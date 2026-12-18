"""Agents and permissions: which paths and canvas regions each AI agent may touch.

Agents use the same commands as people, but every operation an agent runs is
checked against its grants (see ``Context.require``). Only a person can add
an agent or change its access, and changing access always asks first.
"""

from __future__ import annotations

import re
from typing import Any

from backend.whiteboard.engine import MODES, Context
from backend.whiteboard.model import Agent
from backend.whiteboard.ops.placement import apply_position
from backend.whiteboard.registry import OpError, flag, integer, items, number, operation, pair


# Input: ctx (Context), agent (str)
# Output: Agent
# Processing: An agent by name, or NOT_FOUND.
# Changed by: Sourish
# Date: 2026-10-22
def get(ctx: Context, agent: str) -> Agent:
    if agent not in ctx.board.agents:
        raise OpError("NOT_FOUND", f"no agent {agent!r}; /agent add creates one")
    return ctx.board.agents[agent]


# Input: mode (str)
# Output: str
# Processing: Validate an access mode.
# Changed by: Sourish
# Date: 2026-10-22
def check_mode(mode: str) -> str:
    if mode not in MODES:
        raise OpError("INVALID_ARGS", f"mode is one of {list(MODES)}")
    return mode


# Input: ctx (Context), name (str), at (Any)
# Output: dict[str, Any]
# Processing: Place an agent on the whiteboard, with no access yet.
# Changed by: Sourish
# Date: 2026-10-22
@operation("agent.add", command="/agent add", agents=False)
def add(ctx: Context, name: str, at: Any = None) -> dict[str, Any]:
    """Places an agent on the whiteboard."""
    if name in ctx.board.agents or name == "user":
        raise OpError("CONFLICT", f"an agent is already called {name!r}")
    block = ctx.new_block("agent", name, id_hint=f"agent-{name}")
    apply_position(ctx, block, at=at)
    ctx.board.agents[name] = Agent(name=name, block=block.id)
    ctx.notes.append(f"{name} has no access yet; grant it with /agent grant {name} PATH --mode read")
    return {"agent": name, "block": block.id}


CONNECTIONS = ("", "api")
"""Agents run as Plovane's own AI ("api", with your key). There is no MCP connection: outside AI tools
cannot change the whiteboard."""
PROVIDERS = ("", "anthropic", "deepseek", "openai")
MAX_INSTRUCTIONS = 4000


# Input: ctx (Context), agent (str), connection, provider, model, instructions, approvers, place (Any)
# Output: dict[str, Any]
# Processing: Set an agent's profile: how it connects, its instructions, who may approve its access, where it sits.
# Changed by: Claude Code
# Date: 2026-12-12
@operation("agent.configure", command="/agent configure",
           agents=False)
def configure(ctx: Context, agent: str, connection: Any = None, provider: Any = None, model: Any = None,
              instructions: Any = None, approvers: Any = None, place: Any = None) -> dict[str, Any]:
    """Sets how an agent connects, its instructions and who may approve its access."""
    target = get(ctx, agent)
    if connection is not None:
        if str(connection) not in CONNECTIONS:
            raise OpError("INVALID_ARGS", "connection is api (Plovane's AI with your key)")
        target.connection = str(connection)
    if provider is not None:
        if str(provider) not in PROVIDERS:
            raise OpError("INVALID_ARGS", f"provider is one of {list(PROVIDERS[1:])}")
        target.provider = str(provider)
    if model is not None:
        target.model = str(model).strip()[:120]
    if instructions is not None:
        text = str(instructions).strip()
        if len(text) > MAX_INSTRUCTIONS:
            raise OpError("INVALID_ARGS", f"instructions are at most {MAX_INSTRUCTIONS} characters")
        target.instructions = text
    if approvers is not None:
        names = []
        for name in items(approvers):
            if len(name) > 120:
                raise OpError("INVALID_ARGS", "an approver is a name or email of at most 120 characters")
            if name.lower() not in (n.lower() for n in names):
                names.append(name)
        target.approvers = names
    if place is not None:
        x, y = pair(place, "place")
        target.place = {"x": round(min(1.0, max(0.0, float(x))), 4), "y": round(min(1.0, max(0.0, float(y))), 4)}
    return {"agent": target.name, "connection": target.connection, "provider": target.provider,
            "model": target.model, "instructions": target.instructions, "approvers": target.approvers,
            "place": target.place}


MAX_CLONES = 10


# Input: base (str), taken (set[str]), count (int)
# Output: list[str]
# Processing: The next free names after base: deepseek gives deepseek-2, deepseek-3; deepseek-2 gives deepseek-3.
# Changed by: Claude Code
# Date: 2026-12-12
def clone_names(base: str, taken: set[str], count: int) -> list[str]:
    match = re.fullmatch(r"(.+?)-(\d+)", base)
    stem, n = (match.group(1), int(match.group(2))) if match else (base, 1)
    names: list[str] = []
    while len(names) < count:
        n += 1
        name = f"{stem}-{n}"
        if name not in taken and name != "user":
            names.append(name)
    return names


# Input: ctx (Context), agent (str), count (Any), access (Any)
# Output: dict[str, Any]
# Processing: Add copies of an agent with its provider, model, instructions and approvers, and its access unless access is false.
# Changed by: Claude Code
# Date: 2026-12-12
@operation("agent.clone", command="/agent clone",
           confirm=lambda args: flag(args.get("access", True)), agents=False)
def clone(ctx: Context, agent: str, count: Any = 1, access: Any = True) -> dict[str, Any]:
    """Adds copies of an agent: same AI, model, instructions and (asking first) the same access."""
    source = get(ctx, agent)
    many = integer(count, "count")
    if not 1 <= many <= MAX_CLONES:
        raise OpError("INVALID_ARGS", f"count is 1 to {MAX_CLONES}")
    copy_access = flag(access)
    made = []
    for i, name in enumerate(clone_names(agent, set(ctx.board.agents), many), start=1):
        block = ctx.new_block("agent", name, id_hint=f"agent-{name}")
        apply_position(ctx, block)
        twin = Agent(name=name, block=block.id, connection=source.connection, provider=source.provider,
                     model=source.model, instructions=source.instructions, approvers=list(source.approvers))
        if copy_access:
            twin.grants = [dict(g) for g in source.grants]
            twin.regions = [dict(r) for r in source.regions]
        if source.place:
            twin.place = {"x": round(min(0.95, source.place.get("x", 0) + 0.05 * i), 4),
                          "y": round(min(0.95, source.place.get("y", 0) + 0.05 * i), 4)}
        ctx.board.agents[name] = twin
        made.append(name)
    if not copy_access:
        ctx.notes.append(f"the copies have no access yet; grant it with /agent grant {made[0]} PATH --mode read")
    return {"agent": agent, "copies": made, "access": copy_access}


# Input: board (Board), agent (str)
# Output: str
# Processing: The person's instructions for an agent, worded for the end of its system prompt.
# Changed by: Claude
# Date: 2026-11-14
def instructions_for(board: Any, agent: str | None) -> str:
    found = board.agents.get(agent) if agent else None
    if not found or not found.instructions:
        return ""
    return ("\n\nInstructions from the person who set you up. Follow them, within the access you have:\n"
            + found.instructions)


# Input: ctx (Context), agent (str), path (str), mode (str)
# Output: dict[str, Any]
# Processing: Give an agent access to a path.
# Changed by: Sourish
# Date: 2026-10-22
@operation("agent.grant", command="/agent grant",
           confirm=True, agents=False)
def grant(ctx: Context, agent: str, path: str, mode: str = "read") -> dict[str, Any]:
    """Gives an agent access to a path or region."""
    target = get(ctx, agent)
    prefix = path.strip().strip("/")
    if prefix not in ("", ".") and not ctx.fs.exists(prefix):
        raise OpError("NOT_FOUND", f"no file or folder {prefix!r}")
    target.grants = [g for g in target.grants if g["path"].strip("/") != prefix]
    target.grants.append({"path": prefix, "mode": check_mode(mode)})
    return {"agent": agent, "grants": target.grants}


# Input: ctx (Context), agent (str), path (str)
# Output: dict[str, Any]
# Processing: Remove an agent's access to a path, carving it out of wider grants.
# Changed by: Sourish
# Date: 2026-10-22
@operation("agent.revoke", command="/agent revoke",
           confirm=True, agents=False)
def revoke(ctx: Context, agent: str, path: str) -> dict[str, Any]:
    """Removes an agent's access."""
    target = get(ctx, agent)
    prefix = path.strip().strip("/")
    before = len(target.grants)
    target.grants = [g for g in target.grants if g["path"].strip("/") != prefix]
    wider = [g for g in target.grants if g["mode"] != "none" and
             (g["path"] in ("", ".") or prefix.startswith(g["path"].strip("/") + "/"))]
    if wider:
        # A wider grant still covers this path, so record an explicit "none".
        target.grants.append({"path": prefix, "mode": "none"})
    elif len(target.grants) == before:
        raise OpError("NOT_FOUND", f"{agent} has no access to {prefix!r}")
    return {"agent": agent, "grants": target.grants}


# Input: ctx (Context), agent (str), area (Any), mode (str), layer (Any)
# Output: dict[str, Any]
# Processing: Grant access to the blocks inside a canvas rectangle.
# Changed by: Sourish
# Date: 2026-10-22
@operation("agent.region", command="/agent region",
           confirm=True, agents=False)
def region(ctx: Context, agent: str, area: Any, mode: str = "read", layer: Any = None) -> dict[str, Any]:
    """Grants access by canvas coordinates."""
    target = get(ctx, agent)
    parts = area if isinstance(area, (list, tuple)) else str(area).replace(" ", "").split(",")
    if len(parts) != 4:
        raise OpError("INVALID_ARGS", "area looks like x1,y1,x2,y2")
    x1, y1, x2, y2 = (number(p, "area") for p in parts)
    if x2 <= x1 or y2 <= y1:
        raise OpError("INVALID_ARGS", "area needs x2 > x1 and y2 > y1")
    entry = {"area": [x1, y1, x2, y2], "mode": check_mode(mode),
             "layer": None if layer is None else integer(layer, "layer")}
    target.regions.append(entry)
    return {"agent": agent, "regions": target.regions}


# Input: ctx (Context), agent (str)
# Output: dict[str, Any]
# Processing: What an agent can see and change, highlighted.
# Changed by: Sourish
# Date: 2026-10-22
@operation("agent.show", command="/agent show", mutates=False)
def show(ctx: Context, agent: str) -> dict[str, Any]:
    """Highlights what an agent can see and change."""
    target = get(ctx, agent)
    viewer = Context(ctx.ws, ctx.fs, agent, dry_run=True, confirmed=False)
    readable, writable = [], []
    for block in ctx.board.blocks.values():
        level = viewer.access(block)
        if level >= MODES["read-write"]:
            writable.append(block.id)
        elif level >= MODES["read"]:
            readable.append(block.id)
    ctx.board.view["highlight"] = sorted(readable + writable)
    return {"agent": agent, "grants": target.grants, "regions": target.regions,
            "can_change": sorted(writable), "can_read": sorted(readable)}


# Input: ctx (Context), agent (str), last (Any)
# Output: dict[str, Any]
# Processing: Everything an agent has done, newest last.
# Changed by: Sourish
# Date: 2026-10-22
@operation("agent.log", command="/agent log", mutates=False)
def log(ctx: Context, agent: str, last: Any = 20) -> dict[str, Any]:
    """Shows everything an agent has done."""
    get(ctx, agent)
    return {"agent": agent, "entries": ctx.ws.store.read_log(actor=agent, last=integer(last, "last"))}
