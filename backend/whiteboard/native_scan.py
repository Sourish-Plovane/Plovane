"""
Input: The text of an Objective-C (.m, .mm, an ObjC .h) or Swift (.swift) file
Output: Its definitions as the whiteboard's function cards ({name, kind, sig, lines, doc, members}), the calls between
  them ({from, to, count}) and the entry reasons found in the file itself (RCT_EXPORT_METHOD: exported to JavaScript)
Processing: Comments, strings and (ObjC) preprocessor lines are blanked first, keeping every offset and newline, so
  braces are matched on code only. Objective-C: @interface / @implementation / @protocol blocks (to their @end) hold
  - / + methods named by their whole selector (`- (void)foo:(int)a bar:(int)b` is foo:bar:) and macro methods
  (RCT_EXPORT_METHOD(sel), RCT_REMAP_METHOD(js, sel), EX_EXPORT_METHOD_AS(js, sel)); C functions outside them are
  top-level cards; a class extension `@interface Foo ()` is dropped when the file implements Foo. Calls: [x sel…]
  sends whose keywords all appear, @selector(sel), self.getter and name( for C functions. Swift: class / struct / enum /
  protocol / extension / actor bodies hold func, init, deinit, subscript and computed properties (`var x: T {` with no
  `=`); a type nested in a type is its own top-level card; calls are matched by name (name(, self.name). A body runs
  from its declaration (with the @attribute lines above it) to its closing brace; a bodyless requirement to the end of
  its signature. Whiteboard only: ml.serving.outline is not changed.
Changed by: Claude Opus 5.5
Date: 2026-12-22
"""
from __future__ import annotations

import re
from typing import Any

OBJC_MARKS = re.compile(r"^[ \t]*(?:@(?:interface|protocol|implementation|class|property)\b|#import\b)", re.M)
CONTAINER = re.compile(r"^[ \t]*@(interface|implementation|protocol)\s+([A-Za-z_]\w*)[ \t]*(\([ \t]*(\w*)[ \t]*\))?([^\n]*)", re.M)
OBJC_END = re.compile(r"^[ \t]*@end\b", re.M)
MACRO_METHOD = re.compile(r"\b([A-Z][A-Z0-9]*_(?:[A-Z0-9_]*_)?(?:METHOD(?:_AS)?|CUSTOM_VIEW_PROPERTY|CUSTOM_SHADOW_PROPERTY))\s*\(")
C_FUNC = re.compile(r"(?:^|[\s*&])(~?[A-Za-z_][\w:~]*)\s*\(([^{};]*)\)\s*(?:const\s*)?(?:noexcept\s*)?(?:override\s*)?$", re.S)
C_NOT = {"if", "for", "while", "switch", "return", "sizeof", "catch", "else", "do", "case", "defined", "decltype",
         "alignof", "typeof", "__attribute__", "operator", "using", "typedef", "dispatch_once", "dispatch_async"}
SWIFT_DECL = re.compile(
    r"^[ \t]*(?:@[A-Za-z_]\w*(?:\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*\))?\s+)*"
    r"(?:(?:public|private|fileprivate|internal|open|package|final|static|class|override|mutating|nonmutating|convenience|"
    r"required|lazy|weak|unowned|dynamic|optional|indirect|nonisolated|isolated|distributed|"
    r"(?:public|private|fileprivate|internal|package|open)\(set\))\s+)*"
    r"(?P<kw>class|struct|enum|protocol|extension|actor|func|init|deinit|subscript|var)\b", re.M)
SWIFT_TYPES = {"class", "struct", "enum", "protocol", "extension", "actor"}
SWIFT_GOES_ON = re.compile(r"\s*(?:->|throws\b|rethrows\b|async\b|where\b|[:,{&|.]|\)|>)")
SWIFT_ENTRY_ATTRS = re.compile(r"@(?:main|UIApplicationMain|NSApplicationMain)\b")


# Input: path (str), text (str)
# Output: str | None
# Processing: Which scanner a file needs: "objc" for .m / .mm and a .h with ObjC marks (@interface, #import), "swift" for .swift, else None.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def language_of(path: str, text: str) -> str | None:
    low = path.lower()
    if low.endswith(".swift"):
        return "swift"
    if low.endswith((".m", ".mm")):
        return "objc"
    if low.endswith(".h") and OBJC_MARKS.search(text):
        return "objc"
    return None


# Input: text (str), swift (bool)
# Output: str
# Processing: The text with comments and string/char literals (Swift """…""" and #"…"# too) turned to spaces, newlines kept; ObjC preprocessor lines blanked as well.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def blank(text: str, swift: bool) -> str:
    out = list(text)
    n, i = len(text), 0

    # Input: a (int), b (int)
    # Output: None
    # Processing: Spaces over text[a:b], keeping newlines.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def wipe(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    line_start = True
    while i < n:
        ch = text[i]
        if not swift and line_start and ch == "#" or (not swift and line_start and ch in " \t"
                                                       and text[i:].lstrip(" \t").startswith("#")):
            j = i
            while True:  # a preprocessor line, with its \ continuations
                e = text.find("\n", j)
                e = n if e < 0 else e
                if e > 0 and text[e - 1] == "\\" and e < n:
                    j = e + 1
                    continue
                break
            wipe(i, e)
            i, line_start = e, False
            continue
        line_start = ch == "\n"
        if text.startswith("//", i):
            e = text.find("\n", i)
            e = n if e < 0 else e
            wipe(i, e)
            i = e
        elif text.startswith("/*", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if swift and text.startswith("/*", j):
                    depth, j = depth + 1, j + 2
                elif text.startswith("*/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            wipe(i, j)
            i = j
        elif swift and text.startswith('"""', i):
            e = text.find('"""', i + 3)
            e = n if e < 0 else e + 3
            wipe(i + 3, e - 3)
            i = e
        elif ch == '"' or (swift and ch == "#" and text.startswith('#"', i)):
            raw = ch == "#"
            j = i + (2 if raw else 1)
            while j < n and text[j] != "\n":
                if text[j] == "\\" and not raw:
                    j += 2
                    continue
                if text[j] == '"':
                    break
                j += 1
            wipe(i + 1, j)
            i = j + (2 if raw else 1)
        elif ch == "'" and not swift:
            j = i + 1
            while j < n and text[j] not in "'\n":
                j += 2 if text[j] == "\\" else 1
            wipe(i + 1, j)
            i = j + 1
        else:
            i += 1
    return "".join(out)


# Input: code (str: blanked), at (int: index of an opening brace)
# Output: int
# Processing: The index of the brace that closes it (the end of the text when it never closes).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def close_of(code: str, at: int) -> int:
    depth = 0
    for k in range(at, len(code)):
        if code[k] == "{":
            depth += 1
        elif code[k] == "}":
            depth -= 1
            if depth == 0:
                return k
    return len(code) - 1


# Input: code (str), at (int)
# Output: int
# Processing: The 1-based line number of an index.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def line_at(code: str, at: int) -> int:
    return code.count("\n", 0, at) + 1


# Input: lines (list[str]: the original text), start (int: a definition's first line)
# Output: str
# Processing: The first meaningful line of the comment right above a definition (///, //, /** */), or "".
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def doc_above(lines: list[str], start: int) -> str:
    found: list[str] = []
    k = start - 2
    while k >= 0 and len(found) < 12:
        s = lines[k].strip()
        if not s.startswith(("//", "/*", "*")):
            break
        found.append(re.sub(r"\s*\*+/\s*$", "", s.lstrip("/*! ").strip()))
        k -= 1
    text = [t for t in reversed(found) if t and not t.startswith(("@", "MARK:", "TODO", "FIXME", "-"))]
    return text[0][:120] if text else ""


# Input: code (str: blanked), at (int: index just past a method's - or +)
# Output: tuple[str, int] | None
# Processing: An ObjC method's selector and where its head ends (the index of its { or ;): skips the (return type), then reads `part` or `part:(type)arg` pairs, `, ...` varargs too; None when it is no method head.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def selector_at(code: str, at: int) -> tuple[str, int] | None:
    i, n = at, len(code)

    # Input: k (int: index of an opening parenthesis)
    # Output: int
    # Processing: The index just past its closing parenthesis.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def past_parens(k: int) -> int:
        depth = 0
        while k < n:
            if code[k] == "(":
                depth += 1
            elif code[k] == ")":
                depth -= 1
                if depth == 0:
                    return k + 1
            k += 1
        return n

    while i < n and code[i].isspace():
        i += 1
    if i < n and code[i] == "(":
        i = past_parens(i)
    parts: list[str] = []
    keyword = False
    while i < n:
        while i < n and code[i].isspace():
            i += 1
        m = re.compile(r"[A-Za-z_]\w*").match(code, i)
        if not m:
            break
        word, j = m.group(), m.end()
        while j < n and code[j] in " \t":
            j += 1
        if j < n and code[j] == ":":
            keyword = True
            parts.append(word + ":")
            j += 1
            while j < n and code[j].isspace():
                j += 1
            if j < n and code[j] == "(":
                j = past_parens(j)
            arg = re.compile(r"\s*[A-Za-z_]\w*").match(code, j)
            i = arg.end() if arg else j
        elif not parts:
            parts.append(word)
            i = j
            break
        elif keyword and word in ("NS_SWIFT_NAME", "NS_REFINED_FOR_SWIFT", "API_AVAILABLE", "__attribute__",
                                  "NS_DESIGNATED_INITIALIZER", "NS_UNAVAILABLE", "API_UNAVAILABLE") or word.isupper():
            i = past_parens(j) if j < n and code[j] == "(" else j  # trailing attribute macros
        else:
            break
    if not parts:
        return None
    while i < n and code[i] not in "{;@":
        if code[i] == "(":
            i = past_parens(i)
            continue
        if code[i] in "-+" and code[i - 1] == "\n":
            return None
        i += 1
    if i >= n or code[i] == "@":
        return None
    return "".join(parts), i


# Input: inner (str: the text inside a macro method's parentheses), macro (str)
# Output: tuple[str, str]
# Processing: (selector, JavaScript name) of RCT_EXPORT_METHOD(sel), RCT_REMAP_METHOD(js, sel) and *_METHOD_AS(js, sel); a CUSTOM_VIEW_PROPERTY(name, type, cls) is its name.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def macro_selector(inner: str, macro: str) -> tuple[str, str]:
    if "PROPERTY" in macro:
        name = inner.split(",")[0].strip()
        return name, name
    js = ""
    if "REMAP" in macro or macro.endswith("_AS"):
        js, _, inner = inner.partition(",")
        js = js.strip()
    found = selector_at("(void)" + inner + "{", 0)
    sel = found[0] if found else inner.strip().split("(")[0].strip()
    return sel, js or sel.split(":")[0]


# Input: head (str: the code before a { or ;, whitespace collapsed)
# Output: str | None
# Processing: The name of the C function a head declares (`static BOOL Equal(UIEdgeInsets a, ...)`, `Foo::bar()`), or None: no keywords, typedefs, assignments or ALL_CAPS macro calls.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def c_function(head: str) -> str | None:
    f = C_FUNC.search(head)
    if not f or re.match(r"(?:typedef|struct|enum|union|class|return|using|@)", head):
        return None
    name, before = f.group(1), head[:f.start(1)].strip()
    if "=" in before or name in C_NOT or re.fullmatch(r"[A-Z][A-Z0-9_]+", name) or "@" in before:
        return None
    if re.search(r"[\w*&>]$", before) and not re.search(r"\b(?:return|else|do|new|throw)$", before):
        return name
    return name if not before and "::" in name else None


# Input: code (str: blanked), last (int: where the statement starts), stop (int: its { or ;)
# Output: int
# Processing: Where a C function's own text starts: past the blank space and any whole lines of ALL_CAPS macro calls (RCT_EXPORT_MODULE()) left before it with no semicolon.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def c_start(code: str, last: int, stop: int) -> int:
    start = last + len(code[last:stop]) - len(code[last:stop].lstrip())
    while True:
        m = re.compile(r"[A-Z][A-Z0-9_]*\s*\([^\n]*\)[ \t]*\n\s*").match(code, start)
        if not m or m.end() >= stop:
            return start
        start = m.end()


# Input: text (str: an Objective-C file)
# Output: tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]
# Processing: Cards (containers with their methods, top-level C functions), calls between them and entry reasons (exported to JavaScript).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def scan_objc(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    code = blank(text, swift=False)
    lines = text.splitlines()
    cards: list[dict[str, Any]] = []
    reasons: dict[str, str] = {}
    bodies: list[tuple[str, str | None, int, int]] = []  # (qual, owner, body start, body end) for calls
    spans: list[tuple[int, int, re.Match[str]]] = []
    pos = 0
    for m in CONTAINER.finditer(code):
        if m.start() < pos:
            continue
        rest = m.group(5) or ""
        if m.group(1) == "protocol" and not m.group(3) and re.match(r"\s*(?:,\s*\w+\s*)*;", rest):
            continue  # @protocol Foo; a forward declaration
        end = OBJC_END.search(code, m.end())
        stop = end.end() if end else len(code)
        spans.append((m.start(), stop, m))
        pos = stop
    implemented = {m.group(2) for _, _, m in spans if m.group(1) == "implementation" and not m.group(3)}
    prototypes: list[dict[str, Any]] = []  # C function declarations, kept when the file does not define them

    # Input: a (int), b (int), owner (dict[str, Any] | None)
    # Output: None
    # Processing: Reads methods, macro methods and C functions between two indices; methods go to owner's members, C functions to the top.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def walk(a: int, b: int, owner: dict[str, Any] | None) -> None:
        i, last = a, a
        while i < b:
            ch = code[i]
            at_line = owner is not None and ch in "-+" and code[code.rfind("\n", 0, i) + 1:i].strip() == ""
            if at_line and re.match(r"[-+]\s*\(", code[i:i + 80]):
                found = selector_at(code, i + 1)
                if found:
                    sel, head_end = found
                    end = close_of(code, head_end) if code[head_end] == "{" else head_end
                    start_line = line_at(code, i)
                    sig = " ".join(text[i:head_end].split())[:160]
                    card = {"name": sel, "kind": "function", "sig": sig, "lines": [start_line, line_at(code, end)]}
                    doc = doc_above(lines, start_line)
                    if doc:
                        card["doc"] = doc
                    owner.setdefault("members", []).append(card)
                    if code[head_end] == "{":
                        bodies.append((f"{owner['name']}.{sel}", owner["name"], head_end, end))
                    i = last = end + 1
                    continue
            macro = MACRO_METHOD.match(code, i) if owner is not None and (ch.isupper() and code[i - 1:i] in ("\n", " ", "\t", "")) else None
            if macro:
                depth, k = 0, macro.end() - 1
                while k < b:
                    depth += {"(": 1, ")": -1}.get(code[k], 0)
                    if depth == 0:
                        break
                    k += 1
                brace = k + 1
                while brace < b and code[brace].isspace():
                    brace += 1
                if brace < b and code[brace] == "{":
                    sel, js = macro_selector(code[macro.end():k], macro.group(1))
                    end = close_of(code, brace)
                    start_line = line_at(code, i)
                    card = {"name": sel, "kind": "function", "sig": " ".join(text[i:k + 1].split())[:160],
                            "lines": [start_line, line_at(code, end)]}
                    doc = doc_above(lines, start_line)
                    if doc:
                        card["doc"] = doc
                    owner.setdefault("members", []).append(card)
                    qual = f"{owner['name']}.{sel}"
                    reasons[qual] = ("a view property set from JavaScript" if "PROPERTY" in macro.group(1)
                                     else f"exported to JavaScript as {js}")
                    bodies.append((qual, owner["name"], brace, end))
                    i = last = end + 1
                    continue
            if ch == "{":
                stmt = code[last:i]
                end = close_of(code, i)
                head = " ".join(stmt.split())
                if re.search(r'(?:\bnamespace\b[\w\s:]*|\bextern\b\s*)$', head) and owner is None:
                    i = last = i + 1  # namespace x { / extern "C" {: its functions are top-level
                    continue
                name = c_function(head)
                if name:
                    start = c_start(code, last, i)
                    start_line = line_at(code, start)
                    card = {"name": name, "kind": "function", "sig": " ".join(text[start:i].split())[:160],
                            "lines": [start_line, line_at(code, end)]}
                    doc = doc_above(lines, start_line)
                    if doc:
                        card["doc"] = doc
                    cards.append(card)
                    bodies.append((name, None, i, end))
                i = last = end + 1
                continue
            if ch == ";" and owner is None and (name := c_function(" ".join(code[last:i].split()))):
                start = c_start(code, last, i)  # a prototype: BOOL Equal(UIEdgeInsets a, UIEdgeInsets b);
                card = {"name": name, "kind": "function", "sig": " ".join(text[start:i].split())[:160],
                        "lines": [line_at(code, start), line_at(code, i)]}
                doc = doc_above(lines, card["lines"][0])
                if doc:
                    card["doc"] = doc
                prototypes.append(card)
            if ch == ";" or ch == "}":
                last = i + 1
            i += 1

    cursor = 0
    for start, stop, m in spans:
        walk(cursor, start, None)
        kind, name, cat = m.group(1), m.group(2), m.group(3)
        if kind == "interface" and cat is not None and not m.group(4) and name in implemented:
            cursor = stop  # @interface Foo () in Foo.m: private declarations of the class implemented below
            continue
        label = name if cat is None else (f"{name}+{m.group(4)}" if m.group(4) else f"{name} (extension)")
        head = " ".join(text[m.start():m.end()].split())
        end_line = line_at(code, stop - 1)
        card = {"name": label, "kind": "class", "sig": head[:160], "lines": [line_at(code, m.start()), end_line]}
        doc = doc_above(lines, card["lines"][0])
        if doc:
            card["doc"] = doc
        cards.append(card)
        body_start = m.end()
        walk(body_start, stop, card)
        cursor = stop
    walk(cursor, len(code), None)
    defined = {c["name"] for c in cards}
    for card in prototypes:
        if card["name"] not in defined:
            cards.append(card)
            defined.add(card["name"])
    cards.sort(key=lambda c: c["lines"][0])
    return cards, objc_calls(code, cards, bodies), reasons


# Input: code (str: blanked), cards (list[dict[str, Any]]), bodies (list[tuple[str, str | None, int, int]])
# Output: list[dict[str, Any]]
# Processing: Calls between ObjC cards: [x sel] / [x a:… b:…] sends whose keywords all appear inside the brackets (the longest such selector wins), @selector(sel), self.getter, and name( for C functions; the caller's own class first, else the one class that has it.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def objc_calls(code: str, cards: list[dict[str, Any]], bodies: list[tuple[str, str | None, int, int]]) -> list[dict[str, Any]]:
    owners: dict[str, list[str]] = {}  # selector -> classes (card names) that define it
    for c in cards:
        for m in c.get("members", []):
            owners.setdefault(m["name"], [])
            if c["name"] not in owners[m["name"]]:
                owners[m["name"]].append(c["name"])
    functions = {c["name"] for c in cards if c["kind"] == "function"}
    by_first: dict[str, list[str]] = {}
    for sel in owners:
        by_first.setdefault(sel.split(":")[0], []).append(sel)
    counts: dict[tuple[str, str], int] = {}

    # Input: qual (str), owner (str | None), sel (str)
    # Output: None
    # Processing: Counts one call from qual to the class that has sel.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def hit(qual: str, owner: str | None, sel: str) -> None:
        have = owners.get(sel, [])
        cls = owner if owner in have else (have[0] if len(have) == 1 else None)
        if cls and f"{cls}.{sel}" != qual:
            counts[(qual, f"{cls}.{sel}")] = counts.get((qual, f"{cls}.{sel}"), 0) + 1

    words = "|".join(re.escape(w) for w in sorted(by_first, key=len, reverse=True))
    sends = re.compile(r"[\w\])}\s](" + words + r")\s*([:\]])") if words else None
    calls = re.compile(r"(?<![\w.$>])(" + "|".join(re.escape(f) for f in sorted(functions, key=len, reverse=True)) + r")\s*\(") if functions else None
    for qual, owner, a, b in bodies:
        body = code[a + 1:b]
        if sends:
            for m in sends.finditer(body):
                first = m.group(1)
                if m.group(2) == "]":
                    if first in owners:
                        hit(qual, owner, first)
                    continue
                depth, k = 0, m.end()
                while k < len(body):
                    depth += {"[": 1, "]": -1}.get(body[k], 0)
                    if depth < 0:
                        break
                    k += 1
                inside = body[m.start(1):k]
                fits = [s for s in by_first[first] if ":" in s and all(
                    re.search(rf"(?<![\w.]){re.escape(p)}\s*:", inside) for p in s.split(":")[1:-1])]
                if fits:
                    hit(qual, owner, max(fits, key=len))
        for m in re.finditer(r"@selector\(\s*([\w:]+)\s*\)", body):
            if m.group(1) in owners:
                hit(qual, owner, m.group(1))
        for m in re.finditer(r"\bself\.(\w+)\b(?!\s*=[^=])", body):
            if m.group(1) in owners:
                hit(qual, owner, m.group(1))
        if calls:
            for m in calls.finditer(body):
                if m.group(1) != qual:
                    counts[(qual, m.group(1))] = counts.get((qual, m.group(1)), 0) + 1
    return [{"from": a, "to": b, "count": n} for (a, b), n in sorted(counts.items())]


# Input: code (str: blanked Swift), at (int: index just past a declaration's keyword and name)
# Output: tuple[int, bool]
# Processing: Where a Swift declaration's head ends and whether a body follows: the index of its { (True), or of the end of its last signature line (False); a `=` before any { means a stored value (False).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def swift_head(code: str, at: int) -> tuple[int, bool]:
    depth, i, n = 0, at, len(code)
    while i < n:
        ch = code[i]
        if ch in "([<" and not (ch == "<" and code[i - 1:i] == " " and code[i + 1:i + 2] in " ="):
            depth += 1
        elif ch in ")]>" and depth and not (ch == ">" and code[i - 1:i] == "-"):
            depth -= 1
        elif depth == 0:
            if ch == "{":
                return i, True
            if ch == "=" and code[i + 1:i + 2] != "=" and code[i - 1:i] not in "!<>=":
                e = code.find("\n", i)
                return (n if e < 0 else e), False
            if ch == "\n":
                if not SWIFT_GOES_ON.match(code, i + 1):
                    return i, False
        i += 1
    return n, False


# Input: text (str: a Swift file)
# Output: tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]
# Processing: Cards (types with their functions, initialisers, subscripts and computed properties; top-level functions), calls between them by name and entry reasons (@main).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def scan_swift(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    from backend.whiteboard.functions import calls_among

    code = blank(text, swift=True)
    lines = text.splitlines()
    depth_at = [0] * (len(code) + 1)
    d = 0
    for k, ch in enumerate(code):
        depth_at[k] = d
        d += 1 if ch == "{" else -1 if ch == "}" else 0
    cards: list[dict[str, Any]] = []
    reasons: dict[str, str] = {}

    # Input: a (int), b (int), depth (int), owner (dict[str, Any] | None)
    # Output: None
    # Processing: The declarations at one brace depth between two indices: types recurse (a nested type is its own card), others become owner's members or top-level cards.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def walk(a: int, b: int, depth: int, owner: dict[str, Any] | None) -> None:
        for m in SWIFT_DECL.finditer(code, a, b):
            kw_at = m.start("kw")
            if depth_at[kw_at] != depth:
                continue
            kw = m.group("kw")
            rest = code[m.end():m.end() + 200]
            if kw in SWIFT_TYPES:
                nm = re.match(r"\s+([A-Za-z_][\w.]*)", rest)
            elif kw == "func":
                nm = re.match(r"\s+([^\s(<]+)", rest)
            elif kw == "var":
                nm = re.match(r"\s+([A-Za-z_]\w*)", rest)
            else:
                nm = re.match(r"([?!]?)", rest)
            if not nm:
                continue
            name = kw if kw in ("init", "deinit", "subscript") else nm.group(1)
            head_end, has_body = swift_head(code, m.end() + nm.end())
            if kw == "var" and not has_body:
                continue  # a stored property
            if kw == "var" and re.search(r"\b(?:willSet|didSet)\b", code[head_end:head_end + 200].split("}")[0]):
                continue  # a stored property with observers
            end = close_of(code, head_end) if has_body else head_end
            start_line = line_at(code, m.start() + (len(code[m.start():kw_at]) - len(code[m.start():kw_at].lstrip())))
            attrs = re.match(r"\s*((?:@[^\n]*\n\s*)*)", code[m.start():kw_at])
            sig_from = kw_at
            mods = re.search(r"(?:^|\n)[ \t]*((?:[a-z]+(?:\(set\))?\s+)*)$", code[m.start():kw_at])
            if mods:
                sig_from = kw_at - len(mods.group(1))
            sig = " ".join(text[sig_from:head_end].split())[:160]
            card: dict[str, Any] = {"name": name, "kind": "class" if kw in SWIFT_TYPES else "function", "sig": sig,
                                    "lines": [start_line, line_at(code, end - 1 if not has_body and end > 0 and code[end - 1:end] == "\n" else end)]}
            doc = doc_above(lines, start_line)
            if doc:
                card["doc"] = doc
            if attrs and SWIFT_ENTRY_ATTRS.search(text[m.start():kw_at]):
                reasons[name] = "the app's entry point"
            if kw in SWIFT_TYPES:
                cards.append(card)
                if has_body:
                    walk(head_end + 1, end, depth + 1, card)
            elif owner is not None:
                owner.setdefault("members", []).append(card)
            else:
                cards.append(card)

    walk(0, len(code), 0, None)
    cards.sort(key=lambda c: c["lines"][0])
    return cards, calls_among(code.splitlines(), cards), reasons


# Input: path (str), text (str)
# Output: dict[str, Any] | None
# Processing: {language, items, calls, reasons} for an Objective-C or Swift file, or None for any other file.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def scan(path: str, text: str) -> dict[str, Any] | None:
    language = language_of(path, text)
    if language is None:
        return None
    cards, calls, reasons = scan_objc(text) if language == "objc" else scan_swift(text)
    return {"language": language, "items": cards, "calls": calls, "reasons": reasons}
