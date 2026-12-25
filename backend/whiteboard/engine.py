"""Runs whiteboard operations. One code path for people, agents, HTTP and MCP.

Every operation runs inside a transaction: the board is copied and every file
change is journalled. If the handler fails, both are rolled back, so a
half-applied command never exists. On success the change is pushed on the
undo stack and logged. The same mechanism gives the design rules their
features:

- **Preview**: ``dry_run=True`` runs the operation, reports what would change,
  then rolls it back.
- **Confirmation**: an operation marked ``confirm`` answers
  ``needs_confirmation`` with that preview until it is run with ``confirm=True``.
- **Batch**: ``/batch`` runs its commands in one transaction, so all succeed
  or none do.
- **Undo and logs**: every change is reversible and attributed to its actor.
- **Same tools for all**: an AI agent's operations are checked against the
  paths and canvas regions it was granted.
"""

from __future__ import annotations

import base64
import copy
import difflib
import http.client
import inspect
import json
import os
import re
import subprocess
from pathlib import Path
from dataclasses import asdict
from typing import Any, Callable

from backend.whiteboard.model import DEFAULT_SIZE, LAYER_FOR_KIND, Block, Board
from backend.whiteboard.registry import OPERATIONS, OpError, OpSpec
from backend.whiteboard.store import (BOARD_EXTENSION, MAIN_BOARD, SKIP_DIRS, FileJournal, Store, apply_changes, apply_delta,
                                      board_delta, now, slim_entry)

USER = "user"
BOARD_AI = "plovane"
"""The whiteboard AI: the one agent that builds and changes the board. It never writes project code."""
MODES = {"none": 0, "read": 1, "read-write": 2}


# Input: before (dict[str, Any]), after (dict[str, Any]), files (dict[str, Any])
# Output: dict[str, Any]
# Processing: What an operation changed: blocks, arrows, endpoints, agents, layers, styles, templates, overlays, bases, setups, widgets, reactions and files. A change that is not in here is no undo step.
# Changed by: Claude Code
# Date: 2026-12-24
def summarise(before: dict[str, Any], after: dict[str, Any], files: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for key in ("blocks", "arrows", "endpoints", "agents", "layers", "presets", "templates", "overlays", "roles", "bases",
                "setups", "views", "widgets", "reactions"):  # agents: grants show live and undo (#71)
        old, new = before.get(key, {}), after.get(key, {})
        added = sorted(set(new) - set(old))
        removed = sorted(set(old) - set(new))
        changed = sorted(k for k in set(old) & set(new) if old[k] != new[k])
        if added or removed or changed:
            summary[key] = {"added": added, "removed": removed, "changed": changed}
    if files["files"] or files["dirs_created"] or files["dirs_removed"]:
        summary["files"] = sorted(files["files"])
        if files["dirs_created"]:
            summary["folders_created"] = files["dirs_created"]
        if files["dirs_removed"]:
            summary["folders_removed"] = files["dirs_removed"]
    return summary


class Context:
    """What a handler sees: the board, journalled files, and its caller."""

    # Input: workspace (Workspace), fs (FileJournal), actor (str), dry_run (bool), confirmed (bool)
    # Output: None
    # Processing: Bind a handler's view of one transaction.
    # Changed by: Sourish
    # Date: 2026-10-22
    def __init__(self, workspace: Workspace, fs: FileJournal, actor: str, dry_run: bool, confirmed: bool) -> None:
        self.ws = workspace
        self.fs = fs
        self.actor = actor
        self.dry_run = dry_run
        self.confirmed = confirmed
        self.notes: list[str] = []

    # Input: none
    # Output: Board
    # Processing: The board being changed.
    # Changed by: Sourish
    # Date: 2026-10-22
    @property
    def board(self) -> Board:
        return self.ws.board

    # Input: none
    # Output: Path
    # Processing: The project root.
    # Changed by: Sourish
    # Date: 2026-10-22
    @property
    def root(self) -> Path:
        return self.ws.root

    # -- Permissions -------------------------------------------------------------

    # Input: target (Block | str | None)
    # Output: str | None
    # Processing: The project path a block or path argument stands for.
    # Changed by: Sourish
    # Date: 2026-10-22
    def path_of(self, target: Block | str | None) -> str | None:
        if target is None:
            return None
        if isinstance(target, str):
            return target.strip("/")
        if target.path:
            return target.path.strip("/")
        return target.meta.get("file")

    # Input: target (Block | str | None)
    # Output: int
    # Processing: The access level the current agent has to a target.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def access(self, target: Block | str | None) -> int:
        """Path grants: the most specific grant wins, so ``none`` on a subfolder
        carves it out of a wider grant. Region grants add access to blocks
        drawn inside the granted rectangle on their layer."""
        agent = self.board.agents.get(self.actor)
        if agent is None:
            return 0
        level, best = 0, -1
        path = self.path_of(target)
        for grant in agent.grants:
            prefix = grant["path"].strip("/")
            prefix = "" if prefix == "." else prefix  # the whole project is the widest grant, never as specific as a folder "a"
            covers = not prefix or path is not None and (path == prefix or path.startswith(prefix + "/"))
            if covers and len(prefix) > best:
                level, best = MODES[grant["mode"]], len(prefix)
        if isinstance(target, Block):
            x, y = self.board.absolute(target)
            for region in agent.regions:
                x1, y1, x2, y2 = region["area"]
                same_layer = region.get("layer") in (None, target.layer)
                inside = x1 <= x and y1 <= y and x + target.w <= x2 and y + target.h <= y2
                if same_layer and inside:
                    level = max(level, MODES[region["mode"]])
        return level

    # Input: target (Block | str | None), mode (str)
    # Output: None
    # Processing: Refuse unless the actor may read or change the target.
    # Changed by: Sourish
    # Date: 2026-10-22
    def require(self, target: Block | str | None, mode: str = "read-write") -> None:
        """``target`` None means the whole board (layers, presets, theme)."""
        if self.actor == USER:
            return
        if self.access(target) < MODES[mode]:
            name = "the whole board" if target is None else (
                target.id if isinstance(target, Block) else target)
            raise OpError("FORBIDDEN", f"agent {self.actor!r} has no {mode} access to {name}")

    # -- Helpers shared by operations ---------------------------------------------

    # Input: value (float)
    # Output: float
    # Processing: Snap a coordinate to the grid when snapping is on.
    # Changed by: Sourish
    # Date: 2026-10-22
    def snap(self, value: float) -> float:
        grid = self.board.view.get("grid", {})
        if grid.get("snap", True) and grid.get("size", 20):
            size = grid["size"]
            return round(value / size) * size
        return value

    # Input: name (str)
    # Output: int
    # Processing: The next number from a named counter kept on the board.
    # Changed by: Sourish
    # Date: 2026-10-22
    def counter(self, name: str) -> int:
        counters = self.board.view.setdefault("counters", {})
        counters[name] = counters.get(name, 0) + 1
        return counters[name]

    # Input: block (Block)
    # Output: None
    # Processing: Put a new block to the right of its last sibling, wrapping rows.
    # Changed by: Sourish
    # Date: 2026-10-22
    def auto_place(self, block: Block) -> None:
        siblings = [b for b in self.board.blocks.values()
                    if b.id != block.id and b.layer == block.layer and b.parent == block.parent]
        if not siblings:
            block.x, block.y = (20, 40) if block.parent else (40, 40)
            return
        last = max(siblings, key=lambda b: (b.y, b.x))
        x = last.x + last.w + 40
        if x > 1600:
            block.x, block.y = 40 if not block.parent else 20, max(b.y + b.h for b in siblings) + 40
        else:
            block.x, block.y = x, last.y
        block.x, block.y = self.snap(block.x), self.snap(block.y)

    # Input: kind (str), name (str), layer (int | None), parent (str | None), path (str | None), symbol (str | None), meta (dict | None), status (str), id_hint (str | None)
    # Output: Block
    # Processing: Create a block with its kind's defaults and place it.
    # Changed by: Sourish
    # Date: 2026-10-22
    def new_block(
        self, kind: str, name: str, *, layer: int | None = None, parent: str | None = None,
        path: str | None = None, symbol: str | None = None, meta: dict | None = None,
        status: str = "built", id_hint: str | None = None,
    ) -> Block:
        from backend.whiteboard.model import BLOCK_KINDS

        if kind not in BLOCK_KINDS:
            raise OpError("INVALID_ARGS", f"unknown block kind {kind!r}; kinds: {sorted(BLOCK_KINDS)}")
        if layer is None:
            layer = self.board.blocks[parent].layer if parent and kind in ("function", "step", "slot") \
                else LAYER_FOR_KIND.get(kind, self.board.view.get("layer", 1))
        if layer not in self.board.layers:
            raise OpError("NOT_FOUND", f"no layer {layer}; /layer list shows them")
        if parent is not None and parent not in self.board.blocks:
            raise OpError("NOT_FOUND", f"no parent block {parent!r}")
        w, h = DEFAULT_SIZE.get(kind, (160, 80))
        block = Block(
            id=self.board.new_id(id_hint or name), kind=kind, name=name, layer=layer, w=w, h=h,
            parent=parent, path=path, symbol=symbol, meta=dict(meta or {}), status=status,
            preset=kind if kind in self.board.presets else None,
        )
        self.board.blocks[block.id] = block
        self.auto_place(block)
        return block

    # Input: none
    # Output: Any
    # Processing: The model engine, for library operations.
    # Changed by: Sourish
    # Date: 2026-10-22
    def library(self) -> Any:
        return self.ws.library()

    # Input: prompt (str), system (str | None)
    # Output: str
    # Processing: Text from the configured LLM, or LLM_UNAVAILABLE.
    # Changed by: Sourish
    # Date: 2026-10-22
    def llm(self, prompt: str, system: str | None = None) -> str:
        return self.ws.llm(prompt, system)

    # Input: args (list[str]), cwd (Path | None), timeout (int)
    # Output: subprocess.CompletedProcess
    # Processing: Run a command in the project without a shell.
    # Changed by: Sourish
    # Date: 2026-10-22
    def run(self, args: list[str], *, cwd: Path | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(args, cwd=cwd or self.root, capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError:
            raise OpError("UNAVAILABLE", f"{args[0]} is not installed") from None
        except subprocess.TimeoutExpired:
            raise OpError("TIMEOUT", f"{' '.join(args[:3])} took longer than {timeout}s") from None

    # Input: op (str), args (dict[str, Any])
    # Output: dict[str, Any]
    # Processing: Run another operation inside this transaction (batch, templates).
    # Changed by: Sourish
    # Date: 2026-10-22
    def execute(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        spec = self.ws.spec(op)
        self.ws.check_actor(spec, self.actor)
        return call(spec, self, args)


# Input: spec (OpSpec), ctx (Context), args (dict[str, Any])
# Output: dict[str, Any]
# Processing: Call a handler, turning bad arguments into INVALID_ARGS.
# Changed by: Sourish
# Date: 2026-10-22
def call(spec: OpSpec, ctx: Context, args: dict[str, Any]) -> dict[str, Any]:
    signature = inspect.signature(spec.handler)
    clean = {k.replace("-", "_"): v for k, v in args.items()}
    try:
        signature.bind(ctx, **clean)
    except TypeError as exc:
        params = [p for p in signature.parameters if p != "ctx"]
        raise OpError("INVALID_ARGS", argument_message(spec, str(exc), params, list(clean))) from None
    return spec.handler(ctx, **clean) or {}


# Input: spec (OpSpec), problem (str), params (list[str]), given (list[str] | None)
# Output: str
# Processing: Say in plain words what a command didn't expect or was missing (an unknown option first: it is usually the real mistake), with the command's own example when it has one.
# Changed by: Claude Code
# Date: 2026-12-16
def argument_message(spec: OpSpec, problem: str, params: list[str], given: list[str] | None = None) -> str:
    import re as _re

    from backend.whiteboard.commands import COMMANDS

    name = spec.command or spec.name
    example = next((c.example for c in COMMANDS if c.op == spec.name and c.example), "")
    missing = _re.search(r"missing a required argument: '(\w+)'", problem)
    unknown = [g for g in (given or []) if g not in params]
    found = _re.search(r"unexpected keyword argument '(\w+)'", problem)
    extra = unknown[0] if unknown else found.group(1) if found else ""
    if extra:
        options = ", ".join("--" + p.replace("_", "-") for p in params) or "no options"
        text = f"{name} has no --{extra.replace('_', '-')} option. It takes {options}."
    elif missing:
        text = f"{name} needs a {missing.group(1).replace('_', ' ')}."
    else:
        text = f"{name}: {problem}."
    return text + (f" For example: {example}" if example else "")


MANUAL_OPS = frozenset({"block.add", "block.move", "block.rename", "size", "style", "place", "align", "distribute",
                        "text.size", "text.color", "text.weight", "text.wrap"})
"""A person's hand edits: the fields they change get pinned, so the whiteboard AI never undoes them."""


# Input: before (dict[str, dict]), blocks (dict[str, Block])
# Output: list[str]
# Processing: Pinned blocks whose pinned fields changed or that were removed, as "id.field" (or the id) for the message.
# Changed by: Claude Code
# Date: 2026-11-26
def pins_broken(before: dict[str, dict[str, Any]], blocks: dict[str, Any]) -> list[str]:
    broken: list[str] = []
    for block_id, old in before.items():
        fields = (old.get("meta") or {}).get("pinned") or []
        if not fields:
            continue
        new = blocks.get(block_id)
        if new is None:
            broken.append(block_id)
            continue
        broken.extend(f"{block_id}.{f}" for f in fields if old.get(f) != getattr(new, f, None))
    return broken


# Input: before (dict[str, dict]), blocks (dict[str, Block])
# Output: None
# Processing: Pin the fields a person's hand edit changed (a block they drew gets its name and place pinned).
# Changed by: Claude Code
# Date: 2026-11-26
def pin_manual_edits(before: dict[str, dict[str, Any]], blocks: dict[str, Any]) -> None:
    from backend.whiteboard.model import PIN_FIELDS

    for block_id, block in blocks.items():
        old = before.get(block_id)
        fields = {"name", "x", "y"} if old is None else {f for f in PIN_FIELDS if old.get(f) != getattr(block, f)}
        if fields:
            block.meta["pinned"] = sorted(set(block.meta.get("pinned") or ()) | fields)


# Input: root (Path), name (str)
# Output: str
# Processing: A whiteboard file name as a project-relative .plo path, refusing anything outside the project.
# Changed by: Claude Code
# Date: 2026-11-15
def board_name(root: Path, name: str | None) -> str:
    cleaned = str(name or MAIN_BOARD).strip().replace("\\", "/").lstrip("/")
    if not cleaned.endswith(BOARD_EXTENSION):
        raise OpError("INVALID_ARGS", f"a whiteboard is a {BOARD_EXTENSION} file, got {name!r}")
    target = (root / cleaned).resolve()
    if not target.is_relative_to(root):
        raise OpError("INVALID_ARGS", f"{name!r} is outside the project")
    rel = target.relative_to(root).as_posix()
    if any(part in SKIP_DIRS for part in rel.split("/")[:-1]):
        raise OpError("INVALID_ARGS", f"{name!r} is inside a folder whiteboards may not live in")
    return rel


# Input: reason (str: no_key, refused, limit, busy, offline or failed), message (str)
# Output: OpError
# Processing: The error for an AI that did not answer. The code stays LLM_UNAVAILABLE for everything that only needs to know that; reason says which kind it was.
# Changed by: Claude Code
# Date: 2026-12-24
def unavailable(reason: str, message: str) -> OpError:
    error = OpError("LLM_UNAVAILABLE", message)
    error.reason = reason
    return error


# Input: none
# Output: str
# Processing: The AI provider to use when none is named: PLOVANE_LLM_PROVIDER, else the first of Claude, DeepSeek and OpenAI with a key (exported or in the secret store; Claude when none is, so the message says how to add one).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def default_provider() -> str:
    chosen = os.environ.get("PLOVANE_LLM_PROVIDER")
    if chosen:
        return chosen
    from backend.whiteboard import llm_agent

    if llm_agent.own_status()["running"]:  # your own model, while it is served: nothing goes to an outside AI
        return llm_agent.OWN
    return next((p for p in ("anthropic", "deepseek", "openai") if llm_agent.api_key(p)), "anthropic")


DRAWING_OPS = frozenset({
    "align", "arrow.route", "arrow.style", "block.add", "block.group", "block.merge", "block.move", "block.rename",
    "block.split", "blocks.generate", "board.make", "connect", "diagram.draw", "disconnect", "distribute",
    "external.add", "grid", "layer.define", "layer.edit", "layer.remove", "layer.rename", "overlay.define",
    "overlay.drop", "overlay.suggest", "place", "preset.define", "project.describe",
    "project.import", "size", "sketch", "style", "template.apply", "template.create", "template.edit",
    "theme", "view.layout",
    "arrow.detail", "block.pin", "block.unpin", "flow.import", "flow.make", "overlay.from_template", "overlay.rule",
    "project.refresh", "readable.fix", "text.color", "text.shorten", "text.size", "text.weight", "text.wrap",
    "block.put", "arrow.put", "endpoint.put", "layer.put", "overlay.builtin", "base.put", "setup.put",  # .plo statements Atlas writes
})
"""Operations that only change what the whiteboard shows. Agents write code; the person and Plovane's whiteboard
AI draw (the AI redraws the board from the code as it changes), so an agent is refused these. Switching an
agent's own view (/role use, /overlay on|off) is not here: it changes only what that agent sees."""


LIBRARY_LOOKUPS = frozenset({"library.rank", "library.discover", "library.compose", "library.insert", "library.browse",
                             "library.show", "library.palette"})
"""Searching or using the library: an agent runs one of these before it creates a file."""
LIBRARY_FIRST_SECONDS = 1800
"""How long one library search lets an agent create files, before it must search again."""


class Workspace:
    """One project's whiteboard: its board, history and files."""

    # Input: root (Path | str), library (Any), llm (Any), board (str), main (Workspace | None)
    # Output: None
    # Processing: Open (or start) one whiteboard (.plo file) of a project folder.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def __init__(self, root: Path | str, *, library: Any = None, llm: Any = None, board: str = MAIN_BOARD,
                 main: Workspace | None = None) -> None:
        """``library`` is a callable returning the model engine, and ``llm`` a
        callable ``(prompt, system) -> str``. Both default to the real ones
        and are injected by tests. ``board`` is the whiteboard file; any but
        whiteboard.plo shares the agents of ``main`` (opened when not given)."""
        import backend.whiteboard.ops  # noqa: F401  (registers every operation)

        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise OpError("NOT_FOUND", f"project folder {root} does not exist")
        self.board_file = board_name(self.root, board)
        self._main = None if self.board_file == MAIN_BOARD else main
        self._library = library
        self._llm = llm
        self.library_checks: dict[str, float] = {}  # agent -> when it last searched the library (LIBRARY_FIRST)
        self.store = Store(self.root, self.board_file)
        self.plo_error: str | None = None
        """Why the .plo could not be read; until fixed the board shows its last good state and the file is left alone."""
        self.board = Board()
        self.board = self.load()
        self.prompt_context: dict[str, Any] | None = None
        self.processes: dict[str, subprocess.Popen] = {}
        self.listeners: list[Callable[[dict[str, Any]], None]] = []
        """Called with one event per change: the server turns them into live updates."""
        self.current_command: str | None = None
        """The slash command being run, as typed, so its event can show it."""
        self.live: dict[str, Any] | None = None
        """What is happening right now (agents working, API status, attacks); see ops/live.py. Main whiteboard only."""
        from backend.whiteboard.overlays import ScanCache

        self.overlay_cache = ScanCache()
        """File scans for the overlays, reused until a file changes."""

    # Input: none
    # Output: bool
    # Processing: Whether this is the main whiteboard, which holds the project's agents.
    # Changed by: Claude Code
    # Date: 2026-11-15
    @property
    def is_main(self) -> bool:
        return self.board_file == MAIN_BOARD

    # Input: none
    # Output: Workspace
    # Processing: The main whiteboard: this one, or the one whose agents this one shares.
    # Changed by: Claude Code
    # Date: 2026-11-15
    @property
    def main(self) -> Workspace:
        if self.is_main:
            return self
        if self._main is None:
            self._main = Workspace(self.root, library=self._library, llm=self._llm)
        return self._main

    # Input: none
    # Output: None
    # Processing: On a whiteboard other than the main one, take the project's current agents from the main one.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def refresh_agents(self) -> None:
        if self.is_main:
            return
        self.main.sync()
        if self.board.agents != self.main.board.agents:
            self.board.agents = copy.deepcopy(self.main.board.agents)

    # Input: none
    # Output: Board
    # Processing: The board from the .plo file (rebuilt when it differs from the cache), or the cache, or a new board.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def load(self) -> Board:
        from backend.whiteboard.ops.boardfile import build_board, render

        cached = self.store.load_board()
        if not self.is_main:
            cached.agents = copy.deepcopy(self.main.board.agents)
        text = self.store.read_plo()
        self.plo_error = None
        if text is None:
            if self.is_main and self.store.board_path.exists():
                self.store.write_plo(render(cached, self.is_main))  # a project from before .plo files
            return cached
        if text == render(cached, self.is_main):
            return cached
        # The file changed under us (git pull, a teammate, a hand edit): rebuild the board from it.
        self.board = cached
        ctx = Context(self, FileJournal(self.root), USER, dry_run=False, confirmed=True)
        try:
            build_board(ctx, text, keep=cached)
        except OpError as exc:
            self.plo_error = (f"{self.board_file} could not be read, so the whiteboard shows its last good state "
                              f"and leaves the file alone until it is fixed: {exc.message}")
            return cached
        rebuilt = self.board
        self.store.save_board(rebuilt)  # the cache only: the file stays as it was written
        return rebuilt

    # Input: force (bool)
    # Output: None
    # Processing: Save the cache and rewrite the .plo file, unless the file is broken and this is not forced.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def save(self, force: bool = False) -> None:
        from backend.whiteboard.ops.boardfile import render

        plo = None if self.plo_error and not force else render(self.board, self.is_main)
        self.store.save_board(self.board, plo)

    # Input: none
    # Output: bool
    # Processing: Reload when another process, Git or a person changed the cache or the .plo since this one last did.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def sync(self) -> bool:
        if not self.store.board_changed():
            self.refresh_agents()
            return False
        self.board = self.load()
        self.emit({"kind": "external", "actor": None, "op": None, "command": None, "changes": {}})
        return True

    # Input: none
    # Output: dict[str, dict[str, str]]
    # Processing: For every block, the agents that may reach it and how ("read" or "read-write"), by the grant rules; the whiteboard AI is left out.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def access_map(self) -> dict[str, dict[str, str]]:
        names = {level: mode for mode, level in MODES.items()}
        found: dict[str, dict[str, str]] = {}
        for agent in sorted(self.board.agents):
            if agent == BOARD_AI:
                continue  # the whiteboard AI reaches every block; a chip on each would only add noise
            ctx = Context(self, None, agent, dry_run=True, confirmed=False)  # access() reads the board only
            for block in self.board.blocks.values():
                level = ctx.access(block)
                if level:
                    found.setdefault(block.id, {})[agent] = names[level]
        return found

    # Input: event (dict[str, Any])
    # Output: None
    # Processing: Hand one change event to every listener; a failing listener never breaks the operation.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def emit(self, event: dict[str, Any]) -> None:
        event = {"at": now(), "board": self.board_file, **event}
        for listener in list(self.listeners):
            try:
                listener(event)
            except Exception:  # noqa: BLE001  (a closed stream must not undo a change)
                pass

    # Input: none
    # Output: Any
    # Processing: The model engine, loaded on first use.
    # Changed by: Sourish
    # Date: 2026-10-22
    def library(self) -> Any:
        if not self.is_main:
            return self.main.library()  # one model engine per project, shared by every tab
        if self._library is None:
            from ml.serving.engine import get_engine

            self._library = get_engine
        try:
            return self._library()
        except RuntimeError as exc:
            raise OpError("MODEL_UNAVAILABLE", str(exc)) from None

    # Input: none
    # Output: list
    # Processing: The library's entries for browsing, without loading the models unless they already are.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def library_entries(self) -> list:
        from ml.serving import engine as serving

        if self._library is not None and self._library is not serving.get_engine:
            return list(self.library().entries)  # an injected engine (tests, or a custom library)
        if serving._engine is not None:
            return list(serving._engine.entries)
        from ml.ingest.dataset import load_dataset

        if not serving.LIBRARY.exists():
            raise OpError("MODEL_UNAVAILABLE", "ml/data/entries.jsonl is missing. Run: python -m ml.serving.setup")
        stamp = serving.LIBRARY.stat().st_mtime_ns
        if getattr(self, "_entries_stamp", None) != stamp:
            self._entries = list(load_dataset(serving.LIBRARY).entries)
            self._entries_stamp = stamp
        return self._entries

    # Input: prompt (str), system (str | None)
    # Output: str
    # Processing: Ask the configured LLM; Claude by default.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def llm(self, prompt: str, system: str | None = None) -> str:
        reply = self.llm_result(prompt, system)
        if "error" in reply:
            raise unavailable("failed", reply["error"])
        return reply["text"]

    # Input: prompt (str), system (str | None), provider (str | None)
    # Output: dict[str, Any]
    # Processing: Ask Claude, DeepSeek or OpenAI (by any name a person uses for them) and keep its token usage, handing the secret store's key to that one call (never via os.environ); a missing or refused key, a limit, a busy service, a lost connection and an unreadable answer each say so (unavailable). With no provider named, use the first one that has a key.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def llm_result(self, prompt: str, system: str | None = None, *, provider: str | None = None) -> dict[str, Any]:
        if self._llm is not None:
            return {"text": self._llm(prompt, system), "usage": {}}
        from ml.serving import llm

        from backend.whiteboard import llm_agent

        try:
            provider = llm_agent.canonical(provider or default_provider())  # "claude" is anthropic
        except llm_agent.AgentError as exc:
            raise OpError("INVALID_ARGS", str(exc)) from None
        if provider == llm_agent.OWN:
            try:
                text, usage = llm_agent.complete(llm_agent.OWN, llm_agent.model_for(llm_agent.OWN), system or "", prompt,
                                                 max_tokens=4096)
            except llm_agent.AgentError as exc:
                raise OpError("LLM_UNAVAILABLE", str(exc)) from exc
            return {"text": text, "usage": usage}
        name = {"anthropic": "claude"}.get(provider, provider)
        try:
            reply = llm.ask(prompt, provider=provider, system=system, max_tokens=4096, key=llm_agent.api_key(provider))
        except (OSError, http.client.HTTPException) as exc:
            raise unavailable("offline", f"the connection to the {name} AI broke off or took too long; try again") from exc
        except (ValueError, KeyError, IndexError) as exc:
            raise unavailable("failed", f"the {name} AI sent an answer that could not be read; try again") from exc
        if "error" in reply:
            if "is not set" in reply["error"]:
                raise unavailable("no_key", f"no API key for {name}: add one under AI providers "
                                            f"(the A button, top right) or run 'plovane connect {name}'")
            status = re.search(r"HTTP (\d{3})\b", reply["error"])
            code = int(status.group(1)) if status else 0
            if code in (401, 403):
                raise unavailable("refused", f"the {name} key was refused (it may be wrong or expired); "
                                             f"replace it with 'plovane connect {name}'")
            if code == 402:
                raise unavailable("limit", f"the {name} account has no credit left; add some, or use another provider's key")
            if code == 429:
                raise unavailable("limit", f"the {name} key has reached its limit; wait a little, or use another provider's key")
            if code >= 500:
                raise unavailable("busy", f"the {name} AI is busy or down right now; try again in a few minutes")
            if "could not reach" in reply["error"]:
                raise unavailable("offline", f"could not reach the {name} AI; check the internet connection")
            try:  # the provider's own words, when it sent any
                said = str(json.loads(reply.get("detail") or "{}")["error"]["message"])[:300]
            except (ValueError, KeyError, TypeError):
                said = ""
            raise unavailable("failed", f"the {name} AI could not answer: {reply['error']}" + (f" ({said})" if said else ""))
        return reply

    # Input: op (str)
    # Output: OpSpec
    # Processing: Look up an operation, or NOT_FOUND naming close ones.
    # Changed by: Sourish
    # Date: 2026-10-22
    def spec(self, op: str) -> OpSpec:
        if op not in OPERATIONS:
            close = [name for name in OPERATIONS if op.split(".")[0] in name][:8]
            raise OpError("UNKNOWN_OPERATION", f"no operation {op!r}; similar: {close}")
        return OPERATIONS[op]

    # Input: spec (OpSpec), actor (str)
    # Output: None
    # Processing: Refuse person-only operations and unknown agents.
    # Changed by: Sourish
    # Date: 2026-10-22
    def check_actor(self, spec: OpSpec, actor: str) -> None:
        if actor == USER:
            return
        if actor not in self.board.agents and actor != BOARD_AI:  # Atlas is built in: reactions run as it on any board
            raise OpError("FORBIDDEN", f"unknown agent {actor!r}; a person adds it with /agent add")
        if not spec.agents:
            raise OpError("FORBIDDEN", f"{spec.command} changes access and only a person may run it")
        if spec.name in DRAWING_OPS and actor != BOARD_AI:  # the whiteboard AI draws; it never writes code
            raise OpError("FORBIDDEN", f"{spec.command} only changes the drawing, and agents write code: Plovane's "
                                       "whiteboard AI redraws the board from the code you write")
        if spec.name == "file.create" and actor != BOARD_AI and not self.searched_library(actor):
            raise OpError("LIBRARY_FIRST", "reuse comes first: search the library before writing new code, "
                                           '/rank "what this file does". If a result fits, /insert it; if nothing '
                                           'fits, /discover "what it does" finds open-source code on GitHub and '
                                           "Hugging Face and adds it to the library. Then create the file.")

    # Input: actor (str)
    # Output: bool
    # Processing: Whether an agent searched or used the library in the last half hour.
    # Changed by: Claude Code
    # Date: 2026-12-12
    def searched_library(self, actor: str) -> bool:
        import time

        return time.time() - self.main.library_checks.get(actor, 0.0) < LIBRARY_FIRST_SECONDS

    # Input: op (str), args (dict | None), actor (str), confirm (bool), dry_run (bool)
    # Output: dict[str, Any]
    # Processing: Run one operation under the project lock, after picking up other processes' changes.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def execute(
        self, op: str, args: dict[str, Any] | None = None, *, actor: str = USER,
        confirm: bool = False, dry_run: bool = False, record: bool = True,
    ) -> dict[str, Any]:
        spec = OPERATIONS.get(op)
        if not self.is_main and op.startswith("agent.") and spec is not None and spec.mutates:
            # Agents belong to the project: changing them on any whiteboard changes the main one.
            reply = self.main.execute(op, args, actor=actor, confirm=confirm, dry_run=dry_run)
            with self.store.locked():
                self.refresh_agents()
            return reply
        from backend.whiteboard.explorer import FILE_EXPLORER  # explorer imports this module

        if op == "project.import" and self.board_file == FILE_EXPLORER:
            record = False  # this whiteboard always shows the files as they are: undone, they would be back at the next sync
        if op == "library.discover" and (args or {}).get("query") and not dry_run:
            self.search_online(args)  # outside the lock: cloning a repository takes a while
        with self.store.locked():
            self.sync()
            reply = self._execute(op, args, actor=actor, confirm=confirm, dry_run=dry_run, record=record)
        if op in LIBRARY_LOOKUPS and actor != USER and reply.get("ok"):
            import time

            self.main.library_checks[actor] = time.time()
        return reply

    # Input: args (dict)
    # Output: None
    # Processing: Run /discover's online search ahead of the operation, so the board stays usable meanwhile; a failure is reported by the operation itself.
    # Changed by: Claude Code
    # Date: 2026-12-12
    def search_online(self, args: dict[str, Any]) -> None:
        from backend.whiteboard.ops.library import search_online

        try:
            search_online(str(args["query"]), args.get("language"), args.get("where"))
        except Exception:  # noqa: BLE001  (network or licence problems: the operation reports them)
            pass

    # Input: op (str), args (dict | None), actor (str), confirm (bool), dry_run (bool), record (bool)
    # Output: dict[str, Any]
    # Processing: Run one operation with the project lock held and the board current.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def _execute(
        self, op: str, args: dict[str, Any] | None = None, *, actor: str = USER,
        confirm: bool = False, dry_run: bool = False, record: bool = True,
    ) -> dict[str, Any]:
        args = dict(args or {})
        try:
            spec = self.spec(op)
            self.check_actor(spec, actor)
            needs = spec.confirm(args) if callable(spec.confirm) else spec.confirm
            if needs and not confirm and not dry_run:
                preview = self._transaction(spec, args, actor, dry_run=True, confirmed=False)
                return envelope({
                    "status": "needs_confirmation",
                    "message": f"{spec.command} {spec.summary[0].lower()}{spec.summary[1:]} "
                               "Review the preview, then run it again with confirm.",
                    "preview": preview,
                })
            return envelope(self._transaction(spec, args, actor, dry_run=dry_run, confirmed=confirm, record=record))
        except OpError as exc:
            self._log(op, args, actor, ok=False, detail=exc.message)
            return {"ok": False, "data": None, "error": {"code": exc.code, "message": exc.message}}

    # Input: text (str), actor (str), confirm (bool), dry_run (bool)
    # Output: dict[str, Any]
    # Processing: Parse a slash command and run it.
    # Changed by: Sourish
    # Date: 2026-10-22
    def command(self, text: str, *, actor: str = USER, confirm: bool = False, dry_run: bool = False) -> dict[str, Any]:
        from backend.whiteboard.commands import parse

        try:
            op, args = parse(text)
        except OpError as exc:
            return {"ok": False, "data": None, "error": {"code": exc.code, "message": exc.message}}
        return self.execute(op, args, actor=actor, confirm=confirm, dry_run=dry_run)

    # Input: spec (OpSpec), args (dict), actor (str), dry_run (bool), confirmed (bool), record (bool)
    # Output: dict[str, Any]
    # Processing: Run a handler atomically; record undo (only what changed on the board; nothing when record is off, for what the app does by itself), log and save.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def _transaction(self, spec: OpSpec, args: dict[str, Any], actor: str, *, dry_run: bool, confirmed: bool,
                     record: bool = True) -> dict[str, Any]:
        before = self.board.to_dict()
        fs = FileJournal(self.root)
        ctx = Context(self, fs, actor, dry_run, confirmed)
        try:
            result = call(spec, ctx, args)
            if actor == BOARD_AI and any(not f.endswith(".plo") for f in fs.changes()["files"]):  # whiteboard files are board work
                raise OpError("FORBIDDEN", f"{spec.command} would change project files; the whiteboard AI "
                                           "changes the board only, never code")
            if actor == BOARD_AI:
                broken = pins_broken(before["blocks"], self.board.blocks)
                if broken:
                    raise OpError("FORBIDDEN", f"{spec.command} would change what the person pinned ("
                                               f"{', '.join(broken[:4])}); the whiteboard AI leaves pinned blocks as they are")
            elif actor == USER and spec.name in MANUAL_OPS:
                pin_manual_edits(before["blocks"], self.board.blocks)
            if not self.is_main and {k: asdict(v) for k, v in self.board.agents.items()} != before["agents"]:
                raise OpError("FORBIDDEN", f"agents belong to the whole project; change them on {MAIN_BOARD} "
                                           "or with /agent commands outside a batch")
        except OpError:
            fs.rollback()
            self.board = Board.from_dict(before)
            raise
        except Exception as exc:  # a bug must not leave half a change behind
            fs.rollback()
            self.board = Board.from_dict(before)
            raise OpError("INTERNAL", f"{spec.command} failed: {type(exc).__name__}: {exc}") from exc
        changes = fs.changes()
        prompt_context = self.prompt_context
        if prompt_context:
            changed_paths = set(changes.get("files", {}))
            usage = prompt_context.get("tokens", {})
            token_total = sum(int(value or 0) for value in usage.values())
            for block in self.board.blocks.values():
                block_path = (block.path or block.meta.get("file") or "").strip("/")
                if block.id not in before.get("blocks", {}) or block_path in changed_paths:
                    if not block.meta.get("library"):
                        block.status = "generated"
                    block.meta["prompt"] = prompt_context["prompt"]
                    block.meta["tokens"] = token_total
                    block.meta["token_usage"] = usage
            provenance = self.board.view.setdefault("line_provenance", {})
            for path, (encoded_before, encoded_after) in changes.get("files", {}).items():
                old_lines = (base64.b64decode(encoded_before).decode(errors="replace").splitlines()
                             if encoded_before else [])
                new_lines = (base64.b64decode(encoded_after).decode(errors="replace").splitlines()
                             if encoded_after else [])
                generated_lines = []
                for tag, _, _, new_start, new_end in difflib.SequenceMatcher(
                        a=old_lines, b=new_lines, autojunk=False).get_opcodes():
                    if tag in ("insert", "replace"):
                        generated_lines.extend(range(new_start + 1, new_end + 1))
                if generated_lines:
                    line_map = provenance.setdefault(path, {})
                    for line in generated_lines:
                        line_map[str(line)] = {
                            "prompt": prompt_context["prompt"], "tokens": token_total,
                            "token_usage": usage,
                        }
        after = self.board.to_dict()
        summary = summarise(before, after, changes)
        out: dict[str, Any] = {"result": result, "changes": summary}
        if ctx.notes:
            out["notes"] = ctx.notes
        if dry_run:
            fs.rollback()
            self.board = Board.from_dict(before)
            out["dry_run"] = True
            return out
        if spec.mutates and summary and record:
            history = self.store.load_history()
            history["undo"].append({
                "op": spec.name, "actor": actor, "at": now(), "args": _short(args),
                "board": board_delta(before, after), "files": changes,
            })
            history["redo"] = []
            self.store.save_history(history)
        if after != before:
            self.save()
        self._log(spec.name, args, actor, ok=True, detail=summary)
        if summary and spec.name not in ("history.undo", "history.redo"):
            self.emit({"kind": "change", "actor": actor, "op": spec.name,
                       "command": self.current_command, "changes": summary})
        if actor != USER and summary:
            self._mark_work(actor, spec.name, summary)
        return out

    # Input: actor (str), op (str), summary (dict[str, Any])
    # Output: None
    # Processing: Mark the files an agent's change touched as being worked on, for the live view.
    # Changed by: Claude Code
    # Date: 2026-11-18
    def _mark_work(self, actor: str, op: str, summary: dict[str, Any]) -> None:
        from backend.whiteboard.ops import live

        paths = list(summary.get("files", []))
        for key in ("added", "changed"):
            for block_id in summary.get("blocks", {}).get(key, []):
                block = self.board.blocks.get(block_id)
                if block is not None and (block.path or block.meta.get("file")):
                    paths.append(block.path or block.meta["file"])
        paths = [p for p in paths if not p.endswith(BOARD_EXTENSION)]
        if paths and live.touch(self, actor, paths, op):
            live.announce(self, {"what": "working", "agent": actor, "files": sorted(set(paths))[:50]})

    # Input: op (str), args (dict), actor (str), ok (bool), detail (Any)
    # Output: None
    # Processing: Append one line to the operation log.
    # Changed by: Sourish
    # Date: 2026-10-22
    def _log(self, op: str, args: dict[str, Any], actor: str, *, ok: bool, detail: Any) -> None:
        self.store.append_log({"at": now(), "actor": actor, "op": op, "args": _short(args), "ok": ok,
                               "detail": detail})

    # Input: delta (dict[str, Any] | None), direction (str)
    # Output: dict[str, Any]
    # Processing: The board's data with one history step applied, without arrows, endpoints or parents left pointing at a block that step takes away.
    # Changed by: Claude Code
    # Date: 2026-12-23
    def _stepped(self, delta: dict[str, Any] | None, direction: str) -> dict[str, Any]:
        now_data = self.board.to_dict()
        data = apply_delta(now_data, delta, direction=direction)
        gone = set(now_data["blocks"]) - set(data["blocks"])
        if gone:  # something added since, outside the history, may still name them
            data["arrows"] = {k: a for k, a in data["arrows"].items() if not {a["source"], a["target"]} & gone}
            data["endpoints"] = {k: e for k, e in data["endpoints"].items() if e["service"] not in gone}
            for block in data["blocks"].values():
                if block["parent"] in gone:
                    block["parent"] = None
        return data

    # Input: entry (dict[str, Any]), direction (str)
    # Output: list[str]
    # Processing: The files a history step would change that are no longer as that step left them.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def _drifted(self, entry: dict[str, Any], direction: str) -> list[str]:
        expected = 1 if direction == "undo" else 0
        drifted = []
        for rel, states in entry["files"]["files"].items():
            path = self.root / rel
            now_bytes = path.read_bytes() if path.is_file() else None
            want = None if states[expected] is None else base64.b64decode(states[expected])
            if now_bytes != want:
                drifted.append(rel)
        return drifted

    # Input: history (dict[str, list]), direction (str), actor (str)
    # Output: list[str]
    # Processing: Take steps off the top of the undo list that only made or changed other whiteboards which were drawn on since: undoing one would throw that drawing away, and leaving it there would block every older step. The whiteboards passed over stay as they are; returns them, without those that are gone.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def pass_over_whiteboards(self, history: dict[str, list], direction: str, actor: str = USER) -> list[str]:
        kept: list[str] = []
        while direction == "undo" and history["undo"]:
            entry = slim_entry(history["undo"][-1])
            files, drifted = entry["files"]["files"], self._drifted(entry, "undo")
            if not drifted or any(not rel.endswith(BOARD_EXTENSION) for rel in files) or entry["board"] \
                    or (actor != USER and entry["actor"] != actor):
                break
            kept.extend(rel for rel in sorted(files) if (self.root / rel).is_file())
            history["undo"].pop()
        return kept

    # Input: history (dict[str, list]), actor (str)
    # Output: tuple[int, list[str]]
    # Processing: The place in the undo list of the step to undo, and the files that stay as they are. A step whose files were changed since is left in the list, and so is every older step it builds on; the newest step free of those is the one. The last step when there is none, or when an agent would reach a step of somebody else.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def next_to_undo(self, history: dict[str, list], actor: str = USER) -> tuple[int, list[str]]:
        left: list[dict[str, Any]] = []
        kept: list[str] = []
        for at in range(len(history["undo"]) - 1, -1, -1):
            entry = slim_entry(history["undo"][at])
            if actor != USER and entry["actor"] != actor:
                break
            drifted = self._drifted(entry, "undo")
            if not drifted and not any(builds_on(later, entry) for later in left):
                return at, kept
            left.append(entry)
            kept.extend(rel for rel in drifted if rel not in kept and (self.root / rel).is_file())
        return len(history["undo"]) - 1, []

    # Input: direction (str), actor (str)
    # Output: dict[str, Any]
    # Processing: Undo or redo the newest entry that can be, and announce it. Only what the entry changed on the board is put back. Undo leaves a step whose files changed since where it is and takes an older one (next_to_undo; kept names those files); it refuses when there is none, and redo refuses at such a step.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def step_history(self, direction: str, actor: str = USER) -> dict[str, Any]:
        history = self.store.load_history()
        source, target = ("undo", "redo") if direction == "undo" else ("redo", "undo")
        kept = self.pass_over_whiteboards(history, direction, actor)
        if not history[source]:
            raise OpError("NOTHING_TO_" + direction.upper(), f"nothing to {direction}")
        at, stay = self.next_to_undo(history, actor) if direction == "undo" else (len(history[source]) - 1, [])
        kept += [rel for rel in stay if rel not in kept]
        entry = history[source][at]
        if actor != USER and entry["actor"] != actor:
            raise OpError("FORBIDDEN", f"agent {actor!r} may only {direction} its own changes")
        drifted = self._drifted(entry, direction)
        if drifted:
            raise OpError("CONFLICT", f"{drifted} changed since {entry['op']}; {direction} would "
                                      "discard those edits. Commit or revert them first.")
        apply_changes(self.root, entry["files"], direction=direction)
        entry = slim_entry(entry)
        self.board = Board.from_dict(self._stepped(entry["board"], direction))
        history[source].pop(at)
        history[target].append(entry)
        self.store.save_history(history)
        self.refresh_agents()  # an old copy of the agents must not come back with the board
        self.save()
        self._log(f"history.{direction}", {}, actor, ok=True, detail=entry["op"])
        self.emit({"kind": "change", "actor": actor, "op": f"history.{direction}",
                   "command": f"/{direction}", "changes": {"undone" if direction == "undo" else "redone": entry["op"]}})
        return {"action": direction, "op": entry["op"], "at": entry["at"],
                "files": sorted(entry["files"]["files"]), **({"kept": kept} if kept else {})}


# Input: delta (dict[str, Any] | None), at (tuple[str, ...])
# Output: tuple[set[tuple[str, ...]], set[tuple[str, ...]]]
# Processing: Where a history step changed the board, as key paths down to the field, and what that needs to stay as it is: a block's parent and the parent's path, an arrow's ends, an endpoint's service.
# Changed by: Claude Code
# Date: 2026-12-25
def _changed_places(delta: dict[str, Any] | None, at: tuple[str, ...] = ()) -> tuple[set, set]:
    places: set[tuple[str, ...]] = set()
    needs: set[tuple[str, ...]] = set()
    if not delta:
        return places, needs
    for key, change in delta.get("keys", {}).items():
        inner = _changed_places(change, (*at, str(key)))
        places |= inner[0]
        needs |= inner[1]
    if "old" in delta or "new" in delta:
        places.add(at)
        for value in (delta.get("old"), delta.get("new")):
            if len(at) == 2 and isinstance(value, dict):
                needs |= {("blocks", value[k]) for k in ("parent", "source", "target", "service") if value.get(k)}
                needs |= {("blocks", value["parent"], "path")} if value.get("parent") else set()
            elif len(at) == 3 and at[2] in ("parent", "source", "target", "service") and value:
                needs |= {("blocks", value)} | ({("blocks", value, "path")} if at[2] == "parent" else set())
    return places, needs


# Input: later (dict[str, Any]), earlier (dict[str, Any])
# Output: bool
# Processing: Whether undoing the earlier history step would pull something from under the later one, which stays: the same file or field, the folder its files are in, or a block that what it added or removed belongs to.
# Changed by: Claude Code
# Date: 2026-12-25
def builds_on(later: dict[str, Any], earlier: dict[str, Any]) -> bool:
    files = set(later["files"]["files"])
    if files & set(earlier["files"]["files"]):
        return True
    folders = [f.strip("/") + "/" for f in (*earlier["files"]["dirs_created"], *earlier["files"]["dirs_removed"])]
    paths = [*files, *later["files"]["dirs_created"], *later["files"]["dirs_removed"]]
    if any((path.strip("/") + "/").startswith(folder) for path in paths for folder in folders):
        return True
    late, late_needs = _changed_places(later["board"])
    early, early_needs = _changed_places(earlier["board"])
    if any(a[:len(b)] == b[:len(a)] for a in late for b in early):
        return True
    return bool(late_needs & early or early_needs & late)


# Input: args (dict[str, Any])
# Output: dict[str, Any]
# Processing: Arguments with long strings shortened, for logs.
# Changed by: Sourish
# Date: 2026-10-22
def _short(args: dict[str, Any]) -> dict[str, Any]:
    return {k: (v[:200] + "…" if isinstance(v, str) and len(v) > 200 else v) for k, v in args.items()}


# Input: data (dict[str, Any])
# Output: dict[str, Any]
# Processing: Wrap a result in the §4.1 success envelope.
# Changed by: Sourish
# Date: 2026-10-22
def envelope(data: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "data": data, "error": None}
