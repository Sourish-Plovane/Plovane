"""Find the call sites of a function or method across a project (the find_callers MCP tool).

Python is read with ``ast`` (``name(...)`` and ``obj.name(...)`` Call nodes, so strings and comments never match).
JavaScript/TypeScript is scanned on :func:`ml.serving.outline.js_code` (strings, templates, comments and regexes
blanked) for ``name(`` and ``.name(``, skipping the definition itself (``function name(``, a method ``name(...) {``).
Each call site is one compact line::

    path:line[-end]  <the call's first line, trimmed>  @Enclosing.function start-end

``line-end`` is the call's exact span (its parentheses), so an agent can read_lines just that span and Edit it;
the enclosing function and its range come from the outline.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from ml.serving.outline import (JS_LANGUAGES, SKIP_DIRS, js_code, js_match, language_for_path, outline_file,
                                symbol_name)

MAX_SITES = 200
"""Most call sites one reply lists; the rest are counted (``more``)."""
LINE_LIMIT = 120
"""Longest call line a reply shows; read_lines gives the rest."""
JS_DEFINITION_BEFORE = re.compile(r"(?:\bfunction\s*\*?\s*|^\s*(?:(?:static|async|get|set|public|private|protected|"
                                  r"override|readonly)\s+|\*\s*)*#?)$")
"""What stands before a name on a line that defines it rather than calls it."""


# Input: path (Path), base (Path)
# Output: bool
# Processing: Whether a file under base is searched: a Python/JS/TS source outside dependencies, builds and hidden folders, not minified or huge.
# Changed by: Claude
# Date: 2026-12-22
def searched(path: Path, base: Path) -> bool:
    language = language_for_path(str(path))
    if language != "python" and language not in JS_LANGUAGES:
        return False
    if any(part in SKIP_DIRS or part.startswith(".") for part in path.relative_to(base).parts[:-1]):
        return False
    return not path.name.endswith((".min.js", ".d.ts")) and path.stat().st_size <= 400_000


# Input: source (str), name (str)
# Output: list[tuple[int, int]]
# Processing: The (first, last) lines of every name(...) or x.name(...) call in Python source, from its parser.
# Changed by: Claude
# Date: 2026-12-22
def python_calls(source: str, name: str) -> list[tuple[int, int]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Name) and func.id == name) or (isinstance(func, ast.Attribute) and func.attr == name):
                found.add((node.lineno, node.end_lineno or node.lineno))
    return sorted(found)


# Input: source (str), name (str)
# Output: list[tuple[int, int]]
# Processing: The (first, last) lines of every name( or .name( call in JS/TS source, found on blanked code, definitions left out.
# Changed by: Claude
# Date: 2026-12-22
def js_calls(source: str, name: str) -> list[tuple[int, int]]:
    code = js_code(source)
    found = set()
    for m in re.finditer(rf"(?<![\w$#]){re.escape(name)}\s*(?:<[^<>()\n]*>\s*)?\(", code):
        open_at = m.end() - 1
        line_start = code.rfind("\n", 0, m.start()) + 1
        before = code[line_start:m.start()]
        close = js_match(code, open_at)
        after = code[close + 1:close + 200].lstrip() if close >= 0 else ""
        if re.search(r"\bfunction\s*\*?\s*$", before):
            continue  # function name(...)
        if JS_DEFINITION_BEFORE.search(before) and after.startswith(("{", ":")) and not before.rstrip().endswith("."):
            continue  # a method definition: name(...) { or name(...): Type {
        first = source.count("\n", 0, m.start()) + 1
        last = source.count("\n", 0, close) + 1 if close >= 0 else first
        found.add((first, last))
    return sorted(found)


# Input: items (list[dict[str, Any]]), line (int), owner (str)
# Output: tuple[str, list[int]] | None
# Processing: The innermost outline definition whose range holds the line, named Class.method for members.
# Changed by: Claude
# Date: 2026-12-22
def enclosing(items: list[dict[str, Any]], line: int, owner: str = "") -> tuple[str, list[int]] | None:
    best = None
    for item in items:
        start, end = item["lines"]
        if start <= line <= end:
            name = symbol_name(item["sig"])
            qualified = f"{item.get('of') or owner}.{name}" if owner or item.get("of") else name
            inner = enclosing(item.get("members", []), line, name)
            if best is None or end - start < best[1][1] - best[1][0]:
                best = (qualified, [start, end])
            if inner and inner[1][1] - inner[1][0] < best[1][1] - best[1][0]:
                best = inner
    return best


# Input: root (str | Path), name (str)
# Output: list[dict[str, Any]] | None
# Processing: Every call site of a name under a file or folder as {path, lines, text, enclosing}, in path and line order; None for a name that is not an identifier.
# Changed by: Claude
# Date: 2026-12-22
def call_sites(root: str | Path, name: str) -> list[dict[str, Any]] | None:
    name = re.split(r"\.|::", name.strip())[-1].lstrip("#")  # Class.method: calls are matched by the method name
    if not re.fullmatch(r"[A-Za-z_$][\w$]*", name):
        return None
    base = Path(root).expanduser()
    files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file() and searched(p, base))
    sites: list[dict[str, Any]] = []
    for path in files:
        language = language_for_path(str(path))
        if language != "python" and language not in JS_LANGUAGES:
            continue
        source = path.read_text(errors="replace")
        if name not in source:
            continue
        calls = python_calls(source, name) if language == "python" else js_calls(source, name)
        if not calls:
            continue
        lines = source.splitlines()
        items = outline_file(path).get("items", [])
        rel = path.name if base.is_file() else path.relative_to(base).as_posix()
        for first, last in calls:
            text = lines[first - 1].strip() if first <= len(lines) else ""
            sites.append({"path": rel, "lines": [first, last], "text": text, "enclosing": enclosing(items, first)})
    return sites


# Input: site (dict[str, Any])
# Output: str
# Processing: One call site as a reply line: "path:line[-end]  <call line, clipped>  @Enclosing.function start-end".
# Changed by: Claude
# Date: 2026-12-22
def site_row(site: dict[str, Any]) -> str:
    first, last = site["lines"]
    text = site["text"] if len(site["text"]) <= LINE_LIMIT else site["text"][:LINE_LIMIT - 3] + "..."
    row = f"{site['path']}:{first}" + (f"-{last}" if last != first else "") + f"  {text}"
    if site["enclosing"]:
        name, (start, end) = site["enclosing"]
        row += f"  @{name} {start}-{end}"
    return row


# Input: root (str | Path), name (str), max_sites (int)
# Output: dict[str, Any]
# Processing: The find_callers reply: one compact line per call site (at most max_sites, the rest counted in "more") and the count.
# Changed by: Claude
# Date: 2026-12-22
def find_callers(root: str | Path, name: str, max_sites: int = MAX_SITES) -> dict[str, Any]:
    sites = call_sites(root, name)
    if sites is None:
        return {"error": f"not a function name: {name!r}"}
    out: dict[str, Any] = {"callers": "\n".join(site_row(s) for s in sites[:max_sites]), "count": len(sites)}
    if len(sites) > max_sites:
        out["more"] = len(sites) - max_sites
    return out
