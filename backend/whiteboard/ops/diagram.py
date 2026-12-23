"""Draw the whiteboard from the code: Plovane's AI reads what is written and sketches the diagram, with arrows.

``/diagram`` gathers the code as background context, with no AI
and no network: every code file's path, a free one-line summary, the project files it imports, the API routes it
serves, the routes it calls and the outside services it talks to. One AI call turns that into ``/sketch`` lines:
the parts of the project a person would recognise (services, databases, queues, outside APIs) and an arrow for
every call between them, labelled with the request ("POST /orders") or what it does ("reads"). The lines apply as
one undoable change on this whiteboard.

Once a whiteboard was drawn this way, the server redraws it when files are added or removed (see explorer.py),
so the diagram follows the code as an AI agent writes it. Names that still fit are kept, and parts that are no
longer in the code are removed.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from backend.whiteboard import codegen, sketch_tidy
from backend.whiteboard.engine import Context, default_provider
from backend.whiteboard.registry import OpError, operation

CODE = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rb", ".java", ".php")
MAX_FILES = 150
"""Code files described to the AI at most; past this, the shallowest paths are kept."""
MAX_BYTES = 300_000
"""Files larger than this are skipped (bundles, generated code)."""
MAX_CONTEXT = 60_000
"""Characters of background context sent to the AI at most."""
DRAWN = "diagram"
"""Key in ``board.view`` recording that this whiteboard is drawn from the code (and when)."""
SKETCH_KINDS = ("service", "server", "database", "queue", "external")

SYSTEM = """You draw the architecture diagram of a software project on its whiteboard, from its code.
You get the code as context: each file's path, a one-line summary, the project files it imports, the API routes
it serves, the routes it calls and the outside services it reaches. Reply with JSON only:
{"summary": "one plain sentence on what the project is", "sketch": ["line", "line", ...]}
Each line is one of:
  service web, api          (also: server x, database x, queue x, external x)
  web -> api "POST /orders" (an arrow from the caller to what it calls, with a short label)
  rename old "new name"
  remove name
Rules:
- Group files into the parts a person would recognise (web app, API, worker, CLI, ML model...), named in 1-3 plain
  words. Not one block per file. At most 15 parts.
- Add a database, queue or external only when the code really uses one (e.g. postgres, redis, stripe, openai).
- One arrow per caller and callee. Label it with the request when there is one ("POST /orders"), else with what it
  does in 1-3 words ("reads", "imports", "sends email").
- The whiteboard already shows the parts listed in "on_the_whiteboard". Keep their names when they still fit;
  remove the ones that are no longer in the code. Do not repeat lines for what is already drawn and unchanged.
- If "focus" is given, draw that part of the project in more detail."""


# Input: path (str), text (str)
# Output: list[str]
# Processing: Outside hosts a file calls (https://api.stripe.com/... -> api.stripe.com).
# Changed by: Claude Code
# Date: 2026-12-11
def hosts_in(path: str, text: str) -> list[str]:
    from backend.whiteboard.ops.outside_apis import host_of, js_urls, python_urls

    urls = python_urls(text) if path.endswith(".py") else js_urls(text)
    return sorted({h for h in (host_of(u) for u in urls) if h})[:8]


# Input: path (str), text (str), local (set[str])
# Output: list[str]
# Processing: Libraries a file imports from outside the project (they hint at databases, queues and APIs).
# Changed by: Claude Code
# Date: 2026-12-11
def packages_in(path: str, text: str, local: set[str]) -> list[str]:
    found: set[str] = set()
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                found.add(node.module.split(".")[0])
    else:
        found |= {m.group(1).split("/")[0] for m in re.finditer(r"""(?:from\s+|require\()\s*['"]([^'".][^'"]*)['"]""", text)}
    return sorted(found - local)[:10]


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: The background context: what each code file is, imports, serves, calls and reaches. No AI.
# Changed by: Claude Code
# Date: 2026-12-11
def code_context(ctx: Context) -> dict[str, Any]:
    from backend.whiteboard.ops.project import imports_of, python_modules
    from backend.whiteboard.ops.readable import free_summary
    from backend.whiteboard.ops.routes import config_prefixes, js_routes, python_routes

    paths = [p for p in ctx.fs.files_under("") if p.endswith(CODE) and not p.endswith((".min.js", ".d.ts"))]
    paths.sort(key=lambda p: (p.count("/"), p))
    skipped = max(0, len(paths) - MAX_FILES)
    texts: dict[str, str] = {}
    for path in sorted(paths[:MAX_FILES]):
        try:
            text = ctx.fs.read(path)
        except Exception:  # noqa: BLE001  (binary or unreadable files are left out)
            continue
        if len(text) <= MAX_BYTES:
            texts[path] = text
    config = config_prefixes(texts)
    modules = python_modules(ctx)
    local = {p.split("/", 1)[0] for p in texts} | {m.split(".")[0] for m in modules}
    files = []
    for path, text in texts.items():
        routes, calls = python_routes(path, text, config) if path.endswith(".py") else js_routes(path, text)
        entry: dict[str, Any] = {"path": path, "about": free_summary(path, text)}
        imports = [p for p in imports_of(ctx, path, modules) if p != path][:10] if codegen.language_of(path) else []
        for key, value in (("imports", imports), ("serves", [f"{m} {r}" for m, r in routes][:15]),
                           ("calls", [f"{m} {u}" for m, u in calls][:15]), ("reaches", hosts_in(path, text)),
                           ("uses", packages_in(path, text, local))):
            if value:
                entry[key] = value
        files.append(entry)
    drawn = [{"name": b.name, "kind": b.kind} for b in ctx.board.blocks.values() if b.kind in SKETCH_KINDS]
    arrows = []
    for a in ctx.board.arrows.values():
        source, target = ctx.board.blocks.get(a.source), ctx.board.blocks.get(a.target)
        if source and target and source.kind in SKETCH_KINDS and target.kind in SKETCH_KINDS:
            arrows.append(f"{source.name} -> {target.name}" + (f" \"{a.style['label']}\"" if a.style.get("label") else ""))
    context = {"project": ctx.root.name, "files": files, "on_the_whiteboard": {"parts": drawn, "arrows": arrows}}
    if skipped:
        context["files_left_out"] = skipped
    while len(json.dumps(context)) > MAX_CONTEXT and context["files"]:  # drop detail from the deepest files first
        context["files"] = context["files"][: max(1, int(len(context["files"]) * 0.8))]
        context["files_left_out"] = context.get("files_left_out", 0) + 1
        if len(context["files"]) == 1:
            break
    return context


# Input: root (Path | str)
# Output: str
# Processing: A fingerprint of the project's code (each code file's path, size and modified time), so a redraw runs only when the code really changed.
# Changed by: Claude Code
# Date: 2026-12-16
def code_signature(root: Path | str) -> str:
    from backend.whiteboard.store import SKIP_DIRS

    digest = hashlib.sha1()
    base = Path(root)
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.endswith(".egg-info"))
        for name in sorted(files):
            if not name.endswith(CODE):
                continue
            path = Path(folder) / name
            try:
                info = path.stat()
            except OSError:
                continue
            digest.update(f"{path.relative_to(base).as_posix()}|{info.st_size}|{info.st_mtime_ns}\n".encode())
    return digest.hexdigest()


# Input: text (str)
# Output: tuple[str, list[str]]
# Processing: The summary and sketch lines in an AI reply (JSON, maybe inside a code fence or prose).
# Changed by: Claude Code
# Date: 2026-12-11
def read_reply(text: str) -> tuple[str, list[str]]:
    from backend.whiteboard.ops.overlays import first_json

    data = first_json(text)
    sketch = data.get("sketch") or []
    if isinstance(sketch, str):
        sketch = [sketch]
    lines = [str(line).strip() for line in sketch if str(line).strip()]
    return str(data.get("summary") or ""), lines


# Input: ctx (Context), focus (str | None), provider (str | None)
# Output: dict[str, Any]
# Processing: Read the code, ask Plovane's AI for the diagram, clean its lines (sketch_tidy) and sketch it on this whiteboard (one retry if a line is refused). Marks the whiteboard as drawn from the code, so it is redrawn as the code changes.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("diagram.draw", command="/diagram")
def draw(ctx: Context, focus: str | None = None, provider: str | None = None) -> dict[str, Any]:
    """Reads the code and lets Plovane's AI draw the whiteboard diagram with arrows (one AI call, one undo step)."""
    ctx.require(None, "read")
    context = code_context(ctx)
    if not context["files"]:
        raise OpError("NOT_FOUND", "this project has no code yet to draw from; it is drawn once code is written")
    if focus:
        context["focus"] = str(focus).strip()
    if own_model(provider or default_provider()):
        return draw_with_own_model(ctx, len(context["files"]))
    usage: dict[str, Any] = {}
    problem = ""
    for _ in range(2):
        if problem:
            context["previous_reply_was_refused"] = problem
        reply = ctx.ws.llm_result(json.dumps(context, ensure_ascii=False), SYSTEM, provider=provider)
        for key, value in (reply.get("usage") or {}).items():
            if isinstance(value, (int, float)):
                usage[key] = usage.get(key, 0) + value
        try:
            summary, lines = read_reply(reply["text"])
        except OpError as exc:
            problem = exc.message
            continue
        lines = sketch_tidy.for_board(ctx.board, ctx.root, lines)
        if not lines:
            ctx.board.view[DRAWN] = {"at": time.time(), "files": len(context["files"]), "summary": summary,
                                     "code": code_signature(ctx.ws.root)}
            return {"summary": summary, "changes": [], "note": "the diagram already matches the code", "usage": usage}
        try:
            drawn = ctx.execute("sketch", {"script": lines})
        except OpError as exc:
            problem = f"{exc.message} (lines: {lines})"
            continue
        ctx.board.view[DRAWN] = {"at": time.time(), "files": len(context["files"]), "summary": summary,
                                     "code": code_signature(ctx.ws.root)}
        return {"summary": summary, "lines": lines, "changes": drawn.get("changes", []), "usage": usage,
                "files_read": len(context["files"])}
    raise OpError("LLM_BAD_REPLY", f"the AI's diagram could not be drawn ({problem}); try again")


# Input: provider (str)
# Output: bool
# Processing: Whether a provider name means the project's own trained whiteboard model.
# Changed by: Claude Code
# Date: 2026-12-12
def own_model(provider: str) -> bool:
    from backend.whiteboard import llm_agent

    try:
        return llm_agent.canonical(provider) == llm_agent.OWN
    except llm_agent.AgentError:
        return False


# Input: ctx (Context), files (int)
# Output: dict[str, Any]
# Processing: Draw with your own model in the format it was trained on (file tree and README in, /sketch lines out), clean its lines (sketch_tidy), and mark the board as drawn from the code.
# Changed by: Claude Code
# Date: 2026-12-14
def draw_with_own_model(ctx: Context, files: int) -> dict[str, Any]:
    from backend.whiteboard import board_ai, llm_agent

    readme_path = next((p for p in sorted(ctx.root.glob("README*")) if p.is_file()), None)
    readme = readme_path.read_text(encoding="utf-8", errors="replace") if readme_path else ""
    prompt = board_ai.draw_prompt(ctx.root.name, board_ai.project_tree(ctx.root), readme)
    try:
        text, usage = llm_agent.complete(llm_agent.OWN, llm_agent.model_for(llm_agent.OWN), board_ai.DRAW_SYSTEM, prompt)
    except llm_agent.AgentError as exc:
        raise OpError("LLM_UNAVAILABLE", str(exc)) from exc
    lines = list(dict.fromkeys(line.strip() for line in text.splitlines()
                               if board_ai.SKETCH_LINE.match(line)))[:board_ai.MAX_DRAW_LINES]
    lines = sketch_tidy.for_board(ctx.board, ctx.root, lines)
    if not lines:
        raise OpError("LLM_BAD_REPLY", "your model's reply had no drawing lines; try again")
    drawn = ctx.execute("sketch", {"script": lines})
    ctx.board.view[DRAWN] = {"at": time.time(), "files": files, "summary": "", "by": llm_agent.OWN,
                             "code": code_signature(ctx.ws.root)}
    return {"summary": "Drawn by your Plovane model.", "lines": lines, "changes": drawn.get("changes", []),
            "usage": usage, "files_read": files, "provider": llm_agent.OWN}


# Input: ctx (Context)
# Output: dict[str, Any]
# Processing: The code as background context (what each file is, imports, serves, calls and reaches), for AI agents.
# Changed by: Claude Code
# Date: 2026-12-11
@operation("code.context", command="/context", mutates=False)
def context(ctx: Context) -> dict[str, Any]:
    """The code as background context: each file's summary, imports, routes served and called, outside services."""
    ctx.require(None, "read")
    return code_context(ctx)
