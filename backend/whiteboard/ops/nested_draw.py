"""Nested AI drawing wired to the whiteboard: one lazily drawn :class:`nested_sketch.Diagram` per project.

Off by default. Set ``PLOVANE_NESTED_DRAW=1`` (the ``nested_ai_drawing`` setting) and configure a model to let the
whiteboard AI group the files and name the groups, one level at a time. With the setting off, or no model
configured, every level is grouped by folder with no model call, so a drawing always appears.

Inputs come from the code with no AI: each code file's path and free one-line summary (readable.free_summary) and
the project's own imports (project.imports_of). The model gets its own short system prompt (NESTED_SYSTEM); the
trained DRAW_SYSTEM prompt is not used here.

Levels nest groups -> files -> functions: a group of at most 12 files opens to its files (named by the real file
names), and a file opens to its functions and classes with arrows where one uses another (no model call for either).
Every level shows at most 12 boxes: an inner level keeps only the sibling stubs it has room for, busiest first.

    /nested              the top level: groups, import counts between them, and /sketch lines to draw it
    /nested api          open the group "api" (its inside is asked for once, then cached)
    /nested api --apply  draw that level on this whiteboard as blocks and arrows (one undo step)
"""

from __future__ import annotations

import ast
import math
import os
import threading
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from backend.whiteboard.engine import Context
from backend.whiteboard.ops import nested_sketch
from backend.whiteboard.ops.nested_sketch import Diagram, Level
from backend.whiteboard.registry import OpError, flag, operation

SETTING = "nested_ai_drawing"
"""The setting's name; it is read from the environment variable ENV."""
ENV = "PLOVANE_NESTED_DRAW"
ON = ("1", "on", "true", "yes")
MAX_INPUT_FILES = 1500
"""Code files grouped at most; past this the shallowest paths are kept."""
MAX_LISTED_FILES = 50
"""Files listed per group in a reply (the count is always exact)."""
MAX_NAME_CHARS = 40
NESTED_SYSTEM = ("You group the files of a software project into named parts for a zoomable whiteboard diagram, "
                 "one level at a time. Follow the answer format given in the message exactly: group lines only, "
                 "no prose, no code fences.")

CACHE: dict[str, dict[str, Any]] = {}
"""Project root -> {"key": (code signature, mode), "diagram": Diagram}; one Diagram per project."""
INPUTS: dict[str, dict[str, Any]] = {}
"""Project root -> {"sig": code signature, "paths", "edges"}: one code version's static analysis, shared by both modes."""
FILES: dict[str, dict[str, dict[str, Any]]] = {}
"""Project root -> path -> {"stamp": (size, mtime), "parsed": (text, import nodes), "summary"}: an edit re-reads only that file."""
STATS: Counter = Counter()
"""How often inputs were built ("inputs"), files read ("reads") and summaries made ("summaries"); tests read it."""
CACHE_LOCK = threading.Lock()
INNER_PAD, INNER_HEAD, INNER_GAP = 20, 50, 30
"""Inside an opened group's block: side padding, room for its title, and the gap between child blocks."""


# Input: none
# Output: bool
# Processing: Whether the nested_ai_drawing setting is on (PLOVANE_NESTED_DRAW=1); off by default.
# Changed by: Claude
# Date: 2026-12-21
def enabled() -> bool:
    return os.environ.get(ENV, "").strip().lower() in ON


# Input: ws (Workspace)
# Output: Callable[[str], str] | None
# Processing: The model to group with: the injected one (tests) or the board AI's provider if it has a key; None when off or unconfigured.
# Changed by: Claude
# Date: 2026-12-21
def model_for(ws: Any) -> Callable[[str], str] | None:
    if not enabled():
        return None
    injected = getattr(ws, "_llm", None)
    if injected is not None:
        return lambda prompt: injected(prompt, NESTED_SYSTEM)
    from backend.whiteboard import board_ai, llm_agent

    try:
        name, model = board_ai.provider_and_model()
        if not llm_agent.api_key(name):
            return None
    except llm_agent.AgentError:
        return None
    return lambda prompt: llm_agent.complete(name, model, NESTED_SYSTEM, prompt, max_tokens=800)[0]


# Input: tree (ast.AST)
# Output: list[ast.AST]
# Processing: The import statements of a parsed file, walking statement bodies only (imports are statements), not every expression.
# Changed by: Claude
# Date: 2026-12-22
def import_nodes(tree: ast.AST) -> list[ast.AST]:
    found: list[ast.AST] = []
    stack: list[Any] = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.append(node)
            continue
        for name in ("body", "orelse", "finalbody", "handlers", "cases"):
            value = getattr(node, name, None)
            if isinstance(value, list):
                stack.extend(value)
    return found


# Input: path (str), text (str)
# Output: tuple[str | None, list[ast.AST] | None]
# Processing: What project.imports_of needs from a file (its read_imports cache entry): Python import nodes, JS text, (None, None) if it does not parse.
# Changed by: Claude
# Date: 2026-12-22
def parsed_imports(path: str, text: str) -> tuple[str | None, list[ast.AST] | None]:
    from backend.whiteboard import codegen

    language = codegen.language_of(path)
    if language == "python":
        try:
            return "", import_nodes(ast.parse(text))
        except (SyntaxError, ValueError):
            return None, None
    return (text, None) if language in ("javascript", "typescript") else ("", None)


# Input: ctx (Context), root (Path), entries (dict[str, dict]), path (str)
# Output: dict[str, Any] | None
# Processing: A file's cached entry, read and parsed again only when its size or mtime changed; None when missing, too big or unreadable.
# Changed by: Claude
# Date: 2026-12-22
def file_entry(ctx: Context, root: Path, entries: dict[str, dict[str, Any]], path: str) -> dict[str, Any] | None:
    from backend.whiteboard.ops.diagram import MAX_BYTES

    try:
        info = os.stat(root / path)
    except OSError:
        return None
    if info.st_size > MAX_BYTES:
        return None
    stamp = (info.st_size, info.st_mtime_ns)
    entry = entries.get(path)
    if entry is None or entry["stamp"] != stamp:
        try:
            text = ctx.fs.read(path)
        except Exception:  # noqa: BLE001  (binary or unreadable files are left out)
            return None
        STATS["reads"] += 1
        entry = entries[path] = {"stamp": stamp, "parsed": parsed_imports(path, text), "summary": None}
    return entry


# Input: root (Path), entries (dict[str, dict]), path (str)
# Output: str
# Processing: A file's free one-line summary (readable.free_summary), made the first time a prompt shows the file and kept with its entry.
# Changed by: Claude
# Date: 2026-12-22
def summary_of(root: Path, entries: dict[str, dict[str, Any]], path: str) -> str:
    from backend.whiteboard.ops.readable import free_summary

    entry = entries.get(path)
    if entry is not None and entry["summary"] is not None:
        return entry["summary"]
    try:
        text = (root / path).read_text(encoding="utf-8", errors="replace")
        summary = free_summary(path, text)
    except Exception:  # noqa: BLE001  (a file gone since the scan simply has no summary)
        summary = ""
    STATS["summaries"] += 1
    if entry is not None:
        entry["summary"] = summary
    return summary


# Input: root (Path), entries (dict[str, dict]), path (str)
# Output: list[dict[str, Any]]
# Processing: A file's top-level functions and classes ({"name", "lines", "calls": other names of this file it uses}), read the first time the file is opened and kept with its entry.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def functions_of(root: Path, entries: dict[str, dict[str, Any]], path: str) -> list[dict[str, Any]]:
    import re

    from backend.whiteboard import codegen
    from backend.whiteboard.refactor import symbols

    entry = entries.get(path)
    if entry is not None and entry.get("functions") is not None:
        return entry["functions"]
    units: list[tuple[str, int, set[str]]] = []  # name, lines, names its body uses
    try:
        text = (root / path).read_text(encoding="utf-8", errors="replace")
        if codegen.language_of(path) == "python":  # read the tree directly: symbols() slices source per unit
            for node in ast.parse(text).body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    used = {n.id for part in node.body for n in ast.walk(part) if isinstance(n, ast.Name)}
                    units.append((node.name, (node.end_lineno or node.lineno) - node.lineno + 1, used))
        else:
            for u in symbols(text, path):
                if u.kind != "method":
                    body = u.code.split("\n", 1)[1] if "\n" in u.code else ""
                    units.append((u.name, u.end_line - u.start_line + 1, set(re.findall(r"[A-Za-z_$][\w$]*", body))))
    except Exception:  # noqa: BLE001  (a file gone or not parsed since the scan simply has no functions)
        units = []
    names = [name for name, _, _ in units]
    found = [{"name": name, "lines": lines, "calls": [n for n in names if n in used and n != name]}
             for name, lines, used in units]
    STATS["functions"] += 1
    if entry is not None:
        entry["functions"] = found
    return found


# Input: ctx (Context)
# Output: tuple[list[str], list[tuple[str, str]]]
# Processing: Every code file's path and the imports between the project's own files; no AI, no summaries, unchanged files not re-read (imports_of may add files to its cache, so the walk is over a copy).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def nested_inputs(ctx: Context) -> tuple[list[str], list[tuple[str, str]]]:
    from backend.whiteboard import codegen
    from backend.whiteboard.ops.diagram import CODE
    from backend.whiteboard.ops.project import imports_of, python_modules

    paths = [p for p in ctx.fs.files_under("") if p.endswith(CODE) and not p.endswith((".min.js", ".d.ts"))]
    paths = sorted(sorted(paths, key=lambda p: (p.count("/"), p))[:MAX_INPUT_FILES])
    root = ctx.ws.root.resolve()
    entries = FILES.setdefault(str(root), {})
    parsed: dict[Any, Any] = {}
    for path in paths:
        entry = file_entry(ctx, root, entries, path)
        if entry is not None:
            parsed[path] = entry["parsed"]
    for gone in set(entries) - set(parsed):
        del entries[gone]
    modules = python_modules(ctx)
    edges: list[tuple[str, str]] = []
    for path in list(parsed):
        if codegen.language_of(path):
            try:
                found = imports_of(ctx, path, modules, parsed)
            except Exception:  # noqa: BLE001  (a file that does not parse simply has no arrows)
                found = []
            edges += [(path, other) for other in dict.fromkeys(found) if other != path]
    kept = [p for p in paths if p in parsed]
    return kept, [(a, b) for a, b in edges if b in parsed]


# Input: ctx (Context)
# Output: Diagram
# Processing: This project's Diagram (files open to their functions): inputs built once per code version, the Diagram again only when the code or the mode (AI or folders) changed.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def diagram_for(ctx: Context) -> Diagram:
    from backend.whiteboard.ops.diagram import code_signature

    llm = model_for(ctx.ws)
    root_path = ctx.ws.root.resolve()
    root = str(root_path)
    sig = code_signature(ctx.ws.root)
    key = (sig, "ai" if llm else "folders")
    with CACHE_LOCK:
        held = CACHE.get(root)
        if held is None or held["key"] != key:
            inputs = INPUTS.get(root)
            if inputs is None or inputs["sig"] != sig:
                paths, edges = nested_inputs(ctx)
                STATS["inputs"] += 1
                inputs = INPUTS[root] = {"sig": sig, "paths": paths, "edges": edges}
            if not inputs["paths"]:
                raise OpError("NOT_FOUND", "this project has no code yet to draw from")
            entries = FILES.setdefault(root, {})
            diagram = Diagram(llm, inputs["paths"], inputs["edges"],
                              summarize=lambda path: summary_of(root_path, entries, path),
                              functions=lambda path: functions_of(root_path, entries, path))
            diagram.lock = threading.Lock()  # type: ignore[attr-defined]  (one model call per level at a time)
            held = CACHE[root] = {"key": key, "diagram": diagram}
    return held["diagram"]


# Input: diagram (Diagram), where (str)
# Output: Level
# Processing: The top level ("") or the inside of a group path, as INVALID_ARGS / NOT_FOUND when it cannot be opened.
# Changed by: Claude
# Date: 2026-12-21
def level_of(diagram: Diagram, where: str) -> Level:
    with getattr(diagram, "lock", None) or threading.Lock():  # two requests for one level ask the model once
        try:
            return diagram.zoom(where) if where else diagram.top()
        except KeyError as exc:
            raise OpError("NOT_FOUND", str(exc.args[0])) from None
        except ValueError as exc:
            raise OpError("INVALID_ARGS", str(exc)) from None


# Input: name (str)
# Output: str
# Processing: A group name safe inside a quoted /sketch name: no quotes, ";" or "->", cut at a word boundary to MAX_NAME_CHARS.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def clean_name(name: str) -> str:
    words = str(name).replace('"', "").replace(";", " ").replace("->", " ").split()
    while len(words) > 1 and len(" ".join(words)) > MAX_NAME_CHARS:
        words.pop()
    text = " ".join(words)
    return (text if len(text) <= MAX_NAME_CHARS else text[:MAX_NAME_CHARS - 1] + "\u2026") or "group"


# Input: n (int)
# Output: str
# Processing: An arrow label for how many functions one uses ("uses 1", "uses 3").
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def calls_label(n: int) -> str:
    return f"uses {n}"


# Input: n (int)
# Output: str
# Processing: An arrow label for an import count ("1 import", "3 imports").
# Changed by: Claude
# Date: 2026-12-21
def imports_label(n: int) -> str:
    return f"{n} import" + ("" if n == 1 else "s")


# Input: level (Level), where (str), outside (dict[str, Group]) sibling groups by id, file_edges (list of (src, dst) paths)
# Output: dict[str, Any]
# Processing: A level as JSON for the frontend: groups with unique block names and kinds, at most MAX_GROUPS boxes (busiest stubs that fit; a stub sharing an inner id is "^id", its key), at most MAX_ARROWS directed import/call arrows (rest in hidden_edges, counted per box) and /sketch lines.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def level_reply(level: Level, where: str, outside: dict[str, Any],
                file_edges: list[tuple[str, str]]) -> dict[str, Any]:
    from backend.whiteboard.model import slug

    inside = {g.id for g in level.groups}
    load = Counter()
    for g in level.groups:
        load.update({sid: n for sid, n in g.stubs.items() if sid in outside})
    room = max(0, nested_sketch.MAX_GROUPS - len(level.groups))
    stub_ids = sorted(sorted(load, key=lambda sid: (-load[sid], sid))[:room])
    key = {sid: f"^{sid}" if sid in inside else sid for sid in stub_ids}  # a sibling may share an inner group's id
    taken: set[str] = set()
    label: dict[str, str] = {}
    for k, name in [(g.id, g.name) for g in level.groups] + [(key[s], outside[s].name) for s in stub_ids]:
        base = clean_name(name)
        name, n = base, 2
        while slug(name) in taken:  # a stub named like an inner group: number it, words and length kept in bounds
            name, n = clean_name(" ".join(base.split()[:nested_sketch.MAX_NAME_WORDS - 1] + [str(n)])), n + 1
        taken.add(slug(name))
        label[k] = name
    owner = {p: g.id for g in level.groups for p in g.files}
    for sid in stub_ids:
        owner.update({p: key[sid] for p in getattr(outside.get(sid), "files", []) if p not in owner})
    edges = level.edges if level.kind == "functions" else {
        k: v for k, v in nested_sketch.count_edges(owner, file_edges).items() if k[0] in inside or k[1] in inside}
    edges, hidden = nested_sketch.tidy_edges({k: v for k, v in edges.items() if k[0] in label and k[1] in label})
    prefix = f"{where}/" if where else ""
    groups = [{"id": g.id, "path": prefix + g.id, "name": g.name, "block": label[g.id], "more": g.more,
               "kind": g.kind, "file_count": len(g.files), "files": g.files[:MAX_LISTED_FILES],
               "prefixes": g.prefixes, "stubs": {k: v for k, v in g.stubs.items() if k in key}}
              for g in level.groups]
    stubs = [{"id": s, "name": outside[s].name, "block": label[key[s]],
              "count": sum(g.stubs.get(s, 0) for g in level.groups)} for s in stub_ids]
    for stub in stubs:
        if key[stub["id"]] != stub["id"]:
            stub["key"] = key[stub["id"]]  # the id its edges use
    for box, k in [(g, g["id"]) for g in groups] + [(s, s.get("key", s["id"])) for s in stubs]:
        if nested_sketch.hidden_of(hidden, k):
            box["hidden"] = nested_sketch.hidden_of(hidden, k)  # links not drawn, shown on hover
    lines = [f'service "{label[g.id]}"' for g in level.groups] + [f'service "{s["block"]}"' for s in stubs]
    word = calls_label if level.kind == "functions" else imports_label
    lines += [f'"{label[a]}" -> "{label[b]}" "{word(n)}"' for (a, b), n in sorted(edges.items()) if a in label and b in label]
    return {"where": where, "kind": level.kind, "source": level.source, "tries": level.tries, "errors": level.errors[:10],
            "groups": groups, "stubs": stubs,
            "edges": [{"from": a, "to": b, "count": n} for (a, b), n in sorted(edges.items())],
            "hidden_edges": [{"from": a, "to": b, "count": n} for (a, b), n in hidden.items()], "sketch": lines}


# Input: ctx (Context), where (str)
# Output: dict[str, Any]
# Processing: Draw (or reuse) one level of this project's nested diagram and describe it; mode says whether the AI or folders grouped it.
# Changed by: Claude
# Date: 2026-12-21
def nested_level(ctx: Context, where: str = "") -> dict[str, Any]:
    where = "/".join(part for part in str(where or "").strip().split("/") if part)
    diagram = diagram_for(ctx)
    level = level_of(diagram, where)
    up = where.rsplit("/", 1)[0] if "/" in where else ""
    parent_level = (level_of(diagram, up) if up else diagram.top()) if where else None
    outside = {g.id: g for g in parent_level.groups} if parent_level else {}
    reply = level_reply(level, where, outside, diagram.edges)
    reply["mode"] = "ai" if diagram.llm else "folders"
    reply["setting"] = {"name": SETTING, "env": ENV, "on": enabled()}
    return reply


# Input: ctx (Context), reply (dict[str, Any])
# Output: list[str]
# Processing: Draw a level on the board: the top level as top-level blocks, an opened group's inside as children of that group's block.
# Changed by: Claude
# Date: 2026-12-22
def apply_level(ctx: Context, reply: dict[str, Any]) -> list[str]:
    from backend.whiteboard.ops.sketch import find

    if reply["where"]:
        return apply_inside(ctx, reply)
    if not reply["sketch"]:
        return []
    drawn = ctx.execute("sketch", {"script": reply["sketch"]})
    for group in reply["groups"]:
        block = nested_block(ctx, group["path"], top=True) or find(ctx, group["block"])
        if block is not None:
            ctx.require(block)
            block.meta["nested"] = nested_meta(group, reply)
    return list(drawn.get("changes", []))


# Input: group (dict[str, Any]), reply (dict[str, Any])
# Output: dict[str, Any]
# Processing: The meta.nested mark a group's block carries, so the frontend can open it (with its kind when it is a file or a function, and the links not drawn as arrows for the hover note).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def nested_meta(group: dict[str, Any], reply: dict[str, Any]) -> dict[str, Any]:
    meta = {"path": group["path"], "more": group["more"], "files": group["file_count"], "by": reply["mode"]}
    if group.get("kind", "group") != "group":
        meta["kind"] = group["kind"]
    if group.get("hidden"):
        meta["hidden"] = dict(group["hidden"], unit="calls" if reply.get("kind") == "functions" else "imports")
    return meta


# Input: ctx (Context), path (str), top (bool)
# Output: Block | None
# Processing: The block marked as the nested group at this path (with top, only a top-level one), or None.
# Changed by: Claude
# Date: 2026-12-22
def nested_block(ctx: Context, path: str, top: bool = False) -> Any:
    for block in ctx.board.blocks.values():
        if (block.meta.get("nested") or {}).get("path") == path and not (top and block.parent):
            return block
    return None


# Input: ctx (Context), name (str), holder (Block)
# Output: str
# Processing: A child block name no other services-layer block uses (sketch finds blocks by name), qualified by the holder's name if needed.
# Changed by: Claude
# Date: 2026-12-22
def free_name(ctx: Context, name: str, holder: Any) -> str:
    from backend.whiteboard.ops.sketch import find

    for candidate in [name, clean_name(f"{name} ({holder.name})")] + [f"{name[:30]} {n}" for n in range(2, 99)]:
        if find(ctx, candidate) is None:
            return candidate
    return f"{name[:30]} {len(ctx.board.blocks)}"


# Input: ctx (Context), reply (dict[str, Any])
# Output: list[str]
# Processing: Draw an opened group's inner groups, files or functions as children of its block (drawing the levels above first if needed), with labelled import or call arrows.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def apply_inside(ctx: Context, reply: dict[str, Any]) -> list[str]:
    from backend.whiteboard.ops.arrows import new_arrow
    from backend.whiteboard.ops.sketch import arrow_type, find

    where = reply["where"]
    up = where.rsplit("/", 1)[0] if "/" in where else ""
    changes: list[str] = []
    holder = nested_block(ctx, where)
    if holder is None:  # open a group not drawn yet: draw the level it sits in first
        changes += apply_level(ctx, nested_level(ctx, up))
        holder = nested_block(ctx, where)
    if holder is None:
        raise OpError("NOT_FOUND", f"the group {where!r} is not on this whiteboard; apply the level above first")
    ctx.require(holder)
    blocks: dict[str, Any] = {}
    children = []
    for group in reply["groups"]:
        block = nested_block(ctx, group["path"])
        if block is not None and block.parent != holder.id and block.meta.get("sketch"):
            ctx.require(block)  # drawn loose by an older apply: move it inside its group
            block.parent = holder.id
            changes.append(f"moved {block.id} into {holder.id}")
        if block is None or block.parent != holder.id:
            block = ctx.new_block("service", free_name(ctx, group["block"], holder), layer=holder.layer,
                                  parent=holder.id, id_hint=group["path"].replace("/", "-"))
            block.meta.update({"sketch": True, "by": ctx.actor})
            changes.append(f"added service {block.id} in {holder.id}")
        else:
            ctx.require(block)
        block.meta["nested"] = nested_meta(group, reply)
        blocks[group["id"]] = block
        children.append(block)
    for stub in reply["stubs"]:
        block = nested_block(ctx, f"{up}/{stub['id']}" if up else stub["id"]) or find(ctx, stub["block"])
        if block is not None:
            blocks[stub.get("key", stub["id"])] = block
    for edge in reply["edges"]:
        a, b = blocks.get(edge["from"]), blocks.get(edge["to"])
        if a is None or b is None or a.id == b.id:
            continue
        label = (calls_label if reply.get("kind") == "functions" else imports_label)(edge["count"])
        ctx.require(a)
        arrow = next((x for x in ctx.board.arrows.values() if x.source == a.id and x.target == b.id), None)
        if arrow is None:
            arrow = new_arrow(ctx, a, b, arrow_type(a, b))
            arrow.meta["sketch"] = True
            changes.append(f"linked {a.id} -> {b.id}")
        arrow.style["label"] = label
    changes += lay_out_inside(holder, children)
    return changes


# Input: holder (Block), children (list[Block])
# Output: list[str]
# Processing: Place child blocks in a grid inside their holder (positions are relative to it) and grow the holder to fit; pinned blocks stay.
# Changed by: Claude
# Date: 2026-12-22
def lay_out_inside(holder: Any, children: list[Any]) -> list[str]:
    from backend.whiteboard.model import pinned

    if not children:
        return []
    columns = max(1, math.ceil(math.sqrt(len(children))))
    cell_w = max(b.w for b in children) + INNER_GAP
    cell_h = max(b.h for b in children) + INNER_GAP
    for index, block in enumerate(children):
        if not pinned(block, "x", "y"):
            block.x = INNER_PAD + (index % columns) * cell_w
            block.y = INNER_HEAD + (index // columns) * cell_h
    rows = math.ceil(len(children) / columns)
    if not pinned(holder, "w", "h"):
        holder.w = max(holder.w, INNER_PAD * 2 + columns * cell_w - INNER_GAP)
        holder.h = max(holder.h, INNER_HEAD + rows * cell_h - INNER_GAP + INNER_PAD)
    return [f"laid out {len(children)} blocks in {holder.id}"]


# Input: ctx (Context), where (str), apply (bool)
# Output: dict[str, Any]
# Processing: One level of the nested diagram (top, or a group path like "api/routes"); with apply, drawn on this whiteboard as one undo step.
# Changed by: Claude
# Date: 2026-12-21
@operation("diagram.nested", command="/nested")
def nested(ctx: Context, where: str = "", apply: Any = False) -> dict[str, Any]:
    """One level of the nested diagram: groups of files and imports between them (AI when nested_ai_drawing is on, else folders)."""
    ctx.require(None, "read")
    reply = nested_level(ctx, where)
    if flag(apply):
        reply["changes"] = apply_level(ctx, reply)
    return reply
