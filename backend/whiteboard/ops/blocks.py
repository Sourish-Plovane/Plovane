"""Blocks: add, move, group, split, merge, rename, delete and inspect.

Blocks that stand for code carry it with them: moving a file block moves the
file, renaming a function block renames the function, deleting a block
deletes its code (after showing what depends on it).
"""

from __future__ import annotations

import ast
import json
import keyword
import os
import re
import sys
import unicodedata
from typing import Any

from backend.whiteboard import codegen
from backend.whiteboard.engine import Context
from backend.whiteboard.model import Block
from backend.whiteboard.ops.placement import apply_position, grow_to_fit, resolve_all
from backend.whiteboard.ops.project import blocks_under, check_new_path, drop_blocks, ensure_folder_block, importers_of, read_imports
from backend.whiteboard.refactor import (Modules, Symbol, apply_edits, rename_edits, resolve_from, rewrite_html_links, rewrite_js_imports, rewrite_python_imports,
                                         symbols)
from backend.whiteboard.registry import OpError, integer, operation

LOGICAL_KINDS = ("service", "server", "external", "database", "queue", "group", "note", "slot")
JS_RESERVED = frozenset("""arguments await break case catch class const continue debugger default delete do else enum eval export
extends false finally for function if implements import in instanceof interface let new null package private protected public return
static super switch this throw true try typeof var void while with yield""".split())
"""Words JavaScript and TypeScript keep for themselves: a function or class cannot have one as its name."""
JS_FILES = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
"""Endings of files a JavaScript or TypeScript import can run."""
JS_TOOLS = frozenset("""vite webpack rollup parcel esbuild tsup turbopack next nuxt astro gatsby expo react react-scripts react-native preact
solid-js svelte vue @babel/core @swc/core typescript ts-node tsx bun""".split())
"""Packages that let a project import .jsx, .ts and .tsx files, which JavaScript alone cannot."""


# Input: ctx (Context), block (Block)
# Output: tuple[Symbol, str, str]
# Processing: The symbol, file text and file path for a function, method or class block.
# Changed by: Sourish
# Date: 2026-10-22
def function_unit(ctx: Context, block: Block) -> tuple[Symbol, str, str]:
    file = block.meta.get("file")
    qualname = block.symbol or block.name
    if not file:
        raise OpError("INVALID_ARGS", f"{block.id} is not tied to a file")
    text = ctx.fs.read(file)
    for symbol in symbols(text, file):
        if symbol.qualname == qualname:
            return symbol, text, file
    raise OpError("NOT_FOUND", f"{qualname} is no longer in {file}")


# Input: lines (list[str]), start (int)
# Output: int
# Processing: Extend a definition's first line up over decorators and its comment block.
# Changed by: Sourish
# Date: 2026-10-22
def leading_start(lines: list[str], start: int) -> int:
    """``start`` is 1-based; returns a 1-based line including what belongs
    to the definition above it."""
    index = start - 1
    while index > 0:
        above = lines[index - 1].strip()
        if above.startswith(("@", "#", "//", "/**", "*", "*/")):
            index -= 1
        else:
            break
    return index + 1


# Input: ctx (Context), block (Block), new (str)
# Output: list[str]
# Processing: Rename a function, method or class where it is really referred to.
# Changed by: Sourish
# Date: 2026-10-22
def rename_symbol(ctx: Context, block: Block, new: str) -> list[str]:
    """Python: through the syntax tree (see whiteboard/refactor.py), so an
    unrelated local with the same name is never touched. Other languages:
    the defining file plus the files that import it, by whole word."""
    symbol, text, file = function_unit(ctx, block)
    language = codegen.language_of(file)
    if language == "python":
        files = {f: ctx.fs.read(f) for f in ctx.fs.files_under() if f.endswith(".py")}
        edits, notes = rename_edits(files, file, symbol.qualname, new)
        ctx.notes.extend(notes)
        targets = {path: apply_edits(files[path], found) for path, found in edits.items()}
    else:
        pattern = re.compile(rf"\b{re.escape(symbol.name)}\b")
        users = [file] + [f for f in importers_of(ctx, file) if codegen.language_of(f) == language]
        targets = {path: pattern.sub(new, ctx.fs.read(path)) for path in users}
    changed = []
    for path, updated in targets.items():
        if updated != ctx.fs.read(path):
            ctx.require(path)
            ctx.fs.write(path, updated)
            changed.append(path)
    return sorted(changed)


# Input: name (str), is_file (bool)
# Output: bool
# Processing: Whether a Python import can say this folder name, or this file name without its .py, and look for exactly that name (Python reads letters such as the joined "fi" as plain ones).
# Changed by: Claude Code
# Date: 2026-12-24
def importable(name: str, is_file: bool) -> bool:
    if is_file:
        if not name.endswith(".py"):
            return False
        name = name[:-3]
    return name.isidentifier() and not keyword.iskeyword(name) and unicodedata.normalize("NFKC", name) == name


# Input: ctx (Context), modules (Modules), moved (dict[str, str]), deepest (int), first (bool)
# Output: list[str]
# Processing: Python files with an import of a moved file that spells out the part of its path at position "deepest" or above ("from shop.orders import x" inside app/ leaves out app); with first, only imports that begin with that part.
# Changed by: Claude Code
# Date: 2026-12-24
def python_users(ctx: Context, modules: Modules, moved: dict[str, str], deepest: int, first: bool = False) -> list[str]:
    cache, users = {}, []
    for path in modules.files.values():
        for node in read_imports(ctx, path, cache)[1] or []:
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                module = resolve_from(path, node)
                names = [module, *(f"{module}.{alias.name}" for alias in node.names)] if module else []
            hits = [(name, modules.target(name, path)) for name in names]
            left_out = [len(codegen.module_name(hit).split(".")) - len(name.split(".")) for name, hit in hits if hit in moved]
            if any(n == deepest if first else n <= deepest for n in left_out):
                users.append(path)
                break
    return sorted(users)


# Input: users (list[str])
# Output: str
# Processing: "a.py, b.py and others import it", for a refusal.
# Changed by: Claude Code
# Date: 2026-12-24
def import_it(users: list[str]) -> str:
    return f"{', '.join(users[:3])}{' and others' if len(users) > 3 else ''} import{'s' if len(users) == 1 else ''} it"


# Input: ctx (Context), modules (Modules), old (str), new (str), was_dir (bool), moved (dict[str, str])
# Output: None
# Processing: Refuse a move or rename whose new path the imports of the moved files could not say, or would look up somewhere else; nothing has been written yet. Names nothing imports stay free.
# Changed by: Claude Code
# Date: 2026-12-24
def check_import_names(ctx: Context, modules: Modules, old: str, new: str, was_dir: bool, moved: dict[str, str]) -> None:
    if old == new:
        return  # the move itself says the name is taken
    before, after = old.split("/"), new.split("/")
    last = len(after) - 1
    if before[-1] == "__init__.py" and len(before) > 1:
        package = old.rpartition("/")[0]
        users = python_users(ctx, modules, {f: f for f in ctx.fs.files_under(package)}, len(before))
        if users:
            raise OpError("INVALID_ARGS", f"{old} is what makes {package} a Python package, and {import_it(users)}: "
                                          "it has to keep its name and place")
    shared = len(os.path.commonprefix([before, after]))
    fresh = [(i, part) for i, part in enumerate(after) if i >= shared]
    if after[-1] == before[-1]:
        fresh.pop()  # moved under its own name, which its imports already use
    is_module = not was_dir and old.endswith(".py")
    bad = next((i for i, part in fresh if not importable(part, is_module and i == last)), None)
    if bad is not None and any(f.endswith(".py") for f in moved):
        renamed = bad == last
        users = python_users(ctx, modules, moved, len(before) - 1 if renamed else 0)
        if users or (renamed and was_dir and ctx.fs.exists(f"{old}/__init__.py")):
            why = import_it(users) if users else f"{old} is a Python package"
            rule = "keep the .py ending and use" if is_module and renamed else "use"
            raise OpError("INVALID_ARGS", f"Python cannot import the name “{after[bad]}”, and {why}: {rule} letters, digits and _, "
                                          "not a digit first and not a word Python keeps for itself (such as class)")
    if any(i == last for i, _ in fresh) and (was_dir or is_module):
        name = after[-1] if was_dir else after[-1].removesuffix(".py")
        users = python_users(ctx, modules, moved, len(before) - 1, first=True) if name in sys.stdlib_module_names else []
        if users:
            raise OpError("INVALID_ARGS", f"Python has its own module called “{name}”, and {import_it(users)}: "
                                          "Python could load the wrong one, so use another name")
    check_js_names(ctx, old, new, was_dir, moved, [part for _, part in fresh])
    check_js_kinds(ctx, moved)


# Input: ctx (Context), path (str)
# Output: list[str]
# Processing: The files that load a script: the ones that import it, and the ones that name it another way a rename follows (import(), new URL, a page's script tag).
# Changed by: Claude Code
# Date: 2026-12-24
def script_users(ctx: Context, path: str) -> list[str]:
    users = set(importers_of(ctx, path))
    for file in ctx.fs.files_under():
        if file == path or file in users:
            continue
        fix = rewrite_html_links if file.lower().endswith((".html", ".htm")) else \
            rewrite_js_imports if codegen.language_of(file) in ("javascript", "typescript") else None
        if fix:
            text = ctx.fs.read(file)
            if fix(text, file, file, {path: f"{path}.moved"}, lambda _: False) != text:
                users.add(file)
    return sorted(users)


ES_CODE = re.compile(r"(?m)^\s*(?:import\b(?!\s*\()|export\b)")
COMMON_CODE = re.compile(r"(?m)\bmodule\.exports\b|^\s*exports\.\w|\brequire\s*\(")
TYPED_CODE = re.compile(r"""(?mx)^\s*(?:export\s+)?(?:declare\s+)?(?:interface\s+\w+\s*[<{\w]|type\s+\w+\s*(?:<[^=\n]*>)?\s*=|enum\s+\w+\s*\{|namespace\s+\w|abstract\s+class\b)
    |^\s*(?:import|export)\s+type\b|\b(?:const|let|var)\s+\w+\s*:\s*[\w{[(]|\)\s*:\s*[\w<>\[\]|{}.,\ ]+\s*(?:=>|\{)|\bfunction\b[^(\n]*\(\s*\w+\??\s*:|\bas\s+const\b""")
"""Code only an ES module, a CommonJS module or a TypeScript file can hold."""


# Input: path (str), packages (dict[str, str]: package.json -> its "type")
# Output: str
# Processing: Whether JavaScript reads a file as a "module" or as "commonjs", by its ending and the nearest package.json; empty when neither says.
# Changed by: Claude Code
# Date: 2026-12-24
def script_kind(path: str, packages: dict[str, str]) -> str:
    ending, folder = os.path.splitext(path)[1].lower(), os.path.dirname(path)
    if ending in (".mjs", ".mts", ".cjs", ".cts"):
        return "module" if ending[1] == "m" else "commonjs"
    while True:
        at = f"{folder}/package.json" if folder else "package.json"
        if at in packages or not folder:
            return packages.get(at, "")
        folder = os.path.dirname(folder)


# Input: ctx (Context), moved (dict[str, str])
# Output: None
# Processing: Refuse a move after which an imported script would be read as another kind of module than its code is, or a file with types in it as plain JavaScript: the project would stop running.
# Changed by: Claude Code
# Date: 2026-12-24
def check_js_kinds(ctx: Context, moved: dict[str, str]) -> None:
    scripts = [f for f in moved if f.lower().endswith(JS_FILES)]
    if not scripts:
        return
    packages: dict[str, str] = {}
    for path in ctx.fs.files_under():
        if path.rpartition("/")[2] == "package.json":
            try:
                packages[path] = str((json.loads(ctx.fs.read(path)) or {}).get("type") or "")
            except (ValueError, AttributeError):
                continue
    later = {moved.get(path, path): kind for path, kind in packages.items()}
    for path in scripts:
        new, text = moved[path], ctx.fs.read(path)
        was, now, es = script_kind(path, packages), script_kind(new, later), bool(ES_CODE.search(text))
        ending, plain = os.path.splitext(new)[1], os.path.splitext(new)[1].lower() in (".js", ".jsx", ".mjs", ".cjs")
        if plain and os.path.splitext(path)[1].lower() in (".ts", ".tsx", ".mts", ".cts") and TYPED_CODE.search(text):
            why = f"it has TypeScript types in it, which a {ending} file cannot hold: keep {os.path.splitext(path)[1]}"
        elif now and now != was and (es if now == "commonjs" else not es and COMMON_CODE.search(text)):
            kind = "an ES module (import and export)" if es else "a CommonJS module (require and module.exports)"
            why = f"it is {kind}, and JavaScript would read {new} as the other kind: " + \
                  ("give it the ending " + (".mjs" if es else ".cjs") if os.path.splitext(path)[1].lower() in (".js", ".mjs", ".cjs") else "keep it where it is")
        else:
            continue
        users = script_users(ctx, path)
        if users:
            raise OpError("INVALID_ARGS", f"{import_it(users)}, but {why}")


# Input: ctx (Context)
# Output: set[str]
# Processing: The packages named in the project's package.json files.
# Changed by: Claude Code
# Date: 2026-12-24
def js_packages(ctx: Context) -> set[str]:
    found: set[str] = set()
    for path in ctx.fs.files_under():
        if path.rpartition("/")[2] == "package.json":
            try:
                data = json.loads(ctx.fs.read(path))
                found |= {name for key in ("dependencies", "devDependencies", "peerDependencies") for name in data.get(key) or {}}
            except (ValueError, AttributeError, TypeError):
                continue
    return found


# Input: ctx (Context), old (str), new (str), was_dir (bool), moved (dict[str, str]), fresh (list[str])
# Output: None
# Processing: The same for JavaScript and TypeScript: refuse a new name that ends an import's text early or that an import reads as something else, and an imported script that would stop being a script.
# Changed by: Claude Code
# Date: 2026-12-24
def check_js_names(ctx: Context, old: str, new: str, was_dir: bool, moved: dict[str, str], fresh: list[str]) -> None:
    ending = "" if was_dir else os.path.splitext(new)[1]
    if old.lower().endswith(JS_FILES) and not was_dir and ending.lower() not in JS_FILES:
        users = importers_of(ctx, old)
        if users:
            raise OpError("INVALID_ARGS", f"{import_it(users)}, and an import cannot run “{new.rpartition('/')[2]}”: "
                                          "keep an ending such as .js, .jsx, .ts or .tsx")
    was = os.path.splitext(old)[1].lower()
    if old.lower().endswith(JS_FILES) and not was_dir and ending.lower() != was and importers_of(ctx, old):
        text = ctx.fs.read(old)
        if ending.lower() not in (".js", ".mjs", ".cjs") and not any(f.lower().endswith(ending.lower()) for f in ctx.fs.files_under()) \
                and not (JS_TOOLS & js_packages(ctx)):
            raise OpError("INVALID_ARGS", f"{import_it(importers_of(ctx, old))}, and nothing in this project can run a {ending} file: "
                                          f"keep {was}, or add the tool that builds it to package.json first")
        if (ending.lower() == ".cjs" and re.search(r"(?m)^\s*(?:import\b(?!\s*\()|export\b)", text)) or \
                (ending.lower() == ".mjs" and re.search(r"\bmodule\.exports\b|(?m:^\s*exports\.\w)|\brequire\s*\(", text)):
            raise OpError("INVALID_ARGS", f"{import_it(importers_of(ctx, old))}, and its code is not the kind a {ending} file holds: "
                                          "use " + (".mjs" if ending.lower() == ".cjs" else ".cjs") + " or keep " + was)
    # An import may leave the ending out, so the name is looked for without it.
    odd = next((part.removesuffix(ending) for part in fresh if any(c in part for c in "'\"\\\n#?%")), None)
    if odd is None:
        return
    there = {moved.get(f, f) for f in ctx.fs.files_under()}
    for path in ctx.fs.files_under():
        if codegen.language_of(path) in ("javascript", "typescript"):
            text = ctx.fs.read(path)
            updated = rewrite_js_imports(text, moved.get(path, path), path, moved, there.__contains__)
            if updated.count(odd) > text.count(odd):
                raise OpError("INVALID_ARGS", f"{path} imports it, and JavaScript would read the name “{odd}{ending}” differently in an "
                                              "import: use a name without quotes, backslashes, #, ? or %")


# Input: ctx (Context), old (str), new (str)
# Output: list[str]
# Processing: Move a file or folder and fix every import that pointed into it, refusing first when the new name would break those imports.
# Changed by: Claude Code
# Date: 2026-12-24
def move_with_imports(ctx: Context, old: str, new: str) -> list[str]:
    """Imports in other files are pointed at the new location, and the moved
    files' own relative imports are recomputed. Returns the files changed."""
    old, new = old.strip("/"), new.strip("/")
    was_dir = ctx.fs.is_dir(old)
    check_new_path(ctx, new)
    before = {f: f for f in ctx.fs.files_under(old)} if was_dir else {old: old}
    file_moves = {f: new + f[len(old):] for f in before}
    has_python = any(f.endswith(".py") for f in before)
    modules = Modules({f: ctx.fs.read(f) for f in ctx.fs.files_under() if f.endswith(".py")} if has_python else {})
    check_import_names(ctx, modules, old, new, was_dir, file_moves)
    ctx.fs.move(old, new)
    module_moves = {codegen.module_name(o): codegen.module_name(n)
                    for o, n in file_moves.items() if o.endswith(".py")}
    if was_dir and module_moves:
        module_moves[codegen.module_name(old + "/__init__.py")] = codegen.module_name(new + "/__init__.py")
    leaf = codegen.module_name(old).rpartition(".")[2]
    reverse = {n: o for o, n in file_moves.items()}
    changed = []
    for path in ctx.fs.files_under():
        language = codegen.language_of(path)
        previous = reverse.get(path, path)
        text = ctx.fs.read(path)
        if language == "python" and module_moves:
            if path == previous and leaf not in text:
                continue  # whoever uses something that moved has to name it
            updated = rewrite_python_imports(text, path, previous, module_moves, modules)
        elif language in ("javascript", "typescript"):
            updated = rewrite_js_imports(text, path, previous, file_moves, lambda p: ctx.fs.path(p).is_file())
        elif path.lower().endswith((".html", ".htm")):
            updated = rewrite_html_links(text, path, previous, file_moves, lambda p: ctx.fs.path(p).is_file())
        else:
            continue
        if updated != text:
            ctx.require(path)
            if "\ufffd" in text and "\ufffd".encode() not in ctx.fs.path(path).read_bytes():
                raise OpError("CONFLICT", f"{path} has an import to update, but its text is not UTF-8, so saving it would damage it: "
                                          "save it as UTF-8 first")
            ctx.fs.write(path, updated)
            changed.append(path)
    return sorted(changed)


# Input: ctx (Context)
# Output: None
# Processing: Re-point import arrows' recorded import lines after files moved.
# Changed by: Sourish
# Date: 2026-10-22
def refresh_import_arrows(ctx: Context) -> None:
    from backend.whiteboard.ops.arrows import file_of

    for arrow in ctx.board.arrows.values():
        code = arrow.meta.get("import")
        source, target = ctx.board.blocks.get(arrow.source), ctx.board.blocks.get(arrow.target)
        if code and source and target and file_of(source) and file_of(target):
            arrow.meta["import"] = {"file": file_of(source), "line": codegen.import_line(file_of(source), file_of(target))}


# Input: ctx (Context), unit (Symbol), file (str)
# Output: list[str]
# Processing: Files that refer to a symbol, found the same way rename finds them.
# Changed by: Sourish
# Date: 2026-10-22
def callers_of(ctx: Context, unit: Symbol, file: str) -> list[str]:
    language = codegen.language_of(file)
    if language == "python":
        files = {f: ctx.fs.read(f) for f in ctx.fs.files_under() if f.endswith(".py")}
        edits, _ = rename_edits(files, file, unit.qualname, unit.name + "_")
        return sorted(f for f in edits if f != file)
    pattern = re.compile(rf"\b{re.escape(unit.name)}\s*\(")
    return sorted(f for f in importers_of(ctx, file) if pattern.search(ctx.fs.read(f)))


# Input: ctx (Context), owner (Block)
# Output: dict[str, Block]
# Processing: Blocks for every function, class and method in a file block, made if missing.
# Changed by: Sourish
# Date: 2026-10-22
def symbol_blocks(ctx: Context, owner: Block) -> dict[str, Block]:
    """Classes become containers holding their methods, so class-heavy code
    shows its real structure. Line numbers are refreshed on every call."""
    existing = {b.symbol: b for b in ctx.board.blocks.values()
                if b.kind in ("function", "class") and b.meta.get("file") == owner.path}
    found: dict[str, Block] = {}
    for symbol in symbols(ctx.fs.read(owner.path), owner.path):
        block = existing.get(symbol.qualname)
        if block is None:
            parent = found[symbol.parent].id if symbol.parent in found else owner.id
            block = ctx.new_block("class" if symbol.kind == "class" else "function", symbol.name, parent=parent,
                                  symbol=symbol.qualname, id_hint=f"{owner.id}-{symbol.qualname.replace('.', '-')}",
                                  meta={"file": owner.path})
        block.meta |= {"lines": [symbol.start_line, symbol.end_line], "signature": symbol.signature,
                       "method_of": symbol.parent}
        found[symbol.qualname] = block
    for block in found.values():
        if block.kind == "class":
            grow_to_fit(ctx, block)
    return found


# Input: ctx (Context), block (Block), old_prefix (str), new_prefix (str)
# Output: None
# Processing: Re-point a block and everything under it from one path to another.
# Changed by: Sourish
# Date: 2026-10-22
def repath(ctx: Context, block: Block, old_prefix: str, new_prefix: str) -> None:
    # Input: value (str | None)
    # Output: str | None
    # Processing: A path with the old prefix swapped for the new one.
    # Changed by: Sourish
    # Date: 2026-10-22
    def swap(value: str | None) -> str | None:
        if value and (value == old_prefix or value.startswith(old_prefix + "/")):
            return new_prefix + value[len(old_prefix):]
        return value

    for target in [block, *ctx.board.descendants(block.id)]:
        target.path = swap(target.path)
        if "file" in target.meta:
            target.meta["file"] = swap(target.meta["file"])
    for endpoint in ctx.board.endpoints.values():
        endpoint.handler = swap(endpoint.handler)


# Input: ctx (Context), kind (str), name (str), layer (Any), path (str | None), at, anchor, right_of, left_of, below, above, inside, gap (Any)
# Output: dict[str, Any]
# Processing: Add a block; folder and file blocks create the real folder or file, in the folder of the block they are added inside unless --path says exactly where.
# Changed by: Claude Code
# Date: 2026-12-23
@operation("block.add", command="/block add")
def add(ctx: Context, kind: str, name: str, layer: Any = None, path: str | None = None, at: Any = None,
        anchor: str | None = None, right_of: str | None = None, left_of: str | None = None,
        below: str | None = None, above: str | None = None, inside: str | None = None,
        gap: Any = None) -> dict[str, Any]:
    """Adds a block to a layer."""
    position = {"at": at, "anchor": anchor, "right_of": right_of, "left_of": left_of, "below": below,
                "above": above, "inside": inside, "gap": gap}
    if kind in ("folder", "file"):
        op = "folder.create" if kind == "folder" else "file.create"
        if path and inside:  # an exact path: "inside" then only says where the block is drawn
            made = ctx.execute(op, {"path": path})
            apply_position(ctx, ctx.board.blocks[made["block"]], **position)
            return made
        return ctx.execute(op, {"path": path or name, **{k: v for k, v in position.items() if v is not None}})
    if kind in ("function", "step", "endpoint", "agent", "scan"):
        raise OpError("INVALID_ARGS", {
            "function": "function blocks come from code: /block split FILE --by function",
            "step": "step blocks come from code: /blocks view FILE",
            "endpoint": "endpoints are added with /endpoint add",
            "agent": "agents are added with /agent add",
            "scan": "scan blocks are added with /scan",
        }[kind])
    ctx.require(path or None)
    if path:
        ctx.fs.mkdir(path.strip("/"))
    block = ctx.new_block(kind, name, layer=None if layer is None else integer(layer, "layer"),
                          path=path.strip("/") if path else None)
    apply_position(ctx, block, **position)
    return {"block": block.id, "kind": kind, "layer": block.layer, "x": block.x, "y": block.y}


# Input: ctx (Context), block (str), into (str | None), at, anchor, right_of, left_of, below, above, gap (Any)
# Output: dict[str, Any]
# Processing: Move a block on the canvas or into a container; file blocks move the file.
# Changed by: Sourish
# Date: 2026-10-22
@operation("block.move", command="/block move")
def move(ctx: Context, block: str, into: str | None = None, at: Any = None, anchor: str | None = None,
         right_of: str | None = None, left_of: str | None = None, below: str | None = None,
         above: str | None = None, gap: Any = None) -> dict[str, Any]:
    """Moves a block on the canvas or into a group; moving a file block moves the real file."""
    target = ctx.board.block(block)
    ctx.require(target)
    moved_from = moved_to = None
    if into:
        container = ctx.board.block(into)
        ctx.require(container)
        if target.kind in ("file", "folder") and target.path and container.path and \
                container.kind in ("folder", "service", "server"):
            moved_from, moved_to = target.path, f"{container.path.strip('/')}/{os.path.basename(target.path)}"
            if moved_from != moved_to:
                ctx.require(moved_to)
                fixed = move_with_imports(ctx, moved_from, moved_to)
                repath(ctx, target, moved_from, moved_to)
                refresh_import_arrows(ctx)
                if fixed:
                    ctx.notes.append(f"imports updated in {fixed}")
        apply_position(ctx, target, inside=container.id, at=at, anchor=anchor)
    elif not apply_position(ctx, target, at=at, anchor=anchor, right_of=right_of, left_of=left_of,
                            below=below, above=above, gap=gap):
        raise OpError("INVALID_ARGS", "give --into BLOCK, --at x,y or a relative position")
    return {"block": target.id, "parent": target.parent, "x": target.x, "y": target.y,
            "moved_file": {"from": moved_from, "to": moved_to} if moved_from else None,
            "imports_updated": fixed if moved_from and moved_from != moved_to else []}


# Input: ctx (Context), blocks (Any), name (str), kind (str), path (str | None)
# Output: dict[str, Any]
# Processing: Put blocks inside a new group, server or real folder.
# Changed by: Sourish
# Date: 2026-10-22
@operation("block.group", command="/block group")
def group(ctx: Context, blocks: Any, name: str, kind: str = "group", path: str | None = None) -> dict[str, Any]:
    """Groups blocks into a folder or server."""
    members = resolve_all(ctx, blocks, minimum=1)
    if kind not in ("group", "server", "service", "folder"):
        raise OpError("INVALID_ARGS", "kind is group, server, service or folder")
    parents = {m.parent for m in members}
    if kind == "folder":
        folder = (path or name).strip("/")
        ctx.require(folder)
        ctx.fs.mkdir(folder)
        container = ctx.board.blocks[ensure_folder_block(ctx, folder)]
        for member in members:
            ctx.execute("block.move", {"block": member.id, "into": container.id})
    else:
        container = ctx.new_block(kind, name, layer=min(m.layer for m in members),
                                  parent=parents.pop() if len(parents) == 1 else None)
        left, top = min(m.x for m in members), min(m.y for m in members)
        container.x, container.y = ctx.snap(left - 20), ctx.snap(top - 40)
        for member in members:
            member.parent = container.id
            member.x, member.y = member.x - container.x, member.y - container.y
        grow_to_fit(ctx, container)
    return {"group": container.id, "kind": container.kind, "members": [m.id for m in members]}


# Input: ctx (Context), block (str), by (str)
# Output: dict[str, Any]
# Processing: Show a block's contents as child blocks: its functions or its files.
# Changed by: Sourish
# Date: 2026-10-22
@operation("block.split", command="/block split")
def split(ctx: Context, block: str, by: str = "function") -> dict[str, Any]:
    """Splits a block into smaller blocks."""
    target = ctx.board.block(block)
    ctx.require(target)
    created = []
    if by == "function":
        if target.kind != "file" or not target.path:
            raise OpError("INVALID_ARGS", "split --by function works on a file block")
        before = set(ctx.board.blocks)
        symbol_blocks(ctx, target)
        created = sorted(set(ctx.board.blocks) - before)
    elif by == "file":
        if not target.path or not ctx.fs.is_dir(target.path):
            raise OpError("INVALID_ARGS", "split --by file works on a block with a folder path")
        for file in ctx.fs.files_under(target.path):
            if os.path.dirname(file) == target.path.strip("/") and not ctx.board.block_for_path(file):
                child = ctx.new_block("file", os.path.basename(file), parent=target.id, path=file,
                                      meta={"language": codegen.language_of(file)})
                created.append(child.id)
    else:
        raise OpError("INVALID_ARGS", "by is function or file")
    grow_to_fit(ctx, target)
    ctx.notes.append("the code is unchanged; the new blocks map onto what is already there")
    return {"block": target.id, "created": created}


# Input: ctx (Context), blocks (Any)
# Output: dict[str, Any]
# Processing: Combine blocks into the first one, merging files when they are files.
# Changed by: Sourish
# Date: 2026-10-22
@operation("block.merge", command="/block merge",
           confirm=True)
def merge(ctx: Context, blocks: Any) -> dict[str, Any]:
    """Combines blocks into one."""
    targets = resolve_all(ctx, blocks, minimum=2)
    keep, others = targets[0], targets[1:]
    merged_files = []
    for other in others:
        if keep.kind == "file" and other.kind == "file" and keep.path and other.path:
            if codegen.language_of(keep.path) != codegen.language_of(other.path):
                raise OpError("CONFLICT", f"cannot merge {other.path} into a file of another language")
            c = codegen.comment(codegen.language_of(keep.path))
            merged = codegen.append_block(ctx.fs.read(keep.path),
                                          f"{c} Merged from {other.path}\n{ctx.fs.read(other.path)}")
            ctx.fs.write(keep.path, merged)
            ctx.fs.remove(other.path)
            merged_files.append(other.path)
            for child in ctx.board.descendants(other.id):
                if child.meta.get("file") == other.path:
                    child.meta["file"] = keep.path
        elif other.kind in ("file", "folder") and other.path:
            raise OpError("CONFLICT", f"{other.id} is a {other.kind}; merge files with files only")
        for child in ctx.board.blocks.values():
            if child.parent == other.id:
                child.parent = keep.id
        for arrow in ctx.board.arrows.values():
            arrow.source = keep.id if arrow.source == other.id else arrow.source
            arrow.target = keep.id if arrow.target == other.id else arrow.target
        for endpoint in ctx.board.endpoints.values():
            if endpoint.service == other.id:
                endpoint.service = keep.id
        del ctx.board.blocks[other.id]
    # Merging can leave self-loops and duplicate arrows; drop them.
    seen = set()
    for arrow_id, arrow in list(ctx.board.arrows.items()):
        key = (arrow.source, arrow.target, arrow.type, arrow.endpoint)
        if arrow.source == arrow.target or key in seen:
            del ctx.board.arrows[arrow_id]
        seen.add(key)
    grow_to_fit(ctx, keep)
    return {"kept": keep.id, "merged": [o.id for o in others], "files_merged": merged_files}


# Input: ctx (Context), block (str), name (str)
# Output: dict[str, Any]
# Processing: Rename a block; files, folders and functions are renamed in code too, refusing a name the code cannot use. Spaces around the name are dropped.
# Changed by: Claude Code
# Date: 2026-12-24
@operation("block.rename", command="/block rename")
def rename(ctx: Context, block: str, name: str) -> dict[str, Any]:
    """Renames a block."""
    target = ctx.board.block(block)
    ctx.require(target)
    name = str(name).strip()
    if not name:
        raise OpError("INVALID_ARGS", "give the new name")
    if "/" in name:
        raise OpError("INVALID_ARGS", "a name cannot contain /; use /block move to change folders")
    changed: list[str] = []
    if target.kind in ("file", "folder") and target.path:
        new_path = "/".join([*target.path.strip("/").split("/")[:-1], name])
        ctx.require(new_path)
        old_path = target.path.strip("/")
        fixed = move_with_imports(ctx, old_path, new_path)
        repath(ctx, target, old_path, new_path)
        refresh_import_arrows(ctx)
        changed = sorted({new_path, *fixed})
    elif target.kind in ("function", "class"):
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise OpError("INVALID_ARGS", f"{name!r} is not a valid identifier")
        language = codegen.language_of(target.meta.get("file") or "")
        if keyword.iskeyword(name) if language == "python" else name in JS_RESERVED and language in ("javascript", "typescript"):
            raise OpError("INVALID_ARGS", f"“{name}” is a word {language.capitalize()} keeps for itself, so it cannot be a name")
        old_qualname = target.symbol or target.name
        changed = rename_symbol(ctx, target, name)
        new_qualname = old_qualname.rsplit(".", 1)[0] + "." + name if "." in old_qualname else name
        for child in [target, *ctx.board.descendants(target.id)]:
            if child.symbol == old_qualname or (child.symbol or "").startswith(old_qualname + "."):
                child.symbol = new_qualname + child.symbol[len(old_qualname):]
            if child.meta.get("function") == old_qualname:
                child.meta["function"] = new_qualname
    old = target.name
    target.name = name
    return {"block": target.id, "from": old, "to": name, "files_changed": changed}


# Input: ctx (Context), block (str)
# Output: dict[str, Any]
# Processing: Delete a block and its code after listing its dependents.
# Changed by: Sourish
# Date: 2026-10-22
@operation("block.delete", command="/block delete",
           confirm=True)
def delete(ctx: Context, block: str) -> dict[str, Any]:
    """Removes a block and its code after showing dependents."""
    target = ctx.board.block(block)
    ctx.require(target)
    family = {target.id} | {b.id for b in ctx.board.descendants(target.id)}
    dependents: dict[str, Any] = {
        "incoming_arrows": [a.id for a in ctx.board.arrows.values() if a.target in family and a.source not in family],
        "children": sorted(family - {target.id}),
    }
    code_removed = None
    if target.kind in ("file", "folder") and target.path and ctx.fs.exists(target.path):
        dependents["importers"] = importers_of(ctx, target.path)
        family |= {b.id for b in blocks_under(ctx, target.path)}
        ctx.fs.remove(target.path)
        code_removed = target.path
    elif target.kind in ("function", "class"):
        unit, text, file = function_unit(ctx, target)
        lines = text.splitlines(keepends=True)
        start = leading_start([l.rstrip("\n") for l in lines], unit.start_line)
        dependents["callers"] = callers_of(ctx, unit, file)
        remaining = lines[: start - 1] + lines[unit.end_line:]
        if codegen.language_of(file) == "python" and unit.kind == "method":
            # Removing a class's last method would leave an empty, invalid body.
            try:
                ast.parse("".join(remaining))
            except SyntaxError:
                indent = re.match(r"\s*", lines[unit.start_line - 1]).group(0)
                remaining.insert(start - 1, f"{indent}pass\n")
        ctx.fs.write(file, "".join(remaining))
        code_removed = f"{file}:{start}-{unit.end_line}"
    elif target.kind == "step":
        from backend.whiteboard.ops.english import delete_step_code

        code_removed = delete_step_code(ctx, target)
    removed = drop_blocks(ctx, family)
    if dependents["incoming_arrows"] or dependents.get("importers") or dependents.get("callers"):
        ctx.notes.append("other code depended on this block; see dependents")
    return {"deleted": target.id, "code_removed": code_removed, "dependents": dependents, "removed": removed}


# Input: ctx (Context), block (str)
# Output: dict[str, Any]
# Processing: A block's code, connections and source.
# Changed by: Sourish
# Date: 2026-10-22
@operation("block.info", command="/block info", mutates=False)
def info(ctx: Context, block: str) -> dict[str, Any]:
    """Shows a block's code, connections, and source."""
    target = ctx.board.block(block)
    ctx.require(target, "read")
    code = None
    if target.kind == "file" and target.path and ctx.fs.exists(target.path):
        code = ctx.fs.read(target.path)[:20000]
    elif target.kind == "function":
        code = function_unit(ctx, target)[0].code
    elif target.kind == "step" and target.meta.get("file"):
        lines = ctx.fs.read(target.meta["file"]).splitlines()
        start, end = target.meta["lines"]
        code = "\n".join(lines[start - 1:end])
    names = {b.id: b.name for b in ctx.board.blocks.values()}
    return {
        "block": target.id, "kind": target.kind, "name": target.name, "layer": target.layer,
        "path": target.path, "symbol": target.symbol, "status": target.status, "parent": target.parent,
        "style": ctx.board.resolved_style(target), "meta": target.meta, "code": code,
        "children": [b.id for b in ctx.board.blocks.values() if b.parent == target.id],
        "outgoing": [{"to": names.get(a.target, a.target), "type": a.type, "endpoint": a.endpoint,
                      "status": a.status} for a in ctx.board.arrows.values() if a.source == target.id],
        "incoming": [{"from": names.get(a.source, a.source), "type": a.type, "endpoint": a.endpoint,
                      "status": a.status} for a in ctx.board.arrows.values() if a.target == target.id],
        "endpoints": [e.id for e in ctx.board.endpoints.values() if e.service == target.id],
        "library_entry": target.meta.get("library"),
    }


# Input: ctx (Context), block (str), fields (Any)
# Output: dict[str, Any]
# Processing: Pin a block (all its layout fields, or the ones given) so the whiteboard AI and automatic layout leave them as they are.
# Changed by: Claude Code
# Date: 2026-11-26
@operation("block.pin", command="/pin")
def pin(ctx: Context, block: str, fields: Any = None) -> dict[str, Any]:
    """Pins a block (name, place, size, style...) so the whiteboard AI never changes it; hand edits pin on their own."""
    from backend.whiteboard.model import PIN_FIELDS

    target = ctx.board.block(block)
    ctx.require(target)
    wanted = [f.strip() for f in (fields if isinstance(fields, list) else str(fields or "").split(",")) if f.strip()]
    unknown = [f for f in wanted if f not in PIN_FIELDS]
    if unknown:
        raise OpError("INVALID_ARGS", f"{unknown[0]!r} cannot be pinned; fields: {list(PIN_FIELDS)}")
    held = sorted(set(target.meta.get("pinned") or ()) | set(wanted or PIN_FIELDS))
    target.meta["pinned"] = held
    return {"block": target.id, "pinned": held}


# Input: ctx (Context), block (str)
# Output: dict[str, Any]
# Processing: Unpin a block so the whiteboard AI and automatic layout may arrange it again.
# Changed by: Claude Code
# Date: 2026-11-26
@operation("block.unpin", command="/unpin")
def unpin(ctx: Context, block: str) -> dict[str, Any]:
    """Unpins a block so the whiteboard AI and automatic layout may arrange it again."""
    target = ctx.board.block(block)
    ctx.require(target)
    was = target.meta.pop("pinned", None) or []
    return {"block": target.id, "unpinned": was}
