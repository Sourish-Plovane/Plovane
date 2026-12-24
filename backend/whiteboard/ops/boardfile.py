"""Whiteboard files (#72): every whiteboard is a .plo file, written in Plovane's whiteboard language.

    whiteboard.plo                   the main whiteboard; it also holds the project's agents and access
    designs/payments.plo             another whiteboard: its own drawing, opened in its own tab

The engine rewrites a whiteboard's .plo after every change, and rebuilds the
board from it when the file changes under it (``git pull``, a teammate, a
hand edit, Atlas). The language is described in backend/whiteboard/plo.py and
spec/whiteboard/plo.md; a file reads like this::

    plo 2

    # Checks (built-in overlays)
    check leaked_secrets

    # Drawing
    block api service "Orders API" layer 1 at 120,80 size 200x100
    block db database "Postgres" layer 1 at 420,80 size 160x80
    arrow api-to-db api -> db calls

    # Widgets
    widget progress train "Training on GPU" on api {
      track task "train"
      if task.status = "failed" { color red }
    }

Loading runs the file's statements on a new board. A file may only run what
changes the board (LOADABLE), never project files, so opening a file someone
sent you can only change the drawing.

    /boards                          every whiteboard in the project
    /board new designs/payments      a new, empty whiteboard (designs/payments.plo)
    /board save                      rewrite this whiteboard's own .plo now
    /board save designs/copy         save a copy of this whiteboard as designs/copy.plo
    /board load designs/copy.plo     replace this whiteboard with that file's (confirms)
    /board load                      rebuild this whiteboard from its own .plo (confirms)

Agents belong to the whole project, so only whiteboard.plo carries ``agent``
lines; every other whiteboard shares them.
"""

from __future__ import annotations

import json
import shlex
from dataclasses import replace
from pathlib import PurePosixPath
from typing import Any

from backend.whiteboard.engine import Context
from backend.whiteboard.model import (
    ARROW_TYPES, BLOCK_KINDS, DEFAULT_LAYERS, DEFAULT_PRESETS, Agent, Arrow, Block, Board, Endpoint, Layer,
    Template, default_board,
)
from backend.whiteboard.registry import OpError, integer, items, operation, pair, span
from backend.whiteboard.store import BOARD_EXTENSION, MAIN_BOARD, SKIP_DIRS, now

EXTENSION = BOARD_EXTENSION
DEFAULT_FILE = MAIN_BOARD

LOADABLE = frozenset({
    "block.put", "arrow.put", "endpoint.put", "agent.put", "layer.put", "template.put", "layer.remove",
    "layer.rename", "preset.define", "theme", "grid", "place", "size", "style", "block.rename",
    "project.describe", "overlay.put", "overlay.remove", "overlay.rule", "overlay.builtin", "role.put",
    "role.remove", "widget.put", "when.put", "sketch", "base.put", "setup.put", "plo.link",
})
"""What a whiteboard file may run. None of these touch project files, so
opening a file someone sent you can only change the board."""


# -- Writing commands ---------------------------------------------------------

# Input: value (Any)
# Output: str
# Processing: A number as short text that reads back exactly (200, not 200.0).
# Changed by: Claude Code
# Date: 2026-11-15
def num(value: Any) -> str:
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


# Input: value (str)
# Output: str
# Processing: Text quoted for a command line, JSON-encoded when the parser would misread it.
# Changed by: Claude Code
# Date: 2026-11-15
def text(value: str) -> str:
    """The parser splits on "->" and treats "--x" as a flag; such text travels as a JSON string."""
    value = str(value)
    if "->" in value or value.startswith("-") or value.startswith('"'):
        value = json.dumps(value).replace(">", "\\u003e")
    return shlex.quote(value)


# Input: value (Any)
# Output: str
# Processing: Any data as one quoted JSON argument the parser keeps whole.
# Changed by: Claude Code
# Date: 2026-11-15
def data(value: Any) -> str:
    return shlex.quote(json.dumps(value, separators=(",", ":"), sort_keys=True).replace(">", "\\u003e"))


# Input: board (Board)
# Output: list[Block]
# Processing: Every block, parents before their children and otherwise by id, so the order never drifts.
# Changed by: Claude Code
# Date: 2026-11-15
def parent_first(board: Board) -> list[Block]:
    ordered: list[Block] = []
    placed: set[str] = set()
    pending = sorted(board.blocks.values(), key=lambda b: b.id)
    while pending:
        ready = [b for b in pending if not b.parent or b.parent in placed or b.parent not in board.blocks]
        if not ready:  # a parent loop; keep going rather than lose blocks
            ready = pending[:1]
        for block in ready:
            ordered.append(block)
            placed.add(block.id)
        pending = [b for b in pending if b.id not in placed]
    return ordered


# Input: spec (dict[str, Any]: a widget), blocks (Container[str]), ends (set[frozenset[str]]: what the arrows connect)
# Output: dict[str, Any] | None
# Processing: A widget without the block it sat on when that is gone; None for an animation of a block or arrow that is gone.
# Changed by: Claude Code
# Date: 2026-12-24
def placed_widget(spec: dict[str, Any], blocks: Any, ends: set[frozenset[str]]) -> dict[str, Any] | None:
    source, arrow, target = str(spec.get("arrow") or "").partition("->")
    if arrow and frozenset((source.strip(), target.strip())) not in ends:
        return None
    if not spec.get("on") or spec["on"] in blocks:
        return spec
    return None if spec.get("kind") == "animation" else {k: v for k, v in spec.items() if k != "on"}


# Input: board (Board), agents (bool)
# Output: str
# Processing: A whiteboard's own .plo text: no timestamp or folder name, so it only changes when the board does. What pointed at a deleted block or arrow is written without it, or left out: the file could not be read again.
# Changed by: Claude Code
# Date: 2026-12-24
def render(board: Board, agents: bool = True) -> str:
    from backend.whiteboard import plo

    ends = {frozenset((a.source, a.target)) for a in board.arrows.values()}
    widgets = {wid: spec if spec.get("from") else placed_widget(spec, board.blocks, ends) for wid, spec in board.widgets.items()}
    return plo.render(replace(board, widgets={wid: spec for wid, spec in widgets.items() if spec},
                              agents={k: a if a.block in board.blocks else replace(a, block="") for k, a in board.agents.items()}), agents)


# Input: board (Board), project (str), agents (bool)
# Output: str
# Processing: A copy of the board to send or keep: its .plo text with a comment saying where and when it was saved.
# Changed by: Claude Code
# Date: 2026-12-14
def board_file(board: Board, project: str, *, agents: bool = True) -> str:
    head, _, rest = render(board, agents).partition("\n")
    return f"{head}\n# saved from {project} at {now()}\n{rest}"


# -- Reading values back ------------------------------------------------------

# Input: value (Any)
# Output: Any
# Processing: Text from a command line, decoding the JSON form text() writes.
# Changed by: Claude Code
# Date: 2026-11-15
def plain(value: Any) -> Any:
    if isinstance(value, str) and len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


# Input: value (Any), name (str), kind (type)
# Output: Any
# Processing: A JSON argument: already data (from MCP), or JSON text (from a command line).
# Changed by: Claude Code
# Date: 2026-11-15
def parsed(value: Any, name: str, kind: type | None = None) -> Any:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            near = value[max(0, exc.pos - 20): exc.pos + 20]
            raise OpError("INVALID_ARGS", f"--{name} must be JSON ({exc.msg} at character {exc.pos}, near {near!r})") from None
        except ValueError:
            raise OpError("INVALID_ARGS", f"--{name} must be JSON") from None
    if kind is not None and not isinstance(value, kind):
        raise OpError("INVALID_ARGS", f"--{name} must be a JSON {kind.__name__}")
    return value


# Input: content (Any)
# Output: list[Statement]
# Processing: The statements in a whiteboard file, after checking it is one.
# Changed by: Claude Code
# Date: 2026-12-14
def file_statements(content: Any) -> list[Any]:
    from backend.whiteboard.plo import PloError, parse

    try:
        return parse(content if isinstance(content, str) else "")
    except PloError as exc:
        raise OpError("INVALID_ARGS", f"not a whiteboard file: {exc}") from None


# Input: ctx (Context), content (Any), keep (Board | None)
# Output: int
# Processing: Replace the board with the one a file's statements build; keep what a file does not carry. Raises on a bad line. An arrow from a block to itself, which earlier versions could write, is left out with a note, and so is its animation; a layer outside 0 to 100, which they could write too, is kept, as blocks may be on it. An animation of a deleted block or arrow is left out with a note, and another widget on a deleted block stays without it. An agent keeps the settings a file does not carry.
# Changed by: Claude Code
# Date: 2026-12-24
def build_board(ctx: Context, content: Any, keep: Board | None = None) -> int:
    """Agents belong to the project: a whiteboard other than the main one keeps the
    project's agents and skips any ``/agent put`` lines."""
    from backend.whiteboard.ops.plo import ops_in, run

    main = ctx.ws.is_main
    statements = []
    odd_layers: list[Layer] = []
    for item in file_statements(content):
        bad = [op for op in ops_in([item]) if op not in LOADABLE]
        if bad:
            raise OpError("FORBIDDEN", f"line {item.line} runs {bad[0]}, which a whiteboard file may not run; "
                                       f"files may only use {sorted(LOADABLE)}")
        if item.op == "agent.put" and not main:
            ctx.notes.append(f"skipped line {item.line}: agents belong to the whole project, so only "
                             f"{MAIN_BOARD} sets them")
            continue
        if item.op == "arrow.put" and plain(item.args.get("source")) == plain(item.args.get("target")):
            ctx.notes.append(f"skipped line {item.line}: {plain(item.args.get('source'))} cannot be connected to itself")
            continue
        if item.op == "widget.put" and loops(item.args.get("data")):
            ctx.notes.append(f"skipped line {item.line}: it animates an arrow from a block to itself, which cannot exist")
            continue
        if item.op == "layer.put" and not in_range(layer := layer_of(**item.args)):
            odd_layers.append(layer)
            continue
        statements.append(item)
    old = keep or ctx.board
    fresh = default_board()
    if not main:
        fresh.agents = old.agents
    # What a .plo does not carry stays as it was; overlay views are each person's own.
    fresh.alerts, fresh.compiles, fresh.views = old.alerts, old.compiles, old.views
    fresh.view = {**{k: v for k, v in old.view.items() if k != "about"},  # the file says what the project is
                  "theme": fresh.view["theme"], "grid": fresh.view["grid"]}
    fresh.layers.update({layer.number: layer for layer in odd_layers})
    ctx.ws.board = fresh
    for item in statements:
        if item.op == "widget.put" and not on_board(ctx, item):
            continue
        run(ctx, [item])
    for name, agent in fresh.agents.items():
        if main and name in old.agents:
            fresh.agents[name] = with_profile(agent, old.agents[name])
    return len(statements)


# Input: ctx (Context), item (Statement: a widget.put)
# Output: bool
# Processing: Whether a file's widget can be put on the board. Earlier versions wrote the ones of deleted blocks and arrows: an animation of one is skipped with a note, and any other widget is kept without its block.
# Changed by: Claude Code
# Date: 2026-12-24
def on_board(ctx: Context, item: Any) -> bool:
    from backend.whiteboard.ops.plo import arrow_ref, block_id

    data = item.args.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return True  # running it says what is wrong
    if not isinstance(data, dict):
        return True
    for key, find in (("on", block_id), ("arrow", arrow_ref)):
        if not data.get(key):
            continue
        try:
            find(ctx, data[key])
        except OpError:
            what = f"{data[key]}, which is not on the whiteboard"
            if data.get("kind") == "animation":
                ctx.notes.append(f"skipped line {item.line}: it animates {what}")
                return False
            ctx.notes.append(f"line {item.line}: the widget {item.args.get('widget')} sat on {what}")
            item.args = {**item.args, "data": {k: v for k, v in data.items() if k != key}}
    return True


# Input: agent (Agent), was (Agent | None)
# Output: Agent
# Processing: An agent read from a file with the settings the file does not carry: how it connects, its model, instructions, approvers and place on the canvas.
# Changed by: Claude Code
# Date: 2026-12-24
def with_profile(agent: Agent, was: Agent | None) -> Agent:
    if was is None:
        return agent
    return replace(agent, connection=was.connection, provider=was.provider, model=was.model, instructions=was.instructions,
                   approvers=list(was.approvers), place=dict(was.place))


# -- Put commands: restore one thing exactly ---------------------------------

# Input: ctx (Context), block, kind, name, layer, at, size, parent, path, symbol, preset, status, style, meta (Any)
# Output: dict[str, Any]
# Processing: Create or overwrite one block exactly as given; project files are not touched.
# Changed by: Claude Code
# Date: 2026-11-15
@operation("block.put", command="/block put")
def put_block(ctx: Context, block: str, kind: str, name: str, layer: Any, at: Any = "0,0", size: Any = None,
              parent: str | None = None, path: str | None = None, symbol: str | None = None,
              preset: str | None = None, status: str = "built", style: Any = None,
              meta: Any = None) -> dict[str, Any]:
    """Restores one block exactly (whiteboard files); does not create files."""
    block_id, parent, path, symbol = plain(block), plain(parent), plain(path), plain(symbol)
    ctx.require(None)
    if kind not in BLOCK_KINDS:
        raise OpError("INVALID_ARGS", f"unknown block kind {kind!r}")
    n = integer(layer, "layer")
    if n not in ctx.board.layers:
        raise OpError("NOT_FOUND", f"no layer {n}")
    if parent and parent not in ctx.board.blocks:
        raise OpError("NOT_FOUND", f"no parent block {parent!r}; parents come before their children")
    x, y = pair(at, "at")
    w, h = pair(size, "size", sep="x") if size is not None else (160, 80)
    preset = plain(preset)
    record = Block(id=block_id, kind=kind, name=str(plain(name)), layer=n, x=x, y=y, w=w, h=h, parent=parent,
                   path=path, symbol=symbol, preset=None if preset in (None, "none") else preset,
                   status=str(plain(status)), style=parsed(style or {}, "style", dict),
                   meta=parsed(meta or {}, "meta", dict))
    ctx.board.blocks[block_id] = record
    return {"block": block_id}


# Input: ctx (Context), source, target, id, type, endpoint, status, style, meta (Any)
# Output: dict[str, Any]
# Processing: Create or overwrite one arrow exactly as given; no code is written. An arrow from a block to itself is refused, as in /connect.
# Changed by: Claude Code
# Date: 2026-12-24
@operation("arrow.put", command="/arrow put")
def put_arrow(ctx: Context, source: str, target: str, id: str | None = None, type: str = "calls",
              endpoint: str | None = None, status: str = "built", style: Any = None,
              meta: Any = None) -> dict[str, Any]:
    """Restores one arrow exactly (whiteboard files); does not write code."""
    ctx.require(None)
    source, target = plain(source), plain(target)
    for end in (source, target):
        if end not in ctx.board.blocks:
            raise OpError("NOT_FOUND", f"no block {end!r}; blocks come before arrows")
    if source == target:
        raise OpError("INVALID_ARGS", f"{ctx.board.blocks[source].name} cannot be connected to itself; name two different blocks")
    if type not in ARROW_TYPES:
        raise OpError("INVALID_ARGS", f"arrow type is one of {list(ARROW_TYPES)}")
    arrow_id = plain(id) or ctx.board.new_id(f"{source}-to-{target}", pool=ctx.board.arrows)
    ctx.board.arrows[arrow_id] = Arrow(id=arrow_id, source=source, target=target, type=type,
                                       endpoint=plain(endpoint), status=str(plain(status)),
                                       style=parsed(style or {}, "style", dict), meta=parsed(meta or {}, "meta", dict))
    return {"arrow": arrow_id}


# Input: ctx (Context), endpoint, status, request, response, mock, last_test, handler (Any)
# Output: dict[str, Any]
# Processing: Create or overwrite one endpoint exactly as given; no handler code is written.
# Changed by: Claude Code
# Date: 2026-11-15
@operation("endpoint.put", command="/endpoint put")
def put_endpoint(ctx: Context, endpoint: str, status: str = "planned", request: Any = None, response: Any = None,
                 mock: Any = None, last_test: Any = None, handler: str | None = None) -> dict[str, Any]:
    """Restores one endpoint exactly (whiteboard files); does not write handlers."""
    from backend.whiteboard.ops.endpoints import split_ref

    ctx.require(None)
    service, method, route = split_ref(plain(endpoint))
    if service not in ctx.board.blocks:
        raise OpError("NOT_FOUND", f"no service block {service!r}; blocks come before endpoints")
    key = f"{service}:{method} {route}"
    ctx.board.endpoints[key] = Endpoint(
        id=key, service=service, method=method, path=route, status=str(plain(status)), handler=plain(handler),
        request=None if request is None else parsed(request, "request"),
        response=None if response is None else parsed(response, "response"),
        mock=None if mock is None else parsed(mock, "mock"),
        last_test=None if last_test is None else parsed(last_test, "last-test", dict))
    return {"endpoint": key}


# Input: ctx (Context), agent, block, grants, regions (Any)
# Output: dict[str, Any]
# Processing: Create or overwrite one agent and its access exactly as given; an agent that is there keeps its settings. An empty block is an agent whose card was deleted.
# Changed by: Claude Code
# Date: 2026-12-24
@operation("agent.put", command="/agent put", agents=False)
def put_agent(ctx: Context, agent: str, block: str, grants: Any = None, regions: Any = None) -> dict[str, Any]:
    """Restores one agent and its access (whiteboard files)."""
    from backend.whiteboard.ops.agents import check_mode

    ctx.require(None)
    name, block_id = str(plain(agent)), plain(block)
    if name == "user":
        raise OpError("INVALID_ARGS", "'user' is the person, not an agent")
    if block_id and block_id not in ctx.board.blocks:
        raise OpError("NOT_FOUND", f"no block {block_id!r} for agent {name}; blocks come before agents")
    grant_list = parsed(grants or [], "grants", list)
    region_list = parsed(regions or [], "regions", list)
    for entry in [*grant_list, *region_list]:
        if not isinstance(entry, dict):
            raise OpError("INVALID_ARGS", "each grant and region is a JSON object")
        check_mode(entry.get("mode", ""))
    if any("path" not in g for g in grant_list) or any(len(r.get("area") or []) != 4 for r in region_list):
        raise OpError("INVALID_ARGS", 'grants look like {"path": "src", "mode": "read"}; '
                                      'regions like {"area": [x1, y1, x2, y2], "mode": "read", "layer": 1}')
    ctx.board.agents[name] = with_profile(Agent(name=name, block=block_id or "", grants=grant_list, regions=region_list),
                                          ctx.board.agents.get(name))
    return {"agent": name, "block": block_id}


# Input: data (Any)
# Output: bool
# Processing: Whether a widget's definition animates an arrow from a block to itself.
# Changed by: Claude Code
# Date: 2026-12-24
def loops(data: Any) -> bool:
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return False
    source, arrow, target = str(data.get("arrow") or "").partition("->") if isinstance(data, dict) else ("", "", "")
    return bool(arrow) and source.strip() == target.strip()


# Input: number, zoom, name, show (Any)
# Output: Layer
# Processing: The layer a /layer put describes.
# Changed by: Claude Code
# Date: 2026-12-24
def layer_of(number: Any, zoom: Any, name: str | None = None, show: Any = None) -> Layer:
    n = integer(number, "layer number")
    low, high = span(zoom, "zoom")
    return Layer(n, str(plain(name) or f"Layer {n}"), low, high, items(plain(show)))


# Input: layer (Layer)
# Output: bool
# Processing: Whether a layer's zoom range is one that exists.
# Changed by: Claude Code
# Date: 2026-12-24
def in_range(layer: Layer) -> bool:
    return 0 <= layer.zoom_min < layer.zoom_max <= 100


# Input: ctx (Context), number, name, zoom, show (Any)
# Output: dict[str, Any]
# Processing: Create or overwrite one layer exactly as given; its zoom range must be one that exists, as in /layer define.
# Changed by: Claude Code
# Date: 2026-12-24
@operation("layer.put", command="/layer put")
def put_layer(ctx: Context, number: Any, zoom: Any, name: str | None = None, show: Any = None) -> dict[str, Any]:
    """Restores one layer exactly (whiteboard files)."""
    ctx.require(None)
    layer = layer_of(number, zoom, name, show)
    if not in_range(layer):
        raise OpError("INVALID_ARGS", "zoom ranges run from 0 to 100, low below high")
    ctx.board.layers[layer.number] = layer
    return {"layer": layer.number}


# Input: ctx (Context), template, description, blocks, arrows (Any)
# Output: dict[str, Any]
# Processing: Create or overwrite one custom template exactly as given.
# Changed by: Claude Code
# Date: 2026-11-15
@operation("template.put", command="/template put",
           agents=False)
def put_template(ctx: Context, template: str, description: str = "", blocks: Any = None,
                 arrows: Any = None) -> dict[str, Any]:
    """Restores one custom template exactly (whiteboard files)."""
    ctx.require(None)
    name = str(plain(template))
    existing = ctx.board.templates.get(name)
    if existing is not None and existing.builtin:
        raise OpError("CONFLICT", f"{name!r} is a built-in template")
    ctx.board.templates[name] = Template(name=name, description=str(plain(description) or ""),
                                         blocks=parsed(blocks or [], "blocks", list),
                                         arrows=parsed(arrows or [], "arrows", list))
    return {"template": name}


# -- Whiteboards: list, create, save, load ------------------------------------

# Input: ctx (Context), path (str | None)
# Output: str
# Processing: A project-relative .plo path (.plo added when it has no extension), refusing anything outside the project.
# Changed by: Claude Code
# Date: 2026-11-15
def project_file(ctx: Context, path: str | None) -> str:
    rel = (path or DEFAULT_FILE).strip().lstrip("/")
    if not PurePosixPath(rel).suffix:
        rel += EXTENSION
    resolved = (ctx.root / rel).resolve()
    if not resolved.is_relative_to(ctx.root.resolve()):
        raise OpError("INVALID_ARGS", f"{path!r} is outside the project")
    return resolved.relative_to(ctx.root.resolve()).as_posix()


# Input: root (Path)
# Output: list[str]
# Processing: Every .plo file in the project, the main whiteboard first.
# Changed by: Claude Code
# Date: 2026-11-15
def whiteboards(root: Any) -> list[str]:
    import os
    from pathlib import Path

    found = set()
    base = Path(root)
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.endswith(".egg-info"))
        here = Path(folder).relative_to(base).as_posix()
        found.update(f if here == "." else f"{here}/{f}" for f in files if f.endswith(EXTENSION))
    found.add(MAIN_BOARD)
    return [MAIN_BOARD, *sorted(found - {MAIN_BOARD})]


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: Every whiteboard in the project.
# Changed by: Claude Code
# Date: 2026-11-15
@operation("board.list", command="/boards", mutates=False)
def list_boards(ctx: Context) -> dict[str, Any]:
    """Lists the project's whiteboards (.plo files)."""
    return {"main": MAIN_BOARD, "current": ctx.ws.board_file, "boards": whiteboards(ctx.root)}


# Input: ctx (Context), path (str), content (Any)
# Output: dict[str, Any]
# Processing: Create a new whiteboard file: empty ("plo 2"), or from a whiteboard file's text.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("board.new", command="/board new", agents=False)
def new_board(ctx: Context, path: str, content: Any = None) -> dict[str, Any]:
    """Creates a new whiteboard (.plo file) to open in its own tab."""
    ctx.require(None)
    rel = project_file(ctx, path)
    if not rel.endswith(EXTENSION):
        raise OpError("INVALID_ARGS", f"whiteboard files end in {EXTENSION}")
    if ctx.fs.exists(rel):
        raise OpError("CONFLICT", f"{rel} already exists; open it instead")
    if content is None:
        from backend.whiteboard.plo import HEADER

        text_out = HEADER + "\n"
    else:
        file_statements(content)  # refuse anything that is not a whiteboard file
        text_out = str(content).rstrip("\n") + "\n"
    ctx.fs.allow_plo = True
    try:
        ctx.fs.write(rel, text_out)
    finally:
        ctx.fs.allow_plo = False
    return {"board": rel}


# Input: ctx (Context), path (str | None)
# Output: dict[str, Any]
# Processing: Rewrite this whiteboard's own .plo, or save a copy of it as another .plo; says how many lines it wrote.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("board.save", command="/board save",
           mutates=False, agents=False)
def save(ctx: Context, path: str | None = None) -> dict[str, Any]:
    """Saves the whiteboard to its .plo file, or a copy to another one."""
    ctx.require(None)
    own = ctx.ws.board_file
    rel = project_file(ctx, path or own)
    if rel == own:
        if not ctx.dry_run:
            ctx.ws.plo_error = None
            ctx.ws.save(force=True)
        return {"saved": rel, "lines": render(ctx.board, ctx.ws.is_main).count("\n")}
    if rel == MAIN_BOARD:
        raise OpError("CONFLICT", f"{MAIN_BOARD} is the main whiteboard; open it to change it")
    content = board_file(ctx.board, ctx.root.name, agents=ctx.ws.is_main)  # only the main one owns agents
    ctx.fs.allow_plo = True
    try:
        ctx.fs.write(rel, content)
    finally:
        ctx.fs.allow_plo = False
    return {"saved": rel, "lines": content.count("\n")}


# Input: ctx (Context), path (str | None), content (Any)
# Output: dict[str, Any]
# Processing: Replace this whiteboard with the one a .plo file's statements build, all or nothing.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("board.load", command="/board load",
           confirm=True, agents=False)
def load(ctx: Context, path: str | None = None, content: Any = None) -> dict[str, Any]:
    """Replaces the whiteboard with a saved .plo file."""
    ctx.require(None)
    if content is None:
        rel = project_file(ctx, path or ctx.ws.board_file)
        if not ctx.fs.exists(rel):
            raise OpError("NOT_FOUND", f"no file {rel!r}")
        content = ctx.fs.read(rel)
    ran = build_board(ctx, content)
    if not ctx.dry_run:
        ctx.ws.plo_error = None
    missing = sorted({b.path for b in ctx.board.blocks.values()
                      if b.kind in ("file", "folder") and b.path and not ctx.fs.exists(b.path)})
    if missing:
        ctx.notes.append(f"{len(missing)} file or folder blocks point at paths this project does not have")
    return {"loaded": ran, "blocks": len(ctx.board.blocks), "arrows": len(ctx.board.arrows),
            "agents": sorted(ctx.board.agents), "missing_paths": missing[:50]}
