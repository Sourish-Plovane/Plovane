"""Project structure: real folders and files, and the blocks that stand for them.

The rule from the command sheet: every visual action changes real project
state. Creating a folder block creates the folder; deleting it deletes the
folder, after showing what depends on it.
"""

from __future__ import annotations

import ast
import errno
import os
import re
from typing import Any

from backend.whiteboard import codegen
from backend.whiteboard.refactor import resolve_from
from backend.whiteboard.engine import Context
from backend.whiteboard.model import Block, pinned
from backend.whiteboard.ops.placement import apply_position
from backend.whiteboard.registry import OpError, flag, operation

JS_IMPORT = re.compile(r"""(?:from\s+|require\(\s*|import\s+)['"](\.{1,2}/[^'"]+)['"]""")
JS_EXTENSIONS = ("", ".js", ".ts", ".jsx", ".tsx", ".mjs", "/index.js", "/index.ts")
JVM_IMPORT = re.compile(r"^[ \t]*import\s+(?:static\s+)?([A-Za-z_][\w.]*)", re.M)
"""A Java or Kotlin import: ``import expo.modules.notifications.Foo;`` (a trailing ``.*`` or member is ignored)."""
C_IMPORT = re.compile(r'^[ \t]*#\s*(?:import|include)\s+(?:"([^"]+)"|<([^>]+)>)', re.M)
"""An Objective-C or C import: ``#import "EXFoo.h"``, or ``#import <EXNotifications/EXFoo.h>`` when the project has
that header (system headers such as Foundation.h are not in the project, so they match nothing)."""
NATIVE = {"java", "kotlin", "objc", "cpp"}
"""Languages whose imports are matched by file name (Swift imports whole modules, so it has no file arrows)."""


# Input: ctx (Context), path (str), text (str), cache (dict)
# Output: list[tuple[int, str, str]]
# Processing: A Java, Kotlin, Objective-C or C/C++ file's project imports as (line, imported name, target file): a JVM import's dotted name matched to a .java/.kt file whose path ends with it, a quoted #import to the header beside the file, else (quoted or <Framework/Header.h>) the only project file of that name.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def native_imports(ctx: Context, path: str, text: str, cache: dict[Any, Any]) -> list[tuple[int, str, str]]:
    if "#native" not in cache:
        by_name: dict[str, list[str]] = {}
        for f in ctx.fs.files_under():
            if f.endswith((".java", ".kt", ".h", ".hpp", ".hh")):
                by_name.setdefault(os.path.basename(f), []).append(f)
        cache["#native"] = by_name
    by_name = cache["#native"]
    language = codegen.language_of(path)
    found: list[tuple[int, str, str]] = []
    if language in ("java", "kotlin"):
        for match in JVM_IMPORT.finditer(text):
            parts = match.group(1).split(".")
            for size in (len(parts), len(parts) - 1):  # a.b.Class, or a.b.Class.member (static / Kotlin top level)
                if size < 2:
                    continue
                stem = "/".join(parts[:size])
                hits = [f for ext in (".java", ".kt") for f in by_name.get(parts[size - 1] + ext, [])
                        if f[: -len(ext)].endswith("/" + stem) or f[: -len(ext)] == stem]
                if hits:
                    found.append((text.count("\n", 0, match.start()) + 1, parts[size - 1], hits[0]))
                    break
    elif language in ("objc", "cpp"):
        here = os.path.dirname(path)
        for match in C_IMPORT.finditer(text):
            spec = match.group(1) or match.group(2)
            beside = os.path.normpath(os.path.join(here, spec)).replace(os.sep, "/")
            hits = [beside] if match.group(1) and ctx.fs.path(beside).is_file() else by_name.get(os.path.basename(spec), [])
            if len(hits) == 1:
                found.append((text.count("\n", 0, match.start()) + 1, os.path.basename(spec).rsplit(".", 1)[0], hits[0]))
    return [hit for hit in found if hit[2] != path]


# Input: ctx (Context), folder (str)
# Output: str | None
# Processing: The id of the folder block for a path, creating the chain if missing.
# Changed by: Sourish
# Date: 2026-10-22
def ensure_folder_block(ctx: Context, folder: str) -> str | None:
    folder = folder.strip("/")
    if not folder or folder == ".":
        return None
    existing = ctx.board.block_for_path(folder)
    if existing:
        return existing.id
    parent = ensure_folder_block(ctx, os.path.dirname(folder))
    block = ctx.new_block("folder", os.path.basename(folder), parent=parent, path=folder,
                          id_hint=folder.replace("/", "-"))
    return block.id


# Input: ctx (Context)
# Output: dict[str, str]
# Processing: Every Python module name in the project mapped to its file.
# Changed by: Claude Code
# Date: 2026-11-21
def python_modules(ctx: Context) -> dict[str, str]:
    return {codegen.module_name(f): f for f in ctx.fs.files_under() if f.endswith(".py")}


# Input: ctx (Context), path (str), cache (dict)
# Output: tuple[str | None, list[ast.AST] | None]
# Processing: A file's text and, for Python, its import statements, read and parsed once per cache; (None, None) when the file can't be read or Python doesn't parse.
# Changed by: Claude Code
# Date: 2026-12-24
def read_imports(ctx: Context, path: str, cache: dict[Any, Any]) -> tuple[str | None, list[ast.AST] | None]:
    if path not in cache:
        try:
            text: str | None = ctx.fs.read(path)
        except OpError:
            text = None
        nodes = None
        if text is not None and codegen.language_of(path) == "python":
            try:
                nodes = [n for n in ast.walk(ast.parse(text.removeprefix("\ufeff"))) if isinstance(n, (ast.Import, ast.ImportFrom))]
            except SyntaxError:
                text = None
        cache[path] = (text, nodes)
    return cache[path]


# Input: ctx (Context), path (str), modules (dict[str, str] | None)
# Output: list[str]
# Processing: Project files a source file imports (Python, including absolute imports from a sub-folder's package, and JavaScript/TypeScript, including "@/" path aliases, and Java, Kotlin, Objective-C and C/C++ by file name). Pass ``modules`` (from python_modules) when checking many files, so the project is listed only once, and a ``cache`` dict shared with import_detail so each file is read and parsed once.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def imports_of(ctx: Context, path: str, modules: dict[str, str] | None = None,
               cache: dict[Any, Any] | None = None) -> list[str]:
    language = codegen.language_of(path)
    text, nodes = read_imports(ctx, path, {} if cache is None else cache)
    if text is None:
        return []
    found: list[str] = []
    if language == "python":
        modules = python_modules(ctx) if modules is None else modules
        for node in nodes or []:
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                # Relative imports (from .util import x) resolve against this file's package.
                module = resolve_from(path, node)
                names = [module] + [f"{module}.{a.name}" for a in node.names] if module else []
            for name in names:
                hit = python_target(name, path, modules)
                if hit and hit != path:
                    found.append(hit)
    elif language in ("javascript", "typescript"):
        base = os.path.dirname(path)
        wanted = [os.path.join(base, m.group(1)) for m in JS_IMPORT.finditer(text)]
        for match in JS_ALIAS.finditer(text):  # import x from "@/components/ui/button"
            root = alias_root(ctx, path, match.group(1))
            if root is not None:
                wanted.append(os.path.join(root, match.group(2)))
        for raw in wanted:
            target = os.path.normpath(raw).replace(os.sep, "/")
            for ext in JS_EXTENSIONS:
                if ctx.fs.path(target + ext).is_file():
                    found.append(target + ext)
                    break
    elif language in NATIVE:
        found += [target for _, _, target in native_imports(ctx, path, text, {} if cache is None else cache)]
    return sorted(set(found))


JS_IMPORT_NAMES = re.compile(r"""import\s+(?P<i>[^;'"]*?)\s+from\s+['"](?P<is>[^'"]+)['"]"""
                             r"""|(?:const|let|var)\s+(?P<r>[^=;]+?)\s*=\s*(?:await\s+)?require\(\s*['"](?P<rs>[^'"]+)['"]\s*\)"""
                             r"""|(?:require\(|import\s*)\s*['"](?P<bare>[^'"]+)['"]""", re.S)
"""Named JavaScript imports: ``import X, { a, b as c } from "./m"``, ``const { a } = require("./m")``, ``require("./m")``."""
MAX_USES = 6


# Input: names (str)
# Output: list[str]
# Processing: The local names a JavaScript import or require binds: "X, { a, b as c }" gives X, a, b; "* as m" gives m.
# Changed by: Claude Code
# Date: 2026-11-27
def js_bound_names(names: str) -> list[str]:
    out = []
    for part in re.split(r"[,{}\n]", names):
        part = re.sub(r"^\s*type\s+", "", part.strip())
        part = re.sub(r"^\*\s+as\s+", "", part)
        word = re.match(r"(\w+)", part.split(":")[0].split(" as ")[0].strip())
        if word and word.group(1) not in ("default", "type"):
            out.append(word.group(1))
    return out


# Input: ctx (Context), source (str), target (str)
# Output: dict[str, Any] | None
# Processing: What one file takes from another it imports: the names it uses and the line of the import; None when no import of target is found. Pass ``modules`` and a ``cache`` dict when checking many arrows, so the project is listed once and each file is read and parsed once (re-importing a 240-file project went from about 35 s to about 4 s, and it holds the board lock meanwhile). Java, Kotlin and Objective-C imports name the imported class or header.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def import_detail(ctx: Context, source: str, target: str, modules: dict[str, str] | None = None,
                  cache: dict[Any, Any] | None = None) -> dict[str, Any] | None:
    cache = {} if cache is None else cache
    text, nodes = read_imports(ctx, source, cache)
    if text is None:
        return None
    language = codegen.language_of(source)
    hits: list[tuple[int, list[str]]] = []
    if language == "python":
        modules = python_modules(ctx) if modules is None else modules
        for node in nodes or []:
            if isinstance(node, ast.Import):
                names = [a.asname or a.name for a in node.names if python_target(a.name, source, modules) == target]
                if names:
                    hits.append((node.lineno, names))
            elif isinstance(node, ast.ImportFrom):
                module = resolve_from(source, node)
                if not module:
                    continue
                if python_target(module, source, modules) == target:
                    hits.append((node.lineno, [a.asname or a.name for a in node.names]))
                else:
                    names = [a.name for a in node.names if python_target(f"{module}.{a.name}", source, modules) == target]
                    if names:
                        hits.append((node.lineno, names))
    elif language in ("javascript", "typescript"):
        for match in JS_IMPORT_NAMES.finditer(text):
            spec = match.group("is") or match.group("rs") or match.group("bare") or ""
            if spec.startswith("."):
                raw = os.path.join(os.path.dirname(source), spec)
            elif spec[:2] in ("@/", "~/", "#/"):
                root = alias_root(ctx, source, spec[0])
                if root is None:
                    continue
                raw = os.path.join(root, spec[2:])
            else:
                continue
            base = os.path.normpath(raw).replace(os.sep, "/")
            if not any(base + ext == target for ext in JS_EXTENSIONS):
                continue
            names = js_bound_names(match.group("i") or match.group("r") or "")
            hits.append((text.count("\n", 0, match.start()) + 1, names))
    elif language in NATIVE:
        hits += [(line, [name]) for line, name, hit in native_imports(ctx, source, text, cache) if hit == target]
    if not hits:
        return None
    uses: list[str] = []
    for _, names in hits:
        for name in names:
            # A whole-module import (const user = require("./user")) is used through its members: name those.
            if re.fullmatch(r"\w+", name):  # one scan of the file finds every "name.member"
                if (source, ".") not in cache:
                    index: dict[str, list[str]] = {}
                    for owner, member in MEMBER_USE.findall(text):
                        index.setdefault(owner, []).append(member)
                    cache[(source, ".")] = index
                members = cache[(source, ".")].get(name, [])
            else:
                members = re.findall(rf"(?<![\w.]){re.escape(name)}\.(\w+)", text)
            uses.extend(members if len(names) == 1 and members else [name])
    return {"line": hits[0][0], "uses": list(dict.fromkeys(uses))}


MEMBER_USE = re.compile(r"(?<![\w.])(\w+)\.(\w+)")
"""A "name.member" use, not preceded by a word character or a dot (so ``a.b.c`` gives a.b only)."""


# Input: detail (dict[str, Any])
# Output: str
# Processing: One plain line for an import arrow: "uses a, b and 3 more", or "loads it" when nothing is named.
# Changed by: Claude Code
# Date: 2026-11-27
def uses_text(detail: dict[str, Any]) -> str:
    uses = detail.get("uses") or []
    if not uses:
        return "loads it"
    more = len(uses) - MAX_USES
    return "uses " + ", ".join(uses[:MAX_USES]) + (f" and {more} more" if more > 0 else "")


JS_ALIAS = re.compile(r"""(?:from\s+|require\(\s*|import\s+|import\(\s*)['"]([@~#])/([^'"]+)['"]""")
"""Path aliases: "@/x", "~/x" or "#/x" mean a source folder set in tsconfig.json (usually src/)."""


# Input: name (str), path (str), modules (dict[str, str])
# Output: str | None
# Processing: The project file a Python import names: the module as written, else under one of the importing file's folders (``from app.models`` inside backend/ means backend/app/models.py), nearest folder first.
# Changed by: Claude Code
# Date: 2026-11-27
def python_target(name: str, path: str, modules: dict[str, str]) -> str | None:
    if name in modules:
        return modules[name]
    folder = os.path.dirname(path)
    while folder:
        hit = modules.get(f"{codegen.module_name(folder)}.{name}")
        if hit:
            return hit
        folder = os.path.dirname(folder)
    return None


# Input: ctx (Context), path (str), sign (str)
# Output: str | None
# Processing: The folder an import alias like "@/" stands for: from the nearest tsconfig.json or jsconfig.json "paths" above the file, else the nearest src/ folder above it.
# Changed by: Claude Code
# Date: 2026-11-27
def alias_root(ctx: Context, path: str, sign: str) -> str | None:
    import json

    folder = os.path.dirname(path)
    while True:
        for name in ("tsconfig.json", "jsconfig.json", "tsconfig.app.json"):
            config = os.path.join(folder, name) if folder else name
            if ctx.fs.path(config).is_file():
                try:
                    raw = re.sub(r"(?m)^\s*//.*$|/\*.*?\*/", "", ctx.fs.read(config), flags=re.S)
                    paths = (json.loads(re.sub(r",(\s*[}\]])", r"\1", raw)).get("compilerOptions") or {}).get("paths") or {}
                except (ValueError, OpError, AttributeError):
                    paths = {}
                targets = paths.get(f"{sign}/*")
                if targets:
                    return os.path.normpath(os.path.join(folder, str(targets[0]).rstrip("*").rstrip("/") or ".")).replace(os.sep, "/")
        if os.path.basename(folder) == "src":
            return folder
        if ctx.fs.path(os.path.join(folder, "src") if folder else "src").is_dir() and sign == "@":
            return os.path.join(folder, "src") if folder else "src"
        if not folder:
            return None
        folder = os.path.dirname(folder)


# Input: ctx (Context), path (str)
# Output: list[str]
# Processing: Project files that import any file under a path (the project is listed once).
# Changed by: Claude Code
# Date: 2026-11-21
def importers_of(ctx: Context, path: str) -> list[str]:
    prefix = path.strip("/")
    inside = lambda f: f == prefix or f.startswith(prefix + "/")  # noqa: E731
    modules = python_modules(ctx)
    return sorted(
        f for f in ctx.fs.files_under()
        if not inside(f) and codegen.language_of(f) and any(inside(t) for t in imports_of(ctx, f, modules))
    )


# Input: ctx (Context), path (str)
# Output: list[Block]
# Processing: Blocks that stand for a path or anything under it, with their children.
# Changed by: Sourish
# Date: 2026-10-22
def blocks_under(ctx: Context, path: str) -> list[Block]:
    prefix = path.strip("/")
    roots = [b for b in ctx.board.blocks.values() if b.path and
             (b.path.strip("/") == prefix or b.path.strip("/").startswith(prefix + "/") or
              (b.meta.get("file") or "").startswith(prefix + "/"))]
    seen = {b.id: b for b in roots}
    for root in roots:
        for child in ctx.board.descendants(root.id):
            seen[child.id] = child
    return list(seen.values())


# Input: ctx (Context), ids (set[str])
# Output: dict[str, list[str]]
# Processing: Remove blocks with their arrows and endpoints.
# Changed by: Sourish
# Date: 2026-10-22
def drop_blocks(ctx: Context, ids: set[str]) -> dict[str, list[str]]:
    arrows = [a.id for a in ctx.board.arrows.values() if a.source in ids or a.target in ids]
    endpoints = [e.id for e in ctx.board.endpoints.values() if e.service in ids]
    arrows += [a.id for a in ctx.board.arrows.values() if a.endpoint in endpoints and a.id not in arrows]
    for arrow_id in arrows:
        del ctx.board.arrows[arrow_id]
    for endpoint_id in endpoints:
        del ctx.board.endpoints[endpoint_id]
    for block_id in ids:
        ctx.board.blocks.pop(block_id, None)
    for agent in ctx.board.agents.values():
        if agent.block in ids:
            agent.block = ""
    return {"blocks": sorted(ids), "arrows": sorted(arrows), "endpoints": sorted(endpoints)}


# Input: ctx (Context), path (str), inside (str | None)
# Output: tuple[str, str | None]
# Processing: Where a new file or folder really goes when it is added inside a block: in that block's folder (or the folder around it), unless the path already starts there. The path is cleaned of "./", "//" and spaces around its parts, backslashes count as slashes, and one with ".." is refused, as it could leave that folder. Also gives the block to draw it in, or None for the block of its own folder.
# Changed by: Claude Code
# Date: 2026-12-24
def path_inside(ctx: Context, path: str, inside: str | None) -> tuple[str, str | None]:
    parts = [part for part in (part.strip() for part in str(path).replace("\\", "/").split("/")) if part not in ("", ".")]
    if ".." in parts:
        raise OpError("INVALID_PATH", f"{path!r} goes up with “..”; write the path from the folder it is in")
    if not parts:
        raise OpError("INVALID_ARGS", "give the name of the file or folder to create")
    path = "/".join(parts)
    if not inside:
        return path, None
    container = ctx.board.block(inside)
    if container.kind == "file" or container.meta.get("file"):
        raise OpError("INVALID_ARGS", f"{container.name} is part of a file, and a file cannot hold another file or folder; "
                                      "add it inside a folder")
    around: Block | None = container
    while around is not None and not (around.path and ctx.fs.is_dir(around.path)):
        around = ctx.board.blocks.get(around.parent or "")
    if around is None:
        return path, container.id
    folder = around.path.strip("/")
    if not path.startswith(folder + "/"):
        path = f"{folder}/{path}"
    return path, container.id if os.path.dirname(path) == folder else None


# Input: ctx (Context), path (str)
# Output: None
# Processing: Refuse a new path the disk cannot hold, with the reason: a name that is too long, or a place inside a file.
# Changed by: Claude Code
# Date: 2026-12-24
def check_new_path(ctx: Context, path: str) -> None:
    parts = path.split("/")
    for n in range(1, len(parts) + 1):
        part = "/".join(parts[:n])
        try:
            os.lstat(ctx.fs.path(part))
        except OSError as exc:
            if exc.errno == errno.ENAMETOOLONG:
                raise OpError("INVALID_ARGS", f"the name “{parts[n - 1][:40]}…” is too long for this disk; use a shorter one") from None
            return  # nothing is there yet, so nothing is in the way
        if n < len(parts) and not ctx.fs.is_dir(part):
            raise OpError("CONFLICT", f"{part} is a file, so nothing can be put inside it")


# Input: ctx (Context), path (str), at, anchor, right_of, left_of, below, above, inside, gap (Any)
# Output: dict[str, Any]
# Processing: Create a real folder and its block, in the folder of the block it is added inside.
# Changed by: Claude Code
# Date: 2026-12-24
@operation("folder.create", command="/folder create")
def create_folder(ctx: Context, path: str, at: Any = None, anchor: str | None = None, right_of: str | None = None,
                  left_of: str | None = None, below: str | None = None, above: str | None = None,
                  inside: str | None = None, gap: Any = None) -> dict[str, Any]:
    """Creates a real folder in the project and its block on the whiteboard."""
    folder, inside = path_inside(ctx, path, inside)
    ctx.require(folder)
    check_new_path(ctx, folder)
    if ctx.fs.exists(folder) and not ctx.fs.is_dir(folder):
        raise OpError("CONFLICT", f"{folder} exists and is a file")
    existing = ctx.board.block_for_path(folder)
    if existing and ctx.fs.exists(folder):
        raise OpError("CONFLICT", f"{folder} already has a block ({existing.id})")
    ctx.fs.mkdir(folder)
    if existing:
        existing.status = "built"  # its folder was gone and is back
    block_id = ensure_folder_block(ctx, folder)
    block = ctx.board.blocks[block_id]
    apply_position(ctx, block, at=at, anchor=anchor, right_of=right_of, left_of=left_of, below=below,
                   above=above, inside=inside, gap=gap)
    return {"block": block.id, "path": folder, "layer": block.layer}


# Input: ctx (Context), path (str), template (str | None), at, anchor, right_of, left_of, below, above, inside, gap (Any)
# Output: dict[str, Any]
# Processing: Create a real file, optionally from a template, and its block, in the folder of the block it is added inside.
# Changed by: Claude Code
# Date: 2026-12-24
@operation("file.create", command="/file create")
def create_file(ctx: Context, path: str, template: str | None = None, at: Any = None, anchor: str | None = None,
                right_of: str | None = None, left_of: str | None = None, below: str | None = None,
                above: str | None = None, inside: str | None = None, gap: Any = None) -> dict[str, Any]:
    """Creates a real file, optionally from a starter template."""
    file, inside = path_inside(ctx, path, inside)
    ctx.require(file)
    check_new_path(ctx, file)
    if ctx.fs.exists(file):
        raise OpError("CONFLICT", f"{file} already exists")
    ctx.fs.write(file, codegen.file_content(file, template))
    parent = ensure_folder_block(ctx, os.path.dirname(file))
    block = ctx.board.block_for_path(file)
    if block is None:
        block = ctx.new_block("file", os.path.basename(file), parent=parent, path=file,
                              meta={"language": codegen.language_of(file)})
    else:
        block.status = "built"  # its file was gone and is back: one file has one card
    apply_position(ctx, block, at=at, anchor=anchor, right_of=right_of, left_of=left_of, below=below,
                   above=above, inside=inside, gap=gap)
    return {"block": block.id, "path": file, "template": template, "layer": block.layer}


# Input: ctx (Context), path (str), content (str), base (str | None)
# Output: dict[str, Any]
# Processing: Write new text to an existing file, refusing if it changed since it was opened, and refresh its blocks.
# Changed by: Claude Code
# Date: 2026-11-14
@operation("file.save", command="/file save")
def save_file(ctx: Context, path: str, content: str, base: str | None = None) -> dict[str, Any]:
    """Saves edited text to a file; refuses if it changed on disk since it was opened (base: its text or version)."""
    from backend.whiteboard.ops.blocks import symbol_blocks  # blocks imports this module
    from backend.whiteboard.ops.code import version_of

    file = path.strip("/")
    ctx.require(file)
    if not ctx.fs.exists(file) or ctx.fs.is_dir(file):
        raise OpError("NOT_FOUND", f"no file {file}; create it with /file create")
    if not isinstance(content, str):
        raise OpError("INVALID_ARGS", "content must be the file's full text")
    current = ctx.fs.read(file)
    # base is the text the editor opened (whiteboard) or its version_of fingerprint (code view).
    if base is not None and base != current and base != version_of(current):
        raise OpError("CONFLICT", f"{file} changed on disk after it was opened; reload it before saving")
    lines = content.count("\n") + (bool(content) and not content.endswith("\n"))
    if content == current:
        return {"path": file, "changed": False, "saved": False, "version": version_of(current), "lines": lines,
                "blocks_refreshed": False}
    ctx.fs.write(file, content)
    refreshed = False
    owner = ctx.board.block_for_path(file)
    if owner is not None and codegen.language_of(file):
        if any(b.kind in ("function", "class") and b.meta.get("file") == file for b in ctx.board.blocks.values()):
            try:
                symbol_blocks(ctx, owner)
            except SyntaxError:
                ctx.notes.append(f"{file} does not parse now; function blocks keep their old line numbers")
        if any(b.meta.get("source") == "ai" and b.meta.get("file") == file for b in ctx.board.blocks.values()):
            ctx.notes.append(f"the AI blocks of {file} may point at old lines; run /blocks generate {file} to redo them")
    steps = [b for b in ctx.board.blocks.values() if b.kind == "step" and b.meta.get("file") == file]
    if steps and not any(b.meta.get("changed") for b in steps):
        try:
            ctx.execute("file.blocks", {"file": file, "detail": steps[0].meta.get("detail", 2)})
            refreshed = True
        except OpError as exc:
            ctx.notes.append(f"saved, but the plain-English blocks could not be rebuilt: {exc.message}")
    return {"path": file, "changed": True, "saved": True, "version": version_of(content), "lines": lines,
            "blocks_refreshed": refreshed}


# Input: ctx (Context), under (str)
# Output: dict[str, Any]
# Processing: Every file in the project, or under one folder, for opening.
# Changed by: Claude
# Date: 2026-11-10
@operation("file.list", command="/files", mutates=False)
def list_files(ctx: Context, under: str = "") -> dict[str, Any]:
    """Lists the project's files (skipping .git, node_modules and virtual environments)."""
    base = under.strip("/")
    ctx.require(base or None, "read")
    if base and not ctx.fs.is_dir(base):
        raise OpError("NOT_FOUND", f"no folder {base}")
    files = ctx.fs.files_under(base)
    return {"under": base, "count": len(files), "truncated": len(files) > MAX_LISTED,
            "files": [{"path": f, "language": codegen.language_of(f), "on_board": ctx.board.block_for_path(f) is not None}
                      for f in files[:MAX_LISTED]]}


MAX_LISTED = 5000
"""Most files /files returns; a bigger project is listed folder by folder."""


# Input: ctx (Context), path (str)
# Output: dict[str, Any]
# Processing: Delete a folder after listing what depends on it.
# Changed by: Sourish
# Date: 2026-10-22
@operation("folder.delete", command="/folder delete",
           confirm=True)
def delete_folder(ctx: Context, path: str) -> dict[str, Any]:
    """Deletes a folder after showing what depends on it."""
    folder = path.strip("/")
    ctx.require(folder)
    if not ctx.fs.is_dir(folder):
        raise OpError("NOT_FOUND", f"no folder {folder}")
    importers = importers_of(ctx, folder)
    blocks = blocks_under(ctx, folder)
    ids = {b.id for b in blocks}
    incoming = [a.id for a in ctx.board.arrows.values() if a.target in ids and a.source not in ids]
    files = ctx.fs.files_under(folder)
    ctx.fs.remove(folder)
    removed = drop_blocks(ctx, ids)
    if importers:
        ctx.notes.append(f"these files import from {folder} and will break: {importers}")
    return {"deleted": folder, "files": files, "importers": importers, "incoming_arrows": incoming,
            "removed": removed}


PACK_GAP, PACK_PAD, PACK_HEAD = 24, 20, 48
"""Space between packed blocks, around them inside a folder, and above them for the folder's title."""


# Input: children (list[Block]), origin (tuple[float, float]), ratio (float)
# Output: tuple[float, float]
# Processing: Lay blocks out left to right in rows of a roughly fixed width; return the size used.
# Changed by: Claude
# Date: 2026-11-10
def pack_rows(children: list[Block], origin: tuple[float, float], ratio: float) -> tuple[float, float]:
    area = sum((b.w + PACK_GAP) * (b.h + PACK_GAP) for b in children)
    limit = max(max(b.w for b in children), (area * ratio) ** 0.5)
    x, y, row_h, used_w = 0.0, 0.0, 0.0, 0.0
    for block in children:
        if x and x + block.w > limit:
            x, y, row_h = 0.0, y + row_h + PACK_GAP, 0.0
        if not pinned(block, "x", "y"):
            block.x, block.y = origin[0] + x, origin[1] + y
        x += block.w + PACK_GAP
        row_h = max(row_h, block.h)
        used_w = max(used_w, x - PACK_GAP)
    return used_w, y + row_h


# Input: ctx (Context), added (list[str])
# Output: None
# Processing: Pack each imported folder tree bottom-up so nothing overlaps, then lay out the top-level folders.
# Changed by: Claude
# Date: 2026-11-10
def pack_tree(ctx: Context, added: list[str]) -> None:
    """Folders first, then files, by name. Each folder is sized to hold its packed children
    below its title, so zooming into it shows them inside it."""
    blocks = ctx.board.blocks
    order = lambda b: (b.kind != "folder", b.name.lower())  # noqa: E731

    # Input: block (Block)
    # Output: None
    # Processing: Pack one folder's children (after packing theirs) and size the folder to fit.
    # Changed by: Claude
    # Date: 2026-11-10
    def pack(block: Block) -> None:
        children = sorted((b for b in blocks.values() if b.parent == block.id and b.kind in ("folder", "file")),
                          key=order)
        if not children:
            return
        for child in children:
            pack(child)
        w, h = pack_rows(children, (PACK_PAD, PACK_HEAD), ratio=1.8)
        if not pinned(block, "w", "h"):
            block.w, block.h = max(block.w, w + 2 * PACK_PAD), max(block.h, h + PACK_HEAD + PACK_PAD)

    roots = []
    for block_id in added:
        block = blocks.get(block_id)
        while block is not None and block.parent in blocks:
            block = blocks[block.parent]
        if block is not None and block not in roots:
            roots.append(block)
    for root in roots:
        pack(root)
    top = sorted((b for b in blocks.values() if b.parent is None and b.kind in ("folder", "file")), key=order)
    if top:
        pack_rows(top, (40, 40), ratio=2.4)


# Input: ctx (Context), path (str), arrows (Any)
# Output: dict[str, Any]
# Processing: Create blocks for the project's existing folders, files and imports. A first import also adds free one-line summaries and the app's API routes (/summary, /endpoint scan).
# Changed by: Claude Code
# Date: 2026-12-24
@operation("project.import", command="/project import")
def import_project(ctx: Context, path: str = "", arrows: Any = True) -> dict[str, Any]:
    """Maps existing folders, files and imports onto blocks; Git stays the source of truth."""
    from backend.whiteboard.ops.arrows import new_arrow  # arrows imports this module

    base = path.strip("/")
    ctx.require(base or None, "read")
    added_blocks, added_arrows = [], []
    files = [f for f in ctx.fs.files_under(base) if codegen.language_of(f)]
    for file in files:
        if ctx.board.block_for_path(file):
            continue
        parent = ensure_folder_block(ctx, os.path.dirname(file))
        block = ctx.new_block("file", os.path.basename(file), parent=parent, path=file,
                              meta={"language": codegen.language_of(file)})
        added_blocks.append(block.id)
    missing, back = [], []
    for block in ctx.board.blocks.values():
        if block.kind in ("file", "folder") and block.path and not ctx.fs.exists(block.path):
            block.status = "missing"
            missing.append(block.id)
        elif block.kind in ("file", "folder") and block.path and block.status == "missing":
            block.status = "built"  # the file is back on disk (rewritten, restored from git): drop the badge
            back.append(block.id)
    if flag(arrows):
        modules, parsed = python_modules(ctx), {}
        for file in files:
            source = ctx.board.block_for_path(file)
            for target_path in imports_of(ctx, file, modules, parsed):
                target = ctx.board.block_for_path(target_path)
                if not source or not target or source.id == target.id:
                    continue
                arrow = next((a for a in ctx.board.arrows.values()
                              if a.source == source.id and a.target == target.id and a.type == "import"), None)
                if arrow is None:
                    arrow = new_arrow(ctx, source, target, "import")
                    added_arrows.append(arrow.id)
                detail = import_detail(ctx, file, target_path, modules, parsed)
                if detail:  # zoomed in, the arrow says what is used, not just that a file is imported
                    arrow.meta |= {"uses": detail["uses"], "line": detail["line"], "detail": [uses_text(detail)]}
    extras: dict[str, Any] = {}
    if added_blocks:
        pack_tree(ctx, added_blocks)
        # A new project also gets its free one-line summaries and its API routes, in the same undo step.
        for op, args, key in (("code.summary", {"target": base}, "summaries"), ("endpoint.scan", {"under": base}, "routes")):
            try:
                extras[key] = ctx.execute(op, args)
            except OpError as exc:  # e.g. an agent without whole-board access: the import still stands
                ctx.notes.append(f"{op} skipped: {exc.message}")
    return {"files_found": len(files), "blocks_added": added_blocks, "import_arrows_added": added_arrows,
            "missing_on_disk": missing, "back_on_disk": back, "summarised": sum(1 for v in ((extras.get("summaries") or {}).get("files") or {}).values() if v),
            "routes_found": (extras.get("routes") or {}).get("routes", 0)}


# Input: ctx (Context), paths (Any)
# Output: dict[str, Any]
# Processing: Bring the board up to date with the code after files changed outside the whiteboard: new files get blocks, deleted ones are marked missing, import arrows follow the imports, and summaries, routes and outside APIs are re-read; one undo step, no AI.
# Changed by: Claude Code
# Date: 2026-11-25
@operation("project.refresh", command="/project refresh")
def refresh_project(ctx: Context, paths: Any = None) -> dict[str, Any]:
    """Updates the board from the code after files changed outside the whiteboard (new, edited or deleted files)."""
    ctx.require(None, "read")
    wanted = [str(p).strip("/") for p in (paths if isinstance(paths, list) else str(paths or "").split(",")) if str(p).strip("/")]
    imported = ctx.execute("project.import", {"arrows": True})
    modules = python_modules(ctx)
    dropped: list[str] = []
    for path in wanted or [b.path for b in ctx.board.blocks.values() if b.kind == "file" and b.path]:
        source = ctx.board.block_for_path(path)
        if source is None:
            continue
        still = {t for t in imports_of(ctx, path, modules)} if ctx.fs.exists(path) else set()
        for arrow in list(ctx.board.arrows.values()):
            if arrow.source != source.id or arrow.type != "import":
                continue
            target = ctx.board.blocks.get(arrow.target)
            if target is None or target.path not in still:
                ctx.board.arrows.pop(arrow.id)
                dropped.append(arrow.id)
    extras: dict[str, Any] = {}
    for op, args, key in (("code.summary", {}, "summaries"), ("endpoint.scan", {}, "routes"),
                          ("outside.scan", {}, "outside_apis")):
        try:
            extras[key] = ctx.execute(op, args)
        except OpError as exc:
            ctx.notes.append(f"{op} skipped: {exc.message}")
    return {"paths": wanted, "blocks_added": imported["blocks_added"],
            "import_arrows_added": imported["import_arrows_added"], "import_arrows_removed": dropped,
            "missing_on_disk": imported["missing_on_disk"],
            "routes_found": (extras.get("routes") or {}).get("routes", 0),
            "outside_apis": sorted((extras.get("outside_apis") or {}).get("found") or {})}
