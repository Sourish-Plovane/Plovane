"""
Input: A project root and one source file inside it
Output: The file's functions and classes (name, signature, line range, first doc line, methods), which call which,
  and which are entry points (exported, registered by a decorator, run under __main__, or used by other files)
Processing: The outline comes from ml.serving.outline.outline_file. For languages whose outline is flat (JavaScript,
  C and the like) an item inside a class's line range becomes one of its methods, and items inside a function's
  range are dropped. Python calls come from its syntax tree (name(), self.name, Class.name and functions handed on
  as values; strings and docstrings never count). Other languages are matched by name: a function's lines that say
  `other(` call `other`, with JavaScript/TypeScript strings, regexes and comments blanked first by outline.js_code.
  A function holding nested functions keeps the calls on its own lines. Entry points: Python __all__, decorated
  defs and names used under `if __name__ == "__main__"`; JavaScript export / module.exports / window.X = {...};
  and, for both, public names another project file of the same language uses (a file that names this module).
  Objective-C (.m, .mm, an ObjC .h) and Swift files come from backend.whiteboard.native_scan instead: methods by
  selector, init and computed properties, their calls and RCT_EXPORT_METHOD entries. Kotlin/Java/Swift declarations
  the outline keeps whole (enum X, object X, companion object, data class X, protocol X) are classes named X, so their
  methods nest inside them.
  Used by GET /api/v1/whiteboard/code/functions, the whiteboard's last zoom level (a file's functions as cards).
Changed by: Claude Opus 5.5
Date: 2026-12-22
"""
from __future__ import annotations

import ast
import os
import re
import time
from pathlib import Path
from typing import Any

NAME = re.compile(r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:(?:def|class|struct|interface|type|function\*?|fn|func|fun|const|let|var)\s+)?\*?\s*([A-Za-z_$][\w$]*)")
COMMENT = ("#", "//", "/*", "*", "--")
# Kotlin/Swift/Java type declarations the outline keeps whole: "enum Kind", "enum class Kind", "data class Item(",
# "sealed interface R", "object Log", "companion object", "protocol P", "extension View", "record Point(".
DECLARED = re.compile(r"^(?:(?:public|private|internal|protected|open|final|sealed|data|inner|abstract|annotation|enum|value|static)\s+)*"
                      r"(?:(?:class|interface|enum|object|protocol|extension|record|actor|trait)\s+([A-Za-z_$][\w$]*)|companion\s+object(?:\s+([A-Za-z_$][\w$]*))?\b)")
MAX_TEXT = 400_000
METHOD = re.compile(r"^([ \t]+)(?:(?:static|async|get|set|public|private|protected|readonly|override)\s+)*\*?\s*(#?[A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::[^{]+)?\{")
NOT_METHODS = {"if", "for", "while", "switch", "catch", "function", "return", "with", "else"}
PLAIN_DECORATORS = {"property", "staticmethod", "classmethod", "abstractmethod", "cached_property", "wraps", "cache",
                    "lru_cache", "overload", "override", "setter", "getter", "deleter", "dataclass", "contextmanager",
                    "asynccontextmanager", "total_ordering", "singledispatch", "final"}
FAMILIES = {"python": (".py",), "javascript": (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"),
            "typescript": (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")}
NATIVE_SUFFIXES = (".m", ".mm", ".h", ".swift")  # read by native_scan, not the outline
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "dist", "build", ".venv", "venv", ".next", "vendor", ".plovane"}
MAX_FILES = 4000          # other files read when looking for outside users of a file's functions
MAX_FILE_BYTES = 400_000
SCAN_TTL = 20.0           # seconds a project's file list is reused
_scans: dict[str, tuple[float, list[Path]]] = {}


# Input: sig (str)
# Output: str
# Processing: The declared name in an outline signature: "def load(path)" -> load, "class Board" -> Board, "go = () =>" -> go, "set cursorStyle(v)" -> cursorStyle, "enum Kind" / "object Log" / "data class Item(" -> the name, "companion object" -> Companion.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def name_of(sig: str) -> str:
    sig = re.sub(r"^(?:(?:static|get|set|async|abstract)\s+)+(?=[#A-Za-z_$])", "", sig.strip())  # set cursorStyle(v) -> cursorStyle
    kind = DECLARED.match(sig)
    if kind:  # Kotlin, Swift and Java declarations the outline keeps with their keywords
        return kind.group(1) or kind.group(2) or "Companion"
    m = NAME.match(sig)
    return m.group(1) if m else sig.split("(")[0].strip()[:40]


# Input: sig (str)
# Output: bool
# Processing: Whether a signature declares a class (or struct, interface, type, enum, Kotlin object or companion object, Swift protocol or extension).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def is_class(sig: str) -> bool:
    sig = sig.strip()
    return bool(re.match(r"^(?:export\s+)?(?:default\s+)?(?:abstract\s+)?(class|struct|interface|type)\b", sig)
                or DECLARED.match(sig))


# Input: item (dict[str, Any])
# Output: dict[str, Any]
# Processing: One outline item as a card's data: name, kind, signature, lines and its first doc line.
# Changed by: Claude
# Date: 2026-12-22
def card_of(item: dict[str, Any]) -> dict[str, Any]:
    out = {"name": name_of(item["sig"]), "kind": "class" if is_class(item["sig"]) else "function",
           "sig": item["sig"], "lines": list(item["lines"])}
    if item.get("doc"):
        out["doc"] = item["doc"]
    return out


# Input: items (list[dict[str, Any]])
# Output: list[dict[str, Any]]
# Processing: Top-level cards; an item inside a class's lines becomes its method, one inside a function's lines is dropped.
# Changed by: Claude
# Date: 2026-12-22
def nest(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    top: list[dict[str, Any]] = []
    for item in sorted(items, key=lambda i: (i["lines"][0], -i["lines"][1])):
        card = card_of(item)
        if item.get("members"):
            card["members"] = [card_of(m) for m in item["members"]]
        holder = next((t for t in reversed(top) if t["lines"][0] < card["lines"][0] <= t["lines"][1]), None)
        if holder is None:
            top.append(card)
        elif holder["kind"] == "class":
            holder.setdefault("members", []).append(card)
    return top


# Input: lines (list[str]), card (dict[str, Any])
# Output: list[dict[str, Any]]
# Processing: Methods of a JavaScript/TypeScript class (its outline lists none): "name(...) {" lines one indent in; each ends before the next.
# Changed by: Claude
# Date: 2026-12-22
def class_methods(lines: list[str], card: dict[str, Any]) -> list[dict[str, Any]]:
    start, end = card["lines"]
    found = []
    for number in range(start + 1, end):
        m = METHOD.match(lines[number - 1])
        if m and m.group(2) not in NOT_METHODS and len(m.group(1).expandtabs(4)) <= 8:
            found.append({"name": m.group(2), "kind": "function", "sig": lines[number - 1].strip().rstrip("{").strip()[:160],
                          "lines": [number, number]})
    for i, item in enumerate(found):
        item["lines"][1] = (found[i + 1]["lines"][0] - 1) if i + 1 < len(found) else max(item["lines"][0], end - 1)
    return found


# Input: lines (list[str]), cards (list[dict[str, Any]])
# Output: list[dict[str, Any]]
# Processing: Calls between the cards by name (name(, self.name, name.bind, a name passed as an argument): {from, to, count}.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def calls_among(lines: list[str], cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    leaves: list[tuple[str, str | None, dict[str, Any]]] = []
    for c in cards:
        if c.get("members"):
            leaves += [(f"{c['name']}.{m['name']}", c["name"], m) for m in c["members"]]
            if c["kind"] != "class":  # a function holding nested functions: its own lines call too
                leaves.append((c["name"], None, c))
        else:
            leaves.append((c["name"], None, c))
    by_name: dict[str, list[tuple[str, str | None]]] = {}
    for c in cards:
        by_name.setdefault(c["name"], []).append((c["name"], None))
        for m in c.get("members", []):
            by_name.setdefault(m["name"], []).append((f"{c['name']}.{m['name']}", c["name"]))
    names = [n for n in by_name if len(n) > 1]
    if not names:
        return []
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    # name( is a call; self.name / this.name without ( hands a method on (Thread(target=self.loop)), which counts too.
    # name.bind(…) / name.call(…) and a bare name passed as an argument (on("x", name)) hand a function on as well.
    pattern = re.compile(r"(?<![\w$])(" + alts + r")\s*\(|(?<![\w$])(?:self|this|cls)\.(" + alts + r")\b"
                         r"|(?<![\w$.])(" + alts + r")(?=\.(?:bind|call|apply)\b)|[(,]\s*(" + alts + r")\s*(?=[),])")
    counts: dict[tuple[str, str], int] = {}
    for qual, owner, card in leaves:
        start, end = card["lines"]
        inner = {n for m in (card.get("members") or []) if "." not in qual
                 for n in range(m["lines"][0], m["lines"][1] + 1)}  # a holder's nested functions speak for themselves
        for number, text in enumerate(lines[start - 1:end], start):  # the def line too: a one-line function calls there
            if number in inner or text.lstrip().startswith(COMMENT):
                continue
            for m in pattern.finditer(text):
                options = by_name[m.group(1) or m.group(2) or m.group(3) or m.group(4)]
                target = (next((q for q, o in options if o == owner and owner), None)
                          or next((q for q, o in options if o is None), None)
                          or (options[0][0] if len(options) == 1 else None))
                if target and target != qual:
                    counts[(qual, target)] = counts.get((qual, target), 0) + 1
    return [{"from": a, "to": b, "count": n} for (a, b), n in sorted(counts.items())]


# Input: body (list[ast.stmt])
# Output: list[ast.AST]
# Processing: The definitions in one body, looking inside if/try/with/for/while blocks (as the outline does) but not into functions.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def py_defs(body: list[ast.stmt]) -> list[ast.AST]:
    out: list[ast.AST] = []
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append(node)
        elif isinstance(node, (ast.If, ast.Try, ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)) \
                or type(node).__name__ == "TryStar":
            for field in ("body", "orelse", "finalbody"):
                out += py_defs(getattr(node, field, None) or [])
            for handler in getattr(node, "handlers", []):
                out += py_defs(handler.body)
    return out


# Input: node (ast.AST)
# Output: str
# Processing: A decorator's bare name: @app.route("/x") -> route, @_command("help") -> _command, @functools.wraps(f) -> wraps.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def decorator_name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


# Input: node (ast.If)
# Output: bool
# Processing: Whether a module-level if is `if __name__ == "__main__":`.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def is_main_guard(node: ast.AST) -> bool:
    test = getattr(node, "test", None)
    return (isinstance(node, ast.If) and isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
            and test.left.id == "__name__" and any(isinstance(c, ast.Constant) and c.value == "__main__"
                                                   for c in test.comparators))


# Input: text (str), cards (list[dict[str, Any]])
# Output: tuple[list[dict[str, Any]], dict[str, str]] | None
# Processing: Python calls between the cards from the syntax tree ({from, to, count}), and entry reasons found in the file itself (__all__, a registering decorator, use under __main__); None when the file does not parse.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def py_calls(text: str, cards: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    by_name: dict[str, list[tuple[str, str | None]]] = {}
    for c in cards:
        by_name.setdefault(c["name"], []).append((c["name"], None))
        for m in c.get("members", []):
            by_name.setdefault(m["name"], []).append((f"{c['name']}.{m['name']}", c["name"]))
    classes = {c["name"] for c in cards if c["kind"] == "class"}
    leaves: dict[int, tuple[str, str | None]] = {}  # def line -> (qualified name, owning class)
    for c in cards:
        if c["kind"] == "class":
            for m in c.get("members", []):
                leaves[m["lines"][0]] = (f"{c['name']}.{m['name']}", c["name"])
        else:
            leaves[c["lines"][0]] = (c["name"], None)
    entry: dict[str, str] = {}

    # Input: node (ast.AST), owner (str | None)
    # Output: str | None
    # Processing: The card a name or attribute points at: a top-level name, self.x / cls.x in its class, Class.x.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def target(node: ast.AST, owner: str | None) -> str | None:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            return next((q for q, o in by_name.get(node.id, []) if o is None), None)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            options = by_name.get(node.attr, [])
            base = node.value.id
            if base in ("self", "cls") and owner:
                own = next((q for q, o in options if o == owner), None)
                inherited = [q for q, o in options if o is not None]
                return own or (inherited[0] if len(inherited) == 1 else None)
            if base in classes:
                return next((q for q, o in options if o == base), None)
        return None

    # Input: node (ast.AST), owner (str | None), skip (bool)
    # Output: list[str]
    # Processing: Every card a subtree points at, not going into another card's own def.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def refs(node: ast.AST, owner: str | None, skip: bool = True) -> list[str]:
        out: list[str] = []
        stack = [node]
        while stack:
            cur = stack.pop()
            if skip and cur is not node and isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and cur.lineno in leaves:
                continue
            hit = target(cur, owner)
            if hit:
                out.append(hit)
            stack.extend(ast.iter_child_nodes(cur))
        return out

    counts: dict[tuple[str, str], int] = {}
    seen: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno in leaves \
                and node.lineno not in seen:
            seen.add(node.lineno)
            qual, owner = leaves[node.lineno]
            body = ast.Module(body=node.body, type_ignores=[])
            for hit in refs(body, owner):
                if hit != qual:
                    counts[(qual, hit)] = counts.get((qual, hit), 0) + 1
            marks = [decorator_name(d) for d in node.decorator_list]
            marks = [d for d in marks if d and d not in PLAIN_DECORATORS]
            if marks:
                entry[qual] = f"registered by @{marks[0]}"
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets) \
                and isinstance(node.value, (ast.List, ast.Tuple)):
            for el in node.value.elts:
                if isinstance(el, ast.Constant) and isinstance(el.value, str) and el.value in by_name:
                    entry.setdefault(el.value, "exported")
        elif is_main_guard(node):
            for hit in refs(ast.Module(body=node.body, type_ignores=[]), None):
                entry.setdefault(hit, "run as a script")
    return [{"from": a, "to": b, "count": n} for (a, b), n in sorted(counts.items())], entry


# Input: code (str: JavaScript with strings and comments blanked), start (int: index of an opening brace)
# Output: list[str]
# Processing: The names an object literal hands out: {a, b: c, d() {...}, ...e} -> a, c, d (a value that is a name, else the key).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def object_names(code: str, start: int) -> list[str]:
    depth, top, i = 0, [], start
    while i < len(code):
        ch = code[i]
        if ch in "{([":
            depth += 1
            if depth == 1:
                i += 1
                continue
        elif ch in "})]":
            depth -= 1
            if depth == 0:
                break
        if depth == 1:
            top.append(ch)
        i += 1
    names = []
    for part in "".join(top).split(","):
        part = part.strip()
        if not part or part.startswith("..."):
            continue
        key, _, value = part.partition(":")
        word = re.match(r"\s*(?:async\s+)?\*?\s*([A-Za-z_$][\w$]*)", value if value.strip() else key)
        if word:
            names.append(word.group(1))
    return names


# Input: code (str: a JavaScript/TypeScript file with strings and comments blanked by outline.js_code)
# Output: set[str]
# Processing: Names the file exports: export function/class/const x, export {a, b as c}, export default x, module.exports = {...} or = name (a const object of that name counts), exports.x = and window/root/globalThis.X = {...}.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_exports(code: str) -> set[str]:
    out = set(re.findall(r"\bexport\s+(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?"
                         r"(?:function\s*\*?|class|const|let|var|enum|interface|type|namespace)\s+([A-Za-z_$][\w$]*)", code))
    for m in re.finditer(r"\bexport\s*\{", code):
        out.update(object_names(code, m.end() - 1))  # export {b as c}: b is the name in this file
    for m in re.finditer(r"\bexport\s+default\s+([A-Za-z_$][\w$]*)\s*[;\n]", code):
        out.add(m.group(1))
    out.update(re.findall(r"\b(?:module\.)?exports\.([A-Za-z_$][\w$]*)\s*=", code))
    holders = []
    for m in re.finditer(r"\bmodule\.exports\s*=\s*(\{|[A-Za-z_$][\w$]*)", code):
        if m.group(1) == "{":
            out.update(object_names(code, m.end() - 1))
        else:
            out.add(m.group(1))
            holders.append(m.group(1))
    for m in re.finditer(r"\b(?:window|root|globalThis|self)\.[A-Za-z_$][\w$]*\s*=\s*(?:Object\.assign\(([^;{]*)\{|\{)", code):
        out.update(object_names(code, m.end() - 1))
    for m in re.finditer(r"\b(?:window|root|globalThis|self)\.[A-Za-z_$][\w$]*\s*=\s*Object\.assign\(([^;)]*)\)", code):
        holders += re.findall(r"[A-Za-z_$][\w$]*", m.group(1))
    for name in holders:
        m = re.search(rf"\b(?:const|let|var)\s+{re.escape(name)}\s*=\s*\{{", code)
        if m:
            out.update(object_names(code, m.end() - 1))
    return out


# Input: root (Path), language (str)
# Output: list[Path]
# Processing: The project's source files of a language family (skipping vendored folders and generated build output), reused for 20 s.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def project_files(root: Path, language: str) -> list[Path]:
    from backend.whiteboard.store import BUILD_DIRS, is_build_output

    key = f"{root}|{language}"
    hit = _scans.get(key)
    if hit and time.monotonic() - hit[0] < SCAN_TTL:
        return hit[1]
    suffixes = FAMILIES.get(language, ())
    found: list[Path] = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in sorted(dirs) if not d.startswith(".") and (
            d not in SKIP_DIRS or (d in BUILD_DIRS and not is_build_output(folder, d, root)))]
        found += [Path(folder) / f for f in sorted(files) if f.endswith(suffixes)]
        if len(found) >= MAX_FILES:
            break
    _scans[key] = (time.monotonic(), found[:MAX_FILES])
    return _scans[key][1]


# Input: body (str: another file), stem (str: this module's file name without extension), language (str)
# Output: tuple[set[str], set[str]] | None
# Processing: How another file imports this module: (names it imports by name, aliases it uses as `alias.name`), or None when it does not import it. Python: from a.stem import x, y / from a import stem / import a.stem as m. JavaScript: import {x} / import m / import * as m from '…/stem(.js)', and require('…/stem') into {x} or m.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def imports_of(body: str, stem: str, language: str) -> tuple[set[str], set[str]] | None:
    named: set[str] = set()
    aliases: set[str] = set()
    s = re.escape(stem)
    if language == "python":
        for m in re.finditer(rf"^\s*from\s+[\w.]*?\b{s}\s+import\s+(\([^)]*\)|[^\n]+)", body, re.M):
            for part in m.group(1).strip("()").split(","):
                words = part.split()
                if words:
                    named.add(words[0])
        for m in re.finditer(rf"^\s*from\s+[\w.]+\s+import\s+(\([^)]*\)|[^\n]+)", body, re.M):
            for part in m.group(1).strip("()").split(","):
                words = part.split()
                if words and words[0] == stem:
                    aliases.add(words[-1])
        for m in re.finditer(rf"^\s*import\s+([\w.]*\b{s})(?:\s+as\s+(\w+))?\s*$", body, re.M):
            aliases.add(m.group(2) or m.group(1))
    else:
        source = rf"""['"][^'"]*?\b{s}(?:\.[cm]?[jt]sx?)?['"]"""
        for m in re.finditer(rf"\bimport\s+([^;]*?)\s+from\s+{source}", body):
            clause = m.group(1)
            for inner in re.findall(r"\{([^}]*)\}", clause):
                named.update(p.split()[0] for p in inner.split(",") if p.split())
            outer = re.sub(r"\{[^}]*\}", "", clause)
            aliases.update(re.findall(r"(?:\*\s+as\s+)?([A-Za-z_$][\w$]*)", outer))
        for m in re.finditer(rf"(?:const|let|var)\s+(\{{[^}}]*\}}|[A-Za-z_$][\w$]*)\s*=\s*require\(\s*{source}\s*\)", body):
            if m.group(1).startswith("{"):
                named.update(p.split(":")[0].strip() for p in m.group(1).strip("{}").split(",") if p.strip())
            else:
                aliases.add(m.group(1))
    return (named, aliases) if named or aliases else None


# Input: root (Path), file (Path), language (str), cards (list[dict[str, Any]])
# Output: dict[str, int]
# Processing: For each public name in the file ("name", or "Class.method" as ".method" in a file that imports the class), how many other project files that import this module use it (imported by name or called as alias.name).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def outside_users(root: Path, file: Path, language: str, cards: list[dict[str, Any]]) -> dict[str, int]:
    if language not in FAMILIES:
        return {}
    stem = file.stem
    public = lambda n: not n.startswith(("_", "#"))  # noqa: E731
    tops = {c["name"] for c in cards if public(c["name"])}
    methods = [(c["name"], m["name"]) for c in cards if c["kind"] == "class"
               for m in c.get("members", []) if public(m["name"]) and m["name"] != "constructor"]
    if not tops and not methods:
        return {}
    counts: dict[str, int] = {}
    for other in project_files(root, language):
        if other == file:
            continue
        try:
            if other.stat().st_size > MAX_FILE_BYTES:
                continue
            body = other.read_text(errors="replace")
        except OSError:
            continue
        if stem not in body:
            continue
        found = imports_of(body, stem, language)
        if not found:
            continue
        named, aliases = found
        used = named & tops
        for alias in aliases:
            used |= set(re.findall(rf"(?<![\w$.]){re.escape(alias)}\.([A-Za-z_$][\w$]*)", body)) & tops
        for owner, method in methods:
            if (owner in named or aliases) and re.search(rf"\.{re.escape(method)}\s*\(", body):
                used.add(f"{owner}.{method}")
        for n in used:
            counts[n] = counts.get(n, 0) + 1
    return counts


# Input: cards (list[dict[str, Any]]), reasons (dict[str, str]), users (dict[str, int])
# Output: None
# Processing: Marks cards in place: "public" (no leading _ or #) and "entry" (why it is a way into the file), and "used_by" (how many other files use it); a class is an entry when it or any of its methods is.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def mark_entries(cards: list[dict[str, Any]], reasons: dict[str, str], users: dict[str, int]) -> None:
    for c in cards:
        for qual, card in [(c["name"], c)] + [(f"{c['name']}.{m['name']}", m) for m in c.get("members", [])]:
            card["public"] = not card["name"].startswith(("_", "#"))
            why = reasons.get(qual)
            if users.get(qual):
                card["used_by"] = users[qual]
                why = why or f"used by {users[qual]} other file{'s' if users[qual] > 1 else ''}"
            if why:
                card["entry"] = why
        if c["kind"] == "class" and not c.get("entry") and any(m.get("entry") for m in c.get("members", [])):
            c["entry"] = "its methods are used by other files"


# Input: file (Path)
# Output: tuple[str, dict[str, Any]] | None
# Processing: (text, native_scan result) for an Objective-C (.m, .mm, an ObjC .h) or Swift file, else None (a file too big to scan is None too).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def scan_native(file: Path) -> tuple[str, dict[str, Any]] | None:
    from backend.whiteboard.native_scan import scan

    if file.suffix.lower() not in NATIVE_SUFFIXES:
        return None
    try:
        if file.stat().st_size > MAX_TEXT:
            return None
        text = file.read_text(errors="replace")
    except OSError:
        return None
    found = scan(file.name, text)
    return (text, found) if found is not None else None


# Input: root (Path), rel (str)
# Output: dict[str, Any]
# Processing: A file's function cards (with entry points marked), the calls between them and its text (for the comment above each def), or an error.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def file_functions(root: Path, rel: str) -> dict[str, Any]:
    from ml.serving.outline import outline_file

    base = Path(root).resolve()
    found = (base / (rel or "").strip().lstrip("/")).resolve()
    if not found.is_relative_to(base) or not rel.strip():
        return {"error": "INVALID_ARGS", "message": f"{rel!r} is not a file in the project"}
    if not found.is_file():
        return {"error": "NOT_FOUND", "message": f"no file {rel!r} in the project"}
    path = found.relative_to(base).as_posix()
    native = scan_native(found)
    if native is not None:  # Objective-C and Swift: the whiteboard's own scanner (methods by selector, init, computed properties)
        text, scanned = native
        mark_entries(scanned["items"], scanned["reasons"], {})
        return {"file": path, "language": scanned["language"], "lines": text.count("\n") + 1, "items": scanned["items"],
                "calls": scanned["calls"], "text": text if len(text) <= MAX_TEXT else ""}
    outline = outline_file(found)
    if outline.get("error"):
        return {"file": path, "language": None, "items": [], "calls": [], "text": "", "note": outline["error"]}
    text = found.read_text(errors="replace")
    lines = text.splitlines()
    cards = nest(outline.get("items") or [])
    if outline.get("language") in ("javascript", "typescript"):
        for card in cards:
            if card["kind"] == "class" and not card.get("members"):
                card["members"] = class_methods(lines, card) or card.pop("members", None) or []
                if not card["members"]:
                    card.pop("members")
    language = outline.get("language")
    reasons: dict[str, str] = {}
    found_py = py_calls(text, cards) if language == "python" else None
    if found_py is not None:
        calls, reasons = found_py
    elif language in ("javascript", "typescript"):
        from ml.serving.outline import js_code

        code = js_code(text, quotes=True)
        calls = calls_among(code.splitlines(), cards)
        exported = js_exports(code)
        reasons = {c["name"]: "exported" for c in cards if c["name"] in exported}
    else:
        calls = calls_among(lines, cards)
    mark_entries(cards, reasons, outside_users(base, found, language or "", cards))
    out = {"file": path, "language": language, "lines": outline.get("lines"), "items": cards,
           "calls": calls, "text": text if len(text) <= MAX_TEXT else ""}
    if outline.get("about"):
        out["about"] = outline["about"]
    return out
