"""Clean an AI's /sketch drawing before it goes on the whiteboard, so the board's text is accurate and readable.

Models write names the way their training diagrams did: with emoji ("🐘 PostgreSQL 16"), Markdown ("**API**"),
escaped line breaks ("workingSet\\nMemTable"), the same part twice ("Session Manager", "SessionManager") and long
descriptions ("HTTP boundary Fiber handlers + middleware (Go 1.22, port 8080)"). This step, with no AI:

* cleans every new name and arrow label (no emoji, Markdown or line breaks; short);
* merges names that differ only in spacing, case or punctuation, or by a trailing detail ("Orders API" and
  "Orders API (Flask, port 5000)"), so one part is one block and every arrow finds its box;
* drops boxes the project never mentions anywhere -- not in a path, the code, its config or its docs -- and their
  arrows (databases and queues stay: the code often shows them only through a driver, like psycopg2), so the board never shows a part that is not there (people, "User" or "Browser", always stay);
* drops arrows from a part to itself and repeated arrows.

Names of blocks already on the whiteboard are left exactly as they are, so a redraw can still point at them.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable

KINDS = ("service", "server", "database", "queue", "external")
MAX_NAME = 48
"""Characters a block name keeps at most; a longer one is cut at its own break (" (", " - ", ":") or a word."""
MAX_LABEL_WORDS = 5
TRUSTED_KINDS = ("database", "queue")
"""Kinds never dropped as made up: the code often shows them only through a driver (psycopg2 for Postgres,
sqlite3 for SQLite), so a missing word does not mean a missing part."""
MAX_LABEL = 32
KIND_LINE = re.compile(r"^\s*(" + "|".join(KINDS) + r")\s+(.*)$", re.IGNORECASE)
SUMMARY = re.compile(r"\s+--summary\s+[\"']([^\"']*)[\"']\s*$")
TRAILING_QUOTE = re.compile(r"\s+[\"']([^\"']+)[\"']\s*$")
MARKDOWN = re.compile(r"\*\*|__|`|~~|^#+\s*|^[-*]\s+")
ESCAPED_BREAK = re.compile(r"\\[nrt]|<br\s*/?>", re.IGNORECASE)
BREAKS_AT = (" (", " - ", " – ", " — ", ": ", " | ", " / ")


# Input: char (str)
# Output: bool
# Processing: Whether a character is a picture rather than writing: emoji, symbols, joiners and variation selectors.
# Changed by: Claude Code
# Date: 2026-12-14
def is_picture(char: str) -> bool:
    if char in "\u200d\u20e3" or "\ufe00" <= char <= "\ufe0f":
        return True
    return unicodedata.category(char) in ("So", "Sk", "Cs", "Co")


# Input: text (str), limit (int)
# Output: str
# Processing: Text cut to at most limit characters at its first own break (" (", " - ", ": ", " | "), else at the last whole word.
# Changed by: Claude Code
# Date: 2026-12-14
def shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    breaks = sorted(text.find(mark) for mark in BREAKS_AT if text.find(mark) >= 3)
    if breaks and breaks[0] <= limit:  # the first break: "Angular hub | Port: 4600" is "Angular hub"
        return text[: breaks[0]].strip()
    cut = text[:limit].rsplit(" ", 1)[0].strip()
    return (cut if len(cut) >= 3 else text[:limit]).rstrip(" -:,;|/(+&")


# Input: text (str), limit (int)
# Output: str
# Processing: A name or label as the board shows it: no emoji, Markdown, line breaks or double quotes, spaces collapsed, no stray punctuation at the ends, an unclosed bracket closed, at most limit characters.
# Changed by: Claude Code
# Date: 2026-12-14
def clean(text: str, limit: int = MAX_NAME) -> str:
    text = ESCAPED_BREAK.sub(" ", str(text))
    text = "".join(" " if is_picture(c) or c in "\r\n\t\"" else c for c in text)
    text = MARKDOWN.sub("", text.strip())
    text = re.sub(r"\s+", " ", text).strip(" -–—:;,|.·")
    text = shorten(text, limit)
    if text.count("(") > text.count(")"):
        text = text.rsplit("(", 1)[0].strip() if text.rsplit("(", 1)[0].strip() else text + ")"
    return text.strip(" -–—:;,|.·+&")


# Input: label (str)
# Output: str
# Processing: An arrow label kept to a few words ("POST /orders", "reads", "sends email").
# Changed by: Claude Code
# Date: 2026-12-14
def clean_label(label: str) -> str:
    text = clean(label, MAX_LABEL)
    return " ".join(text.split()[:MAX_LABEL_WORDS])


# Input: name (str)
# Output: str
# Processing: The key two spellings of one part share: lower case, letters and digits only ("Session Manager" and "session-manager" both "sessionmanager").
# Changed by: Claude Code
# Date: 2026-12-14
def key_of(name: str) -> str:
    return re.sub(r"[\W_]+", "", name.lower()) or name.lower()


# Input: name (str)
# Output: str
# Processing: A name without its trailing detail ("Orders API (Flask, port 5000)" is "Orders API"), so a short mention elsewhere in the drawing finds it.
# Changed by: Claude Code
# Date: 2026-12-14
def head_of(name: str) -> str:
    breaks = sorted(name.find(mark) for mark in BREAKS_AT if name.find(mark) >= 3)
    return name[: breaks[0]].strip() if breaks else name


# Input: text (str)
# Output: list[str]
# Processing: The comma-separated names of a sketch line part (quotes kept together, as /sketch reads them).
# Changed by: Claude Code
# Date: 2026-12-14
def split_names(text: str) -> list[str]:
    from backend.whiteboard.ops.sketch import names

    return names(text)


# Input: line (str)
# Output: tuple[str, str]
# Processing: An arrow line split into its path and its label, read as /sketch reads it: a trailing quoted text is the label only when a target is still left after the last "->" ('a -> "Big API"' names the target).
# Changed by: Claude Code
# Date: 2026-12-14
def split_label(line: str) -> tuple[str, str]:
    quoted = TRAILING_QUOTE.search(line)
    if quoted and "->" not in quoted.group(1) and line[: quoted.start()].split("->")[-1].strip():
        return line[: quoted.start()], quoted.group(1)
    return line, ""


# Input: root (Path)
# Output: dict[str, Any] | None
# Processing: What the project's code, config and docs mention (the checker's facts), or None when there is nothing to check against.
# Changed by: Claude Code
# Date: 2026-12-14
def project_facts(root: Path) -> dict[str, Any] | None:
    try:
        from ml.whiteboard_data.check import facts

        known = facts(root)
    except Exception:  # the check is a bonus: a drawing is never refused because it failed
        return None
    return known if known["files"] or known["docs"] else None


class Tidy:
    """One drawing's cleanup: the names seen so far, and which of them are kept."""

    # Input: existing (Iterable[str]), known (dict[str, Any] | None)
    # Output: None
    # Processing: Start with the names already on the whiteboard (kept as they are) and the project's facts.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def __init__(self, existing: Iterable[str], known: dict[str, Any] | None) -> None:
        self.existing = {name.lower(): name for name in existing}
        self.spelling: dict[str, str] = {key_of(name): name for name in self.existing.values()}
        self.short: dict[str, str] = {key_of(head_of(name)): name for name in self.existing.values()}
        self.known = known
        self.dropped: list[str] = []
        self.cleaned: dict[str, str] = {}

    # Input: raw (str), kind (str)
    # Output: str | None
    # Processing: The name a raw name becomes: a block already on the board as it is; else cleaned and merged with an earlier spelling of the same part (also one that differs only by a trailing detail); None when the project never mentions it (databases and queues are never dropped).
    # Changed by: Claude Code
    # Date: 2026-12-14
    def name(self, raw: str, kind: str = "") -> str | None:
        raw = raw.strip()
        if raw.lower() in self.existing:
            return self.existing[raw.lower()]
        if raw in self.cleaned:
            return self.cleaned[raw] or None
        name = clean(raw)
        key, short = key_of(name), key_of(head_of(name))
        if not name:
            result = ""
        elif key in self.spelling:
            result = self.spelling[key]
        elif short in self.spelling:  # "Orders API (Flask)" after "Orders API"
            result = self.spelling[short]
        elif key in self.short:  # "Orders API" after "Orders API (Flask, port 5000)"
            result = self.short[key]
        elif kind not in TRUSTED_KINDS and self.invented(name):
            self.dropped.append(name)
            result = ""
        else:
            self.spelling[key] = name
            self.short.setdefault(short, name)
            result = name
        self.cleaned[raw] = result
        return result or None

    # Input: name (str)
    # Output: bool
    # Processing: Whether nothing in the project mentions a box name (people like "User" are never invented).
    # Changed by: Claude Code
    # Date: 2026-12-14
    def invented(self, name: str) -> bool:
        if self.known is None:
            return False
        from ml.whiteboard_data.check import ground, is_actor

        return not is_actor(name) and ground(name, self.known)[1] == 0.0

    # Input: line (str)
    # Output: str | None
    # Processing: One sketch line cleaned, or None when nothing of it is left.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def line(self, line: str) -> str | None:
        kind = KIND_LINE.match(line)
        if kind:
            rest, summary = kind.group(2), ""
            tail = SUMMARY.search(rest)
            if tail:
                rest, summary = rest[: tail.start()], f' --summary "{clean(tail.group(1), 200)}"'
            verb = kind.group(1).lower()
            kept = list(dict.fromkeys(n for n in (self.name(raw, verb) for raw in split_names(rest)) if n))
            return f"{verb} " + ", ".join(f'"{n}"' for n in kept) + summary if kept else None
        verb = line.split(" ", 1)[0].lower()
        if "->" in line and verb not in ("unlink", "rename", "remove"):
            return self.arrow(line)
        return line

    # Input: line (str)
    # Output: str | None
    # Processing: An arrow line with clean names and label; sides that were dropped leave it out, as does an arrow to itself.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def arrow(self, line: str) -> str | None:
        line, label = split_label(line)
        label = clean_label(label) if label else ""
        stages = [list(dict.fromkeys(n for n in (self.name(raw) for raw in split_names(part)) if n))
                  for part in line.split("->")]
        if len(stages) < 2 or not all(stages):
            return None
        if len(stages) == 2 and len(stages[0]) == len(stages[1]) == 1 and stages[0][0] == stages[1][0]:
            return None
        text = " -> ".join(", ".join(f'"{n}"' for n in stage) for stage in stages)
        return f'{text} "{label}"' if label else text


# Input: lines (list[str]), root (Path | None), existing (Iterable[str])
# Output: tuple[list[str], dict[str, Any]]
# Processing: The drawing's lines cleaned (see the module notes), repeats removed, and what was dropped.
# Changed by: Claude Code
# Date: 2026-12-14
def tidy_lines(lines: list[str], root: Path | None = None, existing: Iterable[str] = ()) -> tuple[list[str], dict[str, Any]]:
    tidy = Tidy(existing, project_facts(root) if root is not None else None)
    out = [t for t in (tidy.line(line) for line in lines) if t]
    seen_arrows: set[str] = set()
    kept: list[str] = []
    for line in out:
        key = split_label(line)[0] if "->" in line else line
        if key in seen_arrows:
            continue
        seen_arrows.add(key)
        kept.append(line)
    return kept, {"dropped": tidy.dropped, "renamed": {raw: new for raw, new in tidy.cleaned.items() if new and new != raw}}


# Input: board (Any), root (Path), lines (list[str])
# Output: list[str]
# Processing: tidy_lines for a drawing about to go on a whiteboard: the names of the blocks it already shows are kept as they are.
# Changed by: Claude Code
# Date: 2026-12-14
def for_board(board: Any, root: Path, lines: list[str]) -> list[str]:
    from backend.whiteboard.ops.sketch import LAYER

    existing = [b.name for b in board.blocks.values() if b.layer == LAYER]
    return tidy_lines(lines, root, existing)[0]
