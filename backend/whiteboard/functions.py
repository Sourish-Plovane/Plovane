"""
Input: A project root and one source file inside it
Output: The file's functions and classes (name, signature, line range, first doc line, methods) and which call which
Processing: The outline comes from ml.serving.outline.outline_file. For languages whose outline is flat (JavaScript,
  C and the like) an item inside a class's line range becomes one of its methods, and items inside a function's
  range are dropped. Calls are found by name: a function's lines (comments skipped) that say `other(` call `other`.
  Used by GET /api/v1/whiteboard/code/functions, the whiteboard's last zoom level (a file's functions as cards).
Changed by: Claude
Date: 2026-12-22
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

NAME = re.compile(r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:(?:def|class|struct|interface|type|function\*?|fn|func|const|let|var)\s+)?\*?\s*([A-Za-z_$][\w$]*)")
COMMENT = ("#", "//", "/*", "*", "--")
MAX_TEXT = 400_000
METHOD = re.compile(r"^([ \t]+)(?:(?:static|async|get|set|public|private|protected|readonly|override)\s+)*\*?\s*(#?[A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::[^{]+)?\{")
NOT_METHODS = {"if", "for", "while", "switch", "catch", "function", "return", "with", "else"}


# Input: sig (str)
# Output: str
# Processing: The declared name in an outline signature: "def load(path)" -> load, "class Board" -> Board, "go = () =>" -> go.
# Changed by: Claude
# Date: 2026-12-22
def name_of(sig: str) -> str:
    m = NAME.match(sig.strip())
    return m.group(1) if m else sig.split("(")[0].strip()[:40]


# Input: sig (str)
# Output: bool
# Processing: Whether a signature declares a class (or struct, interface, type).
# Changed by: Claude
# Date: 2026-12-22
def is_class(sig: str) -> bool:
    return bool(re.match(r"^(?:export\s+)?(?:default\s+)?(?:abstract\s+)?(class|struct|interface|type)\b", sig.strip()))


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
# Processing: Calls between the cards by name (name( or self.name): {from, to, count}; from and to are "name" or "Class.method".
# Changed by: Claude
# Date: 2026-12-22
def calls_among(lines: list[str], cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    leaves: list[tuple[str, str | None, dict[str, Any]]] = []
    for c in cards:
        if c.get("members"):
            leaves += [(f"{c['name']}.{m['name']}", c["name"], m) for m in c["members"]]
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
    pattern = re.compile(r"(?<![\w$])(" + alts + r")\s*\(|(?<![\w$])(?:self|this|cls)\.(" + alts + r")\b")
    counts: dict[tuple[str, str], int] = {}
    for qual, owner, card in leaves:
        start, end = card["lines"]
        for text in lines[start - 1:end]:  # the def line too: a one-line function calls there; its own name is skipped below
            if text.lstrip().startswith(COMMENT):
                continue
            for m in pattern.finditer(text):
                options = by_name[m.group(1) or m.group(2)]
                target = (next((q for q, o in options if o == owner and owner), None)
                          or next((q for q, o in options if o is None), None)
                          or (options[0][0] if len(options) == 1 else None))
                if target and target != qual:
                    counts[(qual, target)] = counts.get((qual, target), 0) + 1
    return [{"from": a, "to": b, "count": n} for (a, b), n in sorted(counts.items())]


# Input: root (Path), rel (str)
# Output: dict[str, Any]
# Processing: A file's function cards, the calls between them and its text (for the comment above each def), or an error.
# Changed by: Claude
# Date: 2026-12-22
def file_functions(root: Path, rel: str) -> dict[str, Any]:
    from ml.serving.outline import outline_file

    base = Path(root).resolve()
    found = (base / (rel or "").strip().lstrip("/")).resolve()
    if not found.is_relative_to(base) or not rel.strip():
        return {"error": "INVALID_ARGS", "message": f"{rel!r} is not a file in the project"}
    if not found.is_file():
        return {"error": "NOT_FOUND", "message": f"no file {rel!r} in the project"}
    outline = outline_file(found)
    path = found.relative_to(base).as_posix()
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
    out = {"file": path, "language": outline.get("language"), "lines": outline.get("lines"), "items": cards,
           "calls": calls_among(lines, cards), "text": text if len(text) <= MAX_TEXT else ""}
    if outline.get("about"):
        out["about"] = outline["about"]
    return out
