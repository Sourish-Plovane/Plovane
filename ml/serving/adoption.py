"""Who has used code that came from outside the library, and whether everyone is shown it yet.

The library cannot hold everything, so code found live (GitHub, Hugging Face, a registry) joins it only when
someone uses it. One person's choice is not proof that the code is good for everyone: an adopted entry is shown
in full to the people who used it, and to everyone else only once PROMOTE_AT different people have used it.
Until then others see it at most as one "new" result at the end of a list, so it can still earn its promotion.

Uses are counted by the shared library service when PLOVANE_LIBRARY_SERVICE names one (POST /v1/adopt), so
the count is across people; without one they are counted on this computer, which can only ever see one person.
A person is an anonymous id kept on their computer, never their email.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

PROMOTE_AT = 3
"""Different people who must use an adopted entry before everyone is shown it."""
ADOPTED_TAG = "adopted"
"""Tag on a library entry that joined because someone used it, not because it was harvested and verified."""
SERVICE_TIMEOUT = 4.0
"""Seconds to wait for the shared service before counting locally."""


# Input: none
# Output: Path
# Processing: The folder for this person's Plovane data (PLOVANE_HOME, or ~/.config/plovane).
# Changed by: Claude Code
# Date: 2026-12-16
def user_dir() -> Path:
    return Path(os.environ.get("PLOVANE_HOME") or Path.home() / ".config" / "plovane")


# Input: none
# Output: str
# Processing: This person's anonymous id: PLOVANE_USER_ID, or a random id made once and kept in user_dir()/user_id.
# Changed by: Claude Code
# Date: 2026-12-16
def current_user() -> str:
    if os.environ.get("PLOVANE_USER_ID"):
        return os.environ["PLOVANE_USER_ID"]
    path = user_dir() / "user_id"
    try:
        found = path.read_text().strip()
        if found:
            return found
    except OSError:
        pass
    made = uuid.uuid4().hex
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(made + "\n")
    except OSError:
        pass  # a read-only home still gets an id, for this run
    return made


class AdoptionStore:
    """Uses of adopted entries, one JSON line each ({at, entry, user}), with the distinct users per entry in memory."""

    # Input: path (Path | str)
    # Output: None
    # Processing: Open the store and read the uses already recorded.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._users: dict[str, set[str]] = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    self._users.setdefault(row["entry"], set()).add(row["user"])

    # Input: entry (str), user (str)
    # Output: int
    # Processing: Record that a person used an entry (once per person) and return how many different people have.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def record(self, entry: str, user: str) -> int:
        with self._lock:
            users = self._users.setdefault(entry, set())
            if user not in users:
                users.add(user)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps({"at": time.time(), "entry": entry, "user": user}) + "\n")
            return len(users)

    # Input: entries (list[str]), user (str | None)
    # Output: dict[str, dict[str, Any]]
    # Processing: For each entry, how many different people used it and whether this person is one of them.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def counts(self, entries: list[str], user: str | None = None) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {e: {"adopters": len(self._users.get(e, ())), "mine": bool(user and user in self._users.get(e, ()))}
                    for e in entries}


_local: AdoptionStore | None = None


# Input: none
# Output: AdoptionStore
# Processing: The store on this computer, user_dir()/adoptions.jsonl, opened once.
# Changed by: Claude Code
# Date: 2026-12-16
def local_store() -> AdoptionStore:
    global _local
    if _local is None or _local.path != user_dir() / "adoptions.jsonl":
        _local = AdoptionStore(user_dir() / "adoptions.jsonl")
    return _local


# Input: route (str), body (dict[str, Any])
# Output: dict[str, Any] | None
# Processing: POST to the shared library service, or None when none is set or it does not answer in time.
# Changed by: Claude Code
# Date: 2026-12-16
def _service(route: str, body: dict[str, Any]) -> dict[str, Any] | None:
    base = os.environ.get("PLOVANE_LIBRARY_SERVICE", "").rstrip("/")
    if not base:
        return None
    req = urllib.request.Request(f"{base}{route}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=SERVICE_TIMEOUT) as reply:
            return json.loads(reply.read().decode())
    except (OSError, ValueError):
        return None


# Input: entry (str), user (str | None)
# Output: dict[str, Any]
# Processing: Record one person's use of an adopted entry, on the shared service when there is one, and say whether it is promoted.
# Changed by: Claude Code
# Date: 2026-12-16
def record_use(entry: str, user: str | None = None) -> dict[str, Any]:
    user = user or current_user()
    reply = _service("/v1/adopt", {"entry": entry, "user": user})
    where = "service"
    if reply is None or "adopters" not in reply:
        reply, where = {"adopters": local_store().record(entry, user)}, "this computer"
    count = int(reply["adopters"])
    return {"entry": entry, "adopters": count, "promoted": count >= PROMOTE_AT, "counted_on": where}


# Input: entries (list[str]), user (str | None)
# Output: dict[str, dict[str, Any]]
# Processing: Adopter counts for entries, from the shared service when there is one, else this computer.
# Changed by: Claude Code
# Date: 2026-12-16
def counts(entries: list[str], user: str | None = None) -> dict[str, dict[str, Any]]:
    if not entries:
        return {}
    user = user or current_user()
    reply = _service("/v1/adoption", {"entries": entries, "user": user})
    if reply and isinstance(reply.get("counts"), dict):
        return reply["counts"]
    return local_store().counts(entries, user)


# Input: adopters (int), mine (bool)
# Output: str
# Processing: Who sees an adopted entry: "everyone" once promoted, "you" for a person who used it, otherwise "new".
# Changed by: Claude Code
# Date: 2026-12-16
def exposure(adopters: int, mine: bool) -> str:
    if adopters >= PROMOTE_AT:
        return "everyone"
    return "you" if mine else "new"


# Input: cards (list[dict[str, Any]]), adopted (set[str]), user (str | None)
# Output: list[dict[str, Any]]
# Processing: Apply the promotion rule to search results: unpromoted adopted entries others chose go last, one at most, marked new.
# Changed by: Claude Code
# Date: 2026-12-16
def apply_promotion(cards: list[dict[str, Any]], adopted: set[str], user: str | None = None) -> list[dict[str, Any]]:
    ids = [c.get("block_id") or c.get("id") for c in cards]
    mine_or_theirs = counts([i for i in ids if i in adopted], user)
    kept, new = [], []
    for card, block in zip(cards, ids):
        if block not in adopted:
            kept.append(card)
            continue
        info = mine_or_theirs.get(block, {"adopters": 0, "mine": False})
        card["adopters"] = info["adopters"]
        card["exposure"] = exposure(info["adopters"], info["mine"])
        (new if card["exposure"] == "new" else kept).append(card)
    for card in new[:1]:  # one unproven pick per list: enough to be found and promoted, too few to crowd others out
        card["new"] = True
        kept.append(card)
    return kept
