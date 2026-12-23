"""A compact outline of code: what each function and class is, without its body.

An agent looking for where something happens usually reads whole files. The
outline gives every definition's signature, first doc line and line range,
so the agent reads one outline and then only the lines it needs
(``read_lines``). Python is parsed with ``ast``; every other language with
declaration patterns, which is enough to locate code: JavaScript, TypeScript,
C, C++, CUDA, Java, C#, Dart, Go, Rust, Kotlin, Swift, Scala, PHP (braces), and
Ruby and Lua (``end``).
"""

from __future__ import annotations

import ast
import difflib
import re
from pathlib import Path
from typing import Any

LANGUAGES = {".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript",
             ".cjs": "javascript", ".ts": "typescript", ".tsx": "typescript", ".cpp": "cpp", ".cc": "cpp",
             ".cxx": "cpp", ".hpp": "cpp", ".h": "cpp", ".cu": "cuda", ".cuh": "cuda",
             ".c": "c", ".java": "java", ".cs": "csharp", ".dart": "dart", ".go": "go", ".rs": "rust",
             ".kt": "kotlin", ".kts": "kotlin", ".swift": "swift", ".scala": "scala", ".php": "php",
             ".rb": "ruby", ".lua": "lua"}
KEYWORD_LANGUAGES = {"go", "rust", "kotlin", "swift", "scala", "php", "ruby", "lua"}
"""Languages that declare a function with a keyword (func, fn, fun, def, function)."""
C_LIKE_LANGUAGES = {"c", "java", "csharp", "dart"}
"""Languages that declare a function as ``type name(args) {``, like C."""
END_LANGUAGES = {"ruby", "lua"}
"""Languages whose blocks close with ``end`` rather than a brace."""


# Input: path (str)
# Output: str | None
# Processing: The outline language for a file name, from its extension.
# Changed by: Claude Code
# Date: 2026-12-15
def language_for_path(path: str) -> str | None:
    return LANGUAGES.get(Path(path).suffix.lower())

SKIP_DIRS = {"node_modules", ".git", "__pycache__", "dist", "build", ".venv", "venv", ".next", "vendor"}
CPP = re.compile(
    r"^(?P<indent>[ \t]*)(?:template\s*<[^>]*>\s*)?(?:(?:static|inline|virtual|constexpr|__global__|__device__|__host__)\s+)*"
    r"(?:class|struct)\s+(?P<cls>\w+)(?![^;{]*;)"
    r"|^(?P<indent2>[ \t]*)(?:(?:static|inline|virtual|constexpr|__global__|__device__|__host__|template\s*<[^>]*>)\s+)*"
    r"[\w:<>,*&\s]+?\b(?P<fn>~?\w+(?:::\w+)*)\s*(?P<fargs>\([^;{}]*\))\s*(?:const\s*)?(?:noexcept\s*)?\{", re.M)
CPP_NOT_FN = {"if", "for", "while", "switch", "return", "catch", "sizeof", "else", "new", "throw", "using",
              "lock", "foreach", "synchronized", "fixed", "when", "case", "do", "try"}
MODIFIERS = (r"(?:(?:pub(?:\([^)]*\))?|public|private|protected|internal|open|override|static|final|abstract|async|"
             r"unsafe|const|extern(?:[ \t]+\"C\")?|inline|suspend|operator|infix|tailrec|data|sealed|mutating|"
             r"fileprivate|export|default|readonly|local|implicit|lazy|nonmutating|convenience|required|inner|"
             r"enum|value|annotation|"
             r"@\w+(?:\([^)\n]*\))?)[ \t]+)*")
"""Words that may come before a declaration on its own line (an annotation on the line above is not part of it)."""
GENERIC = r"<(?:[^<>()\n]|<(?:[^<>()\n]|<[^<>()\n]*>)*>)*>"
"""Type parameters, nested up to three deep (``<T : Comparable<T>>``)."""
ARGS = r"\((?:[^;{}()]|\((?:[^;{}()]|\([^;{}()]*\))*\))*\)"
"""An argument list with parentheses nested up to three deep (``key: (User) -> T``, ``= new()``)."""
KEYWORD = re.compile(
    r"^(?P<indent>[ \t]*)" + MODIFIERS + r"(?:"
    r"(?:func|fn|fun|function|def)\s+(?:\([^)]*\)\s*)?(?:" + GENERIC + r"\s*)?"
    r"(?P<fn>(?:[\w<>?]+\.|self\.)?[A-Za-z_][\w]*[!?=]?)\s*(?:" + GENERIC + r"|\[[^\]\n]*\])?\s*(?P<fargs>" + ARGS + r")?"
    r"|(?P<kind>class|struct|enum|trait|interface|protocol|object|impl|extension|mod|module|actor)(?:\s*" + GENERIC
    + r")?\s+(?P<cls>[A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)*)(?:" + GENERIC + r")?(?:[ \t]+for[ \t]+(?P<for>[A-Za-z_][\w:]*))?"
    r"|(?P<companion>companion[ \t]+object)\b"
    r"|(?P<special>init[?!]?|deinit|subscript)(?=\s*[(<{])(?:" + GENERIC + r")?\s*(?P<sargs>\([^)]*\))?"
    r"|(?:typealias|type)[ \t]+(?P<alias>[A-Za-z_]\w*)[ \t]*(?:" + GENERIC + r"|\[[^\]\n]*\])?[ \t]*=(?!=)"
    r"|macro_rules![ \t]*(?P<macro>[A-Za-z_]\w*)"
    r"|\$(?P<var>[A-Za-z_]\w*)[ \t]*=[ \t]*(?:static[ \t]+)?(?:function|fn)[ \t]*\("
    r")", re.M)
"""Go, Rust, Kotlin, Swift, Scala, PHP, Ruby and Lua declarations (Go's receiver and Kotlin's receiver type allowed);
Swift's init/deinit/subscript, Kotlin's companion object, type aliases, Rust macros and PHP closures in a variable."""
GO_TYPE = re.compile(r"^type[ \t]+(?P<name>[A-Za-z_]\w*)(?:\[[^\]\n]*\])?[ \t]+(?:=[ \t]*)?(?P<what>\w*)", re.M)
"""A Go ``type Name ...`` declaration (struct, interface, func, alias or any other type)."""
GO_GROUP = re.compile(r"^type[ \t]*\(", re.M)
"""A Go ``type ( ... )`` group: each name inside it is a type declaration."""
GO_MEMBER = re.compile(r"^(?P<indent>[ \t]+)(?P<name>[A-Za-z_]\w*)(?:\[[^\]\n]*\])?[ \t]*(?P<rest>\S.*)$", re.M)
"""A line in a Go type group (``Name type``) or interface body (``Method(args) result``)."""
C_LIKE = re.compile(
    r"^(?P<indent>[ \t]*)(?:@\w+(?:\([^)\n]*\))?[ \t]+)*"
    r"(?:(?:public|private|protected|internal|static|final|abstract|synchronized|native|virtual|override|sealed|"
    r"async|extern|inline|unsafe|partial|readonly|new|const|default|factory|external)[ \t]+)*"
    r"(?:(?P<kind>class|struct|interface|enum|record|mixin|extension|namespace)\s+(?P<cls>\w+(?:\.\w+)*)"
    r"|(?:<[^>\n]+>\s+)?(?P<ret>[\w.<>\[\],?*& \t]+?[ \t*&]\**)(?P<fn>[A-Za-z_]\w*|operator[ \t]*[^\s\w(]{1,3})"
    r"\s*(?:<[^>(\n]*>)?\s*(?P<fargs>" + ARGS + r")"
    r"\s*(?:throws\s+[\w.,\s]+?)?\s*(?:where\s+[^{;=]+?)?(?:const\s*)?(?:async\s*)?(?P<term>\{|;|=>)"
    r"|(?P<ctor>[A-Z]\w*)\s*(?P<cargs>" + ARGS + r")\s*(?:throws\s+[\w.,\s]+?)?\s*"
    r"(?::\s*(?:base|this)\s*\([^;{}]*\)\s*)?\{"
    r"|(?P<compact>[A-Z]\w*)[ \t]*\{"
    r")", re.M)
"""C, Java, C# and Dart: a class or namespace, a ``return-type name(args)`` method with a body, an ``=>``
expression body or none (``;``: interface and abstract methods), or a constructor."""
CONTAINER_WORDS = ("class ", "struct ", "enum ", "trait ", "interface ", "protocol ", "object ", "impl ",
                   "extension ", "mod ", "module ", "actor ", "namespace ", "record ", "mixin ", "companion object",
                   "type ")
"""Signatures of declarations whose members are listed too; anything declared inside a function body is not."""
CHAR_LANGUAGES = {"c", "cpp", "cuda", "java", "csharp", "go", "rust", "kotlin", "scala"}
"""Languages where ``'`` opens a one-character literal (or, in Rust, a lifetime), never a string."""
STATEMENT_WORDS = {"return", "throw", "await", "yield", "new", "else", "case", "goto", "delete", "var", "using"}
"""Words that start a statement, so ``return name(args);`` is a call, not a declaration."""
DECL_CONTINUES_AFTER = (",", "(", "[", "<", "=", ":", "|", "&", "+", ".", "->", "=>")
"""A declaration header line ending with one of these goes on to the next line."""
DECL_CONTINUES_BEFORE = ("{", ":", "where", "throws", "->", "=>", ".", "extends", "implements", "|", "&", "+")
"""A header whose next line starts with one of these goes on to that line."""


# Input: node (ast.AST), source (str)
# Output: str
# Processing: A Python definition's signature line, decorators left out.
# Changed by: Claude Code
# Date: 2026-12-15
def py_signature(node: ast.AST, source: str) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        return f"class {node.name}({bases})" if bases else f"class {node.name}"
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    returns = f" -> {short_annotation(node.returns)}" if node.returns else ""
    return clip(f"{prefix} {node.name}({compact_args(node.args)}){returns}")


SIGNATURE_LIMIT = 160
"""Longest signature an outline line shows; the rest is read with read_lines."""


# Input: text (str), limit (int)
# Output: str
# Processing: The text cut to the limit with an ellipsis.
# Changed by: Claude Code
# Date: 2026-12-15
def clip(text: str, limit: int = SIGNATURE_LIMIT) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# Input: node (ast.AST | None)
# Output: str
# Processing: An annotation without its Annotated[...] metadata (FastAPI-style Doc strings).
# Changed by: Claude Code
# Date: 2026-12-15
def short_annotation(node: ast.AST | None) -> str:
    if node is None:
        return ""
    if isinstance(node, ast.Subscript) and ast.unparse(node.value).split(".")[-1] == "Annotated":
        inner = node.slice.elts[0] if isinstance(node.slice, ast.Tuple) and node.slice.elts else node.slice
        return short_annotation(inner)
    return ast.unparse(node)


# Input: args (ast.arguments)
# Output: str
# Processing: A parameter list with short annotations and long defaults shown as ...
# Changed by: Claude Code
# Date: 2026-12-15
def compact_args(args: ast.arguments) -> str:
    # Input: arg (ast.arg), default (ast.AST | None)
    # Output: str
    # Processing: One parameter as name: type = default.
    # Changed by: Claude Code
    # Date: 2026-12-15
    def one(arg: ast.arg, default: ast.AST | None) -> str:
        text = arg.arg + (f": {short_annotation(arg.annotation)}" if arg.annotation else "")
        if default is not None:
            value = ast.unparse(default)
            text += "=" + (value if len(value) <= 24 else "...")
        return text

    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    parts = [one(a, d) for a, d in zip(positional, defaults)]
    if args.posonlyargs:
        parts.insert(len(args.posonlyargs), "/")
    if args.vararg:
        parts.append("*" + one(args.vararg, None))
    elif args.kwonlyargs:
        parts.append("*")
    parts += [one(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults)]
    if args.kwarg:
        parts.append("**" + one(args.kwarg, None))
    return ", ".join(parts)


# Input: node (ast.AST)
# Output: str
# Processing: The first line of a definition's docstring, or nothing.
# Changed by: Claude Code
# Date: 2026-12-15
def first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) or ""
    return doc.strip().splitlines()[0][:120] if doc.strip() else ""


# Input: source (str)
# Output: list[dict[str, Any]]
# Processing: Every class, function and method in a Python file (also under if/try/with at module or class level, e.g. if TYPE_CHECKING); a top-level class lists its members, a nested class's members follow it marked "of".
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def outline_python(source: str) -> list[dict[str, Any]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    # Input: body (list[ast.stmt])
    # Output: list[ast.AST]
    # Processing: The definitions in one body, looking inside if/try/with/for/while blocks but not into functions.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def defs(body):
        out = []
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out.append(node)
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)) \
                    or type(node).__name__ == "TryStar":
                for field in ("body", "orelse", "finalbody"):
                    out += defs(getattr(node, field, None) or [])
                for handler in getattr(node, "handlers", []):
                    out += defs(handler.body)
        return out

    # Input: node (ast.AST)
    # Output: dict[str, Any]
    # Processing: One definition's outline item: signature, lines from the def line to its end, first doc line.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def entry(node):
        item = {"sig": py_signature(node, source), "lines": [node.lineno, node.end_lineno]}
        doc = first_doc_line(node)
        if doc:
            item["doc"] = doc
        return item

    # Input: cls (ast.ClassDef), of (str | None)
    # Output: list[dict[str, Any]]
    # Processing: A class's members in line order, each nested class followed by its own members marked "of".
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def members(cls, of):
        out = []
        for node in defs(cls.body):
            item = entry(node)
            if of:
                item["of"] = of
            out.append(item)
            if isinstance(node, ast.ClassDef):
                out += members(node, node.name)
        return out

    items = []
    for node in defs(tree.body):
        item = entry(node)
        if isinstance(node, ast.ClassDef):
            found = members(node, None)
            if found:
                item["members"] = found
        items.append(item)
    return items


# Input: source (str), i (int), quote (str)
# Output: int
# Processing: The index just past the string opened at i, or -1 when it does not close before the line ends.
# Changed by: Claude
# Date: 2026-12-21
def string_end(source: str, i: int, quote: str) -> int:
    j, n = i + 1, len(source)
    while j < n:
        c = source[j]
        if c == "\\":
            j += 2  # an escape, so '\\' is one backslash and the quote after it closes the string
            continue
        if c == quote:
            return j + 1
        if c == "\n":
            return -1
        j += 1
    return -1


# Input: source (str), i (int)
# Output: int
# Processing: The index just past a ``'`` at i in a language where it opens a one-character literal ('x', '\\n', '\\u{1F600}'), or i + 1 for a Rust lifetime ('a).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def char_end(source: str, i: int) -> int:
    if source.startswith("\\", i + 1):
        close = source.find("'", i + 3)
        return close + 1 if 0 < close < i + 12 else i + 1
    return i + 3 if source[i + 2:i + 3] == "'" else i + 1


# Input: source (str), i (int), chars (bool)
# Output: int
# Processing: The index past a string, char literal, raw string or comment starting at i, or -1 when none starts there.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def skip_literal(source: str, i: int, chars: bool) -> int:
    ch, n = source[i], len(source)
    if ch == "'" and chars:
        return char_end(source, i)
    if ch in "\"'":
        close = string_end(source, i, ch)
        return close if close > 0 else i + 1  # unclosed: a lone apostrophe (Rust lifetime, JSX text), not a string
    if ch == "`":
        close = source.find("`", i + 1)
        return n if close < 0 else close + 1
    if source.startswith("//", i):
        close = source.find("\n", i)
        return n if close < 0 else close
    if source.startswith("/*", i):
        close = source.find("*/", i)
        return n if close < 0 else close + 2
    return -1


# Input: source (str), start (int), chars (bool)
# Output: int
# Processing: The line where the brace block opening at or after `start` closes (C-like languages; JS/TS use js_end); chars: ' opens a character literal, not a string.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def block_end(source: str, start: int, chars: bool = False) -> int:
    depth = parens = 0
    opened = False
    i, n = start, len(source)
    while i < n:
        ch = source[i]
        if ch in "\"'`/":
            after = skip_literal(source, i, chars)
            if after >= 0:
                i = after
                continue
        if ch == "(":
            parens += 1
        elif ch == ")":
            parens = max(0, parens - 1)
        elif ch == "{" and (parens == 0 or opened):
            depth += 1
            opened = True
        elif ch == "}" and opened:
            depth -= 1
            if depth == 0:
                after = source[i + 1:i + 200].lstrip()
                if after.startswith(("{", "=>")) and parens == 0:
                    opened = False  # that was a TypeScript type literal (`): { r: number } {`): the body follows
                    i += 1
                    continue
                return source.count("\n", 0, i) + 1
        elif ch == ";" and not opened and parens == 0:
            break
        i += 1
    return source.count("\n", 0, start) + 1


JS_LANGUAGES = {"javascript", "typescript"}
"""Languages scanned by js_code and js_end: regex literals, template literals and brace-less arrows."""
REGEX_AFTER = set("(,=:[!&|?{};+-*%<>~^")
"""After one of these characters a ``/`` starts a regex literal, not a division."""
REGEX_KEYWORDS = {"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw",
                  "instanceof", "yield", "await"}
"""After one of these words a ``/`` starts a regex literal."""
JS_CONTINUES_AFTER = set("=,(+-*/%&|?:.[{<>!")
"""A JS line ending with one of these goes on to the next line."""
JS_CONTINUES_BEFORE = (".", "?", ":", "&&", "||", "|", "&", "+", "-", "*", "=>", ")", "]", "}", ",", "as ",
                       "satisfies ")
"""A JS line starting with one of these continues the statement above it."""


# Input: source (str), quotes (bool)
# Output: str
# Processing: JS/TS source of the same length with strings, templates, comments and regexes blanked, brackets kept; with quotes a string or regex keeps a " at each end and a template a ` where it opens and a \\ where it closes, so a line ending in a literal does not look like one ending in an operator and a multi-line template stays open.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_code(source: str, quotes: bool = False) -> str:
    out = list(source)
    n = len(source)
    holes: list[int] = []  # for each open template ${, the brace depth where it returns to the template
    depth = 0
    last = ""  # last significant character, to tell a regex from a division
    word = ""  # last identifier, for `return /re/`

    # Input: a (int), b (int)
    # Output: None
    # Processing: Blank source[a:b] to spaces, keeping newlines so line numbers hold.
    # Changed by: Claude
    # Date: 2026-12-21
    def blank(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    # Input: i (int)
    # Output: int
    # Processing: Blank template text from i to its closing backtick (noted for quotes) or a ${ (pushing a hole), returning where to go on.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def template(i: int) -> int:
        while i < n:
            c = source[i]
            if c == "\\":
                blank(i, i + 2)
                i += 2
            elif c == "`":
                if quotes:
                    holes_closed.append(i)
                blank(i, i + 1)
                return i + 1
            elif source.startswith("${", i):
                blank(i, i + 2)
                holes.append(depth)
                return i + 2
            else:
                blank(i, i + 1)
                i += 1
        return n

    holes_closed: list[int] = []  # (quotes) where each template closes
    marks: list[tuple[int, str]] = []  # (quotes) characters put back after blanking
    i = 0
    while i < n:
        ch = source[i]
        if ch == "}" and holes and depth == holes[-1]:
            holes.pop()
            blank(i, i + 1)
            i, word = template(i + 1), ""
            last = "{" if source[i - 1:i] == "{" else "`"  # after ${ an expression starts: a / there opens a regex
            continue
        if ch == "`":
            blank(i, i + 1)
            marks.append((i, "`"))
            i, word = template(i + 1), ""
            last = "{" if source[i - 1:i] == "{" else "`"  # after ${ an expression starts: a / there opens a regex
            continue
        if ch in "\"'":
            close = string_end(source, i, ch)
            if close > 0:
                blank(i, close)
                marks.extend([(i, '"'), (close - 1, '"')])
                i, last, word = close, ch, ""
                continue
            i += 1  # a lone apostrophe in JSX text, not a string
            continue
        if source.startswith("//", i):
            j = source.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
            continue
        if source.startswith("/*", i):
            j = source.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank(i, j)
            i = j
            continue
        if ch == "/" and (last == "" or last in REGEX_AFTER or word in REGEX_KEYWORDS):
            j, in_class = i + 1, False
            while j < n and source[j] != "\n":
                c = source[j]
                if c == "\\":
                    j += 2
                    continue
                if c == "[":
                    in_class = True
                elif c == "]":
                    in_class = False
                elif c == "/" and not in_class:
                    break
                j += 1
            if j < n and source[j] == "/":
                j += 1
                while j < n and (source[j].isalnum() or source[j] == "_"):
                    j += 1  # flags
                blank(i, j)
                marks.extend([(i, '"'), (j - 1, '"')])
                i, last, word = j, "/", ""
                continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch.isalnum() or ch in "_$":
            word = word + ch if i and (source[i - 1].isalnum() or source[i - 1] in "_$") else ch
            last = ch
        elif not ch.isspace():
            last, word = ch, ""
        i += 1
    if quotes:
        for k, mark in marks + [(k, "\\") for k in holes_closed]:
            out[k] = mark
    return "".join(out)


# Input: code (str), start (int), declaration (bool), nested (bool)
# Output: int
# Processing: The last line of the JS/TS definition at offset start of blanked code (a body's brace, or the statement's end, past blank and comment lines; when nested, an unopened closer ends it).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_end(code: str, start: int, declaration: bool, nested: bool = False) -> int:
    pairs = {")": "(", "]": "[", "}": "{", "\\": "`"}
    stack: list[str] = []
    seen = False
    first = code.count("\n", 0, start)
    lines = code[start:].split("\n")
    last = first + 1  # the line of the last code character seen
    for offset, text in enumerate(lines):
        for col, ch in enumerate(text):
            if ch in "([{`":
                stack.append(ch)
                seen = True
            elif ch in ")]}\\":
                if not stack and nested:
                    return last  # the enclosing block closes here: the definition ended before it
                if stack and stack[-1] == pairs[ch]:
                    stack.pop()
                seen = True
                if declaration and ch == "}" and not stack:
                    rest = (text[col + 1:] + "\n" + "\n".join(lines[offset + 1:offset + 4])).lstrip()
                    if not rest.startswith(("{", "=>", ">", "|", "&", "[", ",", "=")):
                        return first + offset + 1  # the body closed; a `{` after it was a type literal
            elif ch == ";" and not stack:
                return first + offset + 1
            elif not ch.isspace():
                seen = True
            if not ch.isspace():
                last = first + offset + 1
        if declaration or stack or not seen:
            continue
        bare = text.rstrip()
        if not bare or bare[-1] in JS_CONTINUES_AFTER:
            continue  # a blank or comment-only line ends nothing: the line before it went on
        upcoming = next((l.strip() for l in lines[offset + 1:] if l.strip()), "")
        if upcoming.startswith(JS_CONTINUES_BEFORE) and not upcoming.startswith(("++", "--", "+=", "-=")):
            continue
        return first + offset + 1
    return first + len(lines)


JS_TYPE_CONTINUES_BEFORE = ("|", "&", "?", ":", ".", "[", "<", "=>", "extends ", "keyof ", "as ")
"""A line of a type alias starting with one of these continues the type above it."""


# Input: code (str), start (int)
# Output: int
# Processing: The last line of a TypeScript type alias at offset start of blanked code: <> count as brackets (=> does not close one), and it ends at a semicolon, at a closer it never opened, or at a line the next one does not continue.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_type_end(code: str, start: int) -> int:
    depth, line, last, i, n = 0, code.count("\n", 0, start) + 1, code.count("\n", 0, start) + 1, start, len(code)
    while i < n:
        ch = code[i]
        if code.startswith("=>", i):
            i, last = i + 2, line
            continue
        if ch in "([{<`":
            depth += 1
        elif ch in ")]}>\\":
            if depth == 0:
                return last
            depth -= 1
        elif ch == ";" and depth == 0:
            return line
        elif ch == "\n":
            bare = code[code.rfind("\n", 0, i) + 1:i].rstrip()
            if depth == 0 and bare and bare[-1] not in "=|&?:,<(" and not code[i + 1:].lstrip().startswith(
                    JS_TYPE_CONTINUES_BEFORE):
                return line
            line += 1
        if not ch.isspace():
            last = line
        i += 1
    return last


# Input: code (str), i (int)
# Output: int
# Processing: The last line of a block-bodied declaration (interface, enum, namespace) whose head starts at offset i: its first { outside <> and [], matched; the head's line when none.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_block_end(code: str, i: int) -> int:
    angle, n = 0, len(code)
    while i < n:
        ch = code[i]
        if code.startswith("=>", i):
            i += 2
            continue
        if ch == "<":
            angle += 1
        elif ch == ">":
            angle = max(0, angle - 1)
        elif ch in "([" or (ch == "{" and angle):
            end = js_match(code, i)
            if end < 0:
                break
            i = end + 1
            continue
        elif ch == "{":
            end = js_match(code, i)
            return code.count("\n", 0, end if end >= 0 else i) + 1
        elif ch in ";)]}":
            break
        i += 1
    return code.count("\n", 0, min(i, n)) + 1


JS_NAME = r"[A-Za-z_$][\w$]*"
JS_GENERIC = r"(?P<gen><[^;]{0,600}?>\s*)?"
"""A TypeScript type parameter list, on one line or several (``js_generic_ok`` checks its brackets balance)."""
JS_MEMBER_NAME = rf"(?P<name>#?{JS_NAME}|\[[^\]\n]+\]|\"[^\"\n]+\"|'[^'\n]+')"
"""A class or object member's name: plain, #private, computed ([Symbol.iterator]) or quoted ("~validate")."""
JS_MODIFIERS = r"(?:(?:static|async|get|set|public|private|protected|readonly|override|abstract|declare|accessor)\s+)*"
JS_VALUE = (rf"(?P<async>async\s+)?(?:function\b\s*\*?\s*(?:{JS_NAME})?\s*{JS_GENERIC}(?P<fopen>\()"
            rf"|{JS_GENERIC.replace('gen>', 'agen>')}(?P<aopen>\()|(?P<bare>{JS_NAME})\s*=>)")
"""A function value: function (args), (args) => or x =>; the named group marks where its parameters start."""
JS_DEFS = [
    ("function", re.compile(rf"^(?P<indent>[ \t]*)(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:async\s+)?function\s*\*?\s*"
                            rf"(?P<name>{JS_NAME})\s*{JS_GENERIC}(?P<fopen>\()", re.M)),
    ("class", re.compile(rf"^(?P<indent>[ \t]*)(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:(?:const|let|var)\s+{JS_NAME}\s*=\s*"
                         rf"|(?:{JS_NAME}\.)*{JS_NAME}\s*=\s*|{JS_MODIFIERS}#?{JS_NAME}\s*(?::[^=;\n]+)?=\s*)?"
                         rf"(?:abstract\s+)?class\s+(?P<name>{JS_NAME})", re.M)),
    ("const", re.compile(rf"^(?P<indent>[ \t]*)(?:export\s+)?(?:const|let|var)\s+(?P<name>{JS_NAME})\s*(?::[^=;\n]+)?=\s*"
                         + JS_VALUE, re.M)),
    ("type", re.compile(rf"^(?P<indent>[ \t]*)(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?P<word>interface|type)\s+"
                        rf"(?P<name>{JS_NAME})(?=\s*(?:[<={{]|extends\b|$))", re.M)),
    ("enum", re.compile(rf"^(?P<indent>[ \t]*)(?:export\s+)?(?:declare\s+)?(?:const\s+)?enum\s+(?P<name>{JS_NAME})\s*\{{",
                        re.M)),
    ("namespace", re.compile(rf"^(?P<indent>[ \t]*)(?:export\s+)?(?:declare\s+)?(?:(?:namespace|module)\s+"
                             rf"(?P<name>{JS_NAME}(?:\.{JS_NAME})*|\"[^\"\n]+\"|'[^'\n]+')|(?P<global>global))\s*\{{", re.M)),
    ("assign", re.compile(rf"^(?P<indent>[ \t]*)(?P<owner>(?:#?{JS_NAME}(?:\[[^\]\n]+\])?\.)+)(?P<name>#?{JS_NAME})\s*=\s*"
                          + JS_VALUE, re.M)),
    ("method", re.compile(rf"^(?P<indent>[ \t]*)(?P<mods>{JS_MODIFIERS})(?:\*\s*)?{JS_MEMBER_NAME}\s*[?!]?\s*{JS_GENERIC}"
                          rf"(?P<fopen>\()", re.M)),
    ("prop", re.compile(rf"^(?P<indent>[ \t]*){JS_MEMBER_NAME}\s*:\s*" + JS_VALUE, re.M)),
    ("field", re.compile(rf"^(?P<indent>[ \t]*)(?P<mods>{JS_MODIFIERS}){JS_MEMBER_NAME}\s*[?!]?\s*(?::[^=;\n]+)?=\s*"
                         + JS_VALUE, re.M)),
]
"""JS/TS definitions at any depth: declarations, classes, function values bound by const, by a dotted assignment
(X.prototype.f, exports.f, module.exports.f) or as an object property, class methods (getters, setters, static,
async, #private) and class fields holding a function."""
JS_NOT_NAMES = {"if", "for", "while", "switch", "catch", "function", "return", "with", "else", "do", "try", "typeof",
                "await", "new", "yield", "import", "super", "this", "delete", "void", "throw", "case", "in", "of",
                "instanceof", "export", "const", "let", "var", "class"}
"""Words that start a statement or expression, never a method or property name here."""
JS_MEMBER_KEYWORDS = {"catch", "delete", "new", "import", "export", "default", "in", "of", "finally", "throw"}
"""Words that are statements elsewhere but name a method when ( follows at once (Promise.catch, Map.delete)."""
JS_MODIFIERS_SHOWN = {"static", "get", "set", "async", "abstract"}
"""Modifiers an outline line keeps: the rest (public, readonly...) do not change how the method is called."""


# Input: code (str), at (int)
# Output: int
# Processing: The index of the bracket that closes the one opened at `at` in blanked code, or -1.
# Changed by: Claude
# Date: 2026-12-22
def js_match(code: str, at: int) -> int:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    for i in range(at, len(code)):
        ch = code[i]
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack[-1] != pairs[ch]:
                return -1
            stack.pop()
            if not stack:
                return i
    return -1


# Input: code (str), open_at (int)
# Output: bool
# Processing: Whether the parenthesis at open_at in blanked code is an arrow's parameter list (=> after it, past a return type on one line or several).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_is_arrow(code: str, open_at: int) -> bool:
    close = js_match(code, open_at)
    if close < 0:
        return False
    i = js_after_params(code, close, arrow=True)
    return i >= 0 and code.startswith("=>", i)


# Input: code (str), i (int)
# Output: int
# Processing: The offset of the last non-space character of blanked code before offset i, or -1.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_before(code: str, i: int) -> int:
    i -= 1
    while i >= 0 and code[i].isspace():
        i -= 1
    return i


# Input: code (str), close (int), arrow (bool), source (str)
# Output: int
# Processing: Where a function's body starts after its parameters close at `close`: the offset of its { or (arrow) its =>, past a TypeScript return type with <>, type literals, function types and conditional types; -1 when there is no body (an overload, an interface member, a call).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_after_params(code: str, close: int, arrow: bool, source: str = "") -> int:
    i, n = close + 1, len(code)
    while i < n and code[i].isspace():
        i += 1
    if i >= n:
        return -1
    if code[i] == "{" or code.startswith("=>", i):
        return i if (code[i] == "{" or arrow) else -1
    if code[i] != ":":
        return -1
    i, angle, limit = i + 1, 0, min(n, i + 3000)
    while i < limit:
        ch = code[i]
        if code.startswith("=>", i):
            if arrow and angle == 0:
                return i  # the arrow itself (a function type in the return type sits in brackets)
            i += 2
            continue
        if ch == "<":
            angle += 1
        elif ch == ">":
            angle = max(0, angle - 1)
        elif ch in "([":
            end = js_match(code, i)
            if end < 0:
                return -1
            i = end + 1
            continue
        elif ch == "{":
            j = js_before(code, i)
            before = code[j] if j >= 0 else ""
            literal = bool(source) and source[j + 1:i].strip()[:1] in ("'", '"', "`")  # ...| 'b' {: a blanked string type
            if angle == 0 and (literal or (before and before not in ":|&<,(?=" and not (before == ">" and code[j - 1] == "="))):
                return i  # the body: after a type (T, Promise<T>, T[], 'a'), not where a type literal may start
            end = js_match(code, i)
            if end < 0:
                return -1
            i = end + 1
            continue
        elif ch in ";)}]" or (angle == 0 and ch in ",="):
            return -1
        i += 1
    return -1


# Input: code (str), i (int), newline_ends (bool)
# Output: int
# Processing: The last line of a brace-less arrow body starting at i: it ends at a comma or semicolon outside brackets (templates count as brackets), before the closer of the object or class it sits in, or (class fields, newline_ends) at a line the next one does not continue.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_expression_end(code: str, i: int, newline_ends: bool) -> int:
    depth, last = 0, code.count("\n", 0, i) + 1
    line = last
    n = len(code)
    while i < n:
        ch = code[i]
        if ch in "([{`":
            depth += 1
        elif ch in ")]}\\":
            if depth == 0:
                return last
            depth -= 1
        elif ch in ",;" and depth == 0:
            return line
        elif ch == "\n":
            if depth == 0 and newline_ends and last == line:
                bare = code[code.rfind("\n", 0, i) + 1:i].rstrip()
                upcoming = code[i + 1:].lstrip()
                if not (bare and bare[-1] in JS_CONTINUES_AFTER) and not upcoming.startswith(
                        (".", "?", ":", "&&", "||", "|", "&", "+", "-", "*", "=>", "as ", "satisfies ")):
                    return line
            line += 1
        if not ch.isspace():
            last = line
        i += 1
    return last


# Input: code (str), open_at (int), newline_ends (bool), start (int), arrow (bool), source (str)
# Output: int | None
# Processing: The last line of a function whose parameters open at open_at: its body's closing brace (js_end from start when the brackets do not balance), the end of a brace-less arrow body, or None when there is no body (a TypeScript overload or an interface method).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_body_end(code: str, open_at: int, newline_ends: bool = False, start: int = -1, arrow: bool = True,
                source: str = "") -> int | None:
    close = js_match(code, open_at)
    if close < 0:
        return js_end(code, start, declaration=True, nested=True) if start >= 0 else None
    i, n = js_after_params(code, close, arrow, source), len(code)
    if i < 0:
        return None
    is_arrow = code.startswith("=>", i)
    if is_arrow:
        i += 2
        while i < n and code[i].isspace():
            i += 1
    if i < n and code[i] == "{":
        end = js_match(code, i)
        if end < 0:
            return js_end(code, start, declaration=True, nested=True) if start >= 0 else None
        return code.count("\n", 0, end) + 1
    return js_expression_end(code, i, newline_ends) if is_arrow else None


# Input: code (str)
# Output: list[str]
# Processing: For each line of blanked code, the innermost bracket still open where it starts ("" at the top level).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_line_openers(code: str) -> list[str]:
    stack: list[str] = []
    out = [""]
    for ch in code:
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if stack:
                stack.pop()
        elif ch == "\n":
            out.append(stack[-1] if stack else "")
    return out


# Input: code (str), at (int)
# Output: bool
# Processing: Whether offset `at` in blanked code directly follows the block of a try (or of a catch clause), so a catch or finally there is a statement.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_after_try(code: str, at: int) -> bool:
    j = js_before(code, at)
    if j < 0 or code[j] != "}":
        return False
    depth = 0
    for k in range(j, -1, -1):  # back to the { that this } closes
        depth += (code[k] == "}") - (code[k] == "{")
        if depth == 0:
            head = code[:k].rstrip()
            clause = re.search(r"\bcatch\s*(\([^()]*\))?$", head[-200:])
            return head.endswith("try") or (clause is not None and js_after_try(code, len(head) - len(clause.group(0))))
    return False


# Input: code (str), m (re.Match)
# Output: bool
# Processing: Whether a match's TypeScript type parameters (if any) balance their <> and brackets in blanked code.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_generic_ok(code: str, m: re.Match) -> bool:
    for group in ("gen", "agen"):
        if m.groupdict().get(group):
            text = code[m.start(group):m.end(group)].replace("=>", "  ").rstrip()
            angle, brackets = 0, 0
            for k, ch in enumerate(text):
                angle += (ch == "<") - (ch == ">")
                brackets += (ch in "([{") - (ch in ")]}")
                if angle < 0 or brackets < 0 or (angle == 0 and k < len(text) - 1):
                    return False  # the <> closed before the end: a comparison, not type parameters
            if angle != 0 or brackets != 0:
                return False
    return True


# Input: source (str), code (str), m (re.Match)
# Output: str
# Processing: A JS/TS function's parameter list as written, on one line ("(a, b)", or "x" for x =>).
# Changed by: Claude
# Date: 2026-12-22
def js_args(source: str, code: str, m: re.Match) -> str:
    g = m.groupdict()
    if g.get("bare"):
        return g["bare"]
    at = m.start("fopen") if g.get("fopen") else m.start("aopen")
    close = js_match(code, at)
    text = source[at:close + 1] if close > 0 else "()"
    return " ".join(text.split())


# Input: source (str), language (str)
# Output: list[dict[str, Any]]
# Processing: Every JS/TS definition with its exact lines (enums, namespaces and abstract methods too); one inside another's lines is a member of the top-level definition around it ("of" names its direct parent when that is not the top one).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def outline_js(source: str, language: str) -> list[dict[str, Any]]:
    code = js_code(source, quotes=True)
    openers = js_line_openers(code)
    found: dict[int, dict[str, Any]] = {}
    for kind, pattern in JS_DEFS:
        for m in pattern.finditer(source):
            line = source.count("\n", 0, m.start()) + 1
            name = m.group("name") or "global"
            at = m.start() + len(m.group("indent"))
            if line in found or any(code[k] == " " and not source[k].isspace() for k in (at, m.end() - 1)
                                    if source[k] not in "\"'"):
                continue  # this line already has a definition, or the match is inside a string or comment
            if kind in ("method", "prop", "field"):
                if name in JS_NOT_NAMES and not (
                        name in JS_MEMBER_KEYWORDS and (kind != "method" or source[m.end("name")] == "(")):
                    continue  # if (x) {, catch (e) {: a statement; catch(onRejected) { is a method
                if name in ("catch", "finally") and js_after_try(code, at):
                    continue  # }catch(e){ after a try block: a statement
                if openers[line - 1] == "(":
                    continue  # `cb: (x: T) => void` in a parameter list is a type, not a function
            if not js_generic_ok(code, m):
                continue
            if m.groupdict().get("aopen") and not js_is_arrow(code, m.start("aopen")):
                continue  # (a + b) and no => after it: not a function
            arrow = bool(m.groupdict().get("aopen") or m.groupdict().get("bare"))
            if kind == "class":
                sig, end = f"class {name}", js_end(code, m.start(), declaration=True)
            elif kind == "type":
                sig = f"type {name}"
                end = js_block_end(code, m.end()) if m.group("word") == "interface" else js_type_end(code, m.start())
            elif kind in ("enum", "namespace"):
                sig, end = f"{kind} {name}", js_block_end(code, m.start() + len(m.group("indent")))
            elif kind in ("function", "const", "assign"):
                args = js_args(source, code, m)
                owner = m.group("owner") if kind == "assign" else ""
                call = args if args.startswith("(") else f"({args})"  # X.f = v => ...: X.f(v)
                sig = f"{name} = {args} =>" if kind == "const" and arrow else f"{owner}{name}{call}"
                if kind == "function":
                    end = js_body_end(code, m.start("fopen"), start=m.start(), arrow=False, source=source)
                    if end is None:
                        continue  # a TypeScript overload or declare function: no body
                else:  # nested: a closer it never opened (the block it sits in) ends it
                    end = js_end(code, m.start(), declaration=False, nested=True)
            else:
                open_at = m.start("fopen") if m.groupdict().get("fopen") else (
                    m.start("aopen") if m.groupdict().get("aopen") else -1)
                if open_at >= 0:
                    end = js_body_end(code, open_at, newline_ends=kind == "field", start=m.start(),
                                      arrow=bool(m.groupdict().get("aopen")), source=source)
                    if end is None and kind == "method" and "abstract" in (m.group("mods") or "").split():
                        end = js_end(code, m.start(), declaration=False)  # abstract f(): T; has no body
                else:  # x => body
                    after = m.end()
                    while after < len(code) and code[after].isspace():
                        after += 1
                    end = (code.count("\n", 0, js_match(code, after)) + 1 if code[after:after + 1] == "{"
                           else js_expression_end(code, after, kind == "field"))
                if end is None:
                    continue
                mods = [w for w in (m.groupdict().get("mods") or "").split() if w in JS_MODIFIERS_SHOWN]
                if m.groupdict().get("async"):
                    mods.append("async")
                args = js_args(source, code, m)
                sig = " ".join(mods + [f"{name}{args if args.startswith('(') else f'({args})'}"])
            item = {"sig": sig[:160], "lines": [line, max(line, end)], "kind": kind}
            doc = leading_comment(source, m.start())
            if doc:
                item["doc"] = doc
            found[line] = item
    return js_nest([found[line] for line in sorted(found)])


# Input: items (list[dict[str, Any]])
# Output: list[dict[str, Any]]
# Processing: Nest definitions by their ranges, keeping class fields only inside a class and dropping members of a TypeScript type; members flatten under the top-level item.
# Changed by: Claude
# Date: 2026-12-22
def js_nest(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    top: list[dict[str, Any]] = []
    stack: list[dict[str, Any]] = []
    for item in items:
        while stack and stack[-1]["lines"][1] < item["lines"][0]:
            stack.pop()
        parent = stack[-1] if stack else None
        kind = item.pop("kind")
        if parent is not None and item["lines"][1] > parent["lines"][1]:
            continue  # it runs past what holds it: not a real definition
        if (kind == "field" and (parent is None or parent["kind"] != "class")) or (parent and parent["kind"] == "type") \
                or (kind == "prop" and parent and parent["kind"] == "class"):
            continue  # a field outside a class is a plain assignment; `name: T` in a class or type is a type
        item["kind"] = kind
        if parent is None:
            top.append(item)
        else:
            if parent is not stack[0]:
                item["of"] = symbol_name(parent["sig"])
            stack[0].setdefault("members", []).append(item)
        stack.append(item)
    for item in top:
        item.pop("kind", None)
        for member in item.get("members", []):
            member.pop("kind", None)
    return top


# Input: source (str), line (int)
# Output: int
# Processing: The line of the ``end`` that closes a Ruby or Lua block opened on `line` (same indent), or `line` itself for a one-line definition (``...; end`` or Ruby's endless ``def name = value``).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def end_block(source: str, line: int) -> int:
    lines = source.splitlines()
    opening = lines[line - 1]
    indent = len(opening) - len(opening.lstrip())
    words = re.sub(r"^(?:(?:private|protected|public|local)\s+)+", "", opening.strip())
    if re.search(r"\bend\b\s*$", opening.split("#")[0]) and words.startswith(("def ", "function ", "class ", "module ")):
        return line  # one-line definition
    if re.match(r"def\s+(?:self\.)?[\w.]+[?!]?\s*(?:\([^)]*\))?\s*=(?![=~>])", words):
        return line  # Ruby 3 endless method
    for number in range(line, len(lines)):
        text = lines[number]
        stripped = text.strip()
        if not stripped:
            continue
        here = len(text) - len(text.lstrip())
        if here == indent and re.match(r"end\b", stripped):
            return number + 1
        if here < indent and not stripped.startswith(("#", "--")):
            return number  # the block ended without its own end at this indent
    return line


# Input: source (str), start (int), chars (bool)
# Output: int
# Processing: The last line of a declaration starting at `start`: its brace block's close, or, with no block, the line where its header ends (a ``;``, or a line break with every bracket closed and nothing saying the header goes on).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def decl_end(source: str, start: int, chars: bool) -> int:
    parens = 0
    i, n = start, len(source)
    while i < n:
        ch = source[i]
        if ch in "\"'`/":
            after = skip_literal(source, i, chars)
            if after >= 0:
                i = after
                continue
        if ch in "([":
            parens += 1
        elif ch in ")]":
            parens = max(0, parens - 1)
        elif ch == "{" and parens == 0:
            return block_end(source, i, chars)
        elif ch == ";" and parens == 0:
            return source.count("\n", 0, i) + 1
        elif ch == "\n" and parens == 0 and not header_goes_on(source, i):
            return source.count("\n", 0, i) + 1
        i += 1
    return source.count("\n", 0, start) + 1


# Input: source (str), newline (int)
# Output: bool
# Processing: Whether the declaration header whose line ends at `newline` goes on to the next non-blank line (the line ends in an operator, comma or ``where``, or the next starts with ``{``, ``:``, ``where``, ``throws``, ``->``, ``=``...; Swift's trailing ``throws`` ends it).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def header_goes_on(source: str, newline: int) -> bool:
    line = source[source.rfind("\n", 0, newline) + 1:newline]
    line = re.sub(r"\s//.*$", "", line).rstrip()
    if not line.strip():
        return True  # the header has not started yet (blank line or comment-only line)
    if line.endswith(DECL_CONTINUES_AFTER) or re.search(r"\bwhere$", line):
        return True
    ahead = re.match(r"\s*(\S.{0,20})", source[newline + 1:newline + 400])
    if not ahead:
        return False
    upcoming = ahead.group(1)
    return upcoming.startswith(DECL_CONTINUES_BEFORE) or (upcoming.startswith("=") and not upcoming.startswith("=="))


# Input: source (str)
# Output: list[dict[str, Any]]
# Processing: Go declarations the keyword pattern does not see: ``type`` declarations (generic, func, alias, and each one inside a ``type ( ... )`` group) and the methods listed in an interface.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def go_types(source: str) -> list[dict[str, Any]]:
    found = []
    spans = [(m.start("name"), m.group("name"), m.group("what")) for m in GO_TYPE.finditer(source)]
    for group in GO_GROUP.finditer(source):
        close = decl_end(source, group.start(), True)
        body_start = source.find("\n", group.end()) + 1
        body_end = len("\n".join(source.split("\n")[:close - 1]))
        level = None
        for m in GO_MEMBER.finditer(source, body_start, body_end):
            if m.group("rest").startswith(("//", "/*")):
                continue
            width = len(m.group("indent").replace("\t", "    "))
            level = width if level is None else level
            if width == level:
                spans.append((m.start("name"), m.group("name"), m.group("rest").split()[0]))
    for at, name, what in spans:
        end = decl_end(source, at, True)
        line = source.count("\n", 0, at) + 1
        found.append({"sig": f"type {name}", "lines": [line, end], "container": what == "interface"})
        if what != "interface" or end == line:
            continue
        body_start = source.find("\n", at) + 1
        body_end = len("\n".join(source.split("\n")[:end - 1]))
        for m in GO_MEMBER.finditer(source, body_start, body_end):
            if m.group("rest").startswith("("):
                args = re.match(r"\([^)]*\)", m.group("rest"))
                start = m.start("name")
                found.append({"sig": m.group("name") + (args.group(0) if args else "()"),
                              "lines": [source.count("\n", 0, start) + 1, decl_end(source, start, True)]})
    return found


# Input: m (re.Match), language (str)
# Output: tuple[str, bool] | None
# Processing: The signature of a declaration the KEYWORD or C_LIKE pattern matched and whether its members are listed too, or None when it is not a declaration (a call, a statement, a construct of another language).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def braced_sig(m: re.Match, language: str) -> tuple[str, bool] | None:
    g = m.groupdict()
    if g.get("cls"):
        if language == "c" and not m.string[m.end():m.end() + 200].lstrip().startswith("{"):
            return None  # struct name used as a type (struct tm *t), not defined here
        if g.get("kind") == "impl" and g.get("for"):
            return f"impl {g['cls']} for {g['for']}", True
        return f"{g.get('kind') or 'class'} {g['cls']}", True
    if g.get("companion"):
        return "companion object", True
    if g.get("special"):
        if language != "swift":
            return None
        return f"{g['special']}{' '.join((g.get('sargs') or '').split())}", False
    if g.get("alias"):
        return f"type {g['alias']}", False
    if g.get("macro"):
        return f"macro {g['macro']}!", False
    if g.get("var"):
        return (f"${g['var']} = function", False) if language == "php" else None
    if g.get("ctor") or g.get("compact"):
        if g.get("compact") and language != "java":
            return None
        name = g.get("ctor") or g["compact"]
        return f"{name}{' '.join((g.get('cargs') or '()').split())}", False
    if g.get("fn"):
        if g["fn"] in CPP_NOT_FN and language not in KEYWORD_LANGUAGES:
            return None
        words = (g.get("ret") or "").split()
        if words and words[0] in STATEMENT_WORDS:
            return None
        if g.get("term") and g["term"] != "{" and language == "c":
            return None  # a C prototype: the definition with its body is listed where it is
        sig = f"{g['fn']}{' '.join((g.get('fargs') or '()').split())}"
        if language in KEYWORD_LANGUAGES and "." in g["fn"]:
            sig = sig.split(".", 1)[1]  # Kotlin's String.slug(), Ruby's self.call: the name is after the dot
        return sig, False
    if g.get("type"):
        return f"type {g['type']}", True
    return None


# Input: items (list[dict[str, Any]])
# Output: list[dict[str, Any]]
# Processing: Items in line order without the ones declared inside a function body (local functions, statements that look like declarations), one per first line; the container marks dropped.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def drop_local(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kept, open_items, seen = [], [], set()
    for item in sorted(items, key=lambda it: (it["lines"][0], -it["lines"][1])):
        start, end = item["lines"]
        container = item.pop("container", False)
        if start in seen:
            continue
        seen.add(start)
        open_items = [o for o in open_items if o[0] >= start]
        if any(not o[1] for o in open_items):
            continue
        kept.append(item)
        if end > start:
            open_items.append((end, container))
    return kept


# Input: source (str), language (str)
# Output: list[dict[str, Any]]
# Processing: Every declaration in a file of any language but Python that is not inside a function body (JS/TS: every definition, nested, from outline_js), each with its first and last line.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def outline_braced(source: str, language: str) -> list[dict[str, Any]]:
    if language in JS_LANGUAGES:
        return outline_js(source, language)
    pattern = (CPP if language in ("cpp", "cuda") else KEYWORD if language in KEYWORD_LANGUAGES
               else C_LIKE)
    chars = language in CHAR_LANGUAGES
    items = go_types(source) if language == "go" else []
    for m in pattern.finditer(source):
        if pattern is CPP:
            g = m.groupdict()
            if g.get("cls"):
                sig, container = f"class {g['cls']}", True
            elif g.get("fn") and g["fn"] not in CPP_NOT_FN:
                sig, container = f"{g['fn']}{' '.join((g.get('fargs') or '()').split())}", False
            else:
                continue
        else:
            found = braced_sig(m, language)
            if found is None:
                continue
            sig, container = found
        indent = m.group("indent") if m.group("indent") is not None else (m.groupdict().get("indent2") or "")
        at = m.start() + len(indent)
        line = source.count("\n", 0, at) + 1
        if language in END_LANGUAGES:
            end = end_block(source, line)
        elif pattern is CPP:
            end = block_end(source, m.start(), chars)
        else:
            args = next((m.start(k) for k in ("fargs", "cargs", "sargs") if m.groupdict().get(k)), -1)
            end = decl_end(source, args if args >= 0 else at, chars)  # the pattern already read up to the arguments
        item = {"sig": sig[:160], "lines": [line, end], "container": container}
        doc = leading_comment(source, m.start())
        if doc:
            item["doc"] = doc
        items.append(item)
    return drop_local(items)


# Input: source (str), at (int)
# Output: str
# Processing: The first meaningful line of a comment directly above a declaration.
# Changed by: Claude Code
# Date: 2026-12-15
def leading_comment(source: str, at: int) -> str:
    above = source[:at].rstrip().splitlines()[-12:]
    lines = []
    for line in reversed(above):
        s = line.strip()
        if s.startswith(("//", "*", "/*", "*/", "#", "--")) and not s.startswith(("#include", "#define", "#[", "#if")):
            lines.append(s.lstrip("/*!#- ").strip())
        else:
            break
    text = [re.sub(r"\s*\*+/\s*$", "", l) for l in reversed(lines) if l and not l.startswith("@")]
    text = [l for l in text if l]
    return text[0][:120] if text else ""


# Input: path (str | Path)
# Output: dict[str, Any]
# Processing: The outline of one source file, or why there is none.
# Changed by: Claude Code
# Date: 2026-12-15
def outline_file(path: str | Path) -> dict[str, Any]:
    file = Path(path).expanduser()
    language = language_for_path(str(file))
    if language is None:
        return {"file": str(file), "error": "unsupported file type"}
    source = file.read_text(errors="replace")
    items = outline_python(source) if language == "python" else outline_braced(source, language)
    out: dict[str, Any] = {"file": str(file), "language": language, "lines": source.count("\n") + 1,
                           "items": items}
    if language == "python":
        try:
            doc = ast.get_docstring(ast.parse(source))
        except SyntaxError:
            doc = None
        if doc:
            out["about"] = doc.strip().splitlines()[0][:160]
    return out


NAME_FIRST_LANGUAGES = {"python", "javascript", "typescript", "rust", "kotlin", "scala", "swift", "ruby", "lua"}
"""Languages whose parameters are written ``name: type = default``: the text outline keeps only the names."""
SHORT_LIMIT = 90
"""Longest signature a text outline line shows; read_symbol or read_lines gives the rest."""
ARG_LIMIT = 3
"""Most parameter names a text outline line shows before "...": grep shows none of a multi-line def's."""
OPENERS, CLOSERS = "([{<", ")]}>"


# Input: text (str), sep (str)
# Output: list[str]
# Processing: The text split at each sep that is not inside brackets or quotes.
# Changed by: Claude
# Date: 2026-12-22
def split_top(text: str, sep: str = ",") -> list[str]:
    parts, depth, last, quote = [], 0, 0, ""
    for i, ch in enumerate(text):
        if quote:
            quote = "" if ch == quote and text[i - 1] != "\\" else quote
        elif ch in "'\"`":
            quote = ch
        elif ch == sep and depth == 0:
            parts.append(text[last:i])
            last = i + 1
        elif ch in OPENERS:
            depth += 1
        elif ch in CLOSERS and not (ch == ">" and i and text[i - 1] in "=-"):
            depth = max(0, depth - 1)
    parts.append(text[last:])
    return parts


# Input: arg (str)
# Output: str
# Processing: One parameter's name without its type or default ("timeout: float = 3" -> "timeout").
# Changed by: Claude
# Date: 2026-12-22
def arg_name(arg: str) -> str:
    arg = arg.strip()
    for sep in (":", "="):
        arg = split_top(arg, sep)[0].strip()
    return arg


# Input: sig (str), language (str)
# Output: str
# Processing: A signature as a text outline shows it: no def keyword or return type, parameter names only, clipped.
# Changed by: Claude
# Date: 2026-12-22
def short_sig(sig: str, language: str) -> str:
    sig = re.sub(r"^(async )?def ", lambda m: m.group(1) or "", sig)
    sig = re.sub(r"^([\w$]+) = ([\w$]+) =>$", r"\1(\2)", sig)  # nameOf = b => is shown as nameOf(b)
    open_at = sig.find("(")
    if open_at < 0 or sig.startswith("class ") or language not in NAME_FIRST_LANGUAGES:
        sig = re.sub(r",\s+", ",", sig)  # class A(B,C), f(int a,char *b): no space after commas
        return sig if len(sig) <= SHORT_LIMIT else sig[:SHORT_LIMIT - 3] + "..."
    head, rest = sig[:open_at], sig[open_at + 1:]
    inside = split_top(rest, ")")[0]
    names = [arg_name(a) for a in split_top(inside)]
    names = [a for a in names if a and a not in ("self", "cls", "/", "&self", "&mut self", "mut self")]
    if len(names) > ARG_LIMIT:
        names = names[:ARG_LIMIT] + ["..."]
    head = re.sub(r"\s*=\s*$", "", head.strip())  # name = (a, b) => is shown as name(a, b)
    short = f"{head}({','.join(names)})"
    return short if len(short) <= SHORT_LIMIT else short[:SHORT_LIMIT - 3] + "..."  # ASCII: JSON escapes "…"


# Input: outline (dict[str, Any]), docs (bool), header (bool), full (bool)
# Output: str
# Processing: An outline as plain lines "start-end name(args)" (members follow their class, inside its range): no bigger than grepping the definition lines; full keeps the older long form (path, full signatures, docs, indented members).
# Changed by: Claude
# Date: 2026-12-22
def outline_text(outline: dict[str, Any], docs: bool = False, header: bool = False, full: bool = False) -> str:
    if full:
        docs, header = True, True
    rows = []
    if header:
        head = f"{outline['file']} ({outline.get('lines', '?')} lines)"
        if docs and outline.get("about"):
            head += f"  # {outline['about']}"
        rows.append(head)
    language = outline.get("language", "")

    # Input: item (dict[str, Any]), indent (str)
    # Output: None
    # Processing: Append one definition (a one-line one as just its line), then its members, not indented: the ranges nest.
    # Changed by: Claude
    # Date: 2026-12-22
    def add(item: dict[str, Any], indent: str) -> None:
        start, end = item["lines"]
        if full:
            row = f"{indent}{start}-{end} {item['sig']}"
        else:
            row = f"{indent}{start}-{end}" if end != start else f"{indent}{start}"
            row += " " + short_sig(item["sig"], language)
        if docs and item.get("doc"):
            row += f"  # {item['doc']}"
        rows.append(row)
        for member in item.get("members", []):
            add(member, indent + "  " if full else indent)

    for item in outline.get("items", []):
        add(item, "  " if full else " " if header else "")
    return "\n".join(rows)


# Input: root (str | Path), max_files (int), text (bool), docs (bool), full (bool)
# Output: dict[str, Any]
# Processing: Outlines of a folder's source files, skipping builds and dependencies; as plain lines (first doc lines too when docs, the long form when full) when text.
# Changed by: Claude
# Date: 2026-12-22
def outline_tree(root: str | Path, *, max_files: int = 200, text: bool = False, docs: bool = False,
                 full: bool = False) -> dict[str, Any]:
    base = Path(root).expanduser()
    if base.is_file():
        single = outline_file(base)
        return {"outline": outline_text(single, docs=docs, full=full)} if text and "items" in single else single
    files = []
    for path in sorted(base.rglob("*")):
        if not path.is_file() or language_for_path(str(path)) is None:
            continue
        if any(part in SKIP_DIRS or part.startswith(".") for part in path.relative_to(base).parts[:-1]):
            continue
        if path.name.endswith((".min.js", ".d.ts")) or path.stat().st_size > 400_000:
            continue
        entry = outline_file(path)
        entry["file"] = str(path.relative_to(base))
        files.append(entry)
        if len(files) >= max_files:
            break
    truncated = len(files) >= max_files
    if text:
        body = "\n".join(outline_text(f, docs=docs, header=True, full=full) for f in files if "items" in f)
        return {"root": str(base), "outline": body, "truncated": truncated}
    return {"root": str(base), "files": files, "truncated": truncated}


# Input: path (str | Path), start (int), end (int)
# Output: dict[str, Any]
# Processing: Just the lines asked for, numbered, so an agent reads one definition and not the file.
# Changed by: Claude Code
# Date: 2026-12-15
def read_lines(path: str | Path, start: int, end: int) -> dict[str, Any]:
    file = Path(path).expanduser()
    lines = file.read_text(errors="replace").splitlines()
    start, end = max(1, start), min(len(lines), end)
    return {"file": str(file), "start": start, "end": end, "code": "\n".join(lines[start - 1:end])}


# Input: sig (str)
# Output: str
# Processing: The bare name a signature declares (def foo(...) -> foo, Class::run(...) -> run, static get size() -> size, X.prototype.f(a) -> f, [Symbol.iterator]() -> iterator).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def symbol_name(sig: str) -> str:
    head = re.sub(r"^(async def|def|class|type|struct|enum|trait|interface|protocol|object|impl|extension|mod|module|"
                  r"actor|record|mixin|namespace)\s+", "", sig.strip())
    head = re.sub(r"^(?:(?:static|async|get|set|abstract)\s+)+(?=[#\w$\[\"'])", "", head)  # JS method modifiers
    head = re.sub(r"^\[([^\]]+)\]|^[\"']([^\"']+)[\"']", lambda m: m.group(1) or m.group(2), head)  # [Symbol.iterator], "~validate"
    head = re.split(r"[\s(<:=]", head.split("(")[0].split("::")[-1], maxsplit=1)[0]  # Class::run, not an argument's Self::Item
    return head.split(".")[-1] if "." in head else head  # X.prototype.f, exports.f: the name is after the last dot


# Input: path (str | Path), name (str)
# Output: dict[str, Any]
# Processing: One definition's code by name (Class.method or Class::method for members, X.f for X.prototype.f; #f before f when asked for #f), or the names it could have meant.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def read_symbol(path: str | Path, name: str) -> dict[str, Any]:
    outline = outline_file(Path(path).expanduser())
    wanted = [w for w in re.split(r"\.|::", name.strip()) if w != "prototype"]
    found, names = [], []
    for item in outline.get("items", []):
        owner = symbol_name(item["sig"])
        head = (item["sig"].split("(")[0].split() or [""])[-1]
        dotted = [w for w in head.split(".") if w != "prototype"] if "." in head else []  # X.prototype.f -> [X, f]
        names.append(".".join(dotted) or owner)
        if (len(wanted) == 1 and owner.lstrip("#") == wanted[0].lstrip("#")) or \
                (len(wanted) == 2 and f"{wanted[0]}::{wanted[1]}(" in item["sig"].replace(" ", "")) or \
                (len(wanted) > 1 and dotted[-len(wanted):] == wanted):
            found.append(item)
        for member in item.get("members", []):
            member_name = symbol_name(member["sig"])
            parent = member.get("of", owner)
            names.append(f"{parent}.{member_name}")
            if member_name.lstrip("#") == wanted[-1].lstrip("#") and (len(wanted) == 1 or wanted[-2] in (owner, parent)):
                found.append(member)
    if not found:
        close = difflib.get_close_matches(name, names, n=5, cutoff=0.5)
        return {"error": f"no definition named {name!r} in {outline.get('file', path)}", "did_you_mean": close}
    found.sort(key=lambda f: symbol_name(f["sig"]) != wanted[-1])  # an exact name (#delete, not delete) first
    item = found[0]
    reply = read_lines(path, *item["lines"])
    if len(found) > 1:
        reply["also_at"] = [f["lines"] for f in found[1:]]
    return reply
