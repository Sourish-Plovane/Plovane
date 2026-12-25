"""Shared whiteboards: several people on one board, each from their own Plovane.

Every person runs their own local whiteboard server (127.0.0.1). A shared
board lives in a CollabStore (Supabase in production, see supabase/collab.sql);
each local server keeps a linked .plo whiteboard in step with it:

    local edit -> diff against the last synced state -> field ops -> store.push
    store.pull(after=seq) -> fold events in seq order -> write the local board

Merging is last-writer-wins per (block or arrow, field), with a version
counter per field: edits by two people to different blocks, or to different
fields of one block, both survive; two edits to the same field keep the one
the store numbered last, and the loser is told ("overwrote").

Routes (person only, registered by ``register``):

    GET    /api/v1/whiteboard/collab/status            sharing set up? who am I? is this board shared, my role
    POST   /api/v1/whiteboard/collab/share             {"board"} make a shared copy of this whiteboard (I own it)
    POST   /api/v1/whiteboard/collab/invite            {"role": "editor"|"viewer", "days": 1..30} one-time link
    POST   /api/v1/whiteboard/collab/join              {"token" or "link"} accept; opens shared/<name>.plo
    GET    /api/v1/whiteboard/collab/members           members and roles
    POST   /api/v1/whiteboard/collab/members/<id>/role {"role"} owner only
    DELETE /api/v1/whiteboard/collab/members/<id>      owner only
    POST   /api/v1/whiteboard/collab/leave             stop being a member; the local copy stays as a plain whiteboard
    POST   /api/v1/whiteboard/collab/sync              {"cursor", "selected"} push, pull, presence; the page calls it each second
    POST   /api/v1/whiteboard/collab/bye               I left (sign-out, tab closed): my presence goes at once
    GET    /api/v1/whiteboard/collab/boards            every shared board I belong to, and its whiteboard here if any
    POST   /api/v1/whiteboard/collab/open              {"board_id"} open a board I belong to in this project

A viewer's local server also refuses every change to the shared whiteboard
(op, command, undo, redo, prompts) with FORBIDDEN.

Who is calling comes from ``current_user()``: plovane-auth's
``backend.whiteboard.auth_bridge.current_user`` when it is there. For local
development only, ``PLOVANE_COLLAB_STORE=file:<path>`` with
``PLOVANE_COLLAB_USER=<id>:<email>`` uses a file-backed fake store and a fixed
user, so two local servers can share a board without Supabase.
"""

from __future__ import annotations

import copy
import fcntl
import hashlib
import inspect
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

KINDS = ("blocks", "arrows")
"""The parts of a board that are shared, merged field by field."""
WHOLE = "*"
"""The field name of an op that creates (value: the record) or deletes (value: None) a whole block or arrow."""
ROLES = ("owner", "editor", "viewer")
INVITE_ROLES = ("editor", "viewer")
WRITERS = ("owner", "editor")
PRESENCE_SECONDS = 5.0
"""A page beats each second; someone not seen for this long is gone (a "bye" removes them at once)."""
CURSOR_SPAN = 20.0
"""A cursor is a spot on a card: fx, fy are fractions of its width and height, kept within this."""
MAX_INVITE_DAYS = 30
MAX_OPS = 500
COLORS = ("#e11d48", "#2563eb", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d")
LINKS_FILE = "collab.json"


class CollabError(Exception):
    """A refused collaboration request: code is one of the server's envelope codes."""

    # Input: code (str), message (str)
    # Output: None
    # Processing: Keep an envelope error code (FORBIDDEN, NOT_FOUND, ...) and a sentence for the person.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# Merge logic (pure)
# ---------------------------------------------------------------------------

# Input: board (dict[str, Any]) a Board.to_dict() or a synced state
# Output: dict[str, dict[str, Any]]
# Processing: Only the shared parts (blocks and arrows), deep-copied, without version counters.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def extract(board: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {kind: copy.deepcopy(dict(board.get(kind) or {})) for kind in KINDS}


# Input: kind (str), item (str), field (str)
# Output: str
# Processing: The version-counter key of one field of one block or arrow.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def vkey(kind: str, item: str, field: str) -> str:
    return f"{kind}/{item}/{field}"


# Input: base (dict[str, Any]) last synced state (with "_v"), local (dict[str, Any])
# Output: list[dict[str, Any]]
# Processing: Field ops that turn base into local, each with the version of that field it was based on.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def diff(base: dict[str, Any], local: dict[str, Any]) -> list[dict[str, Any]]:
    versions = base.get("_v", {})
    ops: list[dict[str, Any]] = []
    for kind in KINDS:
        old, new = base.get(kind) or {}, local.get(kind) or {}
        for item in sorted(set(old) | set(new)):
            if item not in new:
                ops.append({"t": kind, "id": item, "f": WHOLE, "v": None,
                            "base": versions.get(vkey(kind, item, WHOLE), 0)})
            elif item not in old:
                ops.append({"t": kind, "id": item, "f": WHOLE, "v": copy.deepcopy(new[item]),
                            "base": versions.get(vkey(kind, item, WHOLE), 0)})
            else:
                for field in sorted(set(old[item]) | set(new[item])):
                    if old[item].get(field) != new[item].get(field):
                        ops.append({"t": kind, "id": item, "f": field, "v": copy.deepcopy(new[item].get(field)),
                                    "base": versions.get(vkey(kind, item, field), 0)})
    return ops


# Input: state (dict[str, Any]) a synced state (changed in place), ops (list[dict]), bump (bool)
# Output: list[dict[str, Any]]
# Processing: Apply ops in order, last writer wins; with bump each field's version goes up; returns ops that overwrote a newer value.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def apply_ops(state: dict[str, Any], ops: list[dict[str, Any]], bump: bool = True) -> list[dict[str, Any]]:
    versions = state.setdefault("_v", {})
    overwrote = []
    for op in ops:
        kind, item, field = op.get("t"), op.get("id"), op.get("f")
        if kind not in KINDS or not isinstance(item, str) or not isinstance(field, str):
            continue  # an op from a newer or broken client: skip it, never fail the whole sync
        table = state.setdefault(kind, {})
        key = vkey(kind, item, field)
        if bump and int(op.get("base", 0) or 0) < versions.get(key, 0):
            overwrote.append(op)
        if field == WHOLE:
            if op.get("v") is None:
                table.pop(item, None)
            elif isinstance(op["v"], dict):
                table[item] = copy.deepcopy(op["v"])
                for other in [k for k in versions if k.startswith(f"{kind}/{item}/") and k != key]:
                    if bump:
                        versions[other] = versions.get(other, 0) + 1  # a re-created record replaces every field
        elif item in table:
            table[item][field] = copy.deepcopy(op.get("v"))
        # A field edit to a block someone else deleted is dropped: the delete came first in seq order.
        if bump:
            versions[key] = versions.get(key, 0) + 1
    return overwrote


# Input: state (dict[str, Any]), events (list[dict]) each {"seq", "ops", ...}
# Output: tuple[dict[str, Any], list[dict[str, Any]]]
# Processing: A new state with the events applied in seq order, and the ops that overwrote a newer value.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def fold(state: dict[str, Any], events: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    merged = copy.deepcopy(state)
    lost: list[dict[str, Any]] = []
    for event in sorted(events, key=lambda e: e["seq"]):
        lost.extend(apply_ops(merged, list(event.get("ops") or [])))
    return merged, lost


# Input: ops (list[dict[str, Any]])
# Output: str
# Processing: A short sentence of what some ops did ("moved auth, added payments"), for a toast.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def describe_ops(ops: list[dict[str, Any]]) -> str:
    words: dict[str, str] = {}
    for op in ops:
        name = f"{'arrow ' if op.get('t') == 'arrows' else ''}{op.get('id')}"
        if op.get("f") == WHOLE:
            words[name] = "removed" if op.get("v") is None else "added"
        elif name not in words:
            words[name] = "moved" if op.get("f") in ("x", "y") else "changed"
    parts = [f"{verb} {name}" for name, verb in list(words.items())[:3]]
    if len(words) > 3:
        parts.append(f"and {len(words) - 3} more")
    return ", ".join(parts) or "changed the board"


# Input: user_id (str)
# Output: str
# Processing: A stable colour for one person's cursor, avatar and selection outline.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def color_for(user_id: str) -> str:
    return COLORS[int(hashlib.sha256(user_id.encode()).hexdigest(), 16) % len(COLORS)]


# Input: raw (Any) a cursor from a page
# Output: dict[str, Any] | None
# Processing: {level, block, fx, fy}: the level (zoom path), the card, the spot in it; anything else or broken is None.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def clean_cursor(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("block"), str) or not raw["block"]:
        return None
    spot = []
    for key in ("fx", "fy"):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or abs(value) == float("inf"):
            return None
        spot.append(round(max(-CURSOR_SPAN, min(CURSOR_SPAN, float(value))), 4))
    level = raw.get("level")
    return {"level": str(level)[:400] if isinstance(level, str) else "", "block": raw["block"][:200],
            "fx": spot[0], "fy": spot[1]}


# Input: token (str)
# Output: str
# Processing: The SHA-256 hex of an invite token; only this is ever stored.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# Input: text (str) an invite link or a bare token
# Output: str
# Processing: The token out of a pasted invite link (#join=..., ?join=...) or the text itself.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def token_from(text: str) -> str:
    text = (text or "").strip()
    found = re.search(r"[#?&]join=([A-Za-z0-9_\-]+)", text)
    token = found.group(1) if found else text
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,200}", token):
        raise CollabError("INVALID_ARGS", "that does not look like an invite link; paste the whole link you were sent")
    return token


# ---------------------------------------------------------------------------
# Stores
# ---------------------------------------------------------------------------

class CollabStore:
    """Where shared boards live. Every call names the person making it; the store enforces the roles.

    user is {"id": str, "email": str, ...}. Boards are dicts with id, owner_id, project_name, title,
    snapshot, snapshot_seq, head_seq. Errors are CollabError.
    """

    # Input: user (dict), project (str), title (str), snapshot (dict)
    # Output: dict[str, Any]
    # Processing: Create a board owned by the caller; the caller becomes its owner member.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def create_board(self, user: dict, project: str, title: str, snapshot: dict) -> dict[str, Any]:
        raise NotImplementedError

    # Input: user (dict), board_id (str)
    # Output: dict[str, Any]
    # Processing: One board with the caller's role; NOT_FOUND unless the caller is a member.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def get_board(self, user: dict, board_id: str) -> dict[str, Any]:
        raise NotImplementedError

    # Input: user (dict), board_id (str)
    # Output: str
    # Processing: The caller's role on a board; NOT_FOUND unless the caller is a member.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def my_role(self, user: dict, board_id: str) -> str:
        raise NotImplementedError

    # Input: user (dict), board_id (str), role (str), days (float)
    # Output: dict[str, Any]
    # Processing: Owner only: a one-time invite; the raw token is returned once and only its hash kept.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def create_invite(self, user: dict, board_id: str, role: str, days: float) -> dict[str, Any]:
        raise NotImplementedError

    # Input: user (dict), token (str)
    # Output: dict[str, Any]
    # Processing: Use an invite: the caller joins with its role; expired, used or unknown tokens are refused.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def accept_invite(self, user: dict, token: str) -> dict[str, Any]:
        raise NotImplementedError

    # Input: user (dict), board_id (str)
    # Output: list[dict[str, Any]]
    # Processing: Members only: every member with role and email, owner first.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def members(self, user: dict, board_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    # Input: user (dict), board_id (str), member_id (str), role (str)
    # Output: dict[str, Any]
    # Processing: Owner only: make a member an editor or a viewer.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def set_role(self, user: dict, board_id: str, member_id: str, role: str) -> dict[str, Any]:
        raise NotImplementedError

    # Input: user (dict), board_id (str), member_id (str)
    # Output: None
    # Processing: Owner only (or the member themself): take a member off the board; the owner cannot be removed.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def remove_member(self, user: dict, board_id: str, member_id: str) -> None:
        raise NotImplementedError

    # Input: user (dict), board_id (str), ops (list[dict])
    # Output: int
    # Processing: Editors only: append one event of ops; returns its seq.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def push(self, user: dict, board_id: str, ops: list[dict]) -> int:
        raise NotImplementedError

    # Input: user (dict), board_id (str), after (int)
    # Output: list[dict[str, Any]]
    # Processing: Members only: events with seq > after, in order.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def pull(self, user: dict, board_id: str, after: int) -> list[dict[str, Any]]:
        raise NotImplementedError

    # Input: user (dict), board_id (str), snapshot (dict), seq (int)
    # Output: None
    # Processing: Editors only: fold events up to seq into the board's snapshot.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def compact(self, user: dict, board_id: str, snapshot: dict, seq: int) -> None:
        raise NotImplementedError

    # Input: user (dict), board_id (str), info (dict) cursor and selected
    # Output: list[dict[str, Any]]
    # Processing: Members only: record the caller as here now and return everyone seen in the last PRESENCE_SECONDS.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def heartbeat(self, user: dict, board_id: str, info: dict) -> list[dict[str, Any]]:
        raise NotImplementedError

    # Input: user (dict), board_id (str)
    # Output: None
    # Processing: Forget the caller's presence on a board now (they signed out or closed the page).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def bye(self, user: dict, board_id: str) -> None:
        raise NotImplementedError

    # Input: user (dict)
    # Output: list[dict[str, Any]]
    # Processing: Every board the caller belongs to, newest change first: id, title, project_name, role, people, updated_at.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def my_boards(self, user: dict) -> list[dict[str, Any]]:
        raise NotImplementedError


class FakeStore(CollabStore):
    """The store's rules in memory: the reference the tests check, and what Supabase's RLS mirrors."""

    # Input: clock (Callable[[], float] | None)
    # Output: None
    # Processing: Start empty; tests pass a clock to move time for expiry and presence.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self.clock = clock or time.time
        self.data: dict[str, Any] = {"boards": {}, "members": {}, "invites": {}, "events": {}, "presence": {}}

    # Input: none
    # Output: Iterator[dict[str, Any]]
    # Processing: The data to read or change; FileStore makes this a locked load-and-save.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @contextmanager
    def _txn(self) -> Iterator[dict[str, Any]]:
        yield self.data

    # Input: user (dict | None)
    # Output: str
    # Processing: The caller's id, or UNAUTHENTICATED.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @staticmethod
    def _me(user: dict | None) -> str:
        if not user or not user.get("id"):
            raise CollabError("UNAUTHENTICATED", "sign in to share whiteboards")
        return str(user["id"])

    # Input: data (dict), board_id (str), user (dict), allowed (tuple[str, ...])
    # Output: str
    # Processing: The caller's role on a board; NOT_FOUND for non-members (as RLS hides the row), FORBIDDEN for the wrong role.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def _role(self, data: dict, board_id: str, user: dict, allowed: tuple[str, ...] = ROLES) -> str:
        me = self._me(user)
        role = data["members"].get(board_id, {}).get(me, {}).get("role")
        if board_id not in data["boards"] or role is None:
            raise CollabError("NOT_FOUND", "no such shared board, or you are not a member of it")
        if role not in allowed:
            need = "the owner" if allowed == ("owner",) else "editors"
            raise CollabError("FORBIDDEN", f"only {need} can do that; you are a {role} on this board")
        return role

    # Input: user (dict), project (str), title (str), snapshot (dict)
    # Output: dict[str, Any]
    # Processing: Create a board owned by the caller and add them as its owner member.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def create_board(self, user: dict, project: str, title: str, snapshot: dict) -> dict[str, Any]:
        me = self._me(user)
        with self._txn() as data:
            board_id = str(uuid.uuid4())
            data["boards"][board_id] = {"id": board_id, "owner_id": me, "project_name": project[:200],
                                        "title": title[:200], "snapshot": copy.deepcopy(snapshot),
                                        "snapshot_seq": 0, "head_seq": 0, "updated_at": self.clock()}
            data["members"][board_id] = {me: {"user_id": me, "email": user.get("email", ""), "role": "owner",
                                              "added_at": self.clock()}}
            data["events"][board_id] = []
            return {**copy.deepcopy(data["boards"][board_id]), "role": "owner"}

    # Input: user (dict), board_id (str)
    # Output: dict[str, Any]
    # Processing: One board with the caller's role, members only.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def get_board(self, user: dict, board_id: str) -> dict[str, Any]:
        with self._txn() as data:
            role = self._role(data, board_id, user)
            return {**copy.deepcopy(data["boards"][board_id]), "role": role}

    # Input: user (dict), board_id (str)
    # Output: str
    # Processing: The caller's role, members only.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def my_role(self, user: dict, board_id: str) -> str:
        with self._txn() as data:
            return self._role(data, board_id, user)

    # Input: user (dict), board_id (str), role (str), days (float)
    # Output: dict[str, Any]
    # Processing: Owner only: store the hash of a fresh token with role and expiry; return the token once.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def create_invite(self, user: dict, board_id: str, role: str, days: float) -> dict[str, Any]:
        if role not in INVITE_ROLES:
            raise CollabError("INVALID_ARGS", "an invite gives the role editor or viewer")
        if not 0 < float(days) <= MAX_INVITE_DAYS:
            raise CollabError("INVALID_ARGS", f"an invite lasts between a minute and {MAX_INVITE_DAYS} days")
        token = secrets.token_urlsafe(32)
        with self._txn() as data:
            self._role(data, board_id, user, ("owner",))
            expires = self.clock() + float(days) * 86400
            data["invites"][token_hash(token)] = {"board_id": board_id, "role": role, "expires_at": expires,
                                                  "created_by": self._me(user), "used_by": None, "revoked": False}
            return {"token": token, "role": role, "expires_at": expires, "board_id": board_id}

    # Input: user (dict), token (str)
    # Output: dict[str, Any]
    # Processing: Check the invite (known, not revoked, unused, unexpired), add or upgrade the caller, mark it used.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def accept_invite(self, user: dict, token: str) -> dict[str, Any]:
        me = self._me(user)
        with self._txn() as data:
            invite = data["invites"].get(token_hash(token))
            if invite is None or invite["revoked"] or invite["board_id"] not in data["boards"]:
                raise CollabError("NOT_FOUND", "this invite link is not valid")
            if invite["used_by"] is not None:
                raise CollabError("CONFLICT", "this invite link was already used; ask the owner for a new one")
            if invite["expires_at"] < self.clock():
                raise CollabError("CONFLICT", "this invite link has expired; ask the owner for a new one")
            board_id = invite["board_id"]
            members = data["members"][board_id]
            have = members.get(me, {}).get("role")
            if have is None:
                members[me] = {"user_id": me, "email": user.get("email", ""), "role": invite["role"],
                               "added_at": self.clock()}
                have = invite["role"]
            elif have == "viewer" and invite["role"] == "editor":
                members[me]["role"] = have = "editor"
            invite["used_by"] = me
            return {"board_id": board_id, "role": have}

    # Input: user (dict), board_id (str)
    # Output: list[dict[str, Any]]
    # Processing: Every member, owner first then by when they joined.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def members(self, user: dict, board_id: str) -> list[dict[str, Any]]:
        with self._txn() as data:
            self._role(data, board_id, user)
            rows = list(copy.deepcopy(data["members"][board_id]).values())
            return sorted(rows, key=lambda m: (m["role"] != "owner", m["added_at"]))

    # Input: user (dict), board_id (str), member_id (str), role (str)
    # Output: dict[str, Any]
    # Processing: Owner only: change another member's role to editor or viewer.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def set_role(self, user: dict, board_id: str, member_id: str, role: str) -> dict[str, Any]:
        if role not in INVITE_ROLES:
            raise CollabError("INVALID_ARGS", "a member is an editor or a viewer")
        with self._txn() as data:
            self._role(data, board_id, user, ("owner",))
            row = data["members"][board_id].get(member_id)
            if row is None:
                raise CollabError("NOT_FOUND", "that person is not a member of this board")
            if row["role"] == "owner":
                raise CollabError("FORBIDDEN", "the owner's role cannot change")
            row["role"] = role
            return copy.deepcopy(row)

    # Input: user (dict), board_id (str), member_id (str)
    # Output: None
    # Processing: The owner removes anyone but themself; any other member may remove (leave) themself.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def remove_member(self, user: dict, board_id: str, member_id: str) -> None:
        me = self._me(user)
        with self._txn() as data:
            role = self._role(data, board_id, user)
            if role != "owner" and member_id != me:
                raise CollabError("FORBIDDEN", "only the owner can remove other people")
            row = data["members"][board_id].get(member_id)
            if row is None:
                raise CollabError("NOT_FOUND", "that person is not a member of this board")
            if row["role"] == "owner":
                raise CollabError("FORBIDDEN", "the owner cannot leave or be removed; delete the board instead")
            del data["members"][board_id][member_id]
            data["presence"].get(board_id, {}).pop(member_id, None)

    # Input: user (dict), board_id (str), ops (list[dict])
    # Output: int
    # Processing: Editors only: number the event head_seq+1 and append it.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def push(self, user: dict, board_id: str, ops: list[dict]) -> int:
        if not isinstance(ops, list) or not 0 < len(ops) <= MAX_OPS:
            raise CollabError("INVALID_ARGS", f"ops must be a list of 1 to {MAX_OPS} operations")
        with self._txn() as data:
            self._role(data, board_id, user, WRITERS)
            board = data["boards"][board_id]
            board["head_seq"] += 1
            board["updated_at"] = self.clock()
            data["events"][board_id].append({"seq": board["head_seq"], "user_id": self._me(user),
                                             "email": user.get("email", ""), "ops": copy.deepcopy(ops)})
            return board["head_seq"]

    # Input: user (dict), board_id (str), after (int)
    # Output: list[dict[str, Any]]
    # Processing: Members only: the events after a seq.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def pull(self, user: dict, board_id: str, after: int) -> list[dict[str, Any]]:
        with self._txn() as data:
            self._role(data, board_id, user)
            return [copy.deepcopy(e) for e in data["events"][board_id] if e["seq"] > after]

    # Input: user (dict), board_id (str), snapshot (dict), seq (int)
    # Output: None
    # Processing: Editors only: replace the snapshot when seq is newer than the stored one and not past the head.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def compact(self, user: dict, board_id: str, snapshot: dict, seq: int) -> None:
        with self._txn() as data:
            self._role(data, board_id, user, WRITERS)
            board = data["boards"][board_id]
            if board["snapshot_seq"] < seq <= board["head_seq"]:
                board["snapshot"], board["snapshot_seq"] = copy.deepcopy(snapshot), seq

    # Input: user (dict), board_id (str), info (dict)
    # Output: list[dict[str, Any]]
    # Processing: Members only: note the caller's cursor and selection now; everyone seen recently.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def heartbeat(self, user: dict, board_id: str, info: dict) -> list[dict[str, Any]]:
        me = self._me(user)
        with self._txn() as data:
            self._role(data, board_id, user)
            here = data["presence"].setdefault(board_id, {})
            here[me] = {"user_id": me, "email": user.get("email", ""), "color": color_for(me),
                        "cursor": info.get("cursor"), "selected": info.get("selected"), "seen_at": self.clock()}
            now = self.clock()
            return [copy.deepcopy(p) for p in here.values() if now - p["seen_at"] <= PRESENCE_SECONDS]

    # Input: user (dict), board_id (str)
    # Output: None
    # Processing: Drop the caller's presence row on a board (nothing to drop is fine).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def bye(self, user: dict, board_id: str) -> None:
        me = self._me(user)
        with self._txn() as data:
            self._role(data, board_id, user)
            data["presence"].get(board_id, {}).pop(me, None)

    # Input: user (dict)
    # Output: list[dict[str, Any]]
    # Processing: The boards whose member list holds the caller, as RLS would show them, newest change first.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def my_boards(self, user: dict) -> list[dict[str, Any]]:
        me = self._me(user)
        with self._txn() as data:
            rows = []
            for board_id, people in data["members"].items():
                board = data["boards"].get(board_id)
                if board is None or me not in people:
                    continue
                when = float(board.get("updated_at") or 0)
                rows.append({"board_id": board_id, "title": board["title"], "project_name": board["project_name"],
                             "role": people[me]["role"], "people": len(people), "when": when,
                             "updated_at": datetime.fromtimestamp(when, timezone.utc).isoformat()})
            rows.sort(key=lambda r: -r.pop("when"))
            return rows


class FileStore(FakeStore):
    """FakeStore kept in one JSON file under an exclusive lock: two local servers can share boards (development only)."""

    # Input: path (Path | str), clock (Callable[[], float] | None)
    # Output: None
    # Processing: Remember the file; it is created on first write.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, path: Path | str, clock: Callable[[], float] | None = None) -> None:
        super().__init__(clock)
        self.path = Path(path)

    # Input: none
    # Output: Iterator[dict[str, Any]]
    # Processing: Lock the file, load it, hand it out, then save it atomically and unlock.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @contextmanager
    def _txn(self) -> Iterator[dict[str, Any]]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix(".lock"), "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                data = json.loads(self.path.read_text()) if self.path.exists() else copy.deepcopy(self.data)
                yield data
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data))
                os.replace(tmp, self.path)
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


class SupabaseStore(CollabStore):
    """The shared boards in Supabase, through PostgREST with the person's own JWT; RLS (supabase/collab.sql) enforces roles.

    Never uses the service_role key: only the public anon key (as ``apikey``) and the signed-in person's token.
    """

    # Input: url (str), anon_key (str), transport (Callable | None)
    # Output: None
    # Processing: Keep the project URL and public key; tests inject transport(method, url, headers, body) -> (status, json).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, url: str, anon_key: str, transport: Callable | None = None) -> None:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost"):
            raise CollabError("INVALID_ARGS", "the Supabase URL must be https")
        self.url = url.rstrip("/")
        self.anon_key = anon_key
        self.transport = transport or self._urllib

    # Input: method (str), url (str), headers (dict), body (Any)
    # Output: tuple[int, Any]
    # Processing: One HTTP call with urllib; the status and the decoded JSON (or None).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @staticmethod
    def _urllib(method: str, url: str, headers: dict, body: Any) -> tuple[int, Any]:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as reply:
                raw = reply.read()
                return reply.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw) if raw else None
            except ValueError:
                return exc.code, {"message": raw.decode(errors="replace")[:300]}
        except (urllib.error.URLError, TimeoutError) as exc:
            raise CollabError("INTERNAL", f"cannot reach the sharing service: {exc}") from exc

    # Input: user (dict), method (str), path (str), body (Any), prefer (str)
    # Output: Any
    # Processing: Call PostgREST as the person; map refusals to CollabError codes.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def _call(self, user: dict, method: str, path: str, body: Any = None, prefer: str = "") -> Any:
        token = (user or {}).get("jwt")
        if not token:
            raise CollabError("UNAUTHENTICATED", "sign in to share whiteboards")
        headers = {"apikey": self.anon_key, "Authorization": f"Bearer {token}", "Content-Type": "application/json",
                   "Accept": "application/json"}
        if prefer:
            headers["Prefer"] = prefer
        status, reply = self.transport(method, f"{self.url}/rest/v1/{path}", headers, body)
        if status < 300:
            return reply
        message = (reply or {}).get("message", "") if isinstance(reply, dict) else ""
        code = (reply or {}).get("code", "") if isinstance(reply, dict) else ""
        if status == 401:
            raise CollabError("UNAUTHENTICATED", "your sign-in has expired; sign in again")
        if status == 403 or code == "42501":
            raise CollabError("FORBIDDEN", message or "you do not have permission to do that")
        if code == "22023":
            raise CollabError("CONFLICT", message)
        raise CollabError("INVALID_ARGS" if status < 500 else "INTERNAL", message or f"sharing service error {status}")

    # Input: value (str)
    # Output: str
    # Processing: A value quoted for a PostgREST filter.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @staticmethod
    def _q(value: Any) -> str:
        return urllib.parse.quote(str(value), safe="")

    # Input: user (dict), board_id (str)
    # Output: str
    # Processing: The caller's role, or NOT_FOUND (RLS hides boards from non-members).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def _role(self, user: dict, board_id: str) -> str:
        rows = self._call(user, "GET", f"board_members?select=role&board_id=eq.{self._q(board_id)}"
                                        f"&user_id=eq.{self._q(user.get('id'))}") or []
        if not rows:
            raise CollabError("NOT_FOUND", "no such shared board, or you are not a member of it")
        return rows[0]["role"]

    # Input: user (dict), board_id (str)
    # Output: str
    # Processing: The caller's role from board_members.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def my_role(self, user: dict, board_id: str) -> str:
        return self._role(user, board_id)

    # Input: user (dict), project (str), title (str), snapshot (dict)
    # Output: dict[str, Any]
    # Processing: Insert the board; the database trigger adds the caller as owner.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def create_board(self, user: dict, project: str, title: str, snapshot: dict) -> dict[str, Any]:
        rows = self._call(user, "POST", "boards", {"owner_id": user.get("id"), "project_name": project[:200],
                                                   "title": title[:200], "snapshot": snapshot},
                          prefer="return=representation")
        return {**rows[0], "role": "owner"}

    # Input: user (dict), board_id (str)
    # Output: dict[str, Any]
    # Processing: The board row with the caller's role.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def get_board(self, user: dict, board_id: str) -> dict[str, Any]:
        rows = self._call(user, "GET", f"boards?select=*&id=eq.{self._q(board_id)}") or []
        if not rows:
            raise CollabError("NOT_FOUND", "no such shared board, or you are not a member of it")
        return {**rows[0], "role": self._role(user, board_id)}

    # Input: user (dict), board_id (str), role (str), days (float)
    # Output: dict[str, Any]
    # Processing: Insert the token's hash (RLS: owner only); return the token once.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def create_invite(self, user: dict, board_id: str, role: str, days: float) -> dict[str, Any]:
        if role not in INVITE_ROLES or not 0 < float(days) <= MAX_INVITE_DAYS:
            raise CollabError("INVALID_ARGS", f"an invite gives editor or viewer for up to {MAX_INVITE_DAYS} days")
        token = secrets.token_urlsafe(32)
        expires = time.time() + float(days) * 86400
        when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(expires))
        self._call(user, "POST", "invites", {"board_id": board_id, "token_hash": token_hash(token), "role": role,
                                             "expires_at": when, "created_by": user.get("id")},
                   prefer="return=minimal")
        return {"token": token, "role": role, "expires_at": expires, "board_id": board_id}

    # Input: user (dict), token (str)
    # Output: dict[str, Any]
    # Processing: The collab_accept_invite function checks and uses the invite in one transaction.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def accept_invite(self, user: dict, token: str) -> dict[str, Any]:
        rows = self._call(user, "POST", "rpc/collab_accept_invite", {"p_token": token}) or []
        if not rows:
            raise CollabError("NOT_FOUND", "this invite link is not valid")
        return {"board_id": rows[0]["board_id"], "role": rows[0]["role"]}

    # Input: user (dict), board_id (str)
    # Output: list[dict[str, Any]]
    # Processing: Members, owner first.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def members(self, user: dict, board_id: str) -> list[dict[str, Any]]:
        rows = self._call(user, "GET", f"board_members?select=user_id,email,role,added_at"
                                        f"&board_id=eq.{self._q(board_id)}&order=added_at") or []
        if not rows:
            raise CollabError("NOT_FOUND", "no such shared board, or you are not a member of it")
        return sorted(rows, key=lambda m: m["role"] != "owner")

    # Input: user (dict), board_id (str), member_id (str), role (str)
    # Output: dict[str, Any]
    # Processing: PATCH the member's role (RLS: owner only, never the owner row).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def set_role(self, user: dict, board_id: str, member_id: str, role: str) -> dict[str, Any]:
        if role not in INVITE_ROLES:
            raise CollabError("INVALID_ARGS", "a member is an editor or a viewer")
        rows = self._call(user, "PATCH", f"board_members?board_id=eq.{self._q(board_id)}"
                                          f"&user_id=eq.{self._q(member_id)}", {"role": role},
                          prefer="return=representation") or []
        if not rows:
            raise CollabError("FORBIDDEN", "only the owner can change roles, and not their own")
        return rows[0]

    # Input: user (dict), board_id (str), member_id (str)
    # Output: None
    # Processing: DELETE the member row (RLS: owner removes others, anyone leaves; never the owner).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def remove_member(self, user: dict, board_id: str, member_id: str) -> None:
        rows = self._call(user, "DELETE", f"board_members?board_id=eq.{self._q(board_id)}"
                                           f"&user_id=eq.{self._q(member_id)}", prefer="return=representation") or []
        if not rows:
            raise CollabError("FORBIDDEN", "only the owner can remove other people, and the owner cannot leave")

    # Input: user (dict), board_id (str), ops (list[dict])
    # Output: int
    # Processing: collab_push numbers and appends the event under a row lock.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def push(self, user: dict, board_id: str, ops: list[dict]) -> int:
        return int(self._call(user, "POST", "rpc/collab_push", {"p_board": board_id, "p_ops": ops}))

    # Input: user (dict), board_id (str), after (int)
    # Output: list[dict[str, Any]]
    # Processing: Events after a seq; an empty answer from a board the caller lost access to becomes NOT_FOUND.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def pull(self, user: dict, board_id: str, after: int) -> list[dict[str, Any]]:
        rows = self._call(user, "GET", f"board_events?select=seq,user_id,email,ops&board_id=eq.{self._q(board_id)}"
                                        f"&seq=gt.{int(after)}&order=seq&limit=500") or []
        if not rows:
            self._role(user, board_id)  # nothing new, or no longer a member: tell them apart
        return rows

    # Input: user (dict), board_id (str), snapshot (dict), seq (int)
    # Output: None
    # Processing: collab_compact replaces the snapshot (editors only).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def compact(self, user: dict, board_id: str, snapshot: dict, seq: int) -> None:
        self._call(user, "POST", "rpc/collab_compact", {"p_board": board_id, "p_snapshot": snapshot, "p_seq": seq})

    # Input: user (dict), board_id (str), info (dict)
    # Output: list[dict[str, Any]]
    # Processing: Upsert the caller's presence row, then read rows seen in the last PRESENCE_SECONDS.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def heartbeat(self, user: dict, board_id: str, info: dict) -> list[dict[str, Any]]:
        me = str(user.get("id"))
        now = time.time()
        self._call(user, "POST", "board_presence?on_conflict=board_id,user_id",
                   {"board_id": board_id, "user_id": me, "email": user.get("email", ""), "color": color_for(me),
                    "cursor": info.get("cursor"), "selected": info.get("selected"),
                    "seen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))},
                   prefer="resolution=merge-duplicates,return=minimal")
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - PRESENCE_SECONDS))
        return self._call(user, "GET", f"board_presence?select=user_id,email,color,cursor,selected"
                                        f"&board_id=eq.{self._q(board_id)}&seen_at=gt.{self._q(since)}") or []

    # Input: user (dict), board_id (str)
    # Output: None
    # Processing: DELETE the caller's own presence row (RLS: "members clear own presence").
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def bye(self, user: dict, board_id: str) -> None:
        self._call(user, "DELETE", f"board_presence?board_id=eq.{self._q(board_id)}"
                                   f"&user_id=eq.{self._q(str(user.get('id')))}", prefer="return=minimal")

    # Input: user (dict)
    # Output: list[dict[str, Any]]
    # Processing: The caller's memberships with their boards (one call), then everyone's member rows for the head counts.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def my_boards(self, user: dict) -> list[dict[str, Any]]:
        mine = self._call(user, "GET", "board_members?select=role,boards(id,title,project_name,updated_at)"
                                       f"&user_id=eq.{self._q(str(user.get('id')))}") or []
        mine = [m for m in mine if isinstance(m.get("boards"), dict)]
        people: dict[str, int] = {}
        if mine:
            ids = ",".join(self._q(m["boards"]["id"]) for m in mine)
            for row in self._call(user, "GET", f"board_members?select=board_id&board_id=in.({ids})") or []:
                people[row["board_id"]] = people.get(row["board_id"], 0) + 1
        rows = [{"board_id": m["boards"]["id"], "title": m["boards"].get("title") or "",
                 "project_name": m["boards"].get("project_name") or "", "role": m["role"],
                 "people": people.get(m["boards"]["id"], 1), "updated_at": m["boards"].get("updated_at") or ""}
                for m in mine]
        return sorted(rows, key=lambda r: r["updated_at"], reverse=True)


# ---------------------------------------------------------------------------
# Configuration: which store, which person
# ---------------------------------------------------------------------------

# Input: none
# Output: dict[str, Any]
# Processing: ~/.plovane/supabase.json (url, anon_key) if it is there, else {}; other keys in it are never read.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def saved_supabase() -> dict[str, Any]:
    path = Path(os.environ.get("PLOVANE_HOME") or Path.home() / ".plovane") / "supabase.json"
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {k: raw[k] for k in ("url", "anon_key") if isinstance(raw.get(k), str)}


# Input: none
# Output: tuple[CollabStore | None, str]
# Processing: The store from the environment (file:<path> for development, else Supabase), or None and why.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def store_from_env() -> tuple[CollabStore | None, str]:
    mode = os.environ.get("PLOVANE_COLLAB_STORE", "")
    if mode.startswith("file:"):
        return FileStore(mode[5:]), ""
    saved = saved_supabase()
    url = os.environ.get("PLOVANE_SUPABASE_URL") or saved.get("url", "")
    key = os.environ.get("PLOVANE_SUPABASE_ANON_KEY") or saved.get("anon_key", "")
    if not url or not key:
        return None, ("Sharing is not set up on this computer yet: set PLOVANE_SUPABASE_URL and "
                      "PLOVANE_SUPABASE_ANON_KEY (see 'Shared whiteboards' in backend/whiteboard/README.md).")
    try:
        return SupabaseStore(url, key), ""
    except CollabError as exc:
        return None, exc.message


# Input: raw (Any)
# Output: dict[str, Any] | None
# Processing: One shape for a signed-in person from any auth bridge: id, email, jwt (the Supabase token), or None.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def normalise_user(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raw = {k: getattr(raw, k) for k in ("id", "user_id", "email", "supabase_jwt", "access_token", "jwt", "token")
               if hasattr(raw, k)}
    uid = raw.get("id") or raw.get("user_id")
    if not uid:
        return None
    jwt = (raw.get("supabase_jwt") or raw.get("jwt") or raw.get("access_token") or raw.get("token")
           or os.environ.get("PLOVANE_SUPABASE_JWT"))
    return {"id": str(uid), "email": str(raw.get("email") or ""), "jwt": jwt}


# Input: none
# Output: dict[str, Any] | None
# Processing: The signed-in person: the fixed development user with a file store, else plovane-auth's current_user().
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def current_user() -> dict[str, Any] | None:
    fake = os.environ.get("PLOVANE_COLLAB_USER", "")
    if fake and os.environ.get("PLOVANE_COLLAB_STORE", "").startswith("file:"):
        uid, _, email = fake.partition(":")
        return {"id": uid, "email": email, "jwt": None}
    try:
        from backend.whiteboard import auth_bridge  # written by the login work; absent until then
    except ImportError:
        return None
    reader = getattr(auth_bridge, "current_user", None)
    if reader is None:
        return None
    try:
        if inspect.signature(reader).parameters:
            from flask import has_request_context, request

            user = normalise_user(reader(request) if has_request_context() else None)
        else:
            user = normalise_user(reader())
        if user and not user["jwt"]:
            # The token Supabase checks: one the account service signed for this Supabase project (sub = user id).
            for name in ("current_supabase_jwt", "current_access_token"):
                token_fn = getattr(auth_bridge, name, None)
                if token_fn is not None:
                    user["jwt"] = token_fn()
                    if user["jwt"]:
                        break
        return user
    except Exception:  # noqa: BLE001 - a broken sign-in reads as signed out, never as a crash
        return None


# ---------------------------------------------------------------------------
# Local side: linked whiteboards and the sync loop
# ---------------------------------------------------------------------------

class Links:
    """Which local whiteboard (.plo) is linked to which shared board: .plovane/collab.json."""

    # Input: state_dir (Path) the project's .plovane folder
    # Output: None
    # Processing: Load the links file if there is one.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, state_dir: Path) -> None:
        self.path = Path(state_dir) / LINKS_FILE
        try:
            self.data: dict[str, dict[str, Any]] = json.loads(self.path.read_text()).get("links", {})
        except (OSError, ValueError):
            self.data = {}

    # Input: file (str)
    # Output: dict[str, Any] | None
    # Processing: The link of one whiteboard file, or None.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def get(self, file: str) -> dict[str, Any] | None:
        return self.data.get(file)

    # Input: file (str), link (dict[str, Any] | None)
    # Output: None
    # Processing: Set or drop one link and save the file (0600: it names who you share with).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def put(self, file: str, link: dict[str, Any] | None) -> None:
        if link is None:
            self.data.pop(file, None)
        else:
            self.data[file] = link
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"links": self.data}))
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)


class Collab:
    """Shares local whiteboards and keeps them in step with the store."""

    # Input: root (Path), lock (threading.RLock), store (CollabStore | None), why (str), user_fn (Callable)
    # Output: None
    # Processing: Hold the project root, the board lock, the store and how to find the signed-in person.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, root: Path, lock: Any, store: CollabStore | None, why: str = "",
                 user_fn: Callable[[], dict[str, Any] | None] = current_user) -> None:
        self.root = Path(root)
        self.lock = lock
        self.store = store
        self.why = why
        self.user_fn = user_fn
        self.links = Links(self.root / ".plovane")
        self.busy: dict[str, threading.Lock] = {}

    # Input: none
    # Output: tuple[CollabStore, dict[str, Any]]
    # Processing: The store and the signed-in person, or a CollabError saying what is missing.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def ready(self) -> tuple[CollabStore, dict[str, Any]]:
        if self.store is None:
            raise CollabError("UNAVAILABLE", self.why or "sharing is not set up on this computer")
        user = self.user_fn()
        if not user:
            raise CollabError("UNAUTHENTICATED", "sign in to share whiteboards")
        return self.store, user

    # Input: file (str)
    # Output: dict[str, Any]
    # Processing: The link of a whiteboard, or NOT_FOUND if it is not shared.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def link(self, file: str) -> dict[str, Any]:
        found = self.links.get(file)
        if not found:
            raise CollabError("NOT_FOUND", "this whiteboard is not shared yet; press Share first")
        return found

    # Input: file (str)
    # Output: str | None
    # Processing: The local role on a linked whiteboard, or None when it is not shared.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def role_of(self, file: str) -> str | None:
        found = self.links.get(file)
        return found.get("role") if found else None

    # Input: ws (Any) a Workspace, title (str)
    # Output: dict[str, Any]
    # Processing: Make a shared copy of a whiteboard owned by the caller and link the local file to it.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def share(self, ws: Any, title: str = "") -> dict[str, Any]:
        store, user = self.ready()
        if self.links.get(ws.board_file):
            raise CollabError("CONFLICT", "this whiteboard is already shared")
        with self.lock:
            snapshot = extract(ws.board.to_dict())
        stem = ws.board_file.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        default = self.root.name if ws.is_main else f"{self.root.name} / {stem}"
        board = store.create_board(user, self.root.name, title or default, snapshot)
        self.links.put(ws.board_file, {"board_id": board["id"], "role": "owner", "seq": 0,
                                       "base": {**snapshot, "_v": {}}, "title": board["title"]})
        return {"board_id": board["id"], "role": "owner", "title": board["title"]}

    # Input: workspace (Any) the main Workspace, text (str), open_board (Callable[[str], Any])
    # Output: dict[str, Any]
    # Processing: Accept an invite, then make (or reuse) shared/<title>.plo filled with the board and link it.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def join(self, workspace: Any, text: str, open_board: Callable[[str], Any]) -> dict[str, Any]:
        store, user = self.ready()
        accepted = store.accept_invite(user, token_from(text))
        board = store.get_board(user, accepted["board_id"])
        return self._bring_down(workspace, store, user, board, accepted["role"], open_board)

    # Input: workspace (Any) the main Workspace, board_id (str), open_board (Callable[[str], Any])
    # Output: dict[str, Any]
    # Processing: Open a shared board the person already belongs to in this project (members only, as RLS checks).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def open_shared(self, workspace: Any, board_id: str, open_board: Callable[[str], Any]) -> dict[str, Any]:
        store, user = self.ready()
        if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", board_id or ""):
            raise CollabError("INVALID_ARGS", "board_id is the id of a shared board")
        board = store.get_board(user, board_id)
        return self._bring_down(workspace, store, user, board, board["role"], open_board)

    # Input: none
    # Output: dict[str, Any]
    # Processing: The person's shared boards, each with the whiteboard file it is linked to in this project (or None).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def my_boards(self) -> dict[str, Any]:
        store, user = self.ready()
        here = {link["board_id"]: file for file, link in self.links.data.items()}
        boards = [{**b, "file": here.get(b["board_id"])} for b in store.my_boards(user)]
        return {"boards": boards, "user": {"id": user["id"], "email": user["email"]}}

    # Input: workspace (Any), store (CollabStore), user (dict), board (dict), role (str), open_board (Callable)
    # Output: dict[str, Any]
    # Processing: Reuse this board's linked whiteboard, else make shared/<title>.plo filled with the board and link it.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def _bring_down(self, workspace: Any, store: CollabStore, user: dict, board: dict, role: str,
                    open_board: Callable[[str], Any]) -> dict[str, Any]:
        for file, link in self.links.data.items():
            if link["board_id"] == board["id"]:
                link["role"] = role
                self.links.put(file, link)
                return {"file": file, "role": role, "board_id": board["id"], "title": board["title"]}
        events = store.pull(user, board["id"], int(board.get("snapshot_seq") or 0))
        state, _ = fold({**extract(board["snapshot"]), "_v": dict(board["snapshot"].get("_v", {}))}, events)
        name = re.sub(r"[^a-z0-9]+", "-", (board.get("title") or "board").lower()).strip("-")[:40] or "board"
        file = f"shared/{name}-{board['id'][:6]}.plo"
        with self.lock:
            if not (self.root / file).exists():
                reply = workspace.execute("board.new", {"path": file})
                if not reply.get("ok"):
                    raise CollabError("INTERNAL", (reply.get("error") or {}).get("message", "could not make the file"))
            target = open_board(file)
            write_board(target, state)
        seq = max([int(board.get("snapshot_seq") or 0), *(e["seq"] for e in events)])
        self.links.put(file, {"board_id": board["id"], "role": role, "seq": seq, "base": state,
                              "title": board["title"]})
        return {"file": file, "role": role, "board_id": board["id"], "title": board["title"]}

    # Input: ws (Any) the linked Workspace, info (dict) cursor and selected
    # Output: dict[str, Any]
    # Processing: Push local edits, pull and fold everyone's, write the result, beat presence; says what others changed.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def sync(self, ws: Any, info: dict[str, Any]) -> dict[str, Any]:
        store, user = self.ready()
        file = ws.board_file
        link = self.link(file)
        gate = self.busy.setdefault(file, threading.Lock())
        notes: list[dict[str, Any]] = []
        lost: list[dict[str, Any]] = []
        if gate.acquire(blocking=False):  # another tab is already syncing this board: just beat presence
            try:
                try:
                    role = store.my_role(user, link["board_id"])  # the owner may have changed it
                    if role != link["role"]:
                        link["role"] = role
                        self.links.put(file, link)
                    notes, lost = self._exchange(store, user, ws, link)
                except CollabError as exc:
                    if exc.code == "NOT_FOUND":  # removed from the board (or it was deleted)
                        self.links.put(file, None)
                        return {"removed": True, "file": file,
                                "message": "You are no longer a member of this shared board; your copy stays here."}
                    raise
            finally:
                gate.release()
        clean = {"cursor": clean_cursor(info.get("cursor")),
                 "selected": str(info["selected"])[:200] if info.get("selected") else None}
        presence = [{**p, "me": p["user_id"] == user["id"]} for p in store.heartbeat(user, link["board_id"], clean)]
        return {"role": link["role"], "seq": link["seq"], "changes": notes, "presence": presence,
                "overwrote": [describe_ops([op]) for op in lost], "me": {"id": user["id"], "email": user["email"]}}

    # Input: store (CollabStore), user (dict), ws (Any), link (dict)
    # Output: tuple[list[dict], list[dict]]
    # Processing: One push-pull round; the network calls run outside the board lock; local edits made meanwhile are kept.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def _exchange(self, store: CollabStore, user: dict, ws: Any, link: dict) -> tuple[list[dict], list[dict]]:
        base = link["base"]
        with self.lock:
            ws.sync()
            local = extract(ws.board.to_dict())
        ops = diff(base, local)
        if ops and link["role"] in WRITERS:
            for start in range(0, len(ops), MAX_OPS):
                store.push(user, link["board_id"], ops[start:start + MAX_OPS])
        role = link["role"]
        events = store.pull(user, link["board_id"], int(link["seq"]))
        merged, lost = fold(base, events)
        lost = [op for e in events if e["user_id"] != user["id"] for op in e["ops"] if op in lost]  # theirs replaced a newer value
        with self.lock:
            ws.sync()
            now_local = extract(ws.board.to_dict())
            later = diff({**local, "_v": {}}, now_local)  # edits made while we were on the network
            result = copy.deepcopy(merged)
            apply_ops(result, later, bump=False)
            if role not in WRITERS:
                result = copy.deepcopy(merged)  # a viewer's copy always matches the shared board
            if extract(result) != now_local:
                write_board(ws, result)
        if events:
            link["seq"] = events[-1]["seq"]
        link["base"] = merged
        self.links.put(ws.board_file, link)
        if role in WRITERS and events and link["seq"] % 100 == 0:
            try:
                store.compact(user, link["board_id"], merged, link["seq"])
            except CollabError:
                pass  # compaction only speeds up joining; never fail a sync for it
        notes = [{"user_id": e["user_id"], "email": e.get("email", ""), "color": color_for(e["user_id"]),
                  "summary": describe_ops(e["ops"])} for e in events if e["user_id"] != user["id"]]
        return notes, lost

    # Input: file (str)
    # Output: dict[str, Any]
    # Processing: Leave a shared board (not the owner); the local copy stays as a plain whiteboard.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def leave(self, file: str) -> dict[str, Any]:
        store, user = self.ready()
        link = self.link(file)
        if link["role"] == "owner":
            raise CollabError("FORBIDDEN", "you own this board; remove the others instead of leaving")
        try:
            store.remove_member(user, link["board_id"], user["id"])
        except CollabError as exc:
            if exc.code != "NOT_FOUND":
                raise
        self.links.put(file, None)
        return {"left": True, "file": file}

    # Input: file (str)
    # Output: dict[str, Any]
    # Processing: The person left the page or signed out: drop their presence on this shared board now.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def bye(self, file: str) -> dict[str, Any]:
        store, user = self.ready()
        link = self.link(file)
        try:
            store.bye(user, link["board_id"])
        except CollabError as exc:
            if exc.code != "NOT_FOUND":
                raise
        return {"gone": True}


# Input: ws (Any) a Workspace, state (dict) blocks and arrows
# Output: None
# Processing: Replace the whiteboard's blocks and arrows with a synced state, save, and tell the pages to redraw.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def write_board(ws: Any, state: dict[str, Any]) -> None:
    from backend.whiteboard.model import Arrow, Block

    blocks, arrows = {}, {}
    for item, record in (state.get("blocks") or {}).items():
        try:
            blocks[item] = Block(**record)
        except TypeError:
            continue  # a record from a newer Plovane with fields this one does not know
    for item, record in (state.get("arrows") or {}).items():
        try:
            if record.get("source") in blocks and record.get("target") in blocks:
                arrows[item] = Arrow(**record)
        except TypeError:
            continue
    with ws.store.locked():
        ws.board.blocks, ws.board.arrows = blocks, arrows
        ws.save(force=True)
    ws.emit({"kind": "external", "actor": None, "op": "collab.sync", "command": None, "changes": {}})


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------

WRITE_PATHS = ("/command", "/op", "/undo", "/redo", "/prompt/run", "/prompt/confirm", "/build",
               "/diagram/nested/apply", "/agent/run", "/autopilot")
"""Requests that change a whiteboard; a viewer's server refuses them on a shared board."""


# Input: path (str), raw (dict)
# Output: bool
# Processing: Whether a request would change the board: an op or command that mutates, or any other write path.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def changes_board(path: str, raw: dict[str, Any]) -> bool:
    from backend.whiteboard.registry import OPERATIONS, OpError, changes_board as op_changes

    tail = path.split("/api/v1/whiteboard", 1)[-1]
    if not any(tail == p or tail.startswith(p + "/") for p in WRITE_PATHS):
        return False
    try:
        if tail == "/op":
            spec = OPERATIONS.get(str(raw.get("op")))
            return spec is None or op_changes(spec)
        if tail == "/command":
            from backend.whiteboard.commands import parse

            op, _ = parse(str(raw.get("command", "")))
            return op not in OPERATIONS or op_changes(OPERATIONS[op])
    except OpError:
        return False  # the command itself will be refused with a better message
    return True


# Input: app (Flask), workspace (Workspace), lock (RLock), open_board, current, send, person_only (Callable), collab (Collab | None)
# Output: Collab
# Processing: Add the collab routes and the viewer guard to the whiteboard server; app.config["plovane_collab"] holds the Collab.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def register(app: Any, *, workspace: Any, lock: Any, open_board: Callable, current: Callable, send: Callable,
             person_only: Callable, collab: Collab | None = None) -> Collab:
    from flask import request

    from backend.whiteboard.engine import board_name
    from backend.whiteboard.store import MAIN_BOARD

    if collab is None:
        store, why = store_from_env()
        collab = Collab(workspace.root, lock, store, why)
    app.config["plovane_collab"] = collab
    base = "/api/v1/whiteboard/collab"

    # Input: none
    # Output: dict[str, Any]
    # Processing: The JSON body or {}.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def body() -> dict[str, Any]:
        raw = request.get_json(silent=True)
        return raw if isinstance(raw, dict) else {}

    # Input: work (Callable[[], dict])
    # Output: tuple
    # Processing: Run a collab action for the person only and answer with the envelope (CollabError -> its code).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def answer(work: Callable[[], dict[str, Any]]):
        denied = person_only()
        if denied:
            return denied
        try:
            return send({"ok": True, "data": work(), "error": None})
        except CollabError as exc:
            return send({"ok": False, "data": None, "error": {"code": exc.code, "message": exc.message}})

    # Input: none
    # Output: tuple | None
    # Processing: Refuse changes to a shared whiteboard this person may only view.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.before_request
    def viewer_guard():
        if request.method != "POST" or not request.path.startswith("/api/v1/whiteboard/"):
            return None
        raw = body()
        try:
            file = board_name(workspace.root, request.headers.get("X-Plovane-Board") or request.args.get("board")
                              or raw.get("board") or MAIN_BOARD)
        except Exception:  # noqa: BLE001 - a bad name is refused by the route itself
            return None
        if collab.role_of(file) != "viewer" or not changes_board(request.path, raw):
            return None
        return send({"ok": False, "data": None, "error": {"code": "FORBIDDEN", "message":
                     "you can view this shared whiteboard but not change it; ask its owner to make you an editor"}})

    # Input: none
    # Output: tuple
    # Processing: Whether sharing works here, who is signed in, and this whiteboard's link.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.get(f"{base}/status")
    def collab_status():
        # Input: none
        # Output: dict[str, Any]
        # Processing: The status answer.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-22
        def work() -> dict[str, Any]:
            user = collab.user_fn() if collab.store is not None else None
            link = collab.links.get(current().board_file)
            return {"enabled": collab.store is not None, "why": collab.why if collab.store is None else
                    ("" if user else "Sign in to share whiteboards."),
                    "user": {"id": user["id"], "email": user["email"], "color": color_for(user["id"])} if user else None,
                    "file": current().board_file,
                    "shared": {k: link[k] for k in ("board_id", "role", "title")} if link else None,
                    "shared_files": {f: v["role"] for f, v in collab.links.data.items()}}
        return answer(work)

    # Input: none
    # Output: tuple
    # Processing: Share the current whiteboard.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(f"{base}/share")
    def collab_share():
        return answer(lambda: collab.share(current(), str(body().get("title") or "")[:200]))

    # Input: none
    # Output: tuple
    # Processing: Make an invite link for the current shared whiteboard (owner only).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(f"{base}/invite")
    def collab_invite():
        # Input: none
        # Output: dict[str, Any]
        # Processing: Create the invite and build its link from the page's origin.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-22
        def work() -> dict[str, Any]:
            store, user = collab.ready()
            raw = body()
            link = collab.link(current().board_file)
            try:
                days = float(raw.get("days", 7))
            except (TypeError, ValueError):
                raise CollabError("INVALID_ARGS", "days must be a number") from None
            invite = store.create_invite(user, link["board_id"], str(raw.get("role", "editor")), days)
            invite["link"] = f"{request.host_url.rstrip('/')}/whiteboard#join={invite['token']}"
            return invite
        return answer(work)

    # Input: none
    # Output: tuple
    # Processing: Accept an invite link and open the shared whiteboard locally.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(f"{base}/join")
    def collab_join():
        raw = body()
        return answer(lambda: collab.join(workspace, str(raw.get("link") or raw.get("token") or ""), open_board))

    # Input: none
    # Output: tuple
    # Processing: Every shared board the person belongs to, for the projects library.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.get(f"{base}/boards")
    def collab_boards():
        return answer(collab.my_boards)

    # Input: none
    # Output: tuple
    # Processing: Open one of the person's shared boards in this project (reuses its whiteboard if it is here already).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.post(f"{base}/open")
    def collab_open():
        raw = body()
        return answer(lambda: collab.open_shared(workspace, str(raw.get("board_id") or ""), open_board))

    # Input: none
    # Output: tuple
    # Processing: Members of the current shared whiteboard.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.get(f"{base}/members")
    def collab_members():
        # Input: none
        # Output: dict[str, Any]
        # Processing: Members with their colours, and the caller's id.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-22
        def work() -> dict[str, Any]:
            store, user = collab.ready()
            link = collab.link(current().board_file)
            rows = store.members(user, link["board_id"])
            mine = next((m["role"] for m in rows if m["user_id"] == user["id"]), link["role"])
            if mine != link["role"]:  # the owner changed my role: follow it locally too
                link["role"] = mine
                collab.links.put(current().board_file, link)
            return {"members": [{**m, "color": color_for(m["user_id"])} for m in rows], "me": user["id"],
                    "role": mine}
        return answer(work)

    # Input: member_id (str)
    # Output: tuple
    # Processing: Owner only: change a member's role.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(f"{base}/members/<member_id>/role")
    def collab_role(member_id: str):
        # Input: none
        # Output: dict[str, Any]
        # Processing: Change the role in the store.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-22
        def work() -> dict[str, Any]:
            store, user = collab.ready()
            link = collab.link(current().board_file)
            return store.set_role(user, link["board_id"], member_id, str(body().get("role", "")))
        return answer(work)

    # Input: member_id (str)
    # Output: tuple
    # Processing: Owner only: remove a member.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.delete(f"{base}/members/<member_id>")
    def collab_remove(member_id: str):
        # Input: none
        # Output: dict[str, Any]
        # Processing: Remove the member in the store.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-22
        def work() -> dict[str, Any]:
            store, user = collab.ready()
            link = collab.link(current().board_file)
            if member_id == user["id"]:
                raise CollabError("INVALID_ARGS", "use Leave to remove yourself")
            store.remove_member(user, link["board_id"], member_id)
            return {"removed": member_id}
        return answer(work)

    # Input: none
    # Output: tuple
    # Processing: Leave the current shared whiteboard.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(f"{base}/leave")
    def collab_leave():
        return answer(lambda: collab.leave(current().board_file))

    # Input: none
    # Output: tuple
    # Processing: The page is going away or signing out: drop this person's presence now.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(f"{base}/bye")
    def collab_bye():
        return answer(lambda: collab.bye(current().board_file))

    # Input: none
    # Output: tuple
    # Processing: One sync round for the current whiteboard (the page calls it about once a second).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(f"{base}/sync")
    def collab_sync():
        raw = body()
        return answer(lambda: collab.sync(current(), {"cursor": raw.get("cursor"), "selected": raw.get("selected")}))

    return collab
