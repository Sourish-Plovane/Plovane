"""Overlay and role commands: switch overlays on or off, and pick a role.

Each person or agent has their own view (``board.views``): a role plus the
overlays they switched on or off on top of it. Changing a view never changes
code or anyone else's view, and it can be undone like any other change.
"""

from __future__ import annotations

from typing import Any

import json
import re
from collections import Counter

from backend.whiteboard import overlay_match
from backend.whiteboard.engine import BOARD_AI, USER, Context
from backend.whiteboard.overlays import ANALYZERS, active, expand, shared_overlays, view_of
from backend.whiteboard.registry import OpError, flag, integer, operation


# Input: ctx (Context), overlay (str)
# Output: str
# Processing: An overlay id that exists, or NOT_FOUND listing the ones that do (pointing a template name at /overlay from).
# Changed by: Claude Code
# Date: 2026-11-22
def known(ctx: Context, overlay: str) -> str:
    from backend.whiteboard.overlay_templates import TEMPLATES

    oid = str(overlay).strip()
    defs = all_defs(ctx)
    if oid not in defs:
        if oid in TEMPLATES:
            raise OpError("NOT_FOUND", f"{oid!r} is a template, not an overlay yet: make it with /overlay from {oid}")
        raise OpError("NOT_FOUND", f"no overlay {oid!r}; overlays: {sorted(defs)}")
    return oid


# Input: oid (str)
# Output: bool
# Processing: Whether an id names a built-in check, which custom overlays may not take even while it is off the board.
# Changed by: Claude Code
# Date: 2026-12-14
def builtin_name(oid: str) -> bool:
    from backend.whiteboard.overlays import default_overlays

    return oid in default_overlays()


# Input: ctx (Context), names (list)
# Output: list[str]
# Processing: Put the named built-in checks (and their groups) on the board when they are missing; returns what was added.
# Changed by: Claude Code
# Date: 2026-12-14
def add_builtin(ctx: Context, names: list) -> list[str]:
    from backend.whiteboard.overlays import stock_overlay

    added: list[str] = []
    for name in names:
        oid = str(name).strip()
        if oid in all_defs(ctx):
            continue
        for key, spec in sorted(stock_overlay(oid).items(), key=lambda kv: kv[1].get("source") != "group"):
            if key not in ctx.board.overlays:
                ctx.board.overlays[key] = spec
                added.append(key)
    return added


# Input: ctx (Context)
# Output: dict[str, dict[str, Any]]
# Processing: This whiteboard's overlays plus the custom ones shared from the main whiteboard.
# Changed by: Claude Code
# Date: 2026-12-10
def all_defs(ctx: Context) -> dict[str, dict[str, Any]]:
    return {**shared_overlays(ctx.ws, ctx.board), **ctx.board.overlays}


# Input: ctx (Context), oid (str), on (list[str])
# Output: str
# Processing: An overlay's state for the panel: on or off, and for a group on, off or mixed.
# Changed by: Claude Code
# Date: 2026-11-22
def state(ctx: Context, oid: str, on: list[str]) -> str:
    members = expand(all_defs(ctx), [oid])
    if not members:
        return "off"
    lit = sum(m in on for m in members)
    return "on" if lit == len(members) else "off" if lit == 0 else "mixed"


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: Every overlay with its parent, channel and on/off/mixed state, and the actor's role.
# Changed by: Claude Code
# Date: 2026-11-22
@operation("overlay.list", command="/overlay list",
           mutates=False)
def list_overlays(ctx: Context) -> dict[str, Any]:
    """Lists the overlays, which are on, and the current role."""
    shared = shared_overlays(ctx.ws, ctx.board)
    on = active(ctx.board, ctx.actor, shared)
    rows = [{"overlay": oid, "label": spec.get("label", oid), "source": spec.get("source"),
             "parent": spec.get("parent"), "channel": spec.get("channel"), "state": state(ctx, oid, on),
             **({"shared_from": "main whiteboard"} if oid in shared else {})}
            for oid, spec in all_defs(ctx).items()]
    return {"role": view_of(ctx.board, ctx.actor)["base_role"], "overlays": rows, "active": on}


# Input: ctx (Context), person (Any)
# Output: str
# Processing: Whose view a switch changes: the actor's own, or with person the person's (only the whiteboard AI and the person may).
# Changed by: Claude Code
# Date: 2026-11-25
def viewer(ctx: Context, person: Any) -> str:
    if not flag(person):
        return ctx.actor
    if ctx.actor not in (USER, BOARD_AI):
        raise OpError("FORBIDDEN", "only the whiteboard AI may change the person's view")
    return USER


# Input: ctx (Context), overlay (str), turn_on (bool), who (str | None)
# Output: dict[str, Any]
# Processing: Switch an overlay (or every overlay in a group) on or off in one view (the actor's unless who is given).
# Changed by: Claude Code
# Date: 2026-11-25
def switch(ctx: Context, overlay: str, turn_on: bool, who: str | None = None) -> dict[str, Any]:
    if turn_on:
        add_builtin(ctx, [overlay])  # switching on a built-in check puts it on the board first
    oid = known(ctx, overlay)
    who = who or ctx.actor
    shared = shared_overlays(ctx.ws, ctx.board)
    defs = {**shared, **ctx.board.overlays}
    view = view_of(ctx.board, who)
    role = ctx.board.roles.get(view["base_role"] or "", {})
    from_role = set(expand(defs, list(role.get("overlays", [])) + list(shared)))  # shared ones start on
    add, remove = list(view["overlays_add"]), list(view["overlays_remove"])
    for target in expand(defs, [oid]):
        if turn_on:
            if target in from_role:
                remove = [r for r in remove if r != target]
            elif target not in add:
                add.append(target)
        else:
            if target in from_role:
                if target not in remove:
                    remove.append(target)
            else:
                add = [a for a in add if a != target]
    ctx.board.views[who] = {**(ctx.board.views.get(who) or {}), "base_role": view["base_role"],
                            "overlays_add": add, "overlays_remove": remove}
    on = active(ctx.board, who, shared)
    return {"overlay": oid, "state": state(ctx, oid, on), "active": on, "view": who}


# Input: ctx (Context), overlay (str), person (Any)
# Output: dict[str, Any]
# Processing: Switch an overlay or group on (in the person's view with person, for the whiteboard AI).
# Changed by: Claude Code
# Date: 2026-12-12
@operation("overlay.on", command="/overlay on")
def overlay_on(ctx: Context, overlay: str, person: Any = False) -> dict[str, Any]:
    """Switches an overlay (or every overlay in a group) on in your view; --person: in the person's (whiteboard AI)."""
    return switch(ctx, overlay, True, viewer(ctx, person))


# Input: ctx (Context), overlay (str), person (Any)
# Output: dict[str, Any]
# Processing: Switch an overlay or group off (in the person's view with person, for the whiteboard AI).
# Changed by: Claude Code
# Date: 2026-12-12
@operation("overlay.off", command="/overlay off")
def overlay_off(ctx: Context, overlay: str, person: Any = False) -> dict[str, Any]:
    """Switches an overlay (or every overlay in a group) off in your view; --person: in the person's (whiteboard AI)."""
    return switch(ctx, overlay, False, viewer(ctx, person))


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: Every role with its overlays and starting zoom level, and the actor's current role.
# Changed by: Claude Code
# Date: 2026-11-22
@operation("role.list", command="/role list", mutates=False)
def list_roles(ctx: Context) -> dict[str, Any]:
    """Lists the roles and which one you are using."""
    return {"current": view_of(ctx.board, ctx.actor)["base_role"],
            "roles": [{"role": rid, "label": spec.get("label", rid), "overlays": spec.get("overlays", []),
                       "default_level": spec.get("default_level")} for rid, spec in ctx.board.roles.items()]}


# Input: ctx (Context), role (str)
# Output: dict[str, Any]
# Processing: Use a role: its overlays replace the actor's own additions and removals.
# Changed by: Claude Code
# Date: 2026-11-22
@operation("role.use", command="/role use")
def use_role(ctx: Context, role: str) -> dict[str, Any]:
    """Uses a role (developer, cyber, reviewer, ...): shows that role's overlays."""
    rid = str(role).strip()
    if rid not in ctx.board.roles:
        raise OpError("NOT_FOUND", f"no role {rid!r}; roles: {sorted(ctx.board.roles)}")
    add_builtin(ctx, ctx.board.roles[rid].get("overlays", []))  # a role's built-in checks join the board
    ctx.board.views[ctx.actor] = {**(ctx.board.views.get(ctx.actor) or {}), "base_role": rid,
                                  "overlays_add": [], "overlays_remove": []}
    return {"role": rid, "active": active(ctx.board, ctx.actor),
            "default_level": ctx.board.roles[rid].get("default_level")}


OVERLAY_SOURCES = ("group", "premade", "custom")
CHANNELS = ("fill", "border", "badge", "chip", "icon", "port", "arrows", "line_highlight")
APPEARANCES = ("hidden", "count", "mark", "detail")


# Input: value (Any), name (str)
# Output: dict[str, Any]
# Processing: A JSON object argument: already data (from MCP), or JSON text (from a command line or .plo file).
# Changed by: Claude Code
# Date: 2026-11-22
def json_object(value: Any, name: str) -> dict[str, Any]:
    from backend.whiteboard.ops.boardfile import parsed

    return parsed(value, name, dict)


# Input: ctx (Context), overlay (str), data (Any)
# Output: dict[str, Any]
# Processing: Define or replace one overlay exactly, after checking its shape (handbook section 21.4).
# Changed by: Claude Code
# Date: 2026-11-22
@operation("overlay.put", command="/overlay put", agents=False)
def overlay_put(ctx: Context, overlay: str, data: Any) -> dict[str, Any]:
    """Defines or replaces one overlay (used by .plo files); people only."""
    oid = str(overlay).strip()
    if not oid.replace("_", "").isalnum() or not oid[:1].isalpha() or oid.lower() != oid:
        raise OpError("INVALID_ARGS", "an overlay id is lowercase letters, digits and _, starting with a letter")
    spec = json_object(data, "data")
    if not isinstance(spec.get("label"), str) or not spec["label"].strip():
        raise OpError("INVALID_ARGS", "an overlay needs a label")
    if spec.get("source") not in OVERLAY_SOURCES:
        raise OpError("INVALID_ARGS", f"an overlay's source is one of {list(OVERLAY_SOURCES)}")
    parent = spec.get("parent")
    if parent is not None and ctx.board.overlays.get(parent, {}).get("source") != "group":
        raise OpError("INVALID_ARGS", f"parent {parent!r} must be a group overlay defined before this one")
    if spec["source"] != "group":
        if spec.get("channel") not in CHANNELS:
            raise OpError("INVALID_ARGS", f"an overlay's channel is one of {list(CHANNELS)}")
        appearance = spec.get("appearance")
        if not isinstance(appearance, dict) or any(not str(k).isdigit() or v not in APPEARANCES
                                                   for k, v in appearance.items()):
            raise OpError("INVALID_ARGS", "appearance maps zoom level numbers to hidden, count, mark or detail")
    ctx.board.overlays[oid] = spec
    return {"overlay": oid, "source": spec["source"]}


# Input: ctx (Context), overlay (str)
# Output: dict[str, Any]
# Processing: Remove one overlay and anything inside it; roles and views stop naming them.
# Changed by: Claude Code
# Date: 2026-11-22
@operation("overlay.remove", command="/overlay remove",
           agents=False)
def overlay_remove(ctx: Context, overlay: str) -> dict[str, Any]:
    """Removes an overlay (and the overlays inside a group); people only."""
    oid = known(ctx, overlay)
    gone, frontier = {oid}, [oid]
    while frontier:
        current = frontier.pop()
        for child, spec in ctx.board.overlays.items():
            if spec.get("parent") == current and child not in gone:
                gone.add(child)
                frontier.append(child)
    for name in gone:
        ctx.board.overlays.pop(name, None)
    for role in ctx.board.roles.values():
        role["overlays"] = [o for o in role.get("overlays", []) if o not in gone]
    for view in ctx.board.views.values():
        for key in ("overlays_add", "overlays_remove"):
            view[key] = [o for o in view.get(key, []) if o not in gone]
    return {"removed": sorted(gone)}


# Input: ctx (Context), role (str), data (Any)
# Output: dict[str, Any]
# Processing: Define or replace one role exactly.
# Changed by: Claude Code
# Date: 2026-11-22
@operation("role.put", command="/role put", agents=False)
def role_put(ctx: Context, role: str, data: Any) -> dict[str, Any]:
    """Defines or replaces one role (used by .plo files); people only."""
    rid = str(role).strip()
    spec = json_object(data, "data")
    if not rid or not isinstance(spec.get("label"), str):
        raise OpError("INVALID_ARGS", "a role needs an id and a label")
    names = spec.get("overlays", [])
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise OpError("INVALID_ARGS", "a role's overlays is a list of overlay ids")
    unknown = [n for n in names if n not in ctx.board.overlays]
    if unknown:
        raise OpError("INVALID_ARGS", f"role {rid!r} names overlays that don't exist: {unknown}")
    if not isinstance(spec.get("default_level", 0), int):
        raise OpError("INVALID_ARGS", "a role's default_level is a zoom level number")
    ctx.board.roles[rid] = spec
    return {"role": rid, "overlays": names}


# Input: ctx (Context), role (str)
# Output: dict[str, Any]
# Processing: Remove one role; views that used it fall back to the first role.
# Changed by: Claude Code
# Date: 2026-11-22
@operation("role.remove", command="/role remove", agents=False)
def role_remove(ctx: Context, role: str) -> dict[str, Any]:
    """Removes a role; people only."""
    rid = str(role).strip()
    if rid not in ctx.board.roles:
        raise OpError("NOT_FOUND", f"no role {rid!r}; roles: {sorted(ctx.board.roles)}")
    del ctx.board.roles[rid]
    return {"removed": rid}


EVERY_LEVEL = {"0": "count", "1": "count", "2": "count", "3": "mark", "4": "mark", "5": "detail"}
"""What a custom overlay shows when its author gives no appearance: counts zoomed out, marks zoomed in."""

CUSTOM_KEYS = {"label", "description", "channel", "priority", "appearance", "style", "define_tags", "match", "to",
               "via", "parent"}
"""Keys an AI or person may set on an overlay they define; source, author and created_by are filled in."""

MAX_CUSTOM = 30
"""Custom overlays one board keeps at most, so a looping agent can't flood the panel."""


# Input: ctx (Context), overlay (str), data (Any), show (Any)
# Output: dict[str, Any]
# Processing: Define (or replace) a custom overlay from a rule, check it, and switch it on for the person and the author so it shows straight away. Rules are data, so AI agents may do this too.
# Changed by: Claude Code
# Date: 2026-12-10
@operation("overlay.define", command="/overlay define")
def overlay_define(ctx: Context, overlay: str, data: Any, show: Any = True) -> dict[str, Any]:
    """Defines a custom overlay from a rule (match, define_tags); AI agents may use it to fit overlays to the project."""
    oid = str(overlay).strip().lower()
    raw = json_object(data, "data")
    extra = set(raw) - CUSTOM_KEYS
    if extra:
        raise OpError("INVALID_ARGS", f"unknown keys {sorted(extra)}; an overlay definition may set {sorted(CUSTOM_KEYS)}")
    existing = ctx.board.overlays.get(oid)
    if (existing is not None and existing.get("source") != "custom") or (existing is None and builtin_name(oid)):
        raise OpError("CONFLICT", f"{oid!r} is a built-in overlay; pick another id")
    if existing is not None and ctx.actor != USER and existing.get("author") != ctx.actor:
        raise OpError("FORBIDDEN", f"{oid!r} was defined by {existing.get('author')}; only they or a person can change it")
    if existing is None and sum(1 for v in ctx.board.overlays.values() if v.get("source") == "custom") >= MAX_CUSTOM:
        raise OpError("LIMIT", f"this board already has {MAX_CUSTOM} custom overlays; drop one first")
    if ctx.actor != USER:
        ctx.require(None, "read")  # a rule reads every code file, so the author must be able to as well
    spec = {"label": raw.get("label"), "source": "custom", "created_by": "user" if ctx.actor == USER else "ai",
            "author": ctx.actor, "channel": raw.get("channel", "badge"),
            "appearance": raw.get("appearance") or dict(EVERY_LEVEL),
            **{k: raw[k] for k in ("description", "priority", "style", "define_tags", "match", "to", "via", "parent")
               if raw.get(k) is not None}}
    if spec["channel"] == "arrows" and not raw.get("appearance"):
        spec["appearance"] = {"0": "count", "1": "detail", "2": "count", "3": "detail", "4": "detail", "5": "detail"}
    try:  # strict here, so an AI hears what to fix; files opened with /overlay put only report it in the panel
        overlay_match.check(spec, set(ANALYZERS))
    except overlay_match.RuleError as exc:
        raise OpError("INVALID_ARGS", f"overlay {oid!r}: {exc}") from exc
    result = overlay_put(ctx, oid, spec)
    if show is True or str(show).lower() not in ("false", "0", "no"):
        for who in dict.fromkeys([USER, ctx.actor]):
            view = view_of(ctx.board, who)
            if oid not in active(ctx.board, who):
                view["overlays_remove"] = [o for o in view["overlays_remove"] if o != oid]
                if oid not in view["overlays_add"]:
                    view["overlays_add"].append(oid)
                ctx.board.views[who] = view
    return {**result, "shown": show is True or str(show).lower() not in ("false", "0", "no"),
            "note": "switched on in the Overlays panel; /overlay off hides it"}


# Input: ctx (Context), overlay (str)
# Output: dict[str, Any]
# Processing: Remove a custom overlay: an agent only its own, a person any custom one.
# Changed by: Claude Code
# Date: 2026-12-10
@operation("overlay.drop", command="/overlay drop")
def overlay_drop(ctx: Context, overlay: str) -> dict[str, Any]:
    """Removes a custom overlay (an agent may drop only the ones it defined)."""
    oid = known(ctx, overlay)
    spec = ctx.board.overlays[oid]
    if spec.get("source") != "custom":
        raise OpError("FORBIDDEN", f"{oid!r} is built in; a person can hide it with /overlay off {oid}")
    if ctx.actor != USER and spec.get("author") != ctx.actor:
        raise OpError("FORBIDDEN", f"{oid!r} was defined by {spec.get('author')}; only they or a person can drop it")
    return overlay_remove(ctx, oid)


SUGGEST_SYSTEM = """You design overlays for Plovane, a zoomable whiteboard of a software project.
An overlay highlights blocks (folders, files, functions, services, endpoints) that matter for one question,
or draws arrows between them. Overlays are rules, not code. Reply with JSON only:
{"overlays": [{"id": "lowercase_id", "label": "Short plain label", "description": "one sentence",
  "channel": "badge" | "border" | "fill" | "icon" | "arrows",
  "style": {"color": "red|orange|blue|green|purple|gray", "badge": "2-3 words"},
  "define_tags": {"tag_name": {"engine": "regex", "language": "python|javascript|any", "pattern": "<regex>"}},
  "match": {"node_type": "service|folder|file|function|class|endpoint|finding", "path": "<glob>",
            "has_tag": "<tag>", "reaches": {"tag": "<tag>", "via": "calls|imports|contains"},
            "not_reaches": {"tag": "<tag>", "via": "calls|imports|contains"}},
  "to": {...same keys as match without reaches, arrows channel only...},
  "via": "calls|imports (arrows channel only)"}]}
Rules: match needs at least one key. A tag is defined in define_tags, or is a premade one: %s.
node_type "finding" marks each place a tag is found. Regex patterns run line by line; keep them precise.
Suggest only overlays specific to this project that the premade ones don't already cover."""


# Input: text (str)
# Output: dict[str, Any]
# Processing: The first JSON object in an AI reply (it may wrap it in prose or a code fence).
# Changed by: Claude Code
# Date: 2026-12-10
def first_json(text: str) -> dict[str, Any]:
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    body = fence.group(1) if fence else text[text.find("{"): text.rfind("}") + 1]
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise OpError("LLM_BAD_REPLY", "the AI did not answer with overlay JSON; try again") from exc
    if not isinstance(data, dict):
        raise OpError("LLM_BAD_REPLY", "the AI did not answer with overlay JSON; try again")
    return data


# Input: ctx (Context)
# Output: str
# Processing: A short picture of the project for the AI: languages, folders, files, endpoints and what exists.
# Changed by: Claude Code
# Date: 2026-12-10
def project_brief(ctx: Context) -> str:
    files = sorted(ctx.fs.files_under(""))[:4000]
    languages = Counter(f.rsplit(".", 1)[-1] for f in files if "." in f.rsplit("/", 1)[-1])
    folders = Counter(f.split("/", 1)[0] for f in files if "/" in f)
    kinds = Counter(b.kind for b in ctx.board.blocks.values())
    endpoints = sorted(f"{e.method} {e.path}" for e in ctx.board.endpoints.values())[:40]
    return "\n".join([
        f"Project: {ctx.root.name}",
        f"File types: {dict(languages.most_common(10))}",
        f"Top folders: {dict(folders.most_common(15))}",
        f"Sample files: {files[:80]}",
        f"Whiteboard blocks by kind: {dict(kinds)}",
        f"Endpoints: {endpoints or 'none found yet'}",
        f"Overlays that already exist: {sorted(ctx.board.overlays)}",
    ])


# Input: ctx (Context), focus (str | None), count (Any), provider (str | None)
# Output: dict[str, Any]
# Processing: Ask Plovane's AI to design overlays for this project, then define the ones whose rules check out.
# Changed by: Claude Code
# Date: 2026-12-10
@operation("overlay.suggest", command="/overlay suggest")
def overlay_suggest(ctx: Context, focus: str | None = None, count: Any = 3, provider: str | None = None) -> dict[str, Any]:
    """Asks Plovane's AI to design overlays that fit this project (optionally around a focus) and adds them."""
    want = max(1, min(integer(count, "count") if count is not None else 3, 5))
    if ctx.actor != USER:
        ctx.require(None, "read")
    premade = sorted(set(ANALYZERS))
    prompt = (project_brief(ctx) + f"\n\nDesign up to {want} overlays for this project"
              + (f", focused on: {focus}" if focus else "") + ".")
    reply = ctx.ws.llm_result(prompt, SUGGEST_SYSTEM % ", ".join(premade), provider=provider)
    proposals = first_json(reply["text"]).get("overlays") or []
    added, skipped = [], []
    for item in proposals[:want]:
        if not isinstance(item, dict) or not item.get("id"):
            skipped.append({"overlay": None, "why": "no id"})
            continue
        oid = re.sub(r"[^a-z0-9_]", "_", str(item["id"]).lower()).strip("_") or "overlay"
        if not oid[0].isalpha():
            oid = f"o_{oid}"
        if ctx.board.overlays.get(oid, {}).get("source") not in (None, "custom"):
            oid = f"{oid}_custom"
        data = {k: v for k, v in item.items() if k in CUSTOM_KEYS}
        try:
            overlay_define(ctx, oid, data)
            added.append({"overlay": oid, "label": data.get("label")})
        except OpError as exc:
            skipped.append({"overlay": oid, "why": exc.message})
    if not added:
        raise OpError("LLM_BAD_REPLY", "none of the AI's overlays could run: "
                      + "; ".join(f"{s['overlay']}: {s['why']}" for s in skipped) if skipped else
                      "the AI suggested no overlays")
    return {"added": added, "skipped": skipped, "usage": reply.get("usage", {})}


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: The arrows every arrows-channel overlay that is on draws, for agents and tests.
# Changed by: Claude Code
# Date: 2026-12-10
@operation("overlay.arrows", command="/overlay arrows",
           mutates=False)
def overlay_arrows(ctx: Context) -> dict[str, Any]:
    """Lists the numbered arrows drawn by the arrow overlays that are on (API requests and custom ones)."""
    from backend.whiteboard.overlays import overlay_state

    state = overlay_state(ctx.ws, ctx.board, ctx.actor)
    return {oid: (state["results"].get(oid) or {}).get("arrows", []) for oid in state["active"]
            if (state["defs"].get(oid) or {}).get("channel") == "arrows"}


# Input: ctx (Context), overlay (str), data (Any), show (Any)
# Output: dict[str, Any]
# Processing: Define or replace a custom overlay as if/else rules over the board and live signals, and switch it on for the person.
# Changed by: Claude Code
# Date: 2026-11-25
@operation("overlay.rule", command="/overlay rule")
def overlay_rule(ctx: Context, overlay: str, data: Any, show: Any = True) -> dict[str, Any]:
    """Writes an overlay as if/else rules (e.g. an arrow turns red when its API call fails) and shows it to the person."""
    from backend.whiteboard.overlay_rules import RuleError, validate

    oid = "_".join(str(overlay).strip().lower().replace("-", " ").split())  # "area-api" and "Area API" mean area_api
    if not oid.replace("_", "").isalnum() or not oid[:1].isalpha():
        raise OpError("INVALID_ARGS", "an overlay id is lowercase letters, digits and _, starting with a letter")
    existing = ctx.board.overlays.get(oid)
    if existing is None and builtin_name(oid):
        raise OpError("CONFLICT", f"{oid!r} is a built-in check (add it with /overlay from {oid}); pick another id")
    if existing is not None and existing.get("source") != "custom":
        raise OpError("CONFLICT", f"{oid!r} is a {existing.get('source')} overlay; pick another id")
    spec = json_object(data, "data")
    label = spec.get("label")
    if not isinstance(label, str) or not label.strip():
        raise OpError("INVALID_ARGS", "a rule overlay needs a label")
    try:
        rules = validate(spec.get("rules"))
    except RuleError as exc:
        raise OpError("INVALID_ARGS", str(exc)) from None
    only_arrows = all(r["on"] == "arrow" for r in rules)
    channel = spec.get("channel") or ("arrows" if only_arrows else "badge")
    if channel not in CHANNELS:
        raise OpError("INVALID_ARGS", f"an overlay's channel is one of {list(CHANNELS)}")
    appearance = spec.get("appearance") or {"1": "count", "2": "count", "3": "mark", "4": "mark", "5": "detail"}
    if not isinstance(appearance, dict) or any(not str(k).isdigit() or v not in APPEARANCES for k, v in appearance.items()):
        raise OpError("INVALID_ARGS", "appearance maps zoom level numbers to hidden, count, mark or detail")
    priority = spec.get("priority", 50)
    if not isinstance(priority, int) or not 0 <= priority <= 100:
        raise OpError("INVALID_ARGS", "priority is a whole number from 0 to 100")
    style = spec.get("style") if isinstance(spec.get("style"), dict) else {}
    ctx.board.overlays[oid] = {
        "label": label.strip()[:80], "source": "custom", "created_by": "user" if ctx.actor == USER else "ai",
        "author": ctx.actor, "channel": channel, "priority": priority, "appearance": appearance,
        "style": {k: str(v)[:40] for k, v in style.items() if k in ("color", "badge", "icon")}, "rules": rules}
    shown = None
    if flag(show) and oid not in active(ctx.board, USER):
        shown = switch(ctx, oid, True, USER)["state"]
    from backend.whiteboard.overlay_rules import evaluate

    blocks, arrows = evaluate(ctx.ws, ctx.board, ctx.board.overlays[oid])
    out = {"overlay": oid, "rules": len(rules), "channel": channel, "replaced": existing is not None,
           "shown_to_person": shown == "on", "matches_now": {"blocks": len(blocks), "arrows": len(arrows)}}
    if not blocks and not arrows:
        out["note"] = "matches nothing on the board right now"
    return out


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: The overlay templates: the built-in checks (added with /overlay from NAME) and the premade rule templates with their descriptions and blanks.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("overlay.templates", command="/overlay template list", mutates=False)
def overlay_templates(ctx: Context) -> dict[str, Any]:
    """Lists the premade overlay templates the whiteboard AI fills in for a project (blanks and defaults)."""
    from backend.whiteboard.overlay_templates import listing
    from backend.whiteboard.overlays import default_overlays

    builtin = [{"template": oid, "description": spec.get("label", oid), "params": {}, "builtin": True,
                "on_board": oid in ctx.board.overlays}
               for oid, spec in default_overlays().items()]
    return {"templates": builtin + listing()}


# Input: ctx (Context), template (str), id (str | None), set (Any), label (str | None), show (Any)
# Output: dict[str, Any]
# Processing: Add a built-in check (boards start without them) or fill a premade template's blanks for this project and save it as a rule overlay; shown to whoever added it.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("overlay.from_template", command="/overlay from")
def overlay_from(ctx: Context, template: str, id: str | None = None, set: Any = None,  # noqa: A002
                 label: str | None = None, show: Any = True) -> dict[str, Any]:
    """Makes an overlay from a template (a built-in check, or a premade rule template with its blanks filled in for this project, --set '{...}')."""
    from backend.whiteboard.overlay_templates import instantiate
    from backend.whiteboard.overlays import stock_overlay

    builtin = stock_overlay(str(template).strip())
    if builtin:  # a built-in check: boards start without them
        for oid in sorted(builtin, key=lambda o: builtin[o].get("source") != "group"):
            ctx.board.overlays.setdefault(oid, builtin[oid])
        if label:
            ctx.board.overlays[str(template).strip()]["label"] = str(label)
        if show not in (False, "false", "off", "no"):
            from backend.whiteboard.engine import BOARD_AI

            ctx.execute("overlay.on", {"overlay": str(template).strip(), "person": ctx.actor == BOARD_AI})  # Atlas shows it to you
        return {"overlay": str(template).strip(), "added": sorted(builtin), "template": str(template).strip()}
    given = json_object(set, "set") if set not in (None, "") else {}
    try:
        spec = instantiate(str(template).strip(), given)
    except ValueError as exc:
        raise OpError("INVALID_ARGS", str(exc)) from None
    if label:
        spec["label"] = str(label)
    result = ctx.execute("overlay.rule", {"overlay": str(id or template), "data": spec, "show": show})
    ctx.board.overlays[result["overlay"]]["template"] = str(template).strip()
    return {**result, "template": str(template).strip(), "filled": given}
