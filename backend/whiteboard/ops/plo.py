"""The whiteboard language at work: running .plo text, widgets, reactions and asking agents.

    /plo run "TEXT"              run .plo statements now (Atlas writes these; see backend/whiteboard/plo.py)
    /plo show                    this whiteboard as .plo text
    /plo check "TEXT"            read .plo text and say what is wrong, without running it
    /widget put ID --kind progress --label "Training" --on api --track task:train
    /widget set ID --value 40 --text "epoch 4"      live values (anyone: agents report progress here)
    /widget set ID --item "tests" --item-state done
    /widget log ID "line"
    /widget remove ID | /widget list
    /when put ID --data '{"if": {...}, "do": "plo text"}' | /when remove ID | /when check
    /overlay builtin NAME        put a built-in check on the board
    /agent ask NAME "prompt"     slip a prompt into an agent's chat (people and Atlas)

Widgets and reactions are part of the board, so they travel in the .plo file.
Live values and agent states sit beside the board (backend/whiteboard/widgets.py).
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from backend.whiteboard.engine import BOARD_AI, USER, Context
from backend.whiteboard.plo import (
    ANIMATION_EFFECTS, CHART_STYLES, ITEM_STATES, MAX_POINTS, WIDGET_COLORS, WIDGET_KINDS, WIDGET_PROPS,
    WIDGET_STATES, PloError, Statement, parse,
)
from backend.whiteboard.registry import OpError, operation

MAX_WIDGETS = 60
MAX_REACTIONS = 30
MAX_STATEMENTS = 400
MAX_REACTION_DEPTH = 3
REACTION_OPS = frozenset({"widget.set", "widget.log", "widget.put", "widget.remove", "agent.ask", "overlay.on",
                          "overlay.off", "task.start", "task.update", "task.done", "plo.if"})
"""What a reaction may do when it fires: show things and ask agents, never change code or the drawing."""
DELIVERY: dict[str, Callable[[str, str], dict[str, Any]]] = {}
"""Per project folder: how to slip a prompt into an agent's chat; the server's AgentChat registers itself."""
_depth = threading.local()


# Input: ctx (Context)
# Output: None
# Processing: Refuse anyone but a person or Atlas (the whiteboard AI).
# Changed by: Claude Code
# Date: 2026-12-14
def people_or_atlas(ctx: Context, what: str) -> None:
    if ctx.actor not in (USER, BOARD_AI):
        raise OpError("FORBIDDEN", f"{what}: only a person or Atlas (the whiteboard AI) may do this")


# Input: ctx (Context), statements (list[Statement]), only (frozenset | None)
# Output: list[dict[str, Any]]
# Processing: Run statements in order (an if runs the first branch whose condition holds); each operation checks its caller as usual. Stops at the first error, naming the line.
# Changed by: Claude Code
# Date: 2026-12-14
def run(ctx: Context, statements: list[Statement], only: frozenset[str] | None = None) -> list[dict[str, Any]]:
    from backend.whiteboard.overlay_rules import holds
    from backend.whiteboard.registry import OPERATIONS
    from backend.whiteboard.widgets import Facts

    done: list[dict[str, Any]] = []
    for item in statements:
        if only is not None and item.op not in only:
            raise OpError("FORBIDDEN", f"line {item.line}: {item.op} cannot run here; use {sorted(only)}")
        if item.op == "plo.if":
            facts = Facts(ctx.ws, ctx.board).everything()
            for cond, branch in item.branches:
                if cond is None or holds(cond, facts):
                    done += run(ctx, branch, only)
                    break
            continue
        spec = OPERATIONS.get(item.op)
        if spec is None:
            raise OpError("UNKNOWN_COMMAND", f"line {item.line}: no operation {item.op}")
        needs = spec.confirm(item.args) if callable(spec.confirm) else spec.confirm
        if needs and not ctx.confirmed:
            raise OpError("NEEDS_CONFIRMATION", f"line {item.line}: {spec.command} removes something; "
                                                "run the .plo again with confirm")
        try:
            result = ctx.execute(item.op, item.args)
        except OpError as exc:
            raise OpError(exc.code, f"line {item.line} ({item.source or spec.command}): {exc.message}") from None
        done.append({"line": item.line, "op": item.op, "result": result})
    return done


# Input: text (str), header (bool)
# Output: list[Statement]
# Processing: Read .plo text into statements, turning language errors into INVALID_ARGS.
# Changed by: Claude Code
# Date: 2026-12-14
def read(text: Any, header: bool | None = None) -> list[Statement]:
    text = str(text or "")
    if header is None:
        header = text.lstrip().startswith("plo ")
    try:
        statements = parse(text, header=header)
    except PloError as exc:
        raise OpError("INVALID_ARGS", str(exc)) from None
    if len(statements) > MAX_STATEMENTS:
        raise OpError("INVALID_ARGS", f"at most {MAX_STATEMENTS} statements at once")
    return statements


# Input: ctx (Context), text (str), file (str)
# Output: dict[str, Any]
# Processing: Run .plo text (or a .plo file in the project) as one change; reactions are checked after.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("plo.run", command="/plo run")
def plo_run(ctx: Context, text: Any = None, file: str | None = None) -> dict[str, Any]:
    """Runs .plo statements: drawing, overlays with if/elif/else rules, widgets, reactions, ask (Atlas writes these)."""
    if file:
        path = (ctx.root / str(file)).resolve()
        if ctx.root.resolve() not in path.parents or not path.is_file():
            raise OpError("NOT_FOUND", f"no file {file} in the project")
        text = path.read_text(encoding="utf-8")
    if not text:
        raise OpError("INVALID_ARGS", 'give the .plo text: /plo run "widget progress train \\"Training\\""')
    done = run(ctx, read(text))
    fired = react(ctx)
    return {"ran": len(done), "lines": [{"line": d["line"], "op": d["op"]} for d in done], "reactions": fired}


# Input: ctx (Context), text (str)
# Output: dict[str, Any]
# Processing: Read .plo text and report the statements it holds, or the first mistake, without running anything.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("plo.check", command="/plo check", mutates=False)
def plo_check(ctx: Context, text: Any = "") -> dict[str, Any]:
    """Reads .plo text and says what is wrong with it, without running it."""
    try:
        statements = parse(str(text or ""), header=str(text or "").lstrip().startswith("plo "))
    except PloError as exc:
        return {"ok": False, "line": exc.line, "error": exc.plain}
    return {"ok": True, "statements": [{"line": s.line, "op": s.op} for s in statements]}


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: This whiteboard written as .plo text.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("plo.show", command="/plo show", mutates=False)
def plo_show(ctx: Context) -> dict[str, Any]:
    """Shows this whiteboard as .plo text: the drawing, checks, overlays, widgets and reactions."""
    from backend.whiteboard.plo import render

    return {"text": render(ctx.board, ctx.ws.is_main)}


# -- Widgets ------------------------------------------------------------------

# Input: ctx (Context), value (Any)
# Output: str | None
# Processing: The id of the block a widget sits on, from an id, name or path.
# Changed by: Claude Code
# Date: 2026-12-14
def block_id(ctx: Context, value: Any) -> str | None:
    if value in (None, "", False):
        return None
    try:
        return ctx.board.block(str(value)).id
    except OpError:
        raise OpError("NOT_FOUND", f"no block {value!r} to put the widget on") from None


# Input: name (str), value (Any)
# Output: Any
# Processing: One widget setting checked and cleaned (colors, states and numbers from a fixed set).
# Changed by: Claude Code
# Date: 2026-12-14
def clean_setting(name: str, value: Any) -> Any:
    from backend.whiteboard.registry import number
    from backend.whiteboard.widgets import MAX_TEXT, normal_item

    if name == "color" and value not in WIDGET_COLORS:
        raise OpError("INVALID_ARGS", f"a widget color is one of {list(WIDGET_COLORS)}")
    if name == "state" and value not in WIDGET_STATES:
        raise OpError("INVALID_ARGS", f"a widget state is one of {list(WIDGET_STATES)}")
    if name in ("value", "max"):
        return number(value, name)
    if name == "items":
        if isinstance(value, str):
            value = [v.strip() for v in value.split("|") if v.strip()]
        if not isinstance(value, list):
            raise OpError("INVALID_ARGS", 'items is a list, e.g. ["schema", "API", "tests"] or "schema|API|tests"')
        return [normal_item(v) for v in value][:40]
    if name == "pulse":
        return value not in (False, "false", "off", "no", 0)
    if name == "style" and value not in CHART_STYLES:
        raise OpError("INVALID_ARGS", f"a chart style is one of {list(CHART_STYLES)}")
    if name == "effect" and value not in ANIMATION_EFFECTS:
        raise OpError("INVALID_ARGS", f"an animation effect is one of {list(ANIMATION_EFFECTS)}")
    if name == "seconds":
        seconds = number(value, name)
        if seconds < 0 or seconds > 3600:
            raise OpError("INVALID_ARGS", "seconds is between 0 (forever) and 3600")
        return seconds
    if name in ("points", "labels"):
        if isinstance(value, str):
            value = [v.strip() for v in value.replace("|", ",").split(",") if v.strip()]
        if not isinstance(value, list):
            raise OpError("INVALID_ARGS", f"{name} is a list, e.g. {name} [1, 2, 3]")
        if name == "points":
            return [number(v, "a point") for v in value][-MAX_POINTS:]
        return [str(v)[:40] for v in value][:MAX_POINTS]
    if name == "arrow":
        source, arrow, target = str(value).partition("->")
        if not arrow or not source.strip() or not target.strip():
            raise OpError("INVALID_ARGS", 'an arrow is written "SOURCE -> TARGET"')
        return f"{source.strip()} -> {target.strip()}"
    if name in ("label", "text", "unit", "icon"):
        return str(value)[:MAX_TEXT if name == "text" else 60]
    return value


# Input: ctx (Context), text (str)
# Output: str
# Processing: An arrow written "A -> B" with both ends as block ids, refusing arrows the board does not have.
# Changed by: Claude Code
# Date: 2026-12-16
def arrow_ref(ctx: Context, text: str) -> str:
    source, _, target = text.partition(" -> ")
    a, b = block_id(ctx, source), block_id(ctx, target)
    if not any({arrow.source, arrow.target} == {a, b} for arrow in ctx.board.arrows.values()):
        raise OpError("NOT_FOUND", f"no arrow between {source} and {target} to animate")
    return f"{a} -> {b}"


# Input: ctx (Context), widget, kind, data, label, on, color, value, max, unit, state, text, icon, items, pulse, track (Any)
# Output: dict[str, Any]
# Processing: Put (or replace) a widget's definition on the board; data holds what the .plo statement wrote.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("widget.put", command="/widget put")
def widget_put(ctx: Context, widget: str, kind: str | None = None, data: Any = None, label: Any = None,
               on: Any = None, color: Any = None, value: Any = None, max: Any = None, unit: Any = None,
               state: Any = None, text: Any = None, icon: Any = None, items: Any = None, pulse: Any = None,
               track: Any = None) -> dict[str, Any]:
    """Puts a widget on the board: progress, status, checklist, metric, timer, log, note or highlight (--track task:NAME)."""
    from backend.whiteboard.overlay_rules import RuleError, check_condition
    from backend.whiteboard.ops.overlays import json_object
    from backend.whiteboard.widgets import WidgetStore

    wid = str(widget).strip()
    if not wid or len(wid) > 60 or any(c in wid for c in " \n\t\"'"):
        raise OpError("INVALID_ARGS", "a widget id is one word of up to 60 characters, e.g. train or gpu-run")
    spec = dict(json_object(data, "data")) if data not in (None, "") else {}
    given = {"kind": kind, "label": label, "on": on, "color": color, "value": value, "max": max, "unit": unit,
             "state": state, "text": text, "icon": icon, "items": items, "pulse": pulse}
    spec.update({k: v for k, v in given.items() if v is not None})
    if isinstance(track, str) and track:
        source, _, name = track.partition(":")
        spec["track"] = {"kind": source, "name": name}
    if spec.get("kind") not in WIDGET_KINDS:
        raise OpError("INVALID_ARGS", f"a widget kind is one of {list(WIDGET_KINDS)}")
    unknown = set(spec) - {"kind", "track", "rules", "by", *WIDGET_PROPS}
    if unknown:
        raise OpError("INVALID_ARGS", f"unknown widget settings {sorted(unknown)}; use {list(WIDGET_PROPS)}, "
                                      "track and rules")
    clean: dict[str, Any] = {"kind": spec["kind"]}
    for name in WIDGET_PROPS:
        if name in spec:
            clean[name] = block_id(ctx, spec[name]) if name == "on" else clean_setting(name, spec[name])
    if spec.get("track"):
        track_spec = spec["track"]
        if not isinstance(track_spec, dict) or track_spec.get("kind") not in ("task", "agent") or not track_spec.get("name"):
            raise OpError("INVALID_ARGS", "track is task:NAME or agent:NAME")
        clean["track"] = {"kind": track_spec["kind"], "name": str(track_spec["name"])[:80]}
    rules = spec.get("rules") or []
    if not isinstance(rules, list) or len(rules) > 20:
        raise OpError("INVALID_ARGS", "rules is a list of at most 20 {\"if\": condition, \"set\": {...}}")
    for number, rule in enumerate(rules, start=1):
        try:
            check_condition(rule.get("if", {}))
        except (RuleError, AttributeError) as exc:
            raise OpError("INVALID_ARGS", f"widget rule {number}: {exc}") from None
        sets = rule.get("set")
        if not isinstance(sets, dict) or not sets or set(sets) - set(WIDGET_PROPS) - {"on"}:
            raise OpError("INVALID_ARGS", f"widget rule {number}: set changes {list(WIDGET_PROPS)}")
        rule["set"] = {k: clean_setting(k, v) for k, v in sets.items()}
    if rules:
        clean["rules"] = [{"if": r.get("if", {}), "set": r["set"]} for r in rules]
    if clean["kind"] == "animation":
        if not clean.get("effect"):
            raise OpError("INVALID_ARGS", f"an animation needs an effect: one of {list(ANIMATION_EFFECTS)}")
        if bool(clean.get("on")) == bool(clean.get("arrow")):
            raise OpError("INVALID_ARGS", "an animation moves one block (on BLOCK) or one arrow (arrow \"A -> B\")")
        if clean.get("arrow"):
            clean["arrow"] = arrow_ref(ctx, clean["arrow"])
        elif clean["effect"] == "flow":
            raise OpError("INVALID_ARGS", "flow runs along an arrow: animate A -> B flow")
    if clean["kind"] == "chart":
        clean.setdefault("style", "line")
        if clean.get("labels") and clean.get("points") and clean["style"] in ("bar", "pie") \
                and len(clean["labels"]) != len(clean["points"]):
            raise OpError("INVALID_ARGS", f"{len(clean['labels'])} labels for {len(clean['points'])} points; "
                                          "give one label per point")
    clean["by"] = str(spec.get("by") or ctx.actor)
    existing = ctx.board.widgets.get(wid)
    if existing is None and len(ctx.board.widgets) >= MAX_WIDGETS:
        raise OpError("LIMIT", f"at most {MAX_WIDGETS} widgets on one whiteboard; remove some first")
    ctx.board.widgets[wid] = clean
    if clean["kind"] == "timer" and existing is None and not ctx.dry_run:
        WidgetStore(ctx.ws.root).update(wid, {"started": time.time()}, ctx.actor)
    if clean["kind"] == "animation" and not ctx.dry_run:
        WidgetStore(ctx.ws.root).update(wid, {"started": time.time()}, ctx.actor)  # each animate starts it again
    return {"widget": wid, "replaced": existing is not None, "kind": clean["kind"]}


# Input: ctx (Context), widget (str), item (Any), item_state (Any), **values (Any)
# Output: dict[str, Any]
# Processing: Change a widget's live values (or one checklist item); anyone may, so agents can report progress.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("widget.set", command="/widget set", mutates=False)
def widget_set(ctx: Context, widget: str, value: Any = None, max: Any = None, text: Any = None,
               state: Any = None, color: Any = None, label: Any = None, unit: Any = None, icon: Any = None,
               items: Any = None, pulse: Any = None, on: Any = None, item: Any = None,
               item_state: Any = None, point: Any = None, points: Any = None, labels: Any = None,
               style: Any = None, effect: Any = None, seconds: Any = None) -> dict[str, Any]:
    """Sets a widget's live value, text, state or color (agents report progress with this), or ticks a checklist item."""
    from backend.whiteboard.widgets import WidgetStore

    wid = str(widget).strip()
    spec = ctx.board.widgets.get(wid)
    if spec is None:
        raise OpError("NOT_FOUND", f"no widget {wid!r}; widgets: {sorted(ctx.board.widgets)}")
    store = WidgetStore(ctx.ws.root)
    if item is not None:
        status = str(item_state or "done")
        if status not in ITEM_STATES:
            raise OpError("INVALID_ARGS", f"an item's state is one of {list(ITEM_STATES)}")
        if not ctx.dry_run:
            store.item(wid, str(item), status, spec.get("items") or [], ctx.actor)
    given = {"value": value, "max": max, "text": text, "state": state, "color": color, "label": label,
             "unit": unit, "icon": icon, "items": items, "pulse": pulse, "points": points, "labels": labels,
             "style": style, "effect": effect, "seconds": seconds}
    changes = {k: clean_setting(k, v) for k, v in given.items() if v is not None}
    if point is not None:
        from backend.whiteboard.registry import number

        live = store.load()["values"].get(wid, {})
        before = changes.get("points", live.get("points", spec.get("points") or []))
        changes["points"] = (list(before) + [number(point, "point")])[-MAX_POINTS:]
        changes.setdefault("value", changes["points"][-1])  # so rules and reactions can read the newest point
    if on is not None:
        changes["on"] = block_id(ctx, on)
    if not changes and item is None:
        raise OpError("INVALID_ARGS", "say what to change, e.g. --value 40 --text \"epoch 4\"")
    if changes and not ctx.dry_run:
        store.update(wid, changes, ctx.actor)
    fired = react(ctx)
    return {"widget": wid, "set": changes, **({"item": item} if item is not None else {}), "reactions": fired}


# Input: ctx (Context), widget (str), text (str)
# Output: dict[str, Any]
# Processing: Add a line to a log widget.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("widget.log", command="/widget log", mutates=False)
def widget_log(ctx: Context, widget: str, text: Any = "") -> dict[str, Any]:
    """Adds a line to a log widget (the last 40 lines are kept)."""
    from backend.whiteboard.widgets import WidgetStore

    wid = str(widget).strip()
    if wid not in ctx.board.widgets:
        raise OpError("NOT_FOUND", f"no widget {wid!r}")
    if not str(text).strip():
        raise OpError("INVALID_ARGS", "give the line to add")
    if not ctx.dry_run:
        WidgetStore(ctx.ws.root).log(wid, str(text), ctx.actor)
    return {"widget": wid, "logged": str(text)[:200], "reactions": react(ctx)}


# Input: ctx (Context), widget (str)
# Output: dict[str, Any]
# Processing: Take a widget off the board and forget its live values.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("widget.remove", command="/widget remove")
def widget_remove(ctx: Context, widget: str) -> dict[str, Any]:
    """Removes a widget from the board."""
    from backend.whiteboard.widgets import WidgetStore

    wid = str(widget).strip()
    if ctx.board.widgets.pop(wid, None) is None:
        raise OpError("NOT_FOUND", f"no widget {wid!r}")
    if not ctx.dry_run:
        WidgetStore(ctx.ws.root).forget(wid)
    return {"removed": wid}


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: Every widget as it shows now.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("widget.list", command="/widget list", mutates=False)
def widget_list(ctx: Context) -> dict[str, Any]:
    """Lists the widgets on the board and what each shows now."""
    from backend.whiteboard.widgets import view

    return {"widgets": view(ctx.ws, ctx.board)}


# -- Reactions ------------------------------------------------------------------

# Input: statements (list[Statement])
# Output: list[str]
# Processing: Every operation in statements, branches included.
# Changed by: Claude Code
# Date: 2026-12-14
def ops_in(statements: list[Statement]) -> list[str]:
    found = []
    for item in statements:
        found.append(item.op)
        for _, branch in item.branches:
            found += ops_in(branch)
    return found


# Input: ctx (Context), when (str), data (Any)
# Output: dict[str, Any]
# Processing: Put a reaction: .plo statements that run once each time a condition becomes true.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("when.put", command="/when put")
def when_put(ctx: Context, when: str, data: Any) -> dict[str, Any]:
    """Puts a reaction: when a condition becomes true (a task finishes, a widget passes 90%), run .plo statements once."""
    from backend.whiteboard.overlay_rules import RuleError, check_condition
    from backend.whiteboard.ops.overlays import json_object

    people_or_atlas(ctx, "reactions")
    rid = str(when).strip()
    spec = json_object(data, "data")
    try:
        check_condition(spec.get("if"))
    except RuleError as exc:
        raise OpError("INVALID_ARGS", f"when {rid}: {exc}") from None
    body = str(spec.get("do") or "").strip()
    if not body:
        raise OpError("INVALID_ARGS", "a reaction needs something to do")
    bad = sorted(set(ops_in(read(body, header=False))) - REACTION_OPS)
    if bad:
        raise OpError("FORBIDDEN", f"a reaction may only {sorted(REACTION_OPS - {'plo.if'})}, not {bad}")
    if rid not in ctx.board.reactions and len(ctx.board.reactions) >= MAX_REACTIONS:
        raise OpError("LIMIT", f"at most {MAX_REACTIONS} reactions on one whiteboard")
    ctx.board.reactions[rid] = {"if": spec["if"], "do": body}
    return {"when": rid}


# Input: ctx (Context), when (str)
# Output: dict[str, Any]
# Processing: Remove a reaction.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("when.remove", command="/when remove")
def when_remove(ctx: Context, when: str) -> dict[str, Any]:
    """Removes a reaction."""
    people_or_atlas(ctx, "reactions")
    if ctx.board.reactions.pop(str(when).strip(), None) is None:
        raise OpError("NOT_FOUND", f"no reaction {when!r}")
    return {"removed": str(when).strip()}


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: Check every reaction now and run those whose condition just became true.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("when.check", command="/when check")
def when_check(ctx: Context) -> dict[str, Any]:
    """Checks the reactions now and runs those whose condition just became true."""
    return {"fired": react(ctx)}


# Input: ctx (Context)
# Output: list[str]
# Processing: Run each reaction whose condition holds now but did not last time, as Atlas; nested firing is capped.
# Changed by: Claude Code
# Date: 2026-12-14
def react(ctx: Context) -> list[str]:
    from backend.whiteboard.overlay_rules import holds
    from backend.whiteboard.widgets import Facts, WidgetStore

    reactions = ctx.board.reactions
    depth = getattr(_depth, "value", 0)
    if not reactions or ctx.dry_run or depth >= MAX_REACTION_DEPTH:
        return []
    facts = Facts(ctx.ws, ctx.board).everything()
    store = WidgetStore(ctx.ws.root)
    before = store.load()["fired"]
    now: dict[str, bool] = {}
    for rid, spec in sorted(reactions.items()):
        try:
            now[rid] = holds(spec["if"], facts)
        except Exception:  # noqa: BLE001  (a reaction that cannot be judged does not fire)
            now[rid] = False
    store.remember(now)
    fired = [rid for rid in sorted(now) if now[rid] and not before.get(rid)]
    atlas = Context(ctx.ws, ctx.fs, BOARD_AI, ctx.dry_run, True)
    _depth.value = depth + 1
    try:
        for rid in fired:
            try:
                run(atlas, read(reactions[rid]["do"], header=False), REACTION_OPS)
            except OpError as exc:
                ctx.notes.append(f"reaction {rid} failed: {exc.message}")
    finally:
        _depth.value = depth
    return fired


# -- Built-in checks and asking agents --------------------------------------------

# Input: ctx (Context), overlay (str)
# Output: dict[str, Any]
# Processing: Put a built-in check (and its group, or everything in a group) on the board, without switching it on.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("overlay.builtin", command="/overlay builtin")
def overlay_builtin(ctx: Context, overlay: str) -> dict[str, Any]:
    """Puts a built-in check on the board (a .plo 'check NAME' line); /overlay on shows it."""
    from backend.whiteboard.ops.overlays import add_builtin
    from backend.whiteboard.overlays import stock_overlay

    name = str(overlay).strip()
    if not stock_overlay(name):
        from backend.whiteboard.overlays import default_overlays

        raise OpError("NOT_FOUND", f"no built-in check {name!r}; built-in checks: {sorted(default_overlays())}")
    return {"overlay": name, "added": add_builtin(ctx, [name])}


# Input: ctx (Context), agent (str), text (str)
# Output: dict[str, Any]
# Processing: Slip a prompt into an agent's chat (queued when it is busy); people and Atlas only.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("agent.ask", command="/agent ask", mutates=False)
def agent_ask(ctx: Context, agent: str, text: Any = "") -> dict[str, Any]:
    """Asks an agent something in its chat (Atlas uses it to ask for progress updates); queued if it is busy."""
    people_or_atlas(ctx, "asking agents")
    name = str(agent).strip()
    if name not in ctx.board.agents or name == BOARD_AI:
        raise OpError("NOT_FOUND", f"no agent {name!r}; agents: {sorted(a for a in ctx.board.agents if a != BOARD_AI)}")
    prompt = str(text or "").strip()
    if not prompt:
        raise OpError("INVALID_ARGS", "give the prompt to send")
    if ctx.dry_run:
        return {"agent": name, "delivered": False, "dry_run": True}
    deliver = DELIVERY.get(str(ctx.ws.main.root.resolve()))
    if deliver is None:
        raise OpError("UNAVAILABLE", "agent chats run in the whiteboard server; open the whiteboard to ask agents")
    sender = "Atlas" if ctx.actor == BOARD_AI else "The person"
    return {"agent": name, **deliver(name, f"[{sender} asks] {prompt[:2000]}")}
