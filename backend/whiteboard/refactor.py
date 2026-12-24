"""Safe code changes: symbols, real references, and imports that follow a move.

Renaming by text match breaks code: renaming a function ``total`` must not
touch an unrelated local variable called ``total`` in another file. For
Python this module reads the syntax tree instead:

- :func:`symbols` lists functions, classes and their methods.
- :func:`rename_edits` finds the places that really refer to one symbol: its
  definition, uses not shadowed by a local of the same name, imports of it
  (``from pkg.orders import total``) and attribute uses through the module
  (``orders.total``, ``pkg.orders.total``).
- :func:`rewrite_python_imports` and :func:`rewrite_js_imports` fix import
  statements after files move, both in the files that import a moved file
  and in the moved file's own relative imports.

Every edit is a byte range on one line, because ``ast`` reports columns as
UTF-8 byte offsets.
"""

from __future__ import annotations

import ast
import builtins
import os
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from backend.whiteboard import codegen

JS_SPEC = re.compile(r"""((?:\bfrom\s*|\bimport\s*(?:\(\s*(?:/\*.*?\*/\s*)*)?|\brequire(?:\.resolve)?\(\s*|\bnew\s+URL\(\s*|\b(?:jest|vi)\.\w+\(\s*)['"])"""
                     r"""(\.{1,2}/[^'"?#\n]+)((?:[?#][^'"\n]*)?['"])""")
"""A file named by its place: import and export from, import(), require, require.resolve, new URL and a test's mock, with what follows a ? or #."""
HTML_SPEC = re.compile(r"""(<(?:script|link)\b[^>]*?\s(?:src|href)\s*=\s*["'])((?![a-z][a-z0-9+.-]*:|/)[^"'?#\s]+)((?:[?#][^"']*)?["'])""", re.I)
"""A script or style sheet a page loads by its place beside the page."""
JS_EXTENSIONS = ("", ".js", ".ts", ".jsx", ".tsx", ".mjs", "/index.js", "/index.ts")


@dataclass(frozen=True)
class Symbol:
    """A function, class or method in a source file."""

    name: str
    qualname: str
    """``Cart.add`` for a method, the bare name otherwise."""
    kind: str
    """``function``, ``class`` or ``method``."""
    start_line: int
    end_line: int
    code: str
    signature: str | None = None
    docstring: str = ""
    parent: str | None = None
    """The class a method belongs to."""
    is_template: bool = False


@dataclass(frozen=True)
class Edit:
    line: int
    """1-based line number."""
    start: int
    """Byte offset where the replaced text starts."""
    end: int
    """Byte offset where it ends."""
    text: str


# -- Symbols -------------------------------------------------------------------------


# Input: text (str), path (str)
# Output: list[Symbol]
# Processing: Every function, class and method in a file, in source order.
# Changed by: Sourish
# Date: 2026-10-22
def symbols(text: str, path: str) -> list[Symbol]:
    """Python is read exactly; other languages fall back to the extractor's
    top-level functions."""
    language = codegen.language_of(path)
    if language != "python":
        from ml.ingest.extract import BRACE_LANGUAGES, extract_braced

        if language not in BRACE_LANGUAGES:
            return []
        found = {u.start_line: Symbol(u.name, u.name, "function", u.start_line, u.end_line, u.code, u.signature,
                                      u.docstring)
                 for u in extract_braced(text, language, library_rules=False)}
        if language in ("javascript", "typescript"):
            for unit in js_assigned_functions(text):
                found.setdefault(unit.start_line, unit)
        units = [found[line] for line in sorted(found)]
        return [u for u in units if not any(o is not u and o.start_line <= u.start_line and u.end_line <= o.end_line
                                            for o in units)]  # a helper inside a function stays part of it
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    found: list[Symbol] = []

    # Input: node (ast.AST), kind (str), parent (str | None)
    # Output: Symbol
    # Processing: A Symbol for one definition node.
    # Changed by: Sourish
    # Date: 2026-10-22
    def make(node, kind: str, parent: str | None) -> Symbol:
        start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        signature = f"({ast.unparse(node.args)})" if not isinstance(node, ast.ClassDef) else None
        return Symbol(node.name, f"{parent}.{node.name}" if parent else node.name, kind, start,
                      node.end_lineno or node.lineno, ast.get_source_segment(text, node) or "",
                      signature, ast.get_docstring(node) or "", parent)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.append(make(node, "function", None))
        elif isinstance(node, ast.ClassDef):
            found.append(make(node, "class", None))
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found.append(make(item, "method", node.name))
    return found


JS_ASSIGNED = re.compile(
    r"^(?:export\s+(?:default\s+)?)?(?:(?:module\.)?exports\.(?P<e>\w+)\s*=|(?:const|let|var)\s+(?P<v>\w+)\s*(?::[^=\n]+)?=)"
    r"\s*(?:async\s+)?(?:function\b\s*\*?\s*\w*\s*\((?P<a1>[^)]*)\)|\((?P<a2>[^)]*)\)\s*(?::\s*[^={\n]+?)?\s*=>|(?P<a3>\w+)\s*=>)"
    r"\s*(?::\s*[^{\n]+?)?\s*\{",
    re.MULTILINE)
"""Top-level functions written as assignments: ``exports.getLogin = (req, res) => {``, ``const add = async (a) => {``,
``module.exports.run = function (x) {``."""


# Input: text (str), start (int)
# Output: int | None
# Processing: The index of the brace closing the one at start, skipping strings, template text and comments; None when unbalanced.
# Changed by: Claude Code
# Date: 2026-11-27
def closing_brace(text: str, start: int) -> int | None:
    depth, i, n = 0, start, len(text)
    while i < n:
        c = text[i]
        if c in "\"'`":
            i += 1
            while i < n and text[i] != c:
                i += 2 if text[i] == "\\" else 1
        elif text.startswith("//", i):
            i = text.find("\n", i)
            if i < 0:
                return None
        elif text.startswith("/*", i):
            i = text.find("*/", i)
            if i < 0:
                return None
            i += 1
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


# Input: text (str)
# Output: list[Symbol]
# Processing: Top-level JavaScript/TypeScript functions assigned to a name or an export, with their line range and the comment above.
# Changed by: Claude Code
# Date: 2026-11-27
def js_assigned_functions(text: str) -> list[Symbol]:
    from ml.ingest.extract import doc_comment_above

    found = []
    for match in JS_ASSIGNED.finditer(text):
        end = closing_brace(text, match.end() - 1)
        if end is None:
            continue
        name = match.group("e") or match.group("v")
        args = next((a for a in (match.group("a1"), match.group("a2"), match.group("a3")) if a is not None), "")
        start_line, end_line = text.count("\n", 0, match.start()) + 1, text.count("\n", 0, end) + 1
        found.append(Symbol(name, name, "function", start_line, end_line, text[match.start():end + 1],
                            f"({args.strip()})", doc_comment_above(text, start_line)))
    return found


# Input: text (str), qualname (str)
# Output: ast.AST | None
# Processing: The definition node for a qualified name.
# Changed by: Sourish
# Date: 2026-10-22
def definition(text: str, qualname: str) -> ast.AST | None:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    scope: list[ast.stmt] = tree.body
    node = None
    for part in qualname.split("."):
        node = next((n for n in scope if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                     and n.name == part), None)
        if node is None:
            return None
        scope = node.body
    return node


# -- Module names ---------------------------------------------------------------------


# Input: path (str), node (ast.ImportFrom)
# Output: str | None
# Processing: The absolute module an ImportFrom names, resolving relative dots.
# Changed by: Sourish
# Date: 2026-10-22
def resolve_from(path: str, node: ast.ImportFrom) -> str | None:
    if node.level == 0:
        return node.module
    module = codegen.module_name(path)
    package = module.split(".") if path.endswith("__init__.py") else module.split(".")[:-1]
    if node.level - 1 > len(package):
        return None
    base = package[: len(package) - (node.level - 1)]
    return ".".join(base + ([node.module] if node.module else [])) or None


# -- Scopes ---------------------------------------------------------------------------


# Input: node (ast.AST)
# Output: set[str]
# Processing: Names a function, lambda, class body or comprehension binds locally.
# Changed by: Sourish
# Date: 2026-10-22
def local_names(node: ast.AST) -> set[str]:
    bound: set[str] = set()
    declared_global: set[str] = set()
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        args = node.args
        for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]:
            if arg is not None:
                bound.add(arg.arg)
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
        roots = [g.target for g in node.generators]
    elif isinstance(node, ast.Lambda):
        roots = []
    else:
        roots = list(getattr(node, "body", []))
    stack = list(roots)
    while stack:
        current = stack.pop()
        if isinstance(current, ast.Name) and isinstance(current.ctx, (ast.Store, ast.Del)):
            bound.add(current.id)
        elif isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(current.name)
            stack.extend(current.decorator_list)
            continue  # its body is its own scope
        elif isinstance(current, (ast.Lambda, ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            continue
        elif isinstance(current, (ast.Import, ast.ImportFrom)):
            for alias in current.names:
                bound.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(current, ast.ExceptHandler) and current.name:
            bound.add(current.name)
        elif isinstance(current, (ast.Global, ast.Nonlocal)):
            declared_global.update(current.names)
        stack.extend(ast.iter_child_nodes(current))
    return bound - declared_global


# Input: tree (ast.Module), name (str)
# Output: list[ast.Name]
# Processing: Uses of a module-level name that no inner scope shadows.
# Changed by: Sourish
# Date: 2026-10-22
def global_uses(tree: ast.Module, name: str) -> list[ast.Name]:
    found: list[ast.Name] = []

    # Input: node (ast.AST), shadowed (bool)
    # Output: None
    # Processing: Walk one node, tracking whether name is shadowed here.
    # Changed by: Sourish
    # Date: 2026-10-22
    def visit(node: ast.AST, shadowed: bool) -> None:
        if isinstance(node, ast.Name):
            if node.id == name and not shadowed:
                found.append(node)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for outer in [*node.decorator_list, *node.args.defaults, *node.args.kw_defaults,
                          *( [node.returns] if node.returns else [])]:
                if outer is not None:
                    visit(outer, shadowed)
            inner = shadowed or name in local_names(node)
            for stmt in node.body:
                visit(stmt, inner)
            return
        if isinstance(node, ast.Lambda):
            for outer in [*node.args.defaults, *node.args.kw_defaults]:
                if outer is not None:
                    visit(outer, shadowed)
            visit(node.body, shadowed or name in local_names(node))
            return
        if isinstance(node, ast.ClassDef):
            for outer in [*node.decorator_list, *node.bases, *(k.value for k in node.keywords)]:
                visit(outer, shadowed)
            # Names bound in a class body do not reach its methods.
            class_shadow = shadowed or name in local_names(node)
            for stmt in node.body:
                visit(stmt, shadowed if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) else class_shadow)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            inner = shadowed or name in local_names(node)
            visit(node.generators[0].iter, shadowed)
            for index, generator in enumerate(node.generators):
                if index:
                    visit(generator.iter, inner)
                visit(generator.target, inner)
                for condition in generator.ifs:
                    visit(condition, inner)
            for part in ("elt", "key", "value"):
                if hasattr(node, part):
                    visit(getattr(node, part), inner)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, shadowed)

    visit(tree, False)
    return found


# -- Rename -----------------------------------------------------------------------------


# Input: lines (list[str]), node (ast.AST), name (str), new (str)
# Output: Edit | None
# Processing: The edit renaming a def or class statement's own name.
# Changed by: Sourish
# Date: 2026-10-22
def _def_name_edit(lines: list[str], node: ast.AST, name: str, new: str) -> Edit | None:
    raw = lines[node.lineno - 1].encode()
    match = re.compile(rb"(?:def|class)\s+(" + re.escape(name.encode()) + rb")\b").search(raw, node.col_offset)
    return Edit(node.lineno, match.start(1), match.end(1), new) if match else None


# Input: node (ast.AST), new (str)
# Output: Edit
# Processing: The edit renaming an Attribute node's attribute.
# Changed by: Sourish
# Date: 2026-10-22
def _attr_edit(node: ast.Attribute, new: str) -> Edit:
    end = node.end_col_offset
    return Edit(node.end_lineno, end - len(node.attr.encode()), end, new)


# Input: files (dict[str, str]), defining (str), qualname (str), new (str)
# Output: tuple[dict[str, list[Edit]], list[str]]
# Processing: Every edit that renames one Python symbol across the project, and notes.
# Changed by: Claude Code
# Date: 2026-12-24
def rename_edits(files: dict[str, str], defining: str, qualname: str, new: str) -> tuple[dict[str, list[Edit]], list[str]]:
    """``files`` maps every project .py path to its text. Methods are renamed
    in their class only (with ``self.``/``cls.`` uses); callers through other
    objects cannot be found reliably, so they are named in the notes."""
    edits: dict[str, list[Edit]] = {}
    notes: list[str] = []
    text = files[defining]
    tree = ast.parse(text)
    lines = source_lines(text)
    node = definition(text, qualname)
    if node is None:
        return {}, [f"{qualname} is not defined in {defining}"]
    name = node.name
    own: list[Edit] = [e for e in [_def_name_edit(lines, node, name, new)] if e]

    if "." in qualname:  # a method: rename within its class
        owner = definition(text, qualname.rsplit(".", 1)[0])
        for child in ast.walk(owner):
            if isinstance(child, ast.Attribute) and child.attr == name and isinstance(child.value, ast.Name) \
                    and child.value.id in ("self", "cls"):
                own.append(_attr_edit(child, new))
        callers = [p for p, t in files.items() if re.search(rf"\.{re.escape(name)}\s*\(", t) and p != defining]
        if callers:
            notes.append(f"{qualname} may also be called through other objects in {callers}; check those by hand")
        edits[defining] = own
        return edits, notes

    module = codegen.module_name(defining)
    for use in global_uses(tree, name):
        own.append(Edit(use.lineno, use.col_offset, use.end_col_offset, new))
    for child in ast.walk(tree):  # __all__ = ["total", ...]
        if isinstance(child, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in child.targets):
            for item in ast.walk(child.value):
                if isinstance(item, ast.Constant) and item.value == name:
                    own.append(Edit(item.lineno, item.col_offset + 1, item.end_col_offset - 1, new))
    edits[defining] = own

    for path, source in files.items():
        if path == defining:
            continue
        try:
            other = ast.parse(source)
        except SyntaxError:
            continue
        found: list[Edit] = []
        module_aliases: set[str] = set()
        bound_directly = False
        for child in ast.walk(other):
            if isinstance(child, ast.ImportFrom):
                resolved = resolve_from(path, child)
                for alias in child.names:
                    if resolved == module and alias.name == name:
                        found.append(Edit(alias.lineno, alias.col_offset, alias.col_offset + len(name.encode()), new))
                        bound_directly = bound_directly or alias.asname is None
                    elif resolved and f"{resolved}.{alias.name}" == module:
                        module_aliases.add(alias.asname or alias.name)
            elif isinstance(child, ast.Import):
                for alias in child.names:
                    if alias.name == module:
                        module_aliases.add(alias.asname or alias.name)
        if bound_directly:
            for use in global_uses(other, name):
                found.append(Edit(use.lineno, use.col_offset, use.end_col_offset, new))
        if module_aliases:
            for child in ast.walk(other):
                if isinstance(child, ast.Attribute) and child.attr == name and ast.unparse(child.value) in module_aliases:
                    found.append(_attr_edit(child, new))
        if found:
            edits[path] = found
    return edits, notes


# Input: text (str), edits (list[Edit])
# Output: str
# Processing: Apply byte-range edits to a text, last first so offsets hold.
# Changed by: Claude Code
# Date: 2026-12-24
def apply_edits(text: str, edits: list[Edit]) -> str:
    lines = source_lines(text)
    seen = set()
    for edit in sorted(edits, key=lambda e: (e.line, e.start), reverse=True):
        key = (edit.line, edit.start, edit.end)
        if key in seen:
            continue
        seen.add(key)
        raw = lines[edit.line - 1].encode()
        lines[edit.line - 1] = (raw[: edit.start] + edit.text.encode() + raw[edit.end:]).decode()
    return "".join(lines)


# -- Imports after a move -------------------------------------------------------------------

LOADERS = frozenset(("patch", "setattr", "delattr", "import_module", "__import__"))
"""Calls whose first text names a module, or something in one: mock's patch, monkeypatch.setattr, importlib.import_module. loader knows the ones that take it another way."""


# Input: module (str), moves (dict[str, str])
# Output: str | None
# Processing: Where a module now lives, if it or a parent package moved.
# Changed by: Sourish
# Date: 2026-10-22
def moved_module(module: str | None, moves: dict[str, str]) -> str | None:
    if not module:
        return None
    for old, new in sorted(moves.items(), key=lambda m: -len(m[0])):
        if module == old or module.startswith(old + "."):
            return new + module[len(old):]
    return None


# Input: text (str)
# Output: ast.Module
# Processing: Parse a file's text; a byte order mark in front of it is not Python.
# Changed by: Claude Code
# Date: 2026-12-24
def parse_source(text: str) -> ast.Module:
    return ast.parse(text.removeprefix("\ufeff"))


class Modules:
    """The project's Python modules before a move, for telling what the names in an import stand for.

    A name in ``from pkg import x`` is the file ``pkg/x.py`` only when the package does not give ``x`` another
    meaning itself (``from .x import x``), and a module can be named without the folders Python's search path
    leads to (``import helper`` beside helper.py, ``from core import x`` for src/core)."""

    # Input: texts (dict[str, str]: path -> text of every .py file)
    # Output: None
    # Processing: Note every module and the packages and folders above it.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def __init__(self, texts: dict[str, str]) -> None:
        self.texts = texts
        self.files = {codegen.module_name(path): path for path in texts}
        self.known = {".".join(parts[:n]) for parts in (m.split(".") for m in self.files) for n in range(1, len(parts) + 1)}
        self.sources = sorted({"/".join(parts[: i + 1]) for parts in (p.split("/")[:-1] for p in texts)
                               for i, part in enumerate(parts) if part == "src"})
        self._names: dict[str, tuple[set[str], set[str], bool]] = {}
        self._taken: set[tuple[str, str]] | None = None

    # Input: name (str), path (str)
    # Output: str | None
    # Processing: What goes in front of a module name written in a file to get the module's place in the project ("" for one written in full, "src." for one found through src/); None when the project has no such module.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def prefix(self, name: str, path: str) -> str | None:
        if name in self.known:
            return ""
        if name.split(".")[0] in sys.stdlib_module_names:
            return None
        folder, folders = os.path.dirname(path), []
        while folder:
            folders.append(folder)
            folder = os.path.dirname(folder)
        return next((p for p in (codegen.module_name(f) + "." for f in [*folders, *self.sources]) if p + name in self.known), None)

    # Input: name (str), path (str)
    # Output: str | None
    # Processing: The file a module name written in a file leads to.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def target(self, name: str, path: str) -> str | None:
        prefix = self.prefix(name, path)
        return None if prefix is None else self.files.get(prefix + name)

    # Input: module (str)
    # Output: tuple[set[str], set[str], bool]
    # Processing: The names a module's own code gives a meaning, those among them that stand for its submodule of that name, and whether it takes in names that cannot be known (a star import from outside the project).
    # Changed by: Claude Code
    # Date: 2026-12-24
    def names(self, module: str) -> tuple[set[str], set[str], bool]:
        if module in self._names:
            return self._names[module]
        self._names[module] = (set(), set(), False)  # a circle of star imports ends here
        path = self.files.get(module)
        try:
            tree = parse_source(self.texts[path]) if path else None
        except (SyntaxError, ValueError):
            tree = None
        if tree is None:
            return self._names[module]
        said, itself, unknown = _bound_otherwise(tree), set(), False
        for node in _own_nodes(tree):
            if isinstance(node, ast.Import):
                said |= {alias.asname or alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                home = self.home(node, path)
                for alias in node.names:
                    if alias.name == "*":
                        inner = self.names(home) if home in self.files else (set(), set(), True)
                        said |= {n for n in inner[0] if not n.startswith("_")}
                        unknown = unknown or inner[2]
                        continue
                    name = alias.asname or alias.name
                    said.add(name)
                    if home == module and name == alias.name and self.is_module(module, name, said - {name}):
                        itself.add(name)
        self._names[module] = (said, itself, unknown)
        return self._names[module]

    # Input: node (ast.ImportFrom), path (str)
    # Output: str | None
    # Processing: The module an ImportFrom takes names from, by its place in the project; None for one outside it.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def home(self, node: ast.ImportFrom, path: str) -> str | None:
        module = resolve_from(path, node)
        if module is None or node.level:
            return module
        prefix = self.prefix(module, path)
        return None if prefix is None else prefix + module

    # Input: package (str), name (str), other (set[str] | None: names known to mean something else, instead of the package's own)
    # Output: bool
    # Processing: Whether a name in a package is its submodule, not something the package's own code put there.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def is_module(self, package: str, name: str, other: set[str] | None = None) -> bool:
        if f"{package}.{name}" not in self.known:
            return False
        if other is not None:
            return name not in other
        said, itself, _ = self.names(package)
        return name not in said or name in itself

    # Input: module (str), name (str)
    # Output: bool
    # Processing: Whether another file takes this name from this module, so it has to keep it.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def is_taken(self, module: str, name: str) -> bool:
        if self._taken is None:
            self._taken = set()
            for path, text in self.texts.items():
                try:
                    nodes = [n for n in ast.walk(parse_source(text)) if isinstance(n, ast.ImportFrom)]
                except (SyntaxError, ValueError):
                    continue
                self._taken |= {(home, alias.name) for node in nodes if (home := self.home(node, path)) for alias in node.names}
        return (module, name) in self._taken or (module, "*") in self._taken


# Input: scope (ast.AST: a module, function or class)
# Output: Iterator[ast.AST]
# Processing: Every node that belongs to a scope itself, not to a function, class or comprehension in it.
# Changed by: Claude Code
# Date: 2026-12-24
def _own_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    stack = list(getattr(scope, "body", []))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.ListComp, ast.SetComp,
                                 ast.GeneratorExp, ast.DictComp)):
            stack.extend(ast.iter_child_nodes(node))


# Input: scope (ast.AST: a module, function or class)
# Output: set[str]
# Processing: Names a scope gives a meaning other than by an import: parameters, assignments, functions, classes, loop and error names.
# Changed by: Claude Code
# Date: 2026-12-24
def _bound_otherwise(scope: ast.AST) -> set[str]:
    bound: set[str] = set()
    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        args = scope.args
        bound |= {a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg] if a is not None}
    for node in _own_nodes(scope):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bound.add(node.rest)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            bound |= set(node.names)  # set from inside a function: not an import's name alone
    return bound


# Input: text (str)
# Output: list[str]
# Processing: A text's lines with their ends, split where Python splits them. splitlines() also splits at page breaks and a few other characters, which moved every edit below one.
# Changed by: Claude Code
# Date: 2026-12-24
def source_lines(text: str) -> list[str]:
    return re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+\Z", text)


# Input: lines (list[bytes]: with their line ends), start (tuple[int, int]), end (tuple[int, int]) (line, byte), text (str)
# Output: list[Edit]
# Processing: The edits that replace a stretch of source reaching over one or more lines.
# Changed by: Claude Code
# Date: 2026-12-24
def _replace(lines: list[bytes], start: tuple[int, int], end: tuple[int, int], text: str) -> list[Edit]:
    if start[0] == end[0]:
        return [Edit(start[0], start[1], end[1], text)]
    return [Edit(start[0], start[1], len(lines[start[0] - 1]), text),
            *(Edit(n, 0, len(lines[n - 1]), "") for n in range(start[0] + 1, end[0])), Edit(end[0], 0, end[1], "")]


# Input: node (ast.AST)
# Output: tuple[tuple[int, int], tuple[int, int]]
# Processing: Where a node starts and ends, as (line, byte) pairs.
# Changed by: Claude Code
# Date: 2026-12-24
def _span(node: ast.AST) -> tuple[tuple[int, int], tuple[int, int]]:
    return (node.lineno, node.col_offset), (node.end_lineno or node.lineno, node.end_col_offset or 0)


class _Rewrite:
    """One Python file's imports, and the uses of what they import, after modules moved."""

    # Input: text (str: without a byte order mark), path_now (str), path_before (str), moves (dict[str, str]), modules (Modules)
    # Output: None
    # Processing: Parse the file and note where its package is now.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def __init__(self, text: str, path_now: str, path_before: str, moves: dict[str, str], modules: Modules) -> None:
        self.tree = ast.parse(text)
        self.nodes = list(ast.walk(self.tree))
        self.lines = [line.encode() for line in source_lines(text)]
        self.now, self.before, self.moves, self.modules = path_now, path_before, moves, modules
        self.module = codegen.module_name(path_before)
        self.edits: list[Edit] = []
        self.said_instead: dict[str, str] = {}  # module (new place) -> the name this file has to use for it
        self.extra: dict[int, set[str]] = {}  # import statement (id) -> modules to import after it as well
        scopes = [n for n in self.nodes if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        self.others = {id(scope): _bound_otherwise(scope) for scope in scopes}
        self.taken = set().union(*self.others.values())
        for node in self.nodes:
            if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                self.taken |= local_names(node)

    # Input: module (str: old place)
    # Output: str
    # Processing: A module's place after the move.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def place(self, module: str) -> str:
        return moved_module(module, self.moves) or module

    # Input: module (str: new place), prefix (str: what the file left out in front of it, by its old place)
    # Output: str
    # Processing: How this file names a module, leaving out the same folders as before while they still lead to it.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def say(self, module: str, prefix: str) -> str:
        if not prefix:
            return module
        folder = self.place(prefix[:-1])
        reached = folder.split(".")[-1] == "src" or codegen.module_name(self.now).startswith(folder + ".")
        if reached and module == folder:
            return ""
        return module[len(folder) + 1:] if reached and module.startswith(folder + ".") else module

    # Input: module (str: new place), node (ast.ImportFrom), prefix (str)
    # Output: str
    # Processing: How a "from" names a module: with dots, as it did, while both are in the package the dots counted from, else by its full name.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def say_from(self, module: str, node: ast.ImportFrom, prefix: str) -> str:
        if not node.level:
            return self.say(module, prefix)
        # Input: path (str)
        # Output: list[str]
        # Processing: The package a file's dots count from.
        # Changed by: Claude Code
        # Date: 2026-12-24
        def package(path: str) -> list[str]:
            parts = codegen.module_name(path).split(".")
            return parts if path.endswith("__init__.py") else parts[:-1]

        was, here, there = package(self.before), package(self.now), module.split(".") if module else []
        top = self.place(".".join(was[: len(was) - node.level + 1])).split(".")
        if top != [""] and here[: len(top)] == top and there[: len(top)] == top:
            same = len(os.path.commonprefix([here, there]))
            return "." * (len(here) - same + 1) + ".".join(there[same:])
        source = next((s for s in self.modules.sources if self.before.startswith(s + "/")), None)
        return self.say(module, codegen.module_name(source) + "." if source else "")

    # Input: none
    # Output: list[Edit]
    # Processing: Every edit this file needs: the import statements, the uses of the names they bind, and module names given as text to a loader.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def run(self) -> list[Edit]:
        self.imported = {self.place(p + a.name) for n in self.nodes if isinstance(n, ast.Import) for a in n.names
                         if (p := self.modules.prefix(a.name, self.before)) is not None}
        self.kept: set[str] = set()  # names whose uses stay as they are, since the import keeps the name
        self.plain_import_names()
        self.visit(self.tree, {})
        for node in self.nodes:
            if isinstance(node, ast.Import):
                self.plain_import(node)
            elif isinstance(node, ast.ImportFrom):
                self.from_import(node)
        return self.edits

    # Input: none
    # Output: None
    # Processing: Decide how each "import x" that changes is said: by its new name, or, where that name already means something here or others take the old one from this file, "as" a name of its own.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def plain_import_names(self) -> None:
        from_names = {a.asname or a.name for n in self.nodes if isinstance(n, ast.ImportFrom) for a in n.names}
        from_names |= {a.asname for n in self.nodes if isinstance(n, ast.Import) for a in n.names if a.asname}
        for node in self.nodes:
            for alias in node.names if isinstance(node, ast.Import) else ():
                prefix = self.modules.prefix(alias.name, self.before)
                if prefix is None or alias.asname:
                    continue
                new = self.say(self.place(prefix + alias.name), prefix)
                old_top, new_top = alias.name.split(".")[0], new.split(".")[0]
                if new == alias.name or not new:
                    continue
                if "." not in alias.name and (old_top in self.taken or self.now.endswith("__init__.py")
                                              or self.modules.is_taken(self.module, old_top)):
                    self.kept.add(old_top)
                elif new_top != old_top and (new_top in self.taken | from_names or hasattr(builtins, new_top)):
                    if "." not in alias.name:
                        self.kept.add(old_top)
                    else:
                        free = name = new.replace(".", "_")
                        while free in self.taken | from_names:
                            free += "_"
                        self.said_instead[self.place(prefix + alias.name)] = free if free != name else name

    # Input: node (ast.Import)
    # Output: None
    # Processing: Point one "import a, b" at where each module lives now. "import pkg.x as y" gives y what the package itself calls x, when it has another meaning for that name, so then it is asked for by that name.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def plain_import(self, node: ast.Import) -> None:
        own = {id(a): prefix for a in node.names if a.asname and "." in a.name and (prefix := self.modules.prefix(a.name, self.before)) is not None
               and self.place(prefix + a.name) != prefix + a.name and not self.modules.is_module(*(prefix + a.name).rsplit(".", 1))}
        if own:
            begin, end = _span(node)
            between = "\n" + self.lines[begin[0] - 1][: begin[1]].decode() if not self.lines[begin[0] - 1][: begin[1]].strip() else "; "
            parts = []
            for alias in node.names:
                package, _, leaf = alias.name.rpartition(".")
                if id(alias) in own:
                    parts.append(f"from {self.say(self.place(own[id(alias)] + package), own[id(alias)])} import {leaf} as {alias.asname}")
                else:
                    prefix = self.modules.prefix(alias.name, self.before)
                    name = alias.name if prefix is None else self.say(self.place(prefix + alias.name), prefix)
                    said = alias.asname or (self.said_instead.get(self.place((prefix or "") + alias.name)) if name != alias.name else None)
                    parts.append(f"import {name}" + (f" as {said}" if said else f" as {alias.name}" if alias.name in self.kept and name != alias.name else ""))
            self.edits.extend(_replace(self.lines, begin, end, between.join(parts)))
            return self.also_import(node)
        for alias in node.names:
            prefix = self.modules.prefix(alias.name, self.before)
            if prefix is None:
                continue
            module = self.place(prefix + alias.name)
            new = self.say(module, prefix)
            if new == alias.name or not new:
                continue
            top = alias.name.split(".")[0]
            if alias.asname is None and module in self.said_instead:
                new += f" as {self.said_instead[module]}"
            elif alias.asname is None and "." not in alias.name and top in self.kept:
                new += f" as {top}"
            elif alias.asname is None and new.split(".")[0] != top and top in getattr(self, "still_used", set()):
                new = f"{top}, {new}"  # other uses go through the package this import used to bring in
            (line, start), _ = _span(alias)
            self.edits.append(Edit(line, start, start + len(alias.name.encode()), new))
        self.also_import(node)

    # Input: node (ast.stmt)
    # Output: None
    # Processing: Import, right after a statement, modules its names no longer lead to.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def also_import(self, node: ast.stmt) -> None:
        wanted = sorted(self.extra.get(id(node), ()))
        if wanted:
            (line, start), (last, end) = _span(node)
            lead = self.lines[line - 1][:start]
            between = "\n" + lead.decode() if not lead.strip() else "; "
            self.edits.append(Edit(last, end, end, "".join(f"{between}import {name}" for name in wanted)))

    # Input: node (ast.ImportFrom)
    # Output: None
    # Processing: Point one "from package import a, b" at where each thing it names lives now. A module renamed in place keeps the name the file uses ("a2 as a"); modules that left the package get an import line of their own just before, and the rest of the line, with its brackets and comments, stays. A line that is still right is not touched.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def from_import(self, node: ast.ImportFrom) -> None:
        self.also_import(node)
        old = resolve_from(self.before, node)
        prefix = "" if node.level else self.modules.prefix(old, self.before) if old else None
        if not old or prefix is None:
            return
        package = prefix + old
        home_now = self.place(package)
        homes: list[tuple[str, str]] = []  # for each name: the package it is in now, and how to write it
        for alias in node.names:
            home, leaf = home_now, alias.name
            if alias.name != "*" and self.modules.is_module(package, alias.name):
                home, _, leaf = self.place(f"{package}.{alias.name}").rpartition(".")
            homes.append((home, leaf if leaf == alias.name and not alias.asname else f"{leaf} as {alias.asname or alias.name}"))
        stays = home_now if any(home == home_now for home, _ in homes) else homes[0][0]
        leaving: dict[str, list[str]] = {}
        for home, written in homes:
            if home != stays:
                leaving.setdefault(home, []).append(written)
        name_now, name_before = self.say_from(stays, node, prefix), "." * node.level + (node.module or "")
        renamed = [alias.name for alias, (_, written) in zip(node.names, homes) if written.split(" as ")[0] != alias.name]
        if not leaving and not renamed and name_now == name_before:
            return
        begin, end = _span(node)
        raw = b"".join(self.lines[begin[0] - 1: end[0]])
        alone = not raw[: begin[1]].strip()
        between = "\n" + raw[: begin[1]].decode() if alone else "; "

        # Input: home (str), names (list[str])
        # Output: str
        # Processing: One import statement; a module at the top of the project is imported by its own name.
        # Changed by: Claude Code
        # Date: 2026-12-24
        def statement(home: str, names: list[str]) -> str:
            said = self.say_from(home, node, prefix)
            return f"from {said} import {', '.join(names)}" if said else f"import {', '.join(names)}"

        before = "".join(statement(home, names) + between for home, names in leaving.items())
        gap = rb"(?:[ \t\f]|\\\r?\n)*"  # a statement may go on after a backslash
        header = re.compile(rb"from" + gap + rb"(?:\." + gap + rb")*(?:[\w\x80-\xff]+(?:" + gap + rb"\." + gap + rb"[\w\x80-\xff]+)*)?"
                            + gap + rb"import(?![\w\x80-\xff])").match(raw, begin[1])
        if not name_now or header is None:  # nothing of the line can stay as it is written
            kept = [written for home, written in homes if home == stays]
            self.edits.extend(_replace(self.lines, begin, end, before + statement(stays, kept)))
            return

        # Input: offset (int: into raw)
        # Output: tuple[int, int]
        # Processing: The same place as a (line, byte) pair.
        # Changed by: Claude Code
        # Date: 2026-12-24
        def spot(offset: int) -> tuple[int, int]:
            head = raw[:offset]
            return begin[0] + head.count(b"\n"), offset - (head.rfind(b"\n") + 1)

        if name_now != name_before:
            self.edits.extend(_replace(self.lines, spot(header.start()), spot(header.end()), f"{before}from {name_now} import"))
        elif before:
            self.edits.append(Edit(*begin, begin[1], before))
        spots = [_span(alias) for alias in node.names]
        if leaving and not raw[header.end():].lstrip(b" \t\f\\\r\n").startswith(b"("):
            self.edits.extend(_replace(self.lines, spots[0][0], spots[-1][1], ", ".join(w for home, w in homes if home == stays)))
            return
        for alias, (home, written), (start, stop) in zip(node.names, homes, spots):
            if home == stays:
                if written.split(" as ")[0] != alias.name:
                    self.edits.extend(_replace(self.lines, start, stop, written))
                continue
            row = self.lines[stop[0] - 1]
            comma = re.compile(rb"[ \t]*,[ \t]*").match(row, stop[1])
            cut = comma.end() if comma else stop[1]
            if start[0] == stop[0] and not row[: start[1]].strip() and not row[cut:].strip():
                self.edits.append(Edit(start[0], 0, len(row), ""))  # it had the line to itself
            else:
                self.edits.extend(_replace(self.lines, start, (stop[0], cut), ""))

    # Input: scope (ast.AST: a module, function or class), outer (dict[str, tuple])
    # Output: dict[str, tuple]
    # Processing: What the names imported in a scope stand for: name -> (module by its old place, folders left out in front, whether it is the first part of a full name, the statement); names bound another way hide the outer ones.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def scope(self, scope: ast.AST, outer: dict[str, Any]) -> dict[str, Any]:
        found: dict[str, Any] = {name: None for name in self.others[id(scope)]}
        for node in _own_nodes(scope):
            if isinstance(node, (ast.Global, ast.Nonlocal)):
                found.update({name: outer.get(name) for name in node.names})
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    prefix = self.modules.prefix(alias.name, self.before)
                    if alias.asname:
                        whole = None if prefix is None else prefix + alias.name
                        is_module = whole and ("." not in alias.name or self.modules.is_module(*whole.rsplit(".", 1)))
                        found[alias.asname] = (whole, prefix, False, node) if is_module else None
                    else:
                        top = alias.name.split(".")[0]
                        found[top] = None if prefix is None else (prefix + top, prefix, True, node)
            elif isinstance(node, ast.ImportFrom):
                home = self.modules.home(node, self.before)
                prefix = "" if node.level or not home else home[: len(home) - len(node.module or "")]
                for alias in node.names:
                    is_module = home and alias.name != "*" and self.modules.is_module(home, alias.name)
                    found[alias.asname or alias.name] = (f"{home}.{alias.name}", prefix, False, node) if is_module else None
        return {**outer, **found}

    # Input: node (ast.AST), names (dict[str, tuple])
    # Output: None
    # Processing: Walk the code with what each name stands for at that place, and edit the uses of modules that moved.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def visit(self, node: ast.AST, names: dict[str, Any]) -> None:
        if isinstance(node, ast.Module):
            names = self.scope(node, names)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.annotations(node, names)
            args = node.args
            for part in [*node.decorator_list, *args.defaults, *args.kw_defaults, node.returns,
                         *(a.annotation for a in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg] if a)]:
                if part is not None:
                    self.visit(part, names)
            inner = self.scope(node, {k: v for k, v in names.items() if k != "\0class"} | names.get("\0class", {}))
            for part in node.body:
                self.visit(part, inner)
            return
        elif isinstance(node, ast.ClassDef):
            for part in [*node.decorator_list, *node.bases, *(k.value for k in node.keywords)]:
                self.visit(part, names)
            inner = self.scope(node, names)
            hidden = {k: names.get(k) for k in inner if inner[k] is not names.get(k)}  # a method does not see its class's names
            for part in node.body:
                self.visit(part, {**inner, "\0class": hidden})
            return
        elif isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            first = node.generators[0].iter if hasattr(node, "generators") else None
            if first is not None:
                self.visit(first, names)
            inner = {**names, **{name: None for name in local_names(node)}}
            for part in ast.iter_child_nodes(node):
                for piece in ast.iter_child_nodes(part) if isinstance(part, ast.comprehension) else [part]:
                    if piece is not first:
                        self.visit(piece, inner)
            return
        elif isinstance(node, (ast.Name, ast.Attribute)) and self.use(node, names):
            return
        elif isinstance(node, ast.Call):
            self.loader(node)
        elif isinstance(node, ast.Subscript) and self.is_modules(node.value):  # sys.modules["config"]
            self.named(node.slice)
        elif isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)) and self.is_modules(node.comparators[0]):
            self.named(node.left)
        elif isinstance(node, ast.AnnAssign):
            self.annotations(node, names)
        for part in ast.iter_child_nodes(node):
            self.visit(part, names)

    # Input: node (ast.Name | ast.Attribute), names (dict[str, tuple])
    # Output: bool
    # Processing: Edit one use (config, pkg.alpha.f) whose module moved; False when the node holds something else to look into.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def use(self, node: ast.AST, names: dict[str, Any]) -> bool:
        chain, root = [], node
        while isinstance(root, ast.Attribute):
            chain.append(root)
            root = root.value
        if not isinstance(root, ast.Name):
            return False
        meant = names.get(root.id)
        if not meant or not isinstance(root.ctx, ast.Load):
            return True
        module, prefix, is_plain, statement = meant
        chain.reverse()
        depth = 0
        while depth < len(chain):
            name = chain[depth].attr
            inner = f"{module}.{name}"
            said, itself, _ = self.modules.names(module)
            # A name the package's own code gives a meaning stays valid there, whatever happens to the file.
            if inner not in self.modules.known or (name in said and not (name in itself and self.place(inner) in self.imported)):
                break
            module, depth = inner, depth + 1
        new = self.place(module)
        first = meant[0]
        if is_plain:
            old_text = ".".join([root.id, *(a.attr for a in chain[:depth])])
            text = self.said_instead.get(new) or self.said_under(new) or self.say(new, prefix)
            if depth == 0 and root.id in self.kept:
                text = root.id
            elif root.id in self.kept and new.startswith(self.place(first) + "."):
                text = root.id + new[len(self.place(first)):]
            if text == old_text:
                self.note_use(root.id)
                return True
            if new not in self.imported and not any(m.startswith(new + ".") for m in self.imported) \
                    and text.split(".")[0] != root.id:
                self.extra.setdefault(id(statement), set()).add(text)
        else:
            home = self.place(first)
            if depth == 0 or new == home + module[len(first):]:
                return True
            if new.startswith(home + "."):
                text = root.id + new[len(home):]
            else:
                text = self.say(new, prefix)
                self.extra.setdefault(id(statement), set()).add(text)
        end = _span(chain[depth - 1] if depth else root)[1]
        self.edits.extend(_replace(self.lines, _span(root)[0], end, text))
        return True

    # Input: module (str: new place)
    # Output: str | None
    # Processing: How to say a module inside one that goes by a name of its own here.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def said_under(self, module: str) -> str | None:
        over = next((m for m in self.said_instead if module.startswith(m + ".")), None)
        return self.said_instead[over] + module[len(over):] if over else None

    # Input: name (str)
    # Output: None
    # Processing: Remember that a first part of a full name is still used as it was, so an import has to keep bringing it in.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def note_use(self, name: str) -> None:
        self.__dict__.setdefault("still_used", set()).add(name)

    # Input: node (ast.Call)
    # Output: None
    # Processing: Follow a module named in text for a loader: patch("pkg.orders.total"), import_module("pkg.orders").
    # Changed by: Claude Code
    # Date: 2026-12-24
    def loader(self, node: ast.Call) -> None:
        called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        owner = node.func.value if isinstance(node.func, ast.Attribute) else None
        by_name = {k.arg: k.value for k in node.keywords}
        texts = [*node.args[:2], *[None] * (2 - len(node.args))]
        if self.is_modules(owner):  # sys.modules.get("config"), sys.modules.pop("config")
            self.named(texts[0])
        elif called in LOADERS or called in ("dict", "multiple") and (getattr(owner, "attr", "") or getattr(owner, "id", "")) == "patch":
            first = texts[0] or by_name.get("target") or by_name.get("in_dict") or by_name.get("name")
            if called == "import_module" and isinstance(getattr(first, "value", None), str) and first.value.startswith("."):
                self.named_from(first, texts[1] or by_name.get("package"))
            elif called == "dict" and self.is_modules(first):  # patch.dict(sys.modules, {"config": ...})
                for key in getattr(texts[1] or by_name.get("values"), "keys", None) or []:
                    self.named(key)
            else:
                self.named(first)
        elif called in ("setitem", "delitem") and self.is_modules(texts[0]):
            self.named(texts[1])

    # Input: node (ast.AST | None)
    # Output: bool
    # Processing: Whether it is sys.modules, whose keys are module names.
    # Changed by: Claude Code
    # Date: 2026-12-24
    @staticmethod
    def is_modules(node: ast.AST | None) -> bool:
        return isinstance(node, ast.Attribute) and node.attr == "modules" and getattr(node.value, "id", "") == "sys"

    # Input: text (ast.AST: ".beta"), package (ast.AST | None: what its dots count from)
    # Output: None
    # Processing: Follow a module named from its package, import_module(".beta", "pkg"): with dots while it is still in that package, else by its full name. The package's own name follows too.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def named_from(self, text: ast.AST, package: ast.AST | None) -> None:
        said, dots = getattr(package, "value", None), len(text.value) - len(text.value.lstrip("."))
        own = getattr(package, "id", "") == "__package__"
        if own:
            said = self.module if self.before.endswith("__init__.py") else self.module.rpartition(".")[0]
        if not isinstance(said, str) or not said:
            return
        prefix = self.modules.prefix(said, self.before)
        if prefix is None:
            return
        parts = (prefix + said).split(".")
        base = ".".join(parts[: len(parts) - dots + 1])
        if not base or dots > len(parts):
            return
        new_base, new = self.place(base), self.place(f"{base}{'.' if text.value[dots:] else ''}{text.value[dots:]}")
        written = "." * dots + new[len(new_base) + 1:] if new == new_base or new.startswith(new_base + ".") else new
        if written != text.value:
            self.inside_text(text, [(0, len(text.value.encode()), written)])
        if not own:
            self.named(package)

    # Input: node (ast.AST | None)
    # Output: None
    # Processing: Follow the module a text names, or the module of the thing it names ("pkg.alpha.D").
    # Changed by: Claude Code
    # Date: 2026-12-24
    def named(self, node: ast.AST | None) -> None:
        value = node.value if isinstance(node, ast.Constant) else None
        if not isinstance(value, str) or not re.fullmatch(r"[^\W\d]\w*(?:\.[^\W\d]\w*)*", value):
            return
        parts = value.split(".")
        for size in range(len(parts), 0, -1):
            name = ".".join(parts[:size])
            prefix = self.modules.prefix(name, self.before)
            if prefix is not None:
                new = self.say(self.place(prefix + name), prefix)
                if new and new != name:
                    self.inside_text(node, [(0, len(name.encode()), new)])
                return

    # Input: node (ast.Constant), changes (list[tuple[int, int, str]]: start and end byte in the text, new text)
    # Output: None
    # Processing: Edit inside a text written plainly on one line.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def inside_text(self, node: ast.Constant, changes: list[tuple[int, int, str]]) -> None:
        (line, start), (last, end) = _span(node)
        written, value = self.lines[line - 1][start:end], node.value.encode()
        at = written.find(value)
        if line == last and at > 0 and written[:at].strip(b"rRuU") in (b'"', b"'", b'"""', b"'''"):
            self.edits.extend(Edit(line, start + at + a, start + at + b, text) for a, b, text in changes)

    # Input: node (ast.AST), names (dict[str, tuple])
    # Output: None
    # Processing: Follow the modules in types written as text: def f(x: "pkg.orders.Cart").
    # Changed by: Claude Code
    # Date: 2026-12-24
    def annotations(self, node: ast.AST, names: dict[str, Any]) -> None:
        if isinstance(node, ast.AnnAssign):
            types = [node.annotation]
        else:
            args = node.args
            types = [node.returns, *(a.annotation for a in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg] if a)]
        for text in (n for t in types if t is not None for n in ast.walk(t) if isinstance(n, ast.Constant) and isinstance(n.value, str)):
            try:
                inner = ast.parse(text.value, mode="eval").body
            except (SyntaxError, ValueError):
                continue
            kept, self.edits = self.edits, []
            self.visit(inner, names)
            found, self.edits = self.edits, kept
            if all(e.line == 1 for e in found):
                self.inside_text(text, [(e.start, e.end, e.text) for e in found])


# Input: text (str), path_now (str), path_before (str), moves (dict[str, str]), modules (Modules | None: the project before the move; without it a name counts as a module when it is one that moved)
# Output: str
# Processing: Fix a Python file's imports, and its uses of what they import, after modules moved (module name -> module name).
# Changed by: Claude Code
# Date: 2026-12-24
def rewrite_python_imports(text: str, path_now: str, path_before: str, moves: dict[str, str], modules: Modules | None = None) -> str:
    """Imports of a moved module are pointed at its new name. When this file itself moved, its relative imports are
    written for its new place: with dots while they stay in the same package, else by the full name. Anything that is
    still right is left as it is written."""
    mark, body = ("\ufeff", text[1:]) if text.startswith("\ufeff") else ("", text)
    if modules is None:
        modules = Modules({**{old.replace(".", "/") + ".py": "" for old in moves}, path_before: body})
    try:
        edits = _Rewrite(body, path_now, path_before, moves, modules).run()
    except (SyntaxError, ValueError):
        return text
    return mark + apply_edits(body, edits)


# Input: text (str), path_now (str), path_before (str), file_moves (dict[str, str]), exists (Callable)
# Output: str
# Processing: Fix a JS/TS file's relative import paths after files moved.
# Changed by: Sourish
# Date: 2026-10-22
def rewrite_js_imports(text: str, path_now: str, path_before: str, file_moves: dict[str, str], exists) -> str:
    """``exists(path)`` says whether a project file exists (after the move)."""
    self_moved = path_now != path_before

    # Input: match (re.Match)
    # Output: str
    # Processing: The import with its path recomputed, or unchanged.
    # Changed by: Sourish
    # Date: 2026-10-22
    def fix(match: re.Match) -> str:
        spec = match.group(2)
        base = os.path.normpath(os.path.join(os.path.dirname(path_before), spec)).replace(os.sep, "/")
        for ext in JS_EXTENSIONS:
            old_target = base + ext
            if old_target in file_moves:
                new_target = file_moves[old_target]
            elif self_moved and exists(old_target):
                new_target = old_target
            else:
                continue
            rel = os.path.relpath(new_target, os.path.dirname(path_now) or ".").replace(os.sep, "/")
            if ext and rel.endswith(ext):
                rel = rel[: -len(ext)]  # keep the import written the way it was
            rel = rel if rel.startswith(".") else "./" + rel
            return match.group(1) + rel + match.group(3)
        return match.group(0)

    return JS_SPEC.sub(fix, text)


# Input: text (str), path_now (str), path_before (str), file_moves (dict[str, str]), exists (Callable)
# Output: str
# Processing: Fix the scripts and style sheets a page loads, and the imports in its own scripts, after files moved. A name written without "./" stays that way.
# Changed by: Claude Code
# Date: 2026-12-24
def rewrite_html_links(text: str, path_now: str, path_before: str, file_moves: dict[str, str], exists) -> str:
    # Input: match (re.Match)
    # Output: str
    # Processing: The tag with its path recomputed, or unchanged.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def fix(match: re.Match) -> str:
        said = match.group(2)
        was = os.path.normpath(os.path.join(os.path.dirname(path_before), said)).replace(os.sep, "/")
        now = file_moves.get(was) or (was if path_now != path_before and exists(was) else None)
        if now is None:
            return match.group(0)
        rel = os.path.relpath(now, os.path.dirname(path_now) or ".").replace(os.sep, "/")
        return match.group(1) + (f"./{rel}" if said.startswith(".") and not rel.startswith(".") else rel) + match.group(3)

    return rewrite_js_imports(HTML_SPEC.sub(fix, text), path_now, path_before, file_moves, exists)
