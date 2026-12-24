"""Base, setup, focus and link commands.

    /base list | /base use NAME           which sheet you look at (code, overview, files, or the board's own)
    /setup list | /setup use NAME         a premade base + overlays (developer, security, reviewer, ...)
    /setup ask --answers '{"role": ...}'  the questions Atlas asks to assemble a setup, one at a time
    /overlay focus ID [--off]             show only what an overlay is about (the rest fades)
    /plo link FILE | /plo unlink FILE     pull another .plo file's overlays, bases and setups into this board
    /plo links                            the linked files

Bases and setups are defined in .plo files (base.put, setup.put); see bases.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.whiteboard.bases import (all_bases, all_setups, base_problem, base_view, next_step,
                                      setup_problem)
from backend.whiteboard.engine import BOARD_AI, USER, Context
from backend.whiteboard.ops.overlays import add_builtin, json_object, viewer
from backend.whiteboard.overlays import active, expand, shared_overlays, view_of
from backend.whiteboard.registry import OpError, flag, operation

LINKABLE = frozenset({"overlay.put", "overlay.rule", "overlay.builtin", "role.put", "base.put", "setup.put",
                      "widget.put", "when.put"})
"""What a linked .plo file may define: overlays, roles, bases, setups, widgets and reactions, never blocks."""
LINKED_PARTS = ("overlays", "roles", "bases", "setups", "widgets", "reactions")


# Input: ctx (Context), who (str), sid (str | None), spec (dict[str, Any])
# Output: dict[str, Any]
# Processing: Put a setup into one view: its base, exactly its overlays (built-in checks join the board), its focus and level.
# Changed by: Claude Code
# Date: 2026-12-15
def apply_setup(ctx: Context, who: str, sid: str | None, spec: dict[str, Any]) -> dict[str, Any]:
    names = list(spec.get("overlays", []))
    add_builtin(ctx, names)
    shared = shared_overlays(ctx.ws, ctx.board)
    defs = {**shared, **ctx.board.overlays}
    view = view_of(ctx.board, who)
    role = ctx.board.roles.get(view["base_role"] or "", {})
    want = expand(defs, names)
    from_role = set(expand(defs, list(role.get("overlays", [])) + list(shared)))
    focus = [f for f in expand(defs, list(spec.get("focus", []))) if f in want]
    ctx.board.views[who] = {**(ctx.board.views.get(who) or {}), "base_role": view["base_role"],
                            "overlays_add": [o for o in want if o not in from_role],
                            "overlays_remove": sorted(from_role - set(want)),
                            "base": spec.get("base", "code"), "setup": sid, "focus": focus}
    return {"setup": sid, "label": spec.get("label", sid), "base": spec.get("base", "code"),
            "active": active(ctx.board, who, shared), "focus": focus, "level": spec.get("level", 1), "view": who}


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: Every base, and the one the actor is using.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("base.list", command="/base list", mutates=False)
def base_list(ctx: Context) -> dict[str, Any]:
    """Lists the bases (the sheets you can look at) and which one you are using."""
    return {"current": base_view(ctx.board, ctx.actor)["base"],
            "bases": [{"base": bid, **spec, "builtin": bid not in ctx.board.bases}
                      for bid, spec in all_bases(ctx.board).items()]}


# Input: ctx (Context), base (str), person (Any)
# Output: dict[str, Any]
# Processing: Look at another base, keeping the overlays you have on (in the person's view with person, for Atlas).
# Changed by: Claude Code
# Date: 2026-12-15
@operation("base.use", command="/base use")
def base_use(ctx: Context, base: str, person: Any = False) -> dict[str, Any]:
    """Switches the sheet you look at: code (diagram and what each file does), overview, files, or the board's own."""
    bid = str(base).strip()
    bases = all_bases(ctx.board)
    if bid not in bases:
        raise OpError("NOT_FOUND", f"no base {bid!r}; bases: {', '.join(sorted(bases))}")
    who = viewer(ctx, person)
    ctx.board.views[who] = {**(ctx.board.views.get(who) or {}), "base": bid}
    return {"base": bid, "label": bases[bid]["label"], "view": who}


# Input: ctx (Context), base (str), data (Any)
# Output: dict[str, Any]
# Processing: Define or replace one of the board's bases (.plo base statements; people and Atlas).
# Changed by: Claude Code
# Date: 2026-12-15
@operation("base.put", command="/base put")
def base_put(ctx: Context, base: str, data: Any) -> dict[str, Any]:
    """Defines or replaces a base: its label, what is on top (flow or none) and under it (parts, folders or none)."""
    bid = str(base).strip()
    spec = json_object(data, "data")
    problem = base_problem(spec) if bid else "a base needs an id"
    if problem:
        raise OpError("INVALID_ARGS", problem)
    ctx.board.bases[bid] = {"top": "flow", "bottom": "parts", **spec}
    return {"base": bid}


# Input: ctx (Context), base (str)
# Output: dict[str, Any]
# Processing: Remove one of the board's own bases; views on it go back to code.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("base.remove", command="/base remove", agents=False)
def base_remove(ctx: Context, base: str) -> dict[str, Any]:
    """Removes one of the board's own bases (the built-in ones always stay)."""
    bid = str(base).strip()
    if bid not in ctx.board.bases:
        raise OpError("NOT_FOUND", f"the board has no base {bid!r} of its own")
    del ctx.board.bases[bid]
    for view in ctx.board.views.values():
        if view.get("base") == bid:
            view.pop("base", None)
    return {"removed": bid}


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: Every setup, and the one the actor is using.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("setup.list", command="/setup list", mutates=False)
def setup_list(ctx: Context) -> dict[str, Any]:
    """Lists the setups (premade bases with overlays) and which one you are using."""
    return {"current": base_view(ctx.board, ctx.actor)["setup"],
            "setups": [{"setup": sid, **spec, "builtin": sid not in ctx.board.setups}
                       for sid, spec in all_setups(ctx.board).items()]}


# Input: ctx (Context), setup (str), person (Any)
# Output: dict[str, Any]
# Processing: Use a setup: its base, overlays, focus and starting level replace the actor's (or, for Atlas, the person's).
# Changed by: Claude Code
# Date: 2026-12-15
@operation("setup.use", command="/setup use")
def setup_use(ctx: Context, setup: str, person: Any = False) -> dict[str, Any]:
    """Uses a setup (developer, security, reviewer, newcomer, product, or the board's own)."""
    sid = str(setup).strip()
    setups = all_setups(ctx.board)
    if sid not in setups:
        raise OpError("NOT_FOUND", f"no setup {sid!r}; setups: {', '.join(sorted(setups))}")
    return apply_setup(ctx, viewer(ctx, person), sid, setups[sid])


# Input: ctx (Context), setup (str), data (Any)
# Output: dict[str, Any]
# Processing: Define or replace one of the board's setups (.plo setup statements; people and Atlas).
# Changed by: Claude Code
# Date: 2026-12-15
@operation("setup.put", command="/setup put")
def setup_put(ctx: Context, setup: str, data: Any) -> dict[str, Any]:
    """Defines or replaces a setup: a label, a base, its overlays, which of them are focused, and a level."""
    sid = str(setup).strip()
    spec = {"base": "code", "overlays": [], "focus": [], "level": 1, **json_object(data, "data")}
    problem = setup_problem(spec, all_bases(ctx.board), ctx.board.overlays) if sid else "a setup needs an id"
    if problem:
        raise OpError("INVALID_ARGS", problem)
    ctx.board.setups[sid] = spec
    return {"setup": sid}


# Input: ctx (Context), setup (str)
# Output: dict[str, Any]
# Processing: Remove one of the board's own setups.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("setup.remove", command="/setup remove", agents=False)
def setup_remove(ctx: Context, setup: str) -> dict[str, Any]:
    """Removes one of the board's own setups (the built-in ones always stay)."""
    sid = str(setup).strip()
    if sid not in ctx.board.setups:
        raise OpError("NOT_FOUND", f"the board has no setup {sid!r} of its own")
    del ctx.board.setups[sid]
    return {"removed": sid}


# Input: ctx (Context), answers (Any), apply (Any)
# Output: dict[str, Any]
# Processing: The next question Atlas asks, or (every question answered) the assembled setup, put into the person's view unless apply is off.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("setup.ask", command="/setup ask", mutates=False)
def setup_ask(ctx: Context, answers: Any = None, apply: Any = True) -> dict[str, Any]:
    """Asks the next question for assembling your setup (role, then a follow-up, then detail); applies it when done."""
    if ctx.actor not in (USER, BOARD_AI):
        raise OpError("FORBIDDEN", "only the person (or Atlas for them) sets up their view")
    given = json_object(answers or {}, "answers")
    step = next_step({str(k): str(v) for k, v in given.items()})
    if step["done"] and flag(apply):
        step["applied"] = apply_setup(ctx, USER, None, step["setup"])
        ctx.board.views[USER]["answers"] = {str(k): str(v) for k, v in given.items()}
    return step


# Input: ctx (Context), overlay (str), off (Any), person (Any)
# Output: dict[str, Any]
# Processing: Focus an overlay that is on (only what it is about stays clear; the rest fades), or with off stop focusing it (or all of them, when none is named).
# Changed by: Claude Code
# Date: 2026-12-24
@operation("overlay.focus", command="/overlay focus")
def overlay_focus(ctx: Context, overlay: str = "", off: Any = False, person: Any = False) -> dict[str, Any]:
    """Shows only what an overlay is about (the rest fades); --off shows everything again."""
    who = viewer(ctx, person)
    if not overlay and isinstance(off, str) and off.lower() not in ("true", "false"):  # --off NAME
        overlay, off = off, True
    if not overlay and not flag(off):
        raise OpError("INVALID_ARGS", "say which overlay to focus, e.g. /overlay focus cyber_security, "
                                      "or /overlay focus --off to show everything")
    if not overlay:
        ctx.board.views[who] = {**(ctx.board.views.get(who) or {}), "focus": []}
        return {"overlay": None, "focus": [], "view": who}
    shared = shared_overlays(ctx.ws, ctx.board)
    defs = {**shared, **ctx.board.overlays}
    if overlay not in defs and not flag(off):
        raise OpError("NOT_FOUND", f"no overlay {overlay!r} on this board")
    targets = expand(defs, [overlay]) if overlay in defs else [overlay]  # --off also clears one that is gone
    focus = [f for f in base_view(ctx.board, who)["focus"] if f not in targets]
    if not flag(off):
        on = active(ctx.board, who, shared)
        missing = [t for t in targets if t not in on]
        if missing:
            raise OpError("INVALID_ARGS", f"switch {overlay} on first (/overlay on {overlay})")
        focus += targets
    ctx.board.views[who] = {**(ctx.board.views.get(who) or {}), "focus": focus}
    return {"overlay": overlay, "focus": focus, "view": who}


# Input: ctx (Context), file (str)
# Output: Path
# Processing: A linked file's path inside the project: a .plo file that exists and is not the board's own file.
# Changed by: Claude Code
# Date: 2026-12-15
def link_path(ctx: Context, file: str) -> Path:
    name = str(file or "").strip()
    if not name:
        raise OpError("INVALID_ARGS", "say which .plo file to link, e.g. /plo link security.plo")
    if not name.endswith(".plo"):
        name += ".plo"
    root = ctx.ws.root
    path = (root / name).resolve()
    if root not in path.parents:
        raise OpError("FORBIDDEN", "a linked file has to be inside the project")
    if not path.is_file():
        raise OpError("NOT_FOUND", f"there is no {name} in the project")
    own = ctx.ws.store.plo_path
    if Path(own).resolve() == path:
        raise OpError("INVALID_ARGS", "a whiteboard can't link its own file")
    return path


# Input: ctx (Context), file (str)
# Output: dict[str, Any]
# Processing: Link another .plo file: run its overlay, role, base, setup, widget and reaction lines, and mark what they define as coming from it.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("plo.link", command="/plo link")
def plo_link(ctx: Context, file: str) -> dict[str, Any]:
    """Links another .plo file: its overlays, bases, setups, roles, widgets and reactions join this board."""
    from backend.whiteboard.ops.plo import ops_in, read, run

    path = link_path(ctx, file)
    name = path.relative_to(ctx.ws.root).as_posix()
    statements = read(path.read_text(encoding="utf-8"), header=True)
    bad = sorted({op for op in ops_in(statements) if op not in LINKABLE})
    if bad:
        raise OpError("FORBIDDEN", f"{name} runs {bad[0]}; a linked file may only define "
                                   "overlays, checks, roles, bases, setups, widgets and reactions")
    before = {part: dict(getattr(ctx.board, part)) for part in LINKED_PARTS}
    run(ctx, statements)
    added: dict[str, list[str]] = {}
    for part in LINKED_PARTS:
        items = getattr(ctx.board, part)
        for key, spec in items.items():
            if before[part].get(key) != spec:
                items[key] = {**spec, "from": name}
                added.setdefault(part, []).append(key)
    if name not in ctx.board.links:
        ctx.board.links.append(name)
    return {"linked": name, "added": added}


# Input: ctx (Context), file (str)
# Output: dict[str, Any]
# Processing: Unlink a .plo file and remove everything it defined.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("plo.unlink", command="/plo unlink")
def plo_unlink(ctx: Context, file: str) -> dict[str, Any]:
    """Unlinks a .plo file and removes the overlays, bases, setups and the rest it defined."""
    name = str(file or "").strip()
    name = name if name.endswith(".plo") else name + ".plo"
    if name not in ctx.board.links:
        raise OpError("NOT_FOUND", f"{name} is not linked; linked: {ctx.board.links or 'none'}")
    removed: dict[str, list[str]] = {}
    for part in LINKED_PARTS:
        items = getattr(ctx.board, part)
        for key in [k for k, spec in items.items() if spec.get("from") == name]:
            del items[key]
            removed.setdefault(part, []).append(key)
    ctx.board.links.remove(name)
    return {"unlinked": name, "removed": removed}


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: The linked .plo files and what each one defines.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("plo.links", command="/plo links", mutates=False)
def plo_links(ctx: Context) -> dict[str, Any]:
    """Lists the linked .plo files and what each one defines."""
    return {"links": [{"file": name, **{part: sorted(k for k, s in getattr(ctx.board, part).items()
                                                      if s.get("from") == name)
                                        for part in LINKED_PARTS}}
                      for name in ctx.board.links]}
