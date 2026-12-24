"""Code: open a block's code, see what changed, explain it in plain English."""

from __future__ import annotations

import shutil
import subprocess
from typing import Any

from backend.whiteboard import codegen
from backend.whiteboard.refactor import symbols
from backend.whiteboard.engine import Context
from backend.whiteboard.registry import OpError, flag, operation


# Input: content (str)
# Output: str
# Processing: A short fingerprint of a file's text.
# Changed by: Claude
# Date: 2026-11-10
def version_of(content: str) -> str:
    """A short fingerprint of a file's text; /file save compares it to refuse overwriting newer changes."""
    import hashlib

    return hashlib.sha1(content.encode("utf-8")).hexdigest()[:16]


# Input: ctx (Context), target (str)
# Output: tuple[str, int]
# Processing: The file and first line a block or path refers to.
# Changed by: Sourish
# Date: 2026-10-22
def location(ctx: Context, target: str) -> tuple[str, int]:
    try:
        block = ctx.board.block(target)
    except OpError:
        path = target.strip("/")
        if not ctx.fs.exists(path):
            raise
        ctx.require(path, "read")
        return path, 1
    ctx.require(block, "read")
    if block.kind in ("file", "folder") and block.path:
        return block.path, 1
    if block.meta.get("file"):
        return block.meta["file"], (block.meta.get("lines") or [1])[0]
    raise OpError("INVALID_ARGS", f"{block.id} has no code behind it")


# Input: ctx (Context), target (str), launch (Any)
# Output: dict[str, Any]
# Processing: A block's code location and content, optionally opened in VS Code.
# Changed by: Sourish
# Date: 2026-10-22
@operation("code.open", command="/open", mutates=False)
def open_code(ctx: Context, target: str, launch: Any = False) -> dict[str, Any]:
    """Opens a block's code in the editor."""
    path, line = location(ctx, target)
    if ctx.fs.is_dir(path):
        return {"path": path, "files": ctx.fs.files_under(path)}
    launched = False
    if flag(launch):
        editor = shutil.which("code")
        if editor is None:
            ctx.notes.append("VS Code's `code` command is not on PATH; open the file from the returned path")
        else:
            subprocess.Popen([editor, "-g", f"{ctx.fs.path(path)}:{line}"])
            launched = True
    content = ctx.fs.read(path)
    return {"path": path, "line": line, "content": content, "version": version_of(content), "launched": launched}


# Input: ctx (Context), block (str), since (str | None)
# Output: dict[str, Any]
# Processing: Git diff of a block's file, uncommitted or since a date.
# Changed by: Sourish
# Date: 2026-10-22
@operation("code.diff", command="/diff", mutates=False)
def diff(ctx: Context, block: str, since: str | None = None) -> dict[str, Any]:
    """Shows what changed in a block."""
    path, _ = location(ctx, block)
    if ctx.run(["git", "rev-parse", "--is-inside-work-tree"]).returncode != 0:
        raise OpError("UNAVAILABLE", "the project is not a Git repository")
    base = "HEAD"
    if since:
        found = ctx.run(["git", "rev-list", "-1", f"--before={since}", "HEAD"]).stdout.strip()
        if not found:
            raise OpError("NOT_FOUND", f"no commit before {since!r}")
        base = found
    done = ctx.run(["git", "diff", base, "--", path])
    untracked = ctx.run(["git", "ls-files", "--others", "--exclude-standard", "--", path]).stdout.split()
    return {"path": path, "since": since or "last commit", "base": base, "diff": done.stdout,
            "untracked": untracked}


# Input: ctx (Context), target (str), ai (Any)
# Output: dict[str, Any]
# Processing: Explain a block or file in plain English, by LLM or from its structure; when the AI could not be asked, also why: a sentence, and reason (no_key, refused, limit, busy, offline or failed).
# Changed by: Claude Code
# Date: 2026-12-24
@operation("code.explain", command="/explain", mutates=False)
def explain(ctx: Context, target: str, ai: Any = True) -> dict[str, Any]:
    """Explains a block in plain English."""
    path, _ = location(ctx, target)
    text = ctx.fs.read(path)
    try:
        block = ctx.board.block(target)
    except OpError:
        block = None
    focus = text
    if block is not None and block.kind == "function":
        from backend.whiteboard.ops.blocks import function_unit

        focus = function_unit(ctx, block)[0].code
    unanswered: dict[str, str] = {}
    if flag(ai):
        try:
            answer = ctx.llm(f"Explain what this code does in plain English, in a short paragraph and then "
                             f"a bullet per function, for someone who does not read code.\n\n```\n{focus[:12000]}\n```",
                             system="You explain code clearly and briefly.")
            return {"target": target, "explanation": answer, "source": "llm"}
        except OpError as exc:
            if exc.code != "LLM_UNAVAILABLE":
                raise
            unanswered = {"why": exc.message, "reason": getattr(exc, "reason", "failed")}
            ctx.notes.append(f"{exc.message}. This is a summary of the code's structure instead")
    units = [u for u in symbols(focus, path) if u.kind != "class"]
    lines = [f"{path} is a {codegen.language_of(path) or 'text'} file with {len(units)} function(s)."]
    for unit in units:
        what = unit.docstring.splitlines()[0] if unit.docstring else "no description"
        lines.append(f"- {unit.name}{unit.signature or '()'}: {what}")
    if block is not None:
        outgoing = [a.target for a in ctx.board.arrows.values() if a.source == block.id]
        if outgoing:
            lines.append(f"It connects to: {', '.join(outgoing)}.")
    return {"target": target, "explanation": "\n".join(lines), "source": "structure", **unanswered}


# Input: ctx (Context), path (str | None)
# Output: Path
# Processing: A path inside the project, refusing anything outside it.
# Changed by: Claude Code
# Date: 2026-12-15
def inside_project(ctx: Context, path: str | None):
    resolved = (ctx.root / (path or ".").strip().lstrip("/")).resolve()
    if not resolved.is_relative_to(ctx.root.resolve()):
        raise OpError("INVALID_ARGS", f"{path!r} is outside the project")
    if not resolved.exists():
        raise OpError("NOT_FOUND", f"no file or folder {path!r} in the project")
    return resolved


# Input: ctx (Context), path (str | None)
# Output: dict[str, Any]
# Processing: Every function and class in a file or folder with line ranges and no bodies (long form: full signatures and docs), so agents read only what they need.
# Changed by: Claude
# Date: 2026-12-22
@operation("code.outline", command="/outline", mutates=False)
def outline(ctx: Context, path: str | None = None) -> dict[str, Any]:
    """Signatures and line ranges of a file or folder; then /symbol or /open for one part."""
    from ml.serving.outline import outline_tree

    ctx.require(None, "read")
    found = inside_project(ctx, path)
    reply = outline_tree(found, text=True, full=True)  # the sheet shows full signatures and docs
    reply["outline"] = reply.get("outline", "").replace(str(ctx.root.resolve()) + "/", "")
    if "root" in reply:
        reply["root"] = found.relative_to(ctx.root.resolve()).as_posix() or "."
    return reply


# Input: ctx (Context), path (str), name (str)
# Output: dict[str, Any]
# Processing: One function, method or class by name, instead of the whole file.
# Changed by: Claude Code
# Date: 2026-12-15
@operation("code.symbol", command="/symbol", mutates=False)
def symbol(ctx: Context, path: str, name: str) -> dict[str, Any]:
    """One definition's code by name (Class.method works); unknown names return did_you_mean."""
    from ml.serving.outline import read_symbol

    ctx.require(None, "read")
    found = inside_project(ctx, path)
    if not found.is_file():
        raise OpError("INVALID_ARGS", f"{path!r} is a folder; give a file")
    reply = read_symbol(found, name)
    if "error" in reply:
        raise OpError("NOT_FOUND", reply["error"] + (
            f"; did you mean {', '.join(reply['did_you_mean'])}?" if reply.get("did_you_mean") else ""))
    reply["file"] = found.relative_to(ctx.root.resolve()).as_posix()
    return reply
