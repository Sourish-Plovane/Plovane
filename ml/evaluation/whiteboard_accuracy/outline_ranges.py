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


DEV_DIR = "ml/tests/fixtures/outline_dev"
"""Hand-written dev files in the languages the range checkers above cannot judge (and a few Python/TS constructs)."""

DEV_LABELS: dict[str, list[tuple[int, int, str]]] = {
    # Labelled 2026-12-22 by reading each file: (first line, last line, name) of every definition a
    # reader might look up: functions, methods, constructors, interface/trait/protocol method
    # declarations, classes, structs, enums, interfaces, traits, impl/extension blocks, modules,
    # namespaces and named type declarations. The first line is the line of the name or keyword,
    # not an attribute, annotation or decorator above it. Fields, properties, constants, enum cases
    # and functions local to a function body are not labelled (an outline listing them counts as extra).
    f"{DEV_DIR}/store.go": [
        (20, 25, "Store"), (28, 30, "Loader"), (29, 29, "Load"), (33, 33, "Handler"), (37, 39, "Stats"),
        (41, 41, "Option"), (42, 45, "options"), (49, 55, "New"), (58, 62, "WithLimit"), (65, 74, "Get"),
        (77, 90, "Put"), (92, 94, "String"), (96, 96, "Ratio"), (98, 102, "describe"), (104, 108, "init"),
    ],
    f"{DEV_DIR}/shapes.rs": [
        (5, 12, "Shape"), (6, 6, "area"), (9, 11, "perimeter"), (15, 17, "Circle"), (20, 20, "Rect"),
        (22, 25, "Kind"), (27, 40, "impl Circle"), (30, 32, "new"), (34, 39, "scaled"),
        (42, 50, "impl Shape for Circle"), (43, 45, "area"), (47, 49, "perimeter"),
        (52, 56, "impl Display for Rect"), (53, 55, "fmt"), (58, 60, "impl Shape for Rect"), (59, 59, "area"),
        (62, 77, "util"), (65, 67, "total"), (69, 76, "largest"), (79, 83, "square!"), (85, 90, "load"),
        (92, 94, "double"), (96, 98, "raw_area"), (101, 108, "tests"), (105, 107, "circle_area"),
    ],
    f"{DEV_DIR}/OrderService.java": [
        (13, 109, "OrderService"), (19, 25, "Status"), (22, 24, "isFinal"), (28, 36, "Line"),
        (32, 35, "Line()"), (38, 44, "Order"), (39, 43, "Order (compact constructor)"), (46, 52, "Listener"),
        (47, 47, "placed"), (49, 51, "cancelled"), (54, 56, "OrderService()"), (59, 61, "close"),
        (64, 68, "place"), (70, 74, "place"), (76, 78, "find"), (80, 90, "mapAll"), (92, 96, "count"),
        (98, 100, "reset"), (102, 108, "Report"), (103, 103, "render"), (105, 107, "title"),
    ],
    f"{DEV_DIR}/Repository.kt": [
        (7, 11, "User"), (13, 17, "Result"), (14, 14, "Ok"), (15, 15, "Err"), (16, 16, "Loading"),
        (19, 23, "UserSource"), (20, 20, "fetch"), (22, 22, "all"), (26, 72, "UserRepository"),
        (31, 37, "companion object"), (34, 36, "empty"), (39, 44, "fetch"), (46, 50, "all"), (52, 52, "find"),
        (55, 60, "require"), (62, 68, "Editor"), (63, 67, "rename"), (70, 71, "sorted"), (74, 76, "display"),
        (78, 84, "Role"), (83, 83, "canEdit"), (86, 92, "Registry"), (89, 91, "grant"), (94, 94, "UserMap"),
    ],
    f"{DEV_DIR}/Downloader.swift": [
        (4, 14, "DownloadError"), (16, 18, "Downloading"), (17, 17, "fetch"), (21, 66, "Downloader"),
        (25, 27, "init"), (29, 36, "fetch"), (39, 52, "fetchAll"), (54, 56, "deinit"), (58, 65, "Progress"),
        (62, 64, "advance"), (68, 76, "extension Downloader"), (69, 71, "make"), (73, 75, "subscript"),
        (78, 88, "Cache"), (81, 81, "value"), (83, 87, "insert"), (90, 92, "log"),
    ],
    f"{DEV_DIR}/Inventory.cs": [
        (6, 114, "Shop.Inventory"), (9, 9, "Item"), (11, 14, "IStockSource"), (13, 13, "CountAsync"),
        (17, 90, "Inventory"), (27, 29, "Inventory()"), (31, 37, "Inventory(items)"), (39, 42, "CountAsync"),
        (45, 48, "Add"), (50, 54, "Add"), (56, 64, "Select"), (66, 70, "operator +"), (72, 72, "Has"),
        (74, 82, "Snapshot"), (78, 81, "ToString"), (84, 89, "Level"), (92, 105, "InventoryExtensions"),
        (94, 94, "IsEmpty"), (96, 104, "CountAllAsync"), (107, 113, "Range"), (112, 112, "Contains"),
    ],
    f"{DEV_DIR}/billing.rb": [
        (6, 76, "Billing"), (9, 9, "Error"), (12, 63, "Invoice"), (15, 18, "initialize"), (20, 22, "total"),
        (24, 24, "total_with_tax"), (26, 32, "to_json"), (34, 39, "self.parse"), (41, 43, "paid?"),
        (45, 50, "pay!"), (53, 55, "blank"), (60, 62, "round"), (67, 69, "format_money"), (72, 74, "label"),
        (78, 82, "top_level_helper"),
    ],
    f"{DEV_DIR}/Mailer.php": [
        (12, 15, "Transport"), (14, 14, "send"), (17, 25, "Logs"), (21, 24, "log"), (27, 39, "Priority"),
        (32, 38, "label"), (41, 50, "Message"), (43, 49, "__construct"), (55, 92, "Mailer"),
        (59, 61, "__construct"), (63, 63, "template"), (65, 70, "welcome"), (72, 80, "fake"),
        (82, 91, "headers"), (94, 101, "render_template"), (103, 105, "$greet"),
    ],
    f"{DEV_DIR}/handlers.py": [
        (10, 17, "route"), (21, 42, "Request"), (25, 29, "Meta"), (28, 29, "Inner"), (32, 33, "host"),
        (36, 42, "parse"), (46, 46, "lookup"), (48, 48, "lookup"), (49, 50, "lookup"), (55, 56, "health"),
        (64, 69, "stream"),
    ],
    # TypeScript follows the compiler oracle used for the JS/TS dev and held-out sets: overload
    # signatures without a body and objects that are not functions (handlers) are not definitions.
    f"{DEV_DIR}/api.ts": [
        (4, 8, "Options"), (12, 14, "get"),
        (17, 17, "json"), (18, 20, "text"), (21, 23, "binary"), (26, 53, "Client"), (29, 29, "constructor"),
        (32, 39, "request"), (41, 48, "retry"), (50, 52, "create"), (55, 57, "logged"),
    ],
}


# Input: labels (dict[str, list[tuple[int, int, str]]] | None)
# Output: dict[str, Any]
# Processing: Compare each labelled file's outline with its hand labels by first line: missing, wrong end, or extra.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def evaluate_labels(labels: dict[str, list[tuple[int, int, str]]] | None = None) -> dict[str, Any]:
    rows, skipped, by_language = [], [], {}
    for name, wanted in (labels or DEV_LABELS).items():
        path = ROOT / name
        if not path.exists():
            skipped.append(name)
            continue
        outline = outline_file(path)
        got: dict[int, dict[str, Any]] = {}
        for item in flatten(outline.get("items", [])):
            got.setdefault(item["lines"][0], item)
        stats = by_language.setdefault(outline.get("language", "?"), {"defs": 0, "missing": 0, "wrong": 0, "extra": 0})
        starts = {start for start, _, _ in wanted}
        for start, end, label in wanted:
            stats["defs"] += 1
            item = got.get(start)
            kind = "missing" if item is None else "ok" if item["lines"][1] == end else "wrong"
            if kind != "ok":
                stats[kind] += 1
                rows.append({"kind": kind, "file": name, "name": label, "want": [start, end],
                             "got": item["lines"] if item else None})
        for start, item in got.items():
            if start not in starts:
                stats["extra"] += 1
                rows.append({"kind": "extra", "file": name, "name": item["sig"][:60], "want": None,
                             "got": item["lines"]})
    totals = {k: sum(s[k] for s in by_language.values()) for k in ("defs", "missing", "wrong", "extra")}
    return {**totals, "by_language": by_language, "rows": rows, "skipped": skipped}
