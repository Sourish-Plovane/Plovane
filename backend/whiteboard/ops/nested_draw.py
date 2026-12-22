"""Nested AI drawing wired to the whiteboard: one lazily drawn :class:`nested_sketch.Diagram` per project.

Off by default. Set ``PLOVANE_NESTED_DRAW=1`` (the ``nested_ai_drawing`` setting) and configure a model to let the
whiteboard AI group the files and name the groups, one level at a time. With the setting off, or no model
configured, every level is grouped by folder with no model call, so a drawing always appears.

Inputs come from the code with no AI: each code file's path and free one-line summary (readable.free_summary) and
the project's own imports (project.imports_of). The model gets its own short system prompt (NESTED_SYSTEM); the
trained DRAW_SYSTEM prompt is not used here.

    /nested              the top level: groups, import counts between them, and /sketch lines to draw it
    /nested api          open the group "api" (its inside is asked for once, then cached)
    /nested api --apply  draw that level on this whiteboard as blocks and arrows (one undo step)
"""

from __future__ import annotations

import os
import threading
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
CACHE_LOCK = threading.Lock()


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


# Input: ctx (Context)
# Output: tuple[list[dict[str, str]], list[tuple[str, str]]]
# Processing: Every code file's path and free one-line summary, and the imports between the project's own files; no AI.
# Changed by: Claude
# Date: 2026-12-21
def nested_inputs(ctx: Context) -> tuple[list[dict[str, str]], list[tuple[str, str]]]:
    from backend.whiteboard import codegen
    from backend.whiteboard.ops.diagram import CODE, MAX_BYTES
    from backend.whiteboard.ops.project import imports_of, python_modules
    from backend.whiteboard.ops.readable import free_summary

    paths = [p for p in ctx.fs.files_under("") if p.endswith(CODE) and not p.endswith((".min.js", ".d.ts"))]
    paths = sorted(sorted(paths, key=lambda p: (p.count("/"), p))[:MAX_INPUT_FILES])
    modules = python_modules(ctx)
    cache: dict[Any, Any] = {}
    files: list[dict[str, str]] = []
    edges: list[tuple[str, str]] = []
    for path in paths:
        try:
            text = ctx.fs.read(path)
        except Exception:  # noqa: BLE001  (binary or unreadable files are left out)
            continue
        if len(text) > MAX_BYTES:
            continue
        files.append({"path": path, "summary": free_summary(path, text)})
        if codegen.language_of(path):
            try:
                found = imports_of(ctx, path, modules, cache)
            except Exception:  # noqa: BLE001  (a file that does not parse simply has no arrows)
                found = []
            edges += [(path, other) for other in dict.fromkeys(found) if other != path]
    kept = {f["path"] for f in files}
    return files, [(a, b) for a, b in edges if b in kept]


# Input: ctx (Context)
# Output: Diagram
# Processing: This project's Diagram, made again only when the code or the mode (AI or folders) changed.
# Changed by: Claude
# Date: 2026-12-21
def diagram_for(ctx: Context) -> Diagram:
    from backend.whiteboard.ops.diagram import code_signature

    llm = model_for(ctx.ws)
    root = str(ctx.ws.root.resolve())
    key = (code_signature(ctx.ws.root), "ai" if llm else "folders")
    with CACHE_LOCK:
        held = CACHE.get(root)
        if held is None or held["key"] != key:
            files, edges = nested_inputs(ctx)
            if not files:
                raise OpError("NOT_FOUND", "this project has no code yet to draw from")
            diagram = Diagram(llm, files, edges)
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
# Processing: A group name safe inside a quoted /sketch name: no quotes, ";" or "->", trimmed.
# Changed by: Claude
# Date: 2026-12-21
def clean_name(name: str) -> str:
    text = " ".join(str(name).replace('"', "").replace(";", " ").replace("->", " ").split())
    return text[:MAX_NAME_CHARS].strip() or "group"


# Input: n (int)
# Output: str
# Processing: An arrow label for an import count ("1 import", "3 imports").
# Changed by: Claude
# Date: 2026-12-21
def imports_label(n: int) -> str:
    return f"{n} import" + ("" if n == 1 else "s")


# Input: level (Level), where (str), outside (dict[str, Group]) sibling groups by id, file_edges (list of (src, dst) paths)
# Output: dict[str, Any]
# Processing: A level as JSON for the frontend: groups with unique block names, directed import counts, stubs and /sketch lines.
# Changed by: Claude
# Date: 2026-12-21
def level_reply(level: Level, where: str, outside: dict[str, Any],
                file_edges: list[tuple[str, str]]) -> dict[str, Any]:
    from backend.whiteboard.model import slug

    taken: set[str] = set()
    label: dict[str, str] = {}
    stub_ids = sorted({sid for g in level.groups for sid in g.stubs})
    for gid, name in [(g.id, g.name) for g in level.groups] + [(s, outside[s].name) for s in stub_ids if s in outside]:
        name = clean_name(name)
        if slug(name) in taken:
            name = clean_name(f"{name} {gid}")
        taken.add(slug(name))
        label[gid] = name
    owner = {p: g.id for g in level.groups for p in g.files}
    for sid in stub_ids:
        owner.update({p: sid for p in getattr(outside.get(sid), "files", [])})
    inside = {g.id for g in level.groups}
    edges = {k: v for k, v in nested_sketch.count_edges(owner, file_edges).items()
             if k[0] in inside or k[1] in inside}
    prefix = f"{where}/" if where else ""
    groups = [{"id": g.id, "path": prefix + g.id, "name": g.name, "block": label[g.id], "more": g.more,
               "file_count": len(g.files), "files": g.files[:MAX_LISTED_FILES], "prefixes": g.prefixes,
               "stubs": g.stubs} for g in level.groups]
    stubs = [{"id": s, "name": outside[s].name, "block": label[s],
              "count": sum(g.stubs.get(s, 0) for g in level.groups)} for s in stub_ids if s in outside]
    lines = [f'service "{label[g.id]}"' for g in level.groups] + [f'service "{s["block"]}"' for s in stubs]
    lines += [f'"{label[a]}" -> "{label[b]}" "{imports_label(n)}"' for (a, b), n in sorted(edges.items()) if a in label and b in label]
    return {"where": where, "source": level.source, "tries": level.tries, "errors": level.errors[:10],
            "groups": groups, "stubs": stubs,
            "edges": [{"from": a, "to": b, "count": n} for (a, b), n in sorted(edges.items())], "sketch": lines}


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
# Processing: Draw a level's /sketch lines on the board and mark each group's block with its path, so the frontend can open it.
# Changed by: Claude
# Date: 2026-12-21
def apply_level(ctx: Context, reply: dict[str, Any]) -> list[str]:
    from backend.whiteboard.ops.sketch import find

    if not reply["sketch"]:
        return []
    drawn = ctx.execute("sketch", {"script": reply["sketch"]})
    for group in reply["groups"]:
        block = find(ctx, group["block"])
        if block is not None:
            ctx.require(block)
            block.meta["nested"] = {"path": group["path"], "more": group["more"], "files": group["file_count"],
                                    "by": reply["mode"]}
    return list(drawn.get("changes", []))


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
