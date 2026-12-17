"""Agent memory: the commands behind .plovane/context.plc (backend/whiteboard/plc.py) and the config whiteboard.

    /planes                                   the planes, contexts, overlaps and sends, and the file's text
    /remember "dates are ISO 8601"            save to your context (--with CONTEXT: the overlap you share with it)
    /recall                                   your context's memory and the overlaps it reads
    /send web "the API now has /loans"        carry an item to another context
    /plane add drive2 --label "Research"      a new plane, a separate memory space (people only)
    /context new web --plane main --agents agent-1 --at 300,60      a new context (people only)
    /context join web agent-1                 move an agent into a context (people only)
    /context trim web --budget 2000           cut a context to a token budget, oldest first (people only)

The config whiteboard also uses context.layout (dragging squares), context.move (dragging a memory box),
context.forget, context.apart (an overlap dragged apart) and context.edit. Memory that is trimmed or forgotten is
kept in .plovane/context-trimmed.jsonl.

A project with no context file starts with one plane and one context holding every agent; the file is written the
first time something is remembered or changed.
"""

from __future__ import annotations

import json
import time
from typing import Any

from backend.whiteboard import plc
from backend.whiteboard.engine import BOARD_AI, USER, Context
from backend.whiteboard.registry import OpError, operation


# Input: ctx (Context)
# Output: list[str]
# Processing: The agents placed on the board (not Atlas, which draws for everyone).
# Changed by: Claude Code
# Date: 2026-12-16
def board_agents(ctx: Context) -> list[str]:
    return [name for name in ctx.board.agents if name != BOARD_AI]


# Input: ctx (Context)
# Output: tuple[dict[str, Any], bool]
# Processing: The project's context model and whether its file exists; without one, one plane and one context holding every agent. Squares that overlap get their shared block even when the file was edited by hand or a context grew.
# Changed by: Claude Code
# Date: 2026-12-16
def model_of(ctx: Context) -> tuple[dict[str, Any], bool]:
    try:
        model = plc.load(ctx.root)
    except plc.PlcError as exc:
        raise OpError("INVALID_ARGS", f".plovane/{plc.FILE} could not be read: {exc}") from exc
    if model is None:
        model = plc.starter(board_agents(ctx), ctx.root.name)
        plc.ensure_structure(model, structure(ctx))
        return model, False
    for key in plc.overlaps(model):
        model["shared"].setdefault(key, {"between": key.split("+"), "label": "", "memory": []})
    plc.ensure_structure(model, structure(ctx))
    return model, True


# Input: ctx (Context)
# Output: list[str]
# Processing: The project's structure from the whiteboard, for the permanent partition: the top-level parts (folders, services) and which parts each one's arrows reach.
# Changed by: Claude Code
# Date: 2026-12-16
def structure(ctx: Context) -> list[str]:
    board = getattr(ctx, "board", None)
    if board is None:
        return []
    blocks = board.blocks

    # Input: bid (str)
    # Output: str
    # Processing: The top-level block a block sits in.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def top(bid: str) -> str:
        seen = set()
        while blocks[bid].parent in blocks and bid not in seen:
            seen.add(bid)
            bid = blocks[bid].parent
        return bid

    tops = [b for b in blocks.values() if b.parent not in blocks and b.kind not in ("agent", "note", "text", "sticky")]
    named = [{"id": b.id, "title": b.name + (f" ({b.path})" if b.path and b.path != b.name else "")} for b in tops]
    edges = [{"from": top(a.source), "to": top(a.target)} for a in board.arrows.values()
             if a.source in blocks and a.target in blocks and top(a.source) != top(a.target)]
    return plc.structure_lines(named, edges)


# Input: ctx (Context), model (dict[str, Any])
# Output: dict[str, Any]
# Processing: Run the partitions' clearing rules (what they clear goes to the archive), let Atlas fit and pack the areas, save the model (a bad change becomes INVALID_ARGS) and return what the config whiteboard draws.
# Changed by: Claude Code
# Date: 2026-12-16
def write(ctx: Context, model: dict[str, Any]) -> dict[str, Any]:
    archive(ctx, plc.apply_rules(model), "rules", "cleared by a partition rule")
    plc.arrange(model)  # Atlas keeps the map: areas sized to what they hold, packed clear of each other
    plc.sync_shared(model)
    try:
        plc.save(ctx.root, model)
    except plc.PlcError as exc:
        raise OpError("INVALID_ARGS", str(exc)) from exc
    return plc.graph(model, board_agents(ctx))


# Input: ctx (Context), items (list[dict[str, Any]]), source (str), why (str)
# Output: None
# Processing: Keep memory that was trimmed or forgotten in .plovane/context-trimmed.jsonl.
# Changed by: Claude Code
# Date: 2026-12-16
def archive(ctx: Context, items: list[dict[str, Any]], source: str, why: str) -> None:
    if not items:
        return
    path = ctx.root / ".plovane" / plc.ARCHIVE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps({**item, "at": time.time(), "from": item.get("context", source), "why": why,
                                     "by": ctx.actor, "said_by": item.get("by")}) + "\n")


# Input: ctx (Context), model (dict[str, Any]), name (str | None)
# Output: str
# Processing: The context a command acts for: the one named, else the agent's own, else the only context there is.
# Changed by: Claude Code
# Date: 2026-12-16
def acting_context(ctx: Context, model: dict[str, Any], name: str | None) -> str:
    if name:
        if name not in model["contexts"]:
            raise OpError("NOT_FOUND", f"no context called {name}; contexts: {', '.join(model['contexts']) or 'none'}")
        return name
    own = plc.context_of(model, ctx.actor)
    if own:
        return own
    if len(model["contexts"]) == 1:
        return next(iter(model["contexts"]))
    who = "you are" if ctx.actor == USER else f"{ctx.actor} is"
    raise OpError("INVALID_ARGS", f"{who} in no context here; name one with --context ({', '.join(model['contexts'])})")


# Input: value (Any)
# Output: list[str]
# Processing: A comma list from a flag, or a list.
# Changed by: Claude Code
# Date: 2026-12-16
def listed(value: Any) -> list[str]:
    items = value.split(",") if isinstance(value, str) else value or []
    return [str(v).strip() for v in items if str(v).strip()]


# Input: value (Any)
# Output: dict[str, Any]
# Processing: A mapping given as a dict or as JSON text (from a typed command).
# Changed by: Claude Code
# Date: 2026-12-16
def mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise OpError("INVALID_ARGS", 'write it as JSON, e.g. {"web": [300, 60]}') from exc
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise OpError("INVALID_ARGS", "expected a mapping of context names")
    return value


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: The agent memory as the config whiteboard draws it, with the file's text.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.show", command="/planes", mutates=False)
def show(ctx: Context) -> dict[str, Any]:
    """Shows the agent memory: planes, contexts and their memory, the overlaps they share and the sends."""
    model, exists = model_of(ctx)
    return {"file": f".plovane/{plc.FILE}", "exists": exists, "text": plc.render(model),
            "graph": plc.graph(model, board_agents(ctx))}


# Input: ctx (Context), text (str)
# Output: dict[str, Any]
# Processing: People only: replace the context file with edited text, after checking it reads.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.save", command="/planes save", mutates=False, agents=False)
def save_text(ctx: Context, text: str) -> dict[str, Any]:
    """Saves the context file (.plovane/context.plc) from edited text; people only."""
    try:
        model = plc.parse(str(text or ""))
    except plc.PlcError as exc:
        raise OpError("INVALID_ARGS", str(exc)) from exc
    graph = write(ctx, model)
    return {"saved": f".plovane/{plc.FILE}", "text": plc.render(model), "graph": graph}


# Input: ctx (Context), text (str), shared_with (str | None), context (str | None), partition (str | None), priority (Any)
# Output: dict[str, Any]
# Processing: Save a memory item, optionally in a partition and with a priority, in the actor's context, or in the overlap it shares with another context (saved once, read by both).
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.remember", command="/remember", mutates=False)
def remember(ctx: Context, text: str, shared_with: str | None = None, context: str | None = None,
             partition: str | None = None, priority: Any = None) -> dict[str, Any]:
    """Saves a fact to your context's memory (--in PARTITION files it in a partition, --priority 1-9 says how important
    it is, --with CONTEXT saves it in the overlap you share with that context)."""
    model, _ = model_of(ctx)
    cid = acting_context(ctx, model, context)
    where = cid
    if shared_with:
        key = plc.pair(cid, shared_with)
        if key not in model["shared"]:
            reads = [b["between"][0] if b["between"][1] == cid else b["between"][1]
                     for b in (model["shared"][k] for k in plc.shared_of(model, cid))]
            raise OpError("NOT_FOUND", f"{cid} does not overlap {shared_with}; it overlaps "
                                       f"{', '.join(reads) or 'nothing'}. /send carries an item to any context.")
        where = key
    try:
        rank = int(str(priority)) if priority not in (None, "") else None
        item = plc.remember(model, where, text, ctx.actor, part=partition, priority=rank)
    except ValueError as exc:
        raise OpError("INVALID_ARGS", "priority is a number from 1 (most important) to 9") from exc
    except plc.PlcError as exc:
        raise OpError("INVALID_ARGS", str(exc)) from exc
    write(ctx, model)
    return {"remembered": item["text"], "in": where, "partition": item.get("in"),
            "read_by": model["shared"][where]["between"] if where in model["shared"] else [cid]}


# Input: ctx (Context), context (str | None), last (Any)
# Output: dict[str, Any]
# Processing: The memory the actor's context reads: its own and each overlap's, latest last.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.recall", command="/recall", mutates=False)
def recall(ctx: Context, context: str | None = None, last: Any = plc.SHOWN_MEMORY) -> dict[str, Any]:
    """Shows your context's memory (the project structure apart), and the memory of the overlaps it shares."""
    model, _ = model_of(ctx)
    cid = acting_context(ctx, model, context)
    count = max(1, int(last)) if str(last).isdigit() else plc.SHOWN_MEMORY
    node = model["contexts"][cid]
    loose = [m for m in node["memory"] if not plc.is_permanent(node, m)]
    return {"context": cid, "agents": node["agents"],
            "structure": [m["text"] for m in node["memory"] if plc.is_permanent(node, m)],
            "memory": loose[-count:],
            "shared": {key: model["shared"][key]["memory"][-count:] for key in plc.shared_of(model, cid)}}


# Input: ctx (Context), to (str), text (str), context (str | None)
# Output: dict[str, Any]
# Processing: Carry an item from the actor's context into another context's memory, adding the send arrow when it is new.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.send", command="/send", mutates=False)
def send(ctx: Context, to: str, text: str, context: str | None = None) -> dict[str, Any]:
    """Sends an item from your context to another context (on any plane): it lands in that context's memory."""
    model, _ = model_of(ctx)
    source = acting_context(ctx, model, context)
    try:
        item = plc.send(model, source, to, text, ctx.actor)
    except plc.PlcError as exc:
        raise OpError("INVALID_ARGS", str(exc)) from exc
    write(ctx, model)
    return {"sent": item["text"], "from": source, "to": to}


# Input: ctx (Context), name (str), label (str | None), people (Any)
# Output: dict[str, Any]
# Processing: People only: add a plane, a separate memory space.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.plane", command="/plane add", mutates=False, agents=False)
def add_plane(ctx: Context, name: str, label: str | None = None, people: Any = None) -> dict[str, Any]:
    """Adds a plane: a separate memory space (a drive, a department) with the people who use it. People only."""
    model, _ = model_of(ctx)
    if not plc.valid_id(name) or name in model["planes"]:
        raise OpError("INVALID_ARGS", f"{name!r} is taken or not a usable name (letters, digits, - and _)")
    model["planes"][name] = plc.new_plane(name, label or "")
    model["planes"][name]["people"] = listed(people)
    return {"plane": name, "graph": write(ctx, model)}


# Input: ctx (Context), name (str), plane (str | None), label (str | None), agents (Any), at (Any)
# Output: dict[str, Any]
# Processing: People only: add a context to a plane (clear of the others unless --at says where), moving the agents named into it.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.add", command="/context new", mutates=False, agents=False)
def add_context(ctx: Context, name: str, plane: str | None = None, label: str | None = None, agents: Any = None,
                at: Any = None) -> dict[str, Any]:
    """Adds a context (a square of memory) to a plane; --agents moves agents into it. People only."""
    model, _ = model_of(ctx)
    if not plc.valid_id(name) or name in model["contexts"]:
        raise OpError("INVALID_ARGS", f"{name!r} is taken or not a usable name (letters, digits, - and _)")
    pid = plane or next(iter(model["planes"]), None)
    if pid not in model["planes"]:
        raise OpError("NOT_FOUND", f"no plane called {pid}; add one with /plane add")
    spot = listed(at) if isinstance(at, str) else at
    if spot:
        try:
            x, y = (float(v) for v in spot)
        except (TypeError, ValueError) as exc:
            raise OpError("INVALID_ARGS", "write --at X,Y") from exc
    else:
        right = [plc.rect_of(model, c) for c, v in model["contexts"].items() if v["plane"] == pid]
        x, y = max((r[0] + r[2] for r in right), default=0.0) + 60, 60.0
    model["contexts"][name] = plc.new_context(name, pid, label or "", (x, y))
    moved = []
    for agent in listed(agents):
        if agent not in ctx.board.agents:
            raise OpError("NOT_FOUND", f"no agent {agent!r} on the board")
        plc.join(model, name, agent)
        moved.append(agent)
    report = plc.sync_shared(model)
    return {"context": name, "plane": pid, "agents": moved, "overlaps": report, "graph": write(ctx, model)}


# Input: ctx (Context), context (str), agent (str)
# Output: dict[str, Any]
# Processing: People only: move an agent into a context (an agent works in one at a time).
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.join", command="/context join", mutates=False, agents=False)
def join(ctx: Context, context: str, agent: str) -> dict[str, Any]:
    """Moves an agent into a context, out of any other. People only."""
    model, _ = model_of(ctx)
    if agent not in ctx.board.agents:
        raise OpError("NOT_FOUND", f"no agent {agent!r} on the board")
    try:
        left = plc.join(model, context, agent)
    except plc.PlcError as exc:
        raise OpError("NOT_FOUND", str(exc)) from exc
    return {"agent": agent, "context": context, "left": left, "graph": write(ctx, model)}


# Input: ctx (Context), context (str), budget (Any)
# Output: dict[str, Any]
# Processing: People only: trim a context to a token budget (oldest memory first, kept in the archive); 0 lifts the budget.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.trim", command="/context trim", mutates=False, agents=False)
def trim(ctx: Context, context: str, budget: Any = 0) -> dict[str, Any]:
    """Trims a context to a token budget, oldest memory first (kept in .plovane/context-trimmed.jsonl). People only."""
    model, _ = model_of(ctx)
    try:
        cut = plc.trim(model, context, int(float(budget or 0)) or None)
    except (plc.PlcError, ValueError) as exc:
        raise OpError("INVALID_ARGS", str(exc)) from exc
    archive(ctx, cut, context, "trimmed")
    report = plc.sync_shared(model)
    return {"context": context, "trimmed": len(cut), "tokens": plc.context_tokens(model, context),
            "overlaps": report, "graph": write(ctx, model)}


# Input: ctx (Context), at (Any), planes (Any)
# Output: dict[str, Any]
# Processing: People only (the config whiteboard): move context squares, and onto other planes; overlaps that appear get a shared block, and overlaps pulled apart that hold memory are reported for the person to settle.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.layout", command="/context layout", mutates=False, agents=False)
def layout(ctx: Context, at: Any = None, planes: Any = None) -> dict[str, Any]:
    """Moves context squares on the config whiteboard (and between planes). People only."""
    model, _ = model_of(ctx)
    for cid, plane in mapping(planes).items():
        if cid not in model["contexts"] or plane not in model["planes"]:
            raise OpError("NOT_FOUND", f"no context {cid} or plane {plane}")
        if model["contexts"][cid]["plane"] != plane:
            model["contexts"][cid]["plane"] = plane
            for key in plc.shared_of(model, cid):  # overlaps never cross planes
                if not model["shared"][key]["memory"]:
                    del model["shared"][key]
    for cid, spot in mapping(at).items():
        if cid not in model["contexts"]:
            raise OpError("NOT_FOUND", f"no context called {cid}")
        try:
            area = model["contexts"][cid]["area"]
            x, y = round(float(spot[0]) / plc.CELL), round(float(spot[1]) / plc.CELL)
            model["contexts"][cid]["area"] = [x, y, x + area[2] - area[0], y + area[3] - area[1]]
        except (TypeError, ValueError, IndexError) as exc:
            raise OpError("INVALID_ARGS", "positions are [x, y]") from exc
    report = plc.sync_shared(model)
    try:
        graph = write(ctx, model)
    except OpError:
        # Moved onto another plane while still holding shared memory with its old neighbour: settle that first.
        raise OpError("CONFLICT", "that context still shares memory across planes; settle the overlap first")
    return {"overlaps": report, "graph": graph}


# Input: ctx (Context), source (str), index (Any), target (str)
# Output: dict[str, Any]
# Processing: People only: move a memory item to another context or overlap (dragging a memory box).
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.move", command="/context move", mutates=False, agents=False)
def move(ctx: Context, source: str, index: Any, target: str) -> dict[str, Any]:
    """Moves one memory item to another context or overlap. People only."""
    model, _ = model_of(ctx)
    try:
        item = plc.move_memory(model, source, int(index), target)
    except (plc.PlcError, ValueError) as exc:
        raise OpError("INVALID_ARGS", str(exc)) from exc
    return {"moved": item["text"], "to": target, "graph": write(ctx, model)}


# Input: ctx (Context), source (str), index (Any)
# Output: dict[str, Any]
# Processing: People only: forget one memory item (kept in the archive).
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.forget", command="/context forget", mutates=False, agents=False)
def forget(ctx: Context, source: str, index: Any) -> dict[str, Any]:
    """Forgets one memory item from a context or overlap (kept in .plovane/context-trimmed.jsonl). People only."""
    model, _ = model_of(ctx)
    node = model["contexts"].get(source) or model["shared"].get(source)
    try:
        if node and plc.is_permanent(node, node["memory"][int(index)]):
            raise OpError("INVALID_ARGS", "that is the project structure, which is never cleared; "
                                          "Atlas updates it when the whiteboard changes")
        item = node["memory"].pop(int(index)) if node else None
    except (IndexError, ValueError):
        item = None
    if item is None:
        raise OpError("NOT_FOUND", f"{source} has no memory item {index}")
    archive(ctx, [item], source, "forgotten")
    return {"forgot": item["text"], "graph": write(ctx, model)}


# Input: ctx (Context), key (str), keep (str)
# Output: dict[str, Any]
# Processing: People only: settle an overlap dragged apart: its memory goes to one context, both, or nowhere (kept in the archive).
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.apart", command="/context apart", mutates=False, agents=False)
def apart(ctx: Context, key: str, keep: str) -> dict[str, Any]:
    """Settles an overlap dragged apart: --keep CONTEXT, both or drop decides where its memory goes. People only."""
    model, _ = model_of(ctx)
    block = model["shared"].get(key)
    if block and keep == "drop":
        archive(ctx, block["memory"], key, "overlap removed")
    try:
        plc.resolve_apart(model, key, keep)
    except plc.PlcError as exc:
        raise OpError("INVALID_ARGS", str(exc)) from exc
    return {"settled": key, "kept_in": keep, "graph": write(ctx, model)}


# Input: ctx (Context), context (str), name (str), label (str | None), priority (Any), keep_last (Any), clear_after (str | None), permanent (Any), remove (Any)
# Output: dict[str, Any]
# Processing: People only: add, change or remove a partition of a context's memory and its rules (priority, keep last N, clear after 2d, permanent); removing one keeps its memory, unfiled.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.partition", command="/context partition", mutates=False, agents=False)
def set_partition(ctx: Context, context: str, name: str, label: str | None = None, priority: Any = None,
                  keep_last: Any = None, clear_after: str | None = None, permanent: Any = None,
                  remove: Any = None) -> dict[str, Any]:
    """Adds, changes or removes a partition of a context's memory: --priority 1-9, --keep-last N, --clear-after 2d,
    --permanent (never cleared), --remove. People only."""
    model, _ = model_of(ctx)
    cid = acting_context(ctx, model, context)
    node = model["contexts"][cid]
    if name == plc.STRUCTURE:
        raise OpError("INVALID_ARGS", "the project structure partition is Atlas's: it is permanent and comes first")
    if not plc.valid_id(name):
        raise OpError("INVALID_ARGS", "a partition name is letters, digits, '-', '_' or '.'")
    found = plc.partition(node, name)
    if remove not in (None, False, "", "false", "no"):
        if not found:
            raise OpError("NOT_FOUND", f"{cid} has no partition {name}")
        node["partitions"].remove(found)
        for item in node["memory"]:
            if item.get("in") == name:
                item.pop("in")
        return {"removed": name, "context": cid, "graph": write(ctx, model)}
    if not found:
        found = {"id": name, "label": name, "permanent": False, "priority": plc.DEFAULT_PRIORITY,
                 "keep_last": None, "clear_after": None}
        node["partitions"].append(found)
    try:
        if label is not None:
            found["label"] = " ".join(str(label).split())[:60] or name
        if priority not in (None, ""):
            found["priority"] = int(str(priority))
            if not 1 <= found["priority"] <= 9:
                raise ValueError
        if keep_last not in (None, ""):
            found["keep_last"] = int(str(keep_last)) or None
        if clear_after not in (None, ""):
            found["clear_after"] = None if str(clear_after) in ("0", "never") else str(clear_after).replace(" ", "")
            if found["clear_after"] and not plc.seconds_in(found["clear_after"]):
                raise OpError("INVALID_ARGS", "clear after takes a time like 30m, 6h, 2d or 1w (or never)")
        if permanent is not None:
            found["permanent"] = str(permanent).lower() not in ("false", "no", "0", "off")
    except ValueError as exc:
        raise OpError("INVALID_ARGS", "priority goes from 1 (most important) to 9; keep last takes a count") from exc
    if found["permanent"] and (found["keep_last"] or found["clear_after"]):
        raise OpError("INVALID_ARGS", "a permanent partition is never cleared, so it takes no keep last or clear after")
    return {"partition": dict(found), "context": cid, "graph": write(ctx, model)}


# Input: ctx (Context), target (str), label (str | None), about (str | None), people (Any)
# Output: dict[str, Any]
# Processing: People only: rename a plane, context or overlap, describe a context, or set a plane's people.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("context.edit", command="/context edit", mutates=False, agents=False)
def edit(ctx: Context, target: str, label: str | None = None, about: str | None = None,
         people: Any = None) -> dict[str, Any]:
    """Renames a plane, context or overlap, or sets what a context is about. People only."""
    model, _ = model_of(ctx)
    node = model["contexts"].get(target) or model["shared"].get(target) or model["planes"].get(target)
    if node is None:
        raise OpError("NOT_FOUND", f"no plane, context or overlap called {target}")
    if label is not None:
        node["label"] = " ".join(str(label).split())[:80] or node.get("id", "")
    if about is not None and "about" in node:
        node["about"] = " ".join(str(about).split())[:300]
    if people is not None and "people" in node:
        node["people"] = listed(people)
    return {"edited": target, "graph": write(ctx, model)}
