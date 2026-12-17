"""Plc, the context file: the project's agent memory, laid out as contexts on planes.

The file is ``.plovane/context.plc``. It holds the memory itself, so it is the one place the project's agent memory
is saved, and it says where each context sits on the config whiteboard. It starts with ``plc 1``; ``#`` starts a
comment; indentation shows what belongs to what.

    plc 1
    plane main "Main memory"                  # a plane: one memory space (a drive, a department)
      people sourish                          # who has access to it
      context backend "Server and payments" at 40,60
        about "Owns the API, the database and payments"
        agents pilot-1, agent-2               # the agents working in this context
        files services, bookswap
        budget 6000                           # trimmed to this many tokens (oldest memory goes first)
        memory "charge() is now capture(); callers updated" by agent-2
      context web "The web page" at 200,90
        agents agent-1
        memory "the page needs a /loans endpoint" from backend

    shared backend and web "The API both build against"
      memory "all dates are ISO 8601 strings" by agent-1

    send backend -> web "API changes"
    show memory, sends

A context is a square on its plane; the more memory it holds, the bigger it is (side_of). Two contexts whose squares
overlap share what sits in the overlap: a ``shared`` block, saved once, that the agents of both read. Dragging a
square onto another makes that overlap; dragging it away asks where the shared memory goes. An agent works in one
context and reads its memory and the shared memory of every overlap it is part of; nothing else.

Planes are separate memory spaces: most projects need one. A company with several memory stores, or a person who
likes things organised, uses several, each with the people who have access. Contexts on different planes never
overlap; a ``send`` carries an item from one context to another, on the same plane or another, and it lands in the
target's memory marked with where it came from.

An agent's system prompt is built shared-first (system_parts): the overlaps it reads, then its context, then its own
name, so agents in one context send an identical prefix and the provider's prompt cache stores it once.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

VERSION = 1
FILE = "context.plc"
ARCHIVE = "context-trimmed.jsonl"
"""Memory trimmed off a context is kept here, so a trim can be looked at and undone by hand."""
MAX_ITEM = 400
"""Characters per memory item: a fact, not a report."""
MAX_ITEMS = 200
"""Memory items one context or overlap keeps before the oldest go; budgets usually trim sooner."""
SHOWN_MEMORY = 40
"""Memory items an agent's prompt carries per context or overlap."""
SHOW_CHOICES = ("memory", "sends", "people", "files", "3d")
MIN_SIDE = 150
"""Side of an empty context's square, in whiteboard units."""
PLANE_GAP = 120
"""Space between planes laid side by side."""

_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|(->)|(,)|([^\s,"]+)')
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class PlcError(ValueError):
    """A .plc file or change that cannot be used; the message says why (and names the line for files)."""


# Input: root (Path | str)
# Output: Path
# Processing: Where a project's context file lives: .plovane/context.plc.
# Changed by: Claude Code
# Date: 2026-12-16
def path_for(root: Path | str) -> Path:
    return Path(root) / ".plovane" / FILE


# Input: none
# Output: dict[str, Any]
# Processing: An empty context model.
# Changed by: Claude Code
# Date: 2026-12-16
def empty() -> dict[str, Any]:
    return {"version": VERSION, "planes": {}, "contexts": {}, "shared": {}, "sends": [], "show": ["memory", "sends"]}


# Input: name (str)
# Output: bool
# Processing: Whether a name can be a plane or context id: letters, digits, - _ . only.
# Changed by: Claude Code
# Date: 2026-12-16
def valid_id(name: Any) -> bool:
    return isinstance(name, str) and bool(_ID.match(name))


# Input: a (str), b (str)
# Output: str
# Processing: The key of the overlap between two contexts, the same whichever order they come in.
# Changed by: Claude Code
# Date: 2026-12-16
def pair(a: str, b: str) -> str:
    return "+".join(sorted((a, b)))


# Input: line (str)
# Output: list[tuple[str, str]]
# Processing: Split one line into (kind, text) tokens: "string", "arrow", "comma" or "word"; a # outside quotes ends it.
# Changed by: Claude Code
# Date: 2026-12-16
def tokens(line: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for match in _TOKEN.finditer(line):
        quoted, arrow, comma, word = match.groups()
        if word is not None and word.startswith("#"):
            break
        if quoted is not None:
            out.append(("string", re.sub(r'\\(.)', r"\1", quoted)))
        elif arrow:
            out.append(("arrow", "->"))
        elif comma:
            out.append(("comma", ","))
        else:
            out.append(("word", word))
    return out


# Input: parts (list[tuple[str, str]])
# Output: list[str]
# Processing: A comma or "and" separated list of names or paths.
# Changed by: Claude Code
# Date: 2026-12-16
def names(parts: list[tuple[str, str]]) -> list[str]:
    return [text.rstrip("/") or text for kind, text in parts
            if kind in ("word", "string") and not (kind == "word" and text == "and")]


# Input: text (str)
# Output: str
# Processing: Quote a string for the file.
# Changed by: Claude Code
# Date: 2026-12-16
def quote(text: str) -> str:
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


# Input: pid (str), label (str)
# Output: dict[str, Any]
# Processing: A new, empty plane.
# Changed by: Claude Code
# Date: 2026-12-16
def new_plane(pid: str, label: str = "") -> dict[str, Any]:
    return {"id": pid, "label": label or pid, "people": []}


# Input: cid (str), plane (str), label (str), at (tuple[float, float])
# Output: dict[str, Any]
# Processing: A new, empty context on a plane.
# Changed by: Claude Code
# Date: 2026-12-16
def new_context(cid: str, plane: str, label: str = "", at: tuple[float, float] = (40.0, 60.0)) -> dict[str, Any]:
    return {"id": cid, "plane": plane, "label": label or cid, "about": "", "at": [float(at[0]), float(at[1])],
            "agents": [], "files": [], "budget": None, "memory": []}


# Input: parts (list[tuple[str, str]])
# Output: dict[str, Any]
# Processing: A memory item from the words after "memory": its text and optional "by WHO" and "from CONTEXT".
# Changed by: Claude Code
# Date: 2026-12-16
def memory_item(parts: list[tuple[str, str]]) -> dict[str, Any]:
    item: dict[str, Any] = {"text": parts[0][1][:MAX_ITEM]}
    for i in range(1, len(parts) - 1, 2):
        if parts[i][1] in ("by", "from"):
            item[parts[i][1]] = parts[i + 1][1]
    return item


# Input: text (str)
# Output: dict[str, Any]
# Processing: Read a .plc file into the context model, checking every name it refers to; raises PlcError naming the line.
# Changed by: Claude Code
# Date: 2026-12-16
def parse(text: str) -> dict[str, Any]:
    model = empty()
    plane: dict[str, Any] | None = None
    node: dict[str, Any] | None = None  # the context or shared block indented lines belong to
    shared_lines: dict[str, int] = {}
    send_lines: list[int] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        parts = tokens(raw)
        if not parts:
            continue
        depth = len(raw) - len(raw.lstrip(" \t"))
        head, rest = parts[0][1], parts[1:]
        if depth == 0:
            plane, node = None, None
            if head == "plc":
                continue
            if head == "plane" and rest:
                pid = rest[0][1]
                if not valid_id(pid) or pid in model["planes"]:
                    raise PlcError(f"line {number}: plane {pid!r} is not a usable name or is named twice")
                model["planes"][pid] = new_plane(pid, rest[1][1] if len(rest) > 1 and rest[1][0] == "string" else "")
                plane = model["planes"][pid]
            elif head == "shared":
                label = next((t for k, t in rest if k == "string"), "")
                ends = [t for k, t in rest if k == "word" and t != "and"]
                if len(ends) != 2:
                    raise PlcError(f'line {number}: write shared A and B "what they share"')
                key = pair(*ends)
                model["shared"][key] = {"between": sorted(ends), "label": label, "memory": []}
                shared_lines[key] = number
                node = model["shared"][key]
            elif head == "send":
                if len(rest) < 3 or rest[1][0] != "arrow":
                    raise PlcError(f'line {number}: write send FROM -> TO "what it carries"')
                model["sends"].append({"from": rest[0][1], "to": rest[2][1],
                                       "label": rest[3][1] if len(rest) > 3 and rest[3][0] == "string" else ""})
                send_lines.append(number)
            elif head == "show":
                shown = [n.lower() for n in names(rest)]
                unknown = [n for n in shown if n not in SHOW_CHOICES]
                if unknown:
                    raise PlcError(f"line {number}: show takes {', '.join(SHOW_CHOICES)} (not {', '.join(unknown)})")
                model["show"] = shown
            else:
                raise PlcError(f"line {number}: expected plane, shared, send or show (got {head!r})")
            continue
        if plane is not None and head in ("people", "context"):
            if head == "people":
                plane["people"] += [p for p in names(rest) if p not in plane["people"]]
                continue
            if not rest:
                raise PlcError(f"line {number}: write context NAME \"Label\" at X,Y")
            cid = rest[0][1]
            if not valid_id(cid) or cid in model["contexts"]:
                raise PlcError(f"line {number}: context {cid!r} is not a usable name or is named twice")
            label = rest[1][1] if len(rest) > 1 and rest[1][0] == "string" else ""
            at = (40.0, 60.0)
            if any(t == "at" for _, t in rest):
                spot = re.search(r"\bat\s+(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", raw)
                if not spot:
                    raise PlcError(f"line {number}: write at X,Y, e.g. at 40,60")
                at = (float(spot.group(1)), float(spot.group(2)))
            model["contexts"][cid] = new_context(cid, plane["id"], label, at)
            node = model["contexts"][cid]
            continue
        if node is None:
            raise PlcError(f"line {number}: this line must sit under a context or a shared block")
        target = node
        if head in ("agents", "files") and head in target:
            target[head] += [n for n in names(rest) if n not in target[head]]
        elif head == "about" and rest and rest[0][0] == "string" and "about" in target:
            target["about"] = rest[0][1]
        elif head == "budget" and rest and rest[0][1].isdigit() and "budget" in target:
            target["budget"] = int(rest[0][1])
        elif head == "memory" and rest and rest[0][0] == "string":
            target["memory"].append(memory_item(rest))
        else:
            raise PlcError(f"line {number}: expected about, agents, files, budget or memory (got {head!r})")
    for key, number in shared_lines.items():
        missing = [c for c in model["shared"][key]["between"] if c not in model["contexts"]]
        if missing:
            raise PlcError(f"line {number}: shared names a context that does not exist: {', '.join(missing)}")
        a, b = model["shared"][key]["between"]
        if model["contexts"][a]["plane"] != model["contexts"][b]["plane"]:
            raise PlcError(f"line {number}: {a} and {b} are on different planes; contexts overlap only on one plane")
    for send, number in zip(model["sends"], send_lines):
        for end in (send["from"], send["to"]):
            if end not in model["contexts"]:
                raise PlcError(f"line {number}: send names a context that does not exist: {end}")
    seen: dict[str, str] = {}
    for cid, ctx in model["contexts"].items():
        for agent in ctx["agents"]:
            if agent in seen:
                raise PlcError(f"{agent} is in two contexts ({seen[agent]} and {cid}); an agent works in one context")
            seen[agent] = cid
    return model


# Input: model (dict[str, Any])
# Output: str
# Processing: The model as .plc text, in a fixed order, so a round trip changes nothing.
# Changed by: Claude Code
# Date: 2026-12-16
def render(model: dict[str, Any]) -> str:
    lines = [f"plc {VERSION}",
             "# Agent memory: contexts (squares, sized by what they hold) on planes (memory spaces).",
             "# Where two contexts overlap they share the memory in the shared block, saved once."]

    # Input: item (dict[str, Any]), pad (str)
    # Output: str
    # Processing: One memory line.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def memory_line(item: dict[str, Any], pad: str) -> str:
        tail = "".join(f" {k} {item[k]}" for k in ("by", "from") if item.get(k))
        return f"{pad}memory {quote(item['text'])}{tail}"

    for plane in model["planes"].values():
        lines += ["", f"plane {plane['id']}" + (f" {quote(plane['label'])}" if plane["label"] != plane["id"] else "")]
        if plane["people"]:
            lines.append(f"  people {', '.join(plane['people'])}")
        for ctx in model["contexts"].values():
            if ctx["plane"] != plane["id"]:
                continue
            label = f" {quote(ctx['label'])}" if ctx["label"] != ctx["id"] else ""
            x, y = (round(v) for v in ctx["at"])
            lines.append(f"  context {ctx['id']}{label} at {x},{y}")
            if ctx["about"]:
                lines.append(f"    about {quote(ctx['about'])}")
            for key in ("agents", "files"):
                if ctx[key]:
                    lines.append(f"    {key} {', '.join(ctx[key])}")
            if ctx.get("budget"):
                lines.append(f"    budget {ctx['budget']}")
            lines += [memory_line(m, "    ") for m in ctx["memory"]]
    for key in sorted(model["shared"]):
        block = model["shared"][key]
        label = f" {quote(block['label'])}" if block.get("label") else ""
        lines += ["", f"shared {' and '.join(block['between'])}{label}"]
        lines += [memory_line(m, "  ") for m in block["memory"]]
    if model["sends"]:
        lines.append("")
        lines += [f"send {s['from']} -> {s['to']}" + (f" {quote(s['label'])}" if s.get("label") else "")
                  for s in model["sends"]]
    if model.get("show"):
        lines += ["", f"show {', '.join(model['show'])}"]
    return "\n".join(lines) + "\n"


# -- Size and overlap -------------------------------------------------------------------------------------------

# Input: text (str)
# Output: int
# Processing: A rough token count for text: about four characters a token.
# Changed by: Claude Code
# Date: 2026-12-16
def tokens_in(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


# Input: memory (list[dict[str, Any]])
# Output: int
# Processing: Tokens a list of memory items puts in a prompt.
# Changed by: Claude Code
# Date: 2026-12-16
def memory_tokens(memory: list[dict[str, Any]]) -> int:
    return sum(tokens_in(m["text"]) + 4 for m in memory)


# Input: tokens (int)
# Output: float
# Processing: The side of a context's square for how much it holds: area grows with tokens, so twice the memory is twice the area.
# Changed by: Claude Code
# Date: 2026-12-16
def side_of(tokens: int) -> float:
    return round(MIN_SIDE + 9.0 * math.sqrt(max(0, tokens)), 1)


# Input: model (dict[str, Any]), cid (str)
# Output: int
# Processing: Tokens a context holds: its memory and a little for each file it names.
# Changed by: Claude Code
# Date: 2026-12-16
def context_tokens(model: dict[str, Any], cid: str) -> int:
    ctx = model["contexts"][cid]
    return memory_tokens(ctx["memory"]) + 6 * len(ctx["files"]) + tokens_in(ctx["about"]) * bool(ctx["about"])


# Input: model (dict[str, Any]), cid (str)
# Output: tuple[float, float, float, float]
# Processing: A context's square on its plane: x, y, width, height.
# Changed by: Claude Code
# Date: 2026-12-16
def rect_of(model: dict[str, Any], cid: str) -> tuple[float, float, float, float]:
    ctx = model["contexts"][cid]
    side = side_of(context_tokens(model, cid))
    return ctx["at"][0], ctx["at"][1], side, side


# Input: a (tuple), b (tuple)
# Output: tuple[float, float, float, float] | None
# Processing: Where two squares overlap, or None.
# Changed by: Claude Code
# Date: 2026-12-16
def intersection(a: tuple, b: tuple) -> tuple[float, float, float, float] | None:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    if x2 - x1 <= 1 or y2 - y1 <= 1:
        return None
    return x1, y1, x2 - x1, y2 - y1


# Input: model (dict[str, Any])
# Output: dict[str, tuple[float, float, float, float]]
# Processing: Every pair of contexts on one plane whose squares overlap, by pair key, with the overlap's rectangle.
# Changed by: Claude Code
# Date: 2026-12-16
def overlaps(model: dict[str, Any]) -> dict[str, tuple[float, float, float, float]]:
    found = {}
    ids = sorted(model["contexts"])
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if model["contexts"][a]["plane"] != model["contexts"][b]["plane"]:
                continue
            spot = intersection(rect_of(model, a), rect_of(model, b))
            if spot:
                found[pair(a, b)] = spot
    return found


# Input: model (dict[str, Any])
# Output: dict[str, Any]
# Processing: Make the shared blocks follow the squares: an overlap that is new gets an empty shared block; one that is gone loses an empty block, while a block still holding memory is listed as "apart" for the person to decide.
# Changed by: Claude Code
# Date: 2026-12-16
def sync_shared(model: dict[str, Any]) -> dict[str, Any]:
    now = overlaps(model)
    made, dropped, apart = [], [], []
    for key in now:
        if key not in model["shared"]:
            model["shared"][key] = {"between": key.split("+"), "label": "", "memory": []}
            made.append(key)
    for key in list(model["shared"]):
        if key in now:
            continue
        if model["shared"][key]["memory"]:
            apart.append(key)
        else:
            del model["shared"][key]
            dropped.append(key)
    return {"made": made, "dropped": dropped, "apart": apart}


# -- Loading and saving -----------------------------------------------------------------------------------------

# Input: agents (list[str]), project (str)
# Output: dict[str, Any]
# Processing: A first model: one plane with one context holding every agent, since a project starts in one context.
# Changed by: Claude Code
# Date: 2026-12-16
def starter(agents: list[str], project: str = "project") -> dict[str, Any]:
    model = empty()
    model["planes"]["main"] = new_plane("main", "Main memory")
    model["contexts"]["project"] = new_context("project", "main", project)
    model["contexts"]["project"]["agents"] = list(agents)
    return model


# Input: root (Path | str)
# Output: dict[str, Any] | None
# Processing: The project's context model, or None when it has no context file; raises PlcError when the file is broken.
# Changed by: Claude Code
# Date: 2026-12-16
def load(root: Path | str) -> dict[str, Any] | None:
    path = path_for(root)
    if not path.is_file():
        return None
    return parse(path.read_text(encoding="utf-8"))


# Input: root (Path | str), model (dict[str, Any])
# Output: str
# Processing: Write the model to .plovane/context.plc through a temporary file, after checking it reads back; returns the text.
# Changed by: Claude Code
# Date: 2026-12-16
def save(root: Path | str, model: dict[str, Any]) -> str:
    text = render(model)
    parse(text)  # never write a file that would not read back
    path = path_for(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".plc.tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)
    return text


# -- What agents read and write ---------------------------------------------------------------------------------

# Input: model (dict[str, Any]), agent (str)
# Output: str | None
# Processing: The context an agent works in, if any.
# Changed by: Claude Code
# Date: 2026-12-16
def context_of(model: dict[str, Any], agent: str) -> str | None:
    return next((cid for cid, ctx in model["contexts"].items() if agent in ctx["agents"]), None)


# Input: model (dict[str, Any]), cid (str)
# Output: list[str]
# Processing: The shared blocks a context reads: the overlaps it is part of, by key.
# Changed by: Claude Code
# Date: 2026-12-16
def shared_of(model: dict[str, Any], cid: str) -> list[str]:
    return sorted(key for key, block in model["shared"].items() if cid in block["between"])


# Input: memory (list[dict[str, Any]]), limit (int)
# Output: list[str]
# Processing: Memory items as prompt lines, latest last.
# Changed by: Claude Code
# Date: 2026-12-16
def memory_lines(memory: list[dict[str, Any]], limit: int = SHOWN_MEMORY) -> list[str]:
    return ["- " + m["text"] + (f" (from {m['from']})" if m.get("from") else "") for m in memory[-limit:]]


# Input: model (dict[str, Any]), agent (str)
# Output: tuple[str, str]
# Processing: An agent's memory in two parts, shared-first for prompt caching: the overlaps its context is part of, then its context (the same for every agent in it). Both are empty for an agent in no context.
# Changed by: Claude Code
# Date: 2026-12-16
def system_parts(model: dict[str, Any] | None, agent: str) -> tuple[str, str]:
    if not model:
        return "", ""
    cid = context_of(model, agent)
    if cid is None:
        return "", ""
    shared = []
    for key in shared_of(model, cid):
        block = model["shared"][key]
        a, b = block["between"]
        title = f"## Shared by {a} and {b}" + (f": {block['label']}" if block.get("label") else "")
        shared += [title, *(memory_lines(block["memory"]) or ["(nothing saved here yet)"]), ""]
    ctx = model["contexts"][cid]
    plane = model["planes"][ctx["plane"]]
    lines = [f"## Context {cid}: {ctx['label']} (plane {plane['label']})",
             f"Agents in this context: {', '.join(ctx['agents'])}"]
    if ctx["about"]:
        lines.append(ctx["about"])
    if ctx["files"]:
        lines.append("Files: " + ", ".join(ctx["files"]))
    memory = memory_lines(ctx["memory"])
    lines += ["Memory:", *memory] if memory else []
    others = [model["shared"][k]["between"] for k in shared_of(model, cid)]
    lines.append('Save what this context should know with /remember "..."'
                 + (" (add --with CONTEXT to save it in the overlap you share: "
                    + ", ".join(o[1] if o[0] == cid else o[0] for o in others) + ")" if others else "")
                 + "; read the latest with /recall.")
    targets = sorted({s["to"] for s in model["sends"] if s["from"] == cid})
    if targets:
        lines.append("Carry items to other contexts with /send CONTEXT \"...\": " + ", ".join(targets) + ".")
    return "\n".join(shared).strip(), "\n".join(lines)


# Input: model (dict[str, Any]), where (str), text (str), by (str), sender (str | None)
# Output: dict[str, Any]
# Processing: Save one memory item in a context or a shared block (a pair key), dropping the oldest past MAX_ITEMS and past the context's budget.
# Changed by: Claude Code
# Date: 2026-12-16
def remember(model: dict[str, Any], where: str, text: str, by: str, sender: str | None = None) -> dict[str, Any]:
    node = model["contexts"].get(where) or model["shared"].get(where)
    if node is None:
        raise PlcError(f"no context or overlap called {where}")
    item: dict[str, Any] = {"text": " ".join(str(text).split())[:MAX_ITEM]}
    if not item["text"]:
        raise PlcError('write what to remember, e.g. /remember "dates are ISO 8601"')
    if by:
        item["by"] = by
    if sender:
        item["from"] = sender
    node["memory"].append(item)
    del node["memory"][:-MAX_ITEMS]
    if where in model["contexts"] and model["contexts"][where].get("budget"):
        trim(model, where, model["contexts"][where]["budget"])
    return item


# Input: model (dict[str, Any]), source (str), target (str), text (str), by (str)
# Output: dict[str, Any]
# Processing: Carry an item from one context to another: it lands in the target's memory marked with its source, and the send arrow is added when it is new.
# Changed by: Claude Code
# Date: 2026-12-16
def send(model: dict[str, Any], source: str, target: str, text: str, by: str) -> dict[str, Any]:
    if source not in model["contexts"] or target not in model["contexts"]:
        raise PlcError(f"send goes from one context to another; contexts: {', '.join(model['contexts']) or 'none'}")
    if source == target:
        raise PlcError("that is your own context: use /remember")
    item = remember(model, target, text, by, sender=source)
    if not any(s["from"] == source and s["to"] == target for s in model["sends"]):
        model["sends"].append({"from": source, "to": target, "label": ""})
    return item


# Input: model (dict[str, Any]), cid (str), budget (int | None)
# Output: list[dict[str, Any]]
# Processing: Trim a context to a token budget, oldest memory first, and keep the budget so later memory stays inside it; None lifts the budget. Returns what was cut.
# Changed by: Claude Code
# Date: 2026-12-16
def trim(model: dict[str, Any], cid: str, budget: int | None) -> list[dict[str, Any]]:
    ctx = model["contexts"].get(cid)
    if ctx is None:
        raise PlcError(f"no context called {cid}")
    ctx["budget"] = int(budget) if budget else None
    cut: list[dict[str, Any]] = []
    while ctx["budget"] and ctx["memory"] and context_tokens(model, cid) > ctx["budget"]:
        cut.append(ctx["memory"].pop(0))
    return cut


# Input: model (dict[str, Any]), cid (str), agent (str)
# Output: str | None
# Processing: Put an agent in a context, taking it out of any other (an agent works in one); returns the one it left.
# Changed by: Claude Code
# Date: 2026-12-16
def join(model: dict[str, Any], cid: str, agent: str) -> str | None:
    if cid not in model["contexts"]:
        raise PlcError(f"no context called {cid}")
    left = context_of(model, agent)
    if left == cid:
        return None
    if left:
        model["contexts"][left]["agents"].remove(agent)
    model["contexts"][cid]["agents"].append(agent)
    return left


# Input: model (dict[str, Any]), source (str), index (int), target (str)
# Output: dict[str, Any]
# Processing: Move one memory item between contexts and shared blocks (what dragging a memory box does).
# Changed by: Claude Code
# Date: 2026-12-16
def move_memory(model: dict[str, Any], source: str, index: int, target: str) -> dict[str, Any]:
    nodes = {**model["contexts"], **model["shared"]}
    if source not in nodes or target not in nodes:
        raise PlcError("move memory between contexts or overlaps that exist")
    memory = nodes[source]["memory"]
    if not 0 <= index < len(memory):
        raise PlcError(f"{source} has no memory item {index}")
    item = memory.pop(index)
    nodes[target]["memory"].append(item)
    return item


# Input: model (dict[str, Any]), key (str), keep (str)
# Output: None
# Processing: Settle an overlap that was dragged apart: its memory goes to one side, both sides, or nowhere.
# Changed by: Claude Code
# Date: 2026-12-16
def resolve_apart(model: dict[str, Any], key: str, keep: str) -> None:
    block = model["shared"].get(key)
    if block is None:
        raise PlcError(f"no overlap called {key}")
    a, b = block["between"]
    if keep not in (a, b, "both", "drop"):
        raise PlcError(f"keep one of {a}, {b}, both or drop")
    for side in ((a, b) if keep == "both" else (keep,) if keep in (a, b) else ()):
        model["contexts"][side]["memory"] += [dict(m) for m in block["memory"]]
    del model["shared"][key]


# Input: model (dict[str, Any])
# Output: dict[str, dict[str, float]]
# Processing: Where each plane sits on the whiteboard: side by side, each wrapping its contexts with room to spare.
# Changed by: Claude Code
# Date: 2026-12-16
def plane_frames(model: dict[str, Any]) -> dict[str, dict[str, float]]:
    frames, x = {}, 0.0
    for pid in model["planes"]:
        rects = [rect_of(model, cid) for cid, ctx in model["contexts"].items() if ctx["plane"] == pid]
        width = max([r[0] + r[2] for r in rects] + [360.0]) + 60
        height = max([r[1] + r[3] for r in rects] + [280.0]) + 60
        frames[pid] = {"x": x, "y": 0.0, "w": round(width, 1), "h": round(height, 1)}
        x += width + PLANE_GAP
    return frames


# Input: model (dict[str, Any]), board_agents (list[str])
# Output: dict[str, Any]
# Processing: What the config whiteboard draws: planes and their frames, contexts with squares, sizes and memory, overlaps with their rectangles and memory, sends, and agents in no context.
# Changed by: Claude Code
# Date: 2026-12-16
def graph(model: dict[str, Any], board_agents: list[str]) -> dict[str, Any]:
    placed = {a for ctx in model["contexts"].values() for a in ctx["agents"]}
    spots = overlaps(model)
    contexts = []
    for cid, ctx in model["contexts"].items():
        x, y, w, h = rect_of(model, cid)
        contexts.append({**ctx, "rect": [x, y, w, h], "tokens": context_tokens(model, cid),
                         "memory": [{**m, "tokens": tokens_in(m["text"])} for m in ctx["memory"]],
                         "budget_side": side_of(ctx["budget"]) if ctx.get("budget") else None})
    shared = []
    blocks = {key: {"between": key.split("+"), "label": "", "memory": []} for key in spots}
    blocks.update(model["shared"])  # an overlap with no block yet (squares grew, or the file was edited) still shows
    for key, block in sorted(blocks.items()):
        shared.append({**block, "key": key, "rect": list(spots[key]) if key in spots else None,
                       "tokens": memory_tokens(block["memory"]),
                       "memory": [{**m, "tokens": tokens_in(m["text"])} for m in block["memory"]]})
    return {"planes": [{**p, "frame": f} for p, f in zip(model["planes"].values(), plane_frames(model).values())],
            "contexts": contexts, "shared": shared, "sends": model["sends"],
            "unplaced": [a for a in board_agents if a not in placed], "show": model.get("show", [])}
