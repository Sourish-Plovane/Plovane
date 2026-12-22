"""Does every outline item's [start, end] cover its whole definition?

Python items are checked against ``ast`` (the definition's ``lineno`` and
``end_lineno``). JavaScript and TypeScript items are checked against an
independent scanner that skips strings, template literals, comments and regex
literals, balances ( [ { and ends the statement where the brackets are back to
zero and the next line does not continue it. An item is wrong when its end
cuts the definition short ("short") or runs past it ("long"), or when its start
is not a definition at all ("no_def", Python only). Decorators above a Python
def are counted separately ("misses_decorators"): the def itself is covered.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from ml.serving.outline import outline_file

ROOT = Path(__file__).resolve().parents[3]

FILES = [
    # Python, this repository
    "ml/serving/outline.py",
    "backend/whiteboard/ops/readable.py",
    "backend/whiteboard/engine.py",
    "backend/whiteboard/registry.py",
    "backend/whiteboard/codegen.py",
    "backend/whiteboard/store.py",
    "ml/ranking/features.py",
    "ml/retrieval/fusion.py",
    "ml/ingest/harvest.py",
    "ml/evaluation/project_bench/bench.py",
    "ml/evaluation/project_bench/generator.py",
    "ml/tests/test_project_bench.py",
    "backend/cloud_server/app.py",
    "backend/credits/engine.py",
    "cli/app.py",
    "cli/config.py",
    "ml/config.py",
    "ml/schemas.py",
    "scripts/flow_project.py",
    "backend/mcp_server/server.py",
    # Python, third party (decorators, nested classes, long docstrings)
    ".venv/lib/python3.11/site-packages/flask/app.py",
    ".venv/lib/python3.11/site-packages/click/core.py",
    ".venv/lib/python3.11/site-packages/jinja2/utils.py",
    ".venv/lib/python3.11/site-packages/idna/core.py",
    # JavaScript and TypeScript, this repository
    "frontend/whiteboard/whiteboard.js",
    "frontend/whiteboard/grouping.js",
    "frontend/whiteboard/readable.js",
    "frontend/whiteboard/markdown.js",
    "frontend/whiteboard/arrows.js",
    "frontend/whiteboard/code-view.js",
    "frontend/landing/landing.js",
    "frontend/landing/admin/admin.js",
    "frontend/desktop/main.js",
    "frontend/cli/cli.js",
    "examples/courier/gateway/src/auth.ts",
    "examples/courier/gateway/src/rateLimit.ts",
    "examples/courier/notifications/src/templates.ts",
    "examples/courier/web/src/screens/Checkout.tsx",
    "examples/courier/web/src/api.ts",
    "ml/tests/fixtures/langs/b.ts",
    # JavaScript and TypeScript, third party
    "frontend/whiteboard/vendor/three/OrbitControls.js",
    "node_modules/react/cjs/react.development.js",
    "frontend/desktop/node_modules/semver/semver.js",
    "frontend/desktop/node_modules/boolean/lib/boolean.ts",
    "frontend/desktop/node_modules/debug/src/common.js",
]
"""The files checked; a file missing on this machine is skipped and named in the result."""

CONTINUES_AFTER = set("=,(+-*/%&|?:.[{<>!")
"""A line ending with one of these goes on to the next line."""

CONTINUES_BEFORE = (".", "?", ":", "&&", "||", "|", "&", "+", "-", "*", "=>", ",", "as ", "satisfies ")
"""A next line starting with one of these continues the statement above it (a closing bracket instead ends a member: see js_statement_end)."""

REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^\n")
"""After one of these characters a ``/`` starts a regex literal, not a division."""


# Input: source (str)
# Output: list[str]
# Processing: Each line of JS/TS source with strings, templates, comments and regexes blanked to spaces, brackets kept; a string or regex keeps a " at each end and a template a ` where it opens and a \\ where it closes, so a line ending in a literal does not look like one ending in an operator.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def code_only(source: str) -> list[str]:
    out = []
    i, n = 0, len(source)
    templates: list[int] = []  # brace depth at which each open template's ${ } returns to the template
    depth = 0
    last = "\n"  # last significant character, to tell a regex from a division
    while i < n:
        ch = source[i]
        if templates and ch == "}" and depth == templates[-1]:
            templates.pop()
            i = scan_template(source, i + 1, out, templates, depth)
            last = "{" if source[i - 1:i] == "{" else "`"  # after ${ an expression starts: a / there opens a regex
            continue
        if ch in "\"'":
            j = i + 1
            while j < n and source[j] != ch and source[j] != "\n":
                j += 2 if source[j] == "\\" else 1
            out.append('"' + " " * (j - i - 1) + '"' if j < n and source[j] == ch else " " * (j - i))
            i = j + 1 if j < n and source[j] == ch else j
            last = ch
            continue
        if ch == "`":
            out.append("`")
            i = scan_template(source, i + 1, out, templates, depth)
            last = "{" if source[i - 1:i] == "{" else "`"  # after ${ an expression starts: a / there opens a regex
            continue
        if source.startswith("//", i):
            j = source.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
            continue
        if source.startswith("/*", i):
            j = source.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("".join(c if c == "\n" else " " for c in source[i:j]))
            i = j
            continue
        if ch == "/" and (last in REGEX_BEFORE or source[max(0, i - 7):i].rstrip().endswith(("return", "typeof"))):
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
                out.append('"' + " " * (j - i - 1) + '"')
                i = j + 1
                last = "/"
                continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        out.append(ch)
        if not ch.isspace():
            last = ch
        elif ch == "\n":
            last = last if last in CONTINUES_AFTER else "\n"
        i += 1
    return "".join(out).split("\n")


# Input: source (str), i (int), out (list[str]), templates (list[int]), depth (int)
# Output: int
# Processing: Blank a template literal's text from i up to its closing backtick (marked \\) or a ${, returning where scanning resumes.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def scan_template(source: str, i: int, out: list[str], templates: list[int], depth: int) -> int:
    n = len(source)
    while i < n:
        c = source[i]
        if c == "\\":
            out.append("  " if i + 1 < n and source[i + 1] != "\n" else " \n")
            i += 2
            continue
        if c == "`":
            out.append("\\")
            return i + 1
        if source.startswith("${", i):
            out.append("  ")
            templates.append(depth)
            return i + 2
        out.append("\n" if c == "\n" else " ")
        i += 1
    return i


# Input: lines (list[str]), start (int), angles (bool), raw (list[str] | None)
# Output: int
# Processing: The last line (1-based) of the JS/TS statement that begins on line `start` of blanked code lines (TypeScript, angles: a comma inside <> type parameters does not end it; raw: a next line that is a quoted key starts a new member).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def js_statement_end(lines: list[str], start: int, angles: bool = False, raw: list[str] | None = None) -> int:
    stack: list[str] = []
    pairs = {")": "(", "]": "[", "}": "{", "\\": "`"}
    seen = False
    angle = 0  # open TypeScript <> outside other brackets
    # A member of an object or class ends at a comma or at a bracket it never opened;
    # a var/let/const declaration may list several names after commas.
    declaration = lines[start - 1].lstrip().startswith(("var ", "let ", "const "))
    # a TypeScript class or interface lists its heritage with commas (extends A, B / implements C, D)
    declaration = declaration or (angles and bool(re.match(r"(?:(?:export|default|declare|abstract)\s+)*(?:class|interface)\s",
                                                           lines[start - 1].lstrip())))
    for number in range(start - 1, len(lines)):
        text = lines[number]
        for col, ch in enumerate(text):
            if angles and not stack and ch == "<":
                angle += 1
            elif angles and not stack and ch == ">" and angle and text[col - 1:col] != "=":
                angle -= 1
            if ch in "([{`":
                stack.append(ch)
                seen = True
            elif ch in ")]}\\":
                if not stack:
                    leading = text.lstrip().startswith(ch)
                    return max(start, number) if leading else number + 1
                if stack[-1] == pairs[ch]:
                    stack.pop()
                if not stack and ch == "}":
                    seen = True
            elif ch == ";" and not stack:
                return number + 1
            elif ch == "," and not stack and seen and not declaration and not angle:
                return number + 1
            elif not ch.isspace():
                seen = True
        if stack or not seen or angle:
            continue
        bare = text.rstrip()
        if not bare or bare[-1] in CONTINUES_AFTER:
            continue  # a blank or comment-only line ends nothing: the line before it went on
        ahead = next((k for k in range(number + 1, len(lines)) if lines[k].strip()), None)
        upcoming = lines[ahead].strip() if ahead is not None else ""
        if bare.endswith("}") and (upcoming.startswith("*") or (
                raw is not None and upcoming.startswith(":") and raw[ahead].lstrip()[:1] in "'\"")):
            return number + 1  # a body closed and a *generator() or "quoted": member follows
        if upcoming.startswith(CONTINUES_BEFORE) and not upcoming.startswith(("++", "--", "+=")):
            continue
        if (angles and upcoming.startswith(("extends ", "implements "))) or (declaration and upcoming.startswith("{")):
            continue  # class X / interface X with its heritage, or its body's brace, on the next lines
        return number + 1
    return len(lines)


# Input: path (Path), outline (dict[str, Any])
# Output: list[dict[str, Any]]
# Processing: Each outline item of a Python file judged against the ast node that starts on its first line.
# Changed by: Claude
# Date: 2026-12-21
def check_python(path: Path, outline: dict[str, Any]) -> list[dict[str, Any]]:
    tree = ast.parse(path.read_text(errors="replace"))
    nodes = {n.lineno: n for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    results = []
    for item in flatten(outline["items"]):
        start, end = item["lines"]
        node = nodes.get(start)
        row = {"file": str(path.relative_to(ROOT)), "line": start, "sig": item["sig"][:70], "got": [start, end]}
        if node is None:
            row.update(ok=False, kind="no_def", want=None)
        else:
            row["want"] = [start, node.end_lineno]
            row["ok"] = end == node.end_lineno
            row["kind"] = "ok" if row["ok"] else ("short" if end < node.end_lineno else "long")
            row["misses_decorators"] = bool(node.decorator_list) and min(d.lineno for d in node.decorator_list) < start
        results.append(row)
    return results


# Input: path (Path), outline (dict[str, Any])
# Output: list[dict[str, Any]]
# Processing: Each outline item of a JS/TS file judged against the independent statement-end scanner (TypeScript's <> counted for commas).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def check_braced(path: Path, outline: dict[str, Any]) -> list[dict[str, Any]]:
    source = path.read_text(errors="replace")
    lines, raw = code_only(source), source.split("\n")
    angles = outline.get("language") == "typescript"
    results = []
    for item in flatten(outline["items"]):
        start, end = item["lines"]
        want = js_statement_end(lines, start, angles, raw)
        kind = "ok" if end == want else ("short" if end < want else "long")
        results.append({"file": str(path.relative_to(ROOT)), "line": start, "sig": item["sig"][:70],
                        "got": [start, end], "want": [start, want], "ok": kind == "ok", "kind": kind})
    return results


# Input: items (list[dict[str, Any]])
# Output: list[dict[str, Any]]
# Processing: Outline items with their members listed after them, all at one level.
# Changed by: Claude
# Date: 2026-12-21
def flatten(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    flat = []
    for item in items:
        flat.append(item)
        flat.extend(flatten(item.get("members", [])))
    return flat


# Input: files (list[str] | None)
# Output: dict[str, Any]
# Processing: Check every outline item of the listed files and total the error rate by language and kind.
# Changed by: Claude
# Date: 2026-12-21
def evaluate(files: list[str] | None = None) -> dict[str, Any]:
    rows, skipped, by_language = [], [], {}
    for name in files or FILES:
        path = ROOT / name
        if not path.exists():
            skipped.append(name)
            continue
        outline = outline_file(path)
        if "error" in outline:
            skipped.append(name)
            continue
        language = outline["language"]
        found = check_python(path, outline) if language == "python" else check_braced(path, outline)
        for row in found:
            row["language"] = language
        rows.extend(found)
        stats = by_language.setdefault(language, {"files": 0, "items": 0, "wrong": 0})
        stats["files"] += 1
        stats["items"] += len(found)
        stats["wrong"] += sum(not r["ok"] for r in found)
    wrong = [r for r in rows if not r["ok"]]
    kinds: dict[str, int] = {}
    for r in wrong:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    # worst first: definitions cut short lose the most code, then by how many lines are off
    wrong.sort(key=lambda r: (r["kind"] != "short", -abs((r["want"] or r["got"])[1] - r["got"][1])))
    return {"files": sum(s["files"] for s in by_language.values()), "items": len(rows), "wrong": len(wrong),
            "error_rate": len(wrong) / len(rows) if rows else 0.0, "kinds": kinds, "by_language": by_language,
            "misses_decorators": sum(bool(r.get("misses_decorators")) for r in rows),
            "worst": wrong, "skipped": skipped}
