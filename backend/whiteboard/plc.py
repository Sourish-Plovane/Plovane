"""Plc, the context file: the project's agent memory, laid out as contexts on planes.

The file is ``.plovane/context.plc``. It holds the memory itself, so it is the one place the project's agent memory
is saved, and it says where each context sits on the config whiteboard. It starts with ``plc 1``; ``#`` starts a
comment; indentation shows what belongs to what.

    plc 1
    plane main "Main memory"                  # a plane: one memory space (a drive, a department)
      people sourish                          # who has access to it
      context backend "Server and payments" area 2,3 to 12,12
        about "Owns the API, the database and payments"
        agents pilot-1, agent-2               # the agents working in this context
        files services, bookswap
        budget 6000                           # trimmed to this many tokens (oldest memory goes first)
        memory "charge() is now capture(); callers updated" by agent-2
      context web "The web page" area 10,5 to 18,13
        agents agent-1
        memory "the page needs a /loans endpoint" from backend

    shared backend and web "The API both build against"
      memory "all dates are ISO 8601 strings" by agent-1

    send backend -> web "API changes"
    show memory, sends

A plane is a map of memory, cell by cell (each cell holds CELL_TOKENS tokens; the cells are never shown as numbers).
A context owns an area of that map, ``area X1,Y1 to X2,Y2`` in cells: that is the memory it may use, and its memory
fills the area in order. Atlas keeps the map (arrange): each area is sized to what its context really holds plus a
little room to grow, so only usable memory is mapped, and areas are packed so nothing overlaps by accident. A budget
pins an area's size; trimming shrinks it, oldest memory first. Two contexts whose squares
overlap share what sits in the overlap: a ``shared`` block, saved once, that the agents of both read. Dragging a
square onto another makes that overlap; dragging it away asks where the shared memory goes. An agent works in one
context and reads its memory and the shared memory of every overlap it is part of; nothing else.

Planes are separate memory spaces, stacked one behind another (the 3D view travels through them): most projects need
one; two memory stores, or a separate product that data moves to, may use more. A company with several memory stores, or a person who
likes things organised, uses several, each with the people who have access. Contexts on different planes never
overlap; a ``send`` carries an item from one context to another, on the same plane or another, and it lands in the
target's memory marked with where it came from.

An agent's system prompt is built shared-first (system_parts): the overlaps it reads, then its context, then its own
name, so agents in one context send an identical prefix and the provider's prompt cache stores it once.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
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
CELL = 22.0
"""Whiteboard units per memory cell."""
CELL_TOKENS = 4
"""Tokens one memory cell holds."""
MIN_CELLS = 7
"""Side of an empty context's area, in cells."""
HEADROOM = 1.3
"""Room to grow Atlas leaves in an area: it is sized to what the context holds times this."""
STRUCTURE = "structure"
"""The permanent partition Atlas keeps in every context: the project's structure, which is never cleared."""
DEFAULT_PRIORITY = 5
"""Priority of memory in no partition (1 is the most important)."""
_DURATION = re.compile(r"^(\d+)\s*(m|h|d|w)$")
_SECONDS = {"m": 60, "h": 3600, "d": 86400, "w": 604800}
GAP_CELLS = 2
"""Cells Atlas leaves between areas that do not share memory."""
MIN_SIDE = MIN_CELLS * CELL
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
# Processing: A new, empty context on a plane: an area of the smallest size whose corner is nearest the point at (whiteboard units).
# Changed by: Claude Code
# Date: 2026-12-16
def new_context(cid: str, plane: str, label: str = "", at: tuple[float, float] = (44.0, 66.0)) -> dict[str, Any]:
    x, y = round(float(at[0]) / CELL), round(float(at[1]) / CELL)
    return {"id": cid, "plane": plane, "label": label or cid, "about": "",
            "area": [x, y, x + MIN_CELLS, y + MIN_CELLS], "agents": [], "files": [], "budget": None,
            "partitions": [], "memory": []}


# Input: parts (list[tuple[str, str]])
# Output: dict[str, Any]
# Processing: A memory item from the words after "memory": its text and optional "by WHO" and "from CONTEXT".
# Changed by: Claude Code
# Date: 2026-12-16
def memory_item(parts: list[tuple[str, str]]) -> dict[str, Any]:
    item: dict[str, Any] = {"text": parts[0][1][:MAX_ITEM]}
    for i in range(1, len(parts) - 1, 2):
        key, value = parts[i][1], parts[i + 1][1]
        if key in ("by", "from", "in", "at"):
            item[key] = value
        elif key == "priority" and value.isdigit():
            item["priority"] = int(value)
    return item


# Input: parts (list[tuple[str, str]]), number (int)
# Output: dict[str, Any]
# Processing: A partition from the words after "partition": NAME "Label" and its rules: permanent, priority N, keep last N, clear after 2d.
# Changed by: Claude Code
# Date: 2026-12-16
def partition_of_line(parts: list[tuple[str, str]], number: int) -> dict[str, Any]:
    if not parts or not valid_id(parts[0][1]):
        raise PlcError(f'line {number}: write partition NAME "Label" [permanent] [priority N] [keep last N] [clear after 2d]')
    found = {"id": parts[0][1], "label": parts[0][1], "permanent": False, "priority": DEFAULT_PRIORITY,
             "keep_last": None, "clear_after": None}
    words = [t for _, t in parts[1:]]
    if len(parts) > 1 and parts[1][0] == "string":
        found["label"], words = parts[1][1], words[1:]
    i = 0
    while i < len(words):
        word = words[i]
        if word == "permanent":
            found["permanent"], i = True, i + 1
        elif word == "priority" and i + 1 < len(words) and words[i + 1].isdigit():
            found["priority"], i = int(words[i + 1]), i + 2
        elif words[i:i + 2] == ["keep", "last"] and i + 2 < len(words) and words[i + 2].isdigit():
            found["keep_last"], i = int(words[i + 2]), i + 3
        elif words[i:i + 2] == ["clear", "after"] and i + 2 < len(words) and _DURATION.match(words[i + 2]):
            found["clear_after"], i = words[i + 2], i + 3
        else:
            raise PlcError(f"line {number}: a partition takes permanent, priority N, keep last N or clear after 2d "
                           f"(not {word!r})")
    if found["permanent"] and (found["keep_last"] or found["clear_after"]):
        raise PlcError(f"line {number}: a permanent partition is never cleared, so it takes no clearing rule")
    return found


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
                raise PlcError(f"line {number}: write context NAME \"Label\" area X1,Y1 to X2,Y2")
            cid = rest[0][1]
            if not valid_id(cid) or cid in model["contexts"]:
                raise PlcError(f"line {number}: context {cid!r} is not a usable name or is named twice")
            label = rest[1][1] if len(rest) > 1 and rest[1][0] == "string" else ""
            at = (44.0, 66.0)
            area = None
            if any(t == "area" for _, t in rest):
                found = re.search(r"\barea\s+(-?\d+)\s*,\s*(-?\d+)\s+to\s+(-?\d+)\s*,\s*(-?\d+)", raw)
                if not found:
                    raise PlcError(f"line {number}: write area X1,Y1 to X2,Y2 (cells), e.g. area 2,3 to 12,12")
                area = [int(v) for v in found.groups()]
                if area[2] <= area[0] or area[3] <= area[1]:
                    raise PlcError(f"line {number}: an area runs from its top-left corner to its bottom-right one")
            elif any(t == "at" for _, t in rest):  # the first files placed squares by point
                spot = re.search(r"\bat\s+(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", raw)
                if not spot:
                    raise PlcError(f"line {number}: write area X1,Y1 to X2,Y2, e.g. area 2,3 to 12,12")
                at = (float(spot.group(1)), float(spot.group(2)))
            model["contexts"][cid] = new_context(cid, plane["id"], label, at)
            if area:
                model["contexts"][cid]["area"] = area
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
        elif head == "partition" and "partitions" in target:
            part = partition_of_line(rest, number)
            if any(x["id"] == part["id"] for x in target["partitions"]):
                raise PlcError(f"line {number}: partition {part['id']} is named twice in this context")
            target["partitions"].append(part)
        elif head == "memory" and rest and rest[0][0] == "string":
            item = memory_item(rest)
            if item.get("in") and not any(x["id"] == item["in"] for x in target.get("partitions", [])):
                raise PlcError(f"line {number}: no partition {item['in']} here (write the partition line first)")
            target["memory"].append(item)
        else:
            raise PlcError(f"line {number}: expected about, agents, files, budget, partition or memory (got {head!r})")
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
             "# Agent memory, kept by Atlas. A plane is a map of memory; each context owns an area of it (in cells,",
             "# sized to what it holds). Where two areas overlap, the memory there is shared: saved once, read by both.",
             "# Partitions split a context's memory: priority 1 sits first and is cleared last; a permanent partition",
             "# (the project structure) is never cleared; keep last N and clear after 2d clear the rest."]
    who = [(a, cid) for cid, ctx in model["contexts"].items() for a in ctx["agents"]]
    if who:
        lines += ["#", "# Who works where:"] + [f"#   {a} -> {cid}" for a, cid in who]

    # Input: item (dict[str, Any]), pad (str)
    # Output: str
    # Processing: One memory line.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def memory_line(item: dict[str, Any], pad: str) -> str:
        tail = "".join(f" {k} {item[k]}" for k in ("in", "priority", "by", "from", "at") if item.get(k))
        return f"{pad}memory {quote(item['text'])}{tail}"

    # Input: part (dict[str, Any])
    # Output: str
    # Processing: One partition line with its rules.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def partition_line(part: dict[str, Any]) -> str:
        rules = (" permanent" if part["permanent"] else "") + f" priority {part['priority']}"
        rules += f" keep last {part['keep_last']}" if part.get("keep_last") else ""
        rules += f" clear after {part['clear_after']}" if part.get("clear_after") else ""
        label = f" {quote(part['label'])}" if part["label"] != part["id"] else ""
        return f"    partition {part['id']}{label}{rules}"

    for plane in model["planes"].values():
        lines += ["", f"plane {plane['id']}" + (f" {quote(plane['label'])}" if plane["label"] != plane["id"] else "")]
        if plane["people"]:
            lines.append(f"  people {', '.join(plane['people'])}")
        for ctx in model["contexts"].values():
            if ctx["plane"] != plane["id"]:
                continue
            label = f" {quote(ctx['label'])}" if ctx["label"] != ctx["id"] else ""
            x1, y1, x2, y2 = ctx["area"]
            lines.append(f"  context {ctx['id']}{label} area {x1},{y1} to {x2},{y2}")
            if ctx["about"]:
                lines.append(f"    about {quote(ctx['about'])}")
            for key in ("agents", "files"):
                if ctx[key]:
                    lines.append(f"    {key} {', '.join(ctx[key])}")
            if ctx.get("budget"):
                lines.append(f"    budget {ctx['budget']}")
            lines += [partition_line(part) for part in ctx["partitions"]]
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
# Processing: The width of the area that holds this many tokens, in whiteboard units.
# Changed by: Claude Code
# Date: 2026-12-16
def side_of(tokens: int) -> float:
    return round(cells_for(tokens)[0] * CELL, 1)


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
    x1, y1, x2, y2 = model["contexts"][cid]["area"]
    return x1 * CELL, y1 * CELL, (x2 - x1) * CELL, (y2 - y1) * CELL


# Input: tokens (int)
# Output: tuple[int, int]
# Processing: The area, in cells (width, height), that holds this many tokens: close to square, never under MIN_CELLS a side.
# Changed by: Claude Code
# Date: 2026-12-16
def cells_for(tokens: int) -> tuple[int, int]:
    count = max(MIN_CELLS * MIN_CELLS, math.ceil(max(0, tokens) / CELL_TOKENS))
    width = math.ceil(math.sqrt(count))
    return width, math.ceil(count / width)


# Input: model (dict[str, Any]), cid (str)
# Output: int
# Processing: Tokens a context's area can hold.
# Changed by: Claude Code
# Date: 2026-12-16
def capacity(model: dict[str, Any], cid: str) -> int:
    x1, y1, x2, y2 = model["contexts"][cid]["area"]
    return (x2 - x1) * (y2 - y1) * CELL_TOKENS


# Input: model (dict[str, Any]), cid (str)
# Output: tuple[int, int]
# Processing: The size Atlas gives a context's area: its budget when it has one, else what it holds (with the shared memory it reads) plus room to grow.
# Changed by: Claude Code
# Date: 2026-12-16
def fitted(model: dict[str, Any], cid: str) -> tuple[int, int]:
    budget = model["contexts"][cid].get("budget")
    if budget:
        return cells_for(int(budget))
    shared = sum(memory_tokens(model["shared"][k]["memory"]) for k in shared_of(model, cid))
    return cells_for(math.ceil((context_tokens(model, cid) + shared) * HEADROOM))


# Input: a (list[int]), b (list[int])
# Output: bool
# Processing: Whether two areas (x1, y1, x2, y2 in cells) share any cell.
# Changed by: Claude Code
# Date: 2026-12-16
def _touch(a: list[int], b: list[int]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


# Input: model (dict[str, Any])
# Output: None
# Processing: Atlas keeps the memory map: each area takes its fitted size from its top-left corner (only usable memory is mapped), an area that would land on one it shares no memory with moves right past it, and an area still overlapping the one it shares memory with keeps an overlap big enough for that memory (one pulled apart is left for the person to settle).
# Changed by: Claude Code
# Date: 2026-12-16
def arrange(model: dict[str, Any]) -> None:
    for pid in model["planes"]:
        ids = sorted((c for c, v in model["contexts"].items() if v["plane"] == pid),
                     key=lambda c: (model["contexts"][c]["area"][1], model["contexts"][c]["area"][0]))
        placed: list[str] = []
        for cid in ids:
            area = model["contexts"][cid]["area"]
            width, height = fitted(model, cid)
            x, y = area[0], area[1]
            partners = [p for p in placed if pair(cid, p) in model["shared"]
                        and _touch([x, y, x + width, y + height], model["contexts"][p]["area"])]
            if partners:
                other = model["contexts"][partners[0]]["area"]
                need = math.ceil(memory_tokens(model["shared"][pair(cid, partners[0])]["memory"]) / CELL_TOKENS)
                rows = max(1, min(height, other[3] - max(y, other[1])))
                overlap = max(2, min(width - 1, other[2] - other[0] - 1, math.ceil(need / rows) + 1))
                x = other[2] - overlap
                y = min(max(y, other[1] - height + 2), other[3] - 2)
            for _ in range(4 * len(ids) + 4):
                box = [x, y, x + width, y + height]
                hit = next((p for p in placed if p not in partners and _touch(box, model["contexts"][p]["area"])), None)
                if hit is None:
                    break
                x = model["contexts"][hit]["area"][2] + GAP_CELLS
            model["contexts"][cid]["area"] = [x, y, x + width, y + height]
            placed.append(cid)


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


# -- Partitions -------------------------------------------------------------------------------------------------

# Input: ctx (dict[str, Any]), name (str | None)
# Output: dict[str, Any] | None
# Processing: A context's partition by name, or None (memory in no partition).
# Changed by: Claude Code
# Date: 2026-12-16
def partition(ctx: dict[str, Any], name: str | None) -> dict[str, Any] | None:
    return next((x for x in ctx.get("partitions", []) if x["id"] == name), None) if name else None


# Input: ctx (dict[str, Any]), item (dict[str, Any])
# Output: bool
# Processing: Whether an item sits in a permanent partition, so nothing may clear it.
# Changed by: Claude Code
# Date: 2026-12-16
def is_permanent(ctx: dict[str, Any], item: dict[str, Any]) -> bool:
    part = partition(ctx, item.get("in"))
    return bool(part and part["permanent"])


# Input: ctx (dict[str, Any]), item (dict[str, Any])
# Output: int
# Processing: How important an item is (1 is most): its own priority, else its partition's, else the default.
# Changed by: Claude Code
# Date: 2026-12-16
def priority_of(ctx: dict[str, Any], item: dict[str, Any]) -> int:
    part = partition(ctx, item.get("in"))
    return int(item.get("priority") or (part["priority"] if part else DEFAULT_PRIORITY))


# Input: ctx (dict[str, Any])
# Output: list[int]
# Processing: Indexes of the items that may be cleared, least important first: lowest priority, then oldest.
# Changed by: Claude Code
# Date: 2026-12-16
def clear_order(ctx: dict[str, Any]) -> list[int]:
    loose = [i for i, m in enumerate(ctx["memory"]) if not is_permanent(ctx, m)]
    return sorted(loose, key=lambda i: (-priority_of(ctx, ctx["memory"][i]), i))


# Input: ctx (dict[str, Any])
# Output: list[dict[str, Any]]
# Processing: A context's memory in reading order: most important first, permanent before the rest, and newest first within a priority.
# Changed by: Claude Code
# Date: 2026-12-16
def by_priority(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    order = sorted(range(len(ctx["memory"])),
                   key=lambda i: (not is_permanent(ctx, ctx["memory"][i]), priority_of(ctx, ctx["memory"][i]), -i))
    return [ctx["memory"][i] for i in order]


# Input: text (str)
# Output: float
# Processing: Seconds in a duration such as 2d, 6h, 30m or 1w.
# Changed by: Claude Code
# Date: 2026-12-16
def seconds_in(text: str) -> float:
    found = _DURATION.match(text)
    return int(found.group(1)) * _SECONDS[found.group(2)] if found else 0.0


# Input: stamp (str | None)
# Output: float | None
# Processing: An ISO time as a Unix time, or None when it is missing or unreadable.
# Changed by: Claude Code
# Date: 2026-12-16
def when(stamp: str | None) -> float | None:
    try:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


# Input: model (dict[str, Any]), now (float | None)
# Output: list[dict[str, Any]]
# Processing: Run every partition's clearing rules (keep last N, clear after 2d) and return what was cleared; permanent partitions are never touched.
# Changed by: Claude Code
# Date: 2026-12-16
def apply_rules(model: dict[str, Any], now: float | None = None) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    cleared: list[dict[str, Any]] = []
    for cid, ctx in model["contexts"].items():
        drop: set[int] = set()
        for part in ctx.get("partitions", []):
            if part["permanent"]:
                continue
            mine = [i for i, m in enumerate(ctx["memory"]) if m.get("in") == part["id"]]
            if part.get("clear_after"):
                limit = seconds_in(part["clear_after"])
                drop |= {i for i in mine if (when(ctx["memory"][i].get("at")) or now) < now - limit}
            if part.get("keep_last"):
                drop |= set([i for i in mine if i not in drop][:-part["keep_last"]])
        cleared += [{**ctx["memory"][i], "context": cid} for i in sorted(drop)]
        ctx["memory"] = [m for i, m in enumerate(ctx["memory"]) if i not in drop]
    return cleared


# Input: model (dict[str, Any]), summary (list[str] | None)
# Output: bool
# Processing: Give every context the permanent project-structure partition (priority 1) and, when a summary is given, replace its memory with it; returns whether anything changed.
# Changed by: Claude Code
# Date: 2026-12-16
def ensure_structure(model: dict[str, Any], summary: list[str] | None = None) -> bool:
    changed = False
    for ctx in model["contexts"].values():
        parts = ctx.setdefault("partitions", [])
        if not partition(ctx, STRUCTURE):
            parts.insert(0, {"id": STRUCTURE, "label": "Project structure", "permanent": True, "priority": 1,
                             "keep_last": None, "clear_after": None})
            changed = True
        if summary is None:
            continue
        old = [m["text"] for m in ctx["memory"] if m.get("in") == STRUCTURE]
        new = [line[:MAX_ITEM] for line in summary if line.strip()]
        if old != new:
            rest = [m for m in ctx["memory"] if m.get("in") != STRUCTURE]
            ctx["memory"] = [{"text": line, "in": STRUCTURE, "by": "atlas"} for line in new] + rest
            changed = True
    return changed


# Input: blocks (list[dict[str, Any]]), edges (list[dict[str, Any]]), limit (int)
# Output: list[str]
# Processing: The project's structure in a few plain lines, from the whiteboard's blocks and arrows: each part and what it connects to.
# Changed by: Claude Code
# Date: 2026-12-16
def structure_lines(blocks: list[dict[str, Any]], edges: list[dict[str, Any]], limit: int = 24) -> list[str]:
    title = {b.get("id"): b.get("title") or b.get("id") for b in blocks if b.get("id")}
    links: dict[str, list[str]] = {}
    for edge in edges:
        a, b = edge.get("from") or edge.get("source"), edge.get("to") or edge.get("target")
        if a in title and b in title and title[b] not in links.setdefault(a, []):
            links[a].append(title[b])
    lines = []
    for bid, name in title.items():
        line = name + (" -> " + ", ".join(links[bid][:6]) if links.get(bid) else "")
        lines.append(line)
    return lines[:limit]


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
    ensure_structure(model)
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
    ordered = by_priority(ctx)
    fixed = [m for m in ordered if is_permanent(ctx, m)]
    loose = [m for m in ordered if not is_permanent(ctx, m)][:SHOWN_MEMORY]
    if fixed:
        lines += ["Project structure (kept permanently):", *("- " + m["text"] for m in fixed)]
    memory = memory_lines(loose[::-1], len(loose))
    lines += ["Memory (most important last):", *memory] if memory else []
    others = [model["shared"][k]["between"] for k in shared_of(model, cid)]
    lines.append('Save what this context should know with /remember "..." (--in PARTITION --priority 1-9)'
                 + (" (add --with CONTEXT to save it in the overlap you share: "
                    + ", ".join(o[1] if o[0] == cid else o[0] for o in others) + ")" if others else "")
                 + "; read the latest with /recall.")
    targets = sorted({s["to"] for s in model["sends"] if s["from"] == cid})
    if targets:
        lines.append("Carry items to other contexts with /send CONTEXT \"...\": " + ", ".join(targets) + ".")
    return "\n".join(shared).strip(), "\n".join(lines)


# Input: model (dict[str, Any]), where (str), text (str), by (str), sender (str | None), part (str | None), priority (int | None)
# Output: dict[str, Any]
# Processing: Save one memory item, stamped with the time, in a context or a shared block (a pair key), optionally in a partition and with a priority; past MAX_ITEMS or the budget the least important goes first.
# Changed by: Claude Code
# Date: 2026-12-16
def remember(model: dict[str, Any], where: str, text: str, by: str, sender: str | None = None,
             part: str | None = None, priority: int | None = None) -> dict[str, Any]:
    node = model["contexts"].get(where) or model["shared"].get(where)
    if node is None:
        raise PlcError(f"no context or overlap called {where}")
    item: dict[str, Any] = {"text": " ".join(str(text).split())[:MAX_ITEM]}
    if not item["text"]:
        raise PlcError('write what to remember, e.g. /remember "dates are ISO 8601"')
    if part:
        if not partition(node, part):
            names_here = ", ".join(x["id"] for x in node.get("partitions", [])) or "none yet"
            raise PlcError(f"no partition {part} in {where} (partitions: {names_here})")
        if part == STRUCTURE:
            raise PlcError("Atlas keeps the project structure from the whiteboard; save this in another partition")
        item["in"] = part
    if priority is not None:
        if not 1 <= int(priority) <= 9:
            raise PlcError("priority goes from 1 (most important) to 9")
        item["priority"] = int(priority)
    if by:
        item["by"] = by
    if sender:
        item["from"] = sender
    item["at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    node["memory"].append(item)
    if len(node["memory"]) > MAX_ITEMS:
        order = clear_order(node) if "partitions" in node else list(range(len(node["memory"])))
        drop = set(order[:len(node["memory"]) - MAX_ITEMS])
        node["memory"] = [m for i, m in enumerate(node["memory"]) if i not in drop]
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
# Processing: Trim a context to a token budget, least important then oldest memory first (never permanent memory), and keep the budget so later memory stays inside it; None lifts the budget. Returns what was cut.
# Changed by: Claude Code
# Date: 2026-12-16
def trim(model: dict[str, Any], cid: str, budget: int | None) -> list[dict[str, Any]]:
    ctx = model["contexts"].get(cid)
    if ctx is None:
        raise PlcError(f"no context called {cid}")
    ctx["budget"] = int(budget) if budget else None
    cut: list[dict[str, Any]] = []
    while ctx["budget"] and context_tokens(model, cid) > ctx["budget"]:
        order = clear_order(ctx)
        if not order:
            break  # only permanent memory is left, and that is never cut
        cut.append(ctx["memory"].pop(order[0]))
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
    if is_permanent(nodes[source], memory[index]):
        raise PlcError("that is the project structure, which stays put; Atlas keeps it up to date")
    item = memory.pop(index)
    if not partition(nodes[target], item.get("in")):
        item.pop("in", None)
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
        model["contexts"][side]["memory"] += [{k: v for k, v in m.items() if k != "in"} for m in block["memory"]]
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
                         "capacity": capacity(model, cid), "at": [x, y],
                         "memory": [{**m, "tokens": tokens_in(m["text"])} for m in ctx["memory"]],
                         "budget_side": side_of(ctx["budget"]) if ctx.get("budget") else None})
    shared = []
    blocks = {key: {"between": key.split("+"), "label": "", "memory": []} for key in spots}
    blocks.update(model["shared"])  # an overlap with no block yet (squares grew, or the file was edited) still shows
    for key, block in sorted(blocks.items()):
        shared.append({**block, "key": key, "rect": list(spots[key]) if key in spots else None,
                       "tokens": memory_tokens(block["memory"]),
                       "memory": [{**m, "tokens": tokens_in(m["text"])} for m in block["memory"]]})
    return {"cell": CELL, "cell_tokens": CELL_TOKENS,
            "planes": [{**p, "frame": f, "z": i} for i, (p, f) in
                       enumerate(zip(model["planes"].values(), plane_frames(model).values()))],
            "contexts": contexts, "shared": shared, "sends": model["sends"],
            "unplaced": [a for a in board_agents if a not in placed], "show": model.get("show", [])}
