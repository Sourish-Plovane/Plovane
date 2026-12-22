"""Readable code for little or no money: summaries one layer up, and English line by line.

- **Summaries**: ``/summary`` gives each file block a one-line "what this is",
  shown on its tile in the folder view, and the project one line shown at the
  top. The parser writes them for free (docstring, leading comment, or what
  the file defines); ``--provider claude`` asks an AI once for every stale file
  in a single call. Each is stored in the block's ``meta`` with a fingerprint
  of the file, so it travels with the ``.plo`` through git and is only
  rewritten when the file changes. An agent that has already read a file
  can write the line itself with ``/summary set`` for no extra tokens.
- **Line by line**: ``/translate`` puts a plain-English sentence beside each
  line. Rules word the common lines (assignments, returns, loops, calls,
  definitions) for free; only lines no rule covers go to an AI, all in one
  call, and only with ``--provider``. Every AI sentence is cached by the
  line's text, so the same line anywhere in the project is never paid twice.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from typing import Any

from backend.whiteboard import codegen
from backend.whiteboard.engine import USER, Context
from backend.whiteboard.ops.english import brace_sentence, project_path, sentence, short
from backend.whiteboard.registry import OpError, flag, integer, operation
from backend.whiteboard.store import STATE_DIR

SUMMARY_WORDS = 15
"""Longest summary line kept, in words: a longer sentence is cut at its last clause that fits."""

AI_FILE_CHARS = 1500
"""Characters of each file sent when asking an AI for summaries: enough to tell what it is."""

AI_BATCH = 40
"""Files per AI call for summaries."""

AI_LINES = 200
"""Lines per AI call for translations."""

TRANSLATIONS = "translations.json"

ABBREVIATION = re.compile(r"(?:\b(?:e\.g|i\.e|aka|vs|cf|approx|incl|esp|Mr|Mrs|Ms|Dr|Fig)|(?<![\w.])[A-Z])\.$", re.I)
"""Text ending in an abbreviation whose full stop does not end the sentence."""

TODO_LINE = re.compile(r"^(?:TODO|FIXME|XXX|HACK)\b", re.I)
"""A comment line that is a note to the developer, not a description."""

NOISE_LINE = re.compile(
    r"^(?:-\*-.*-\*-|(?:vim?|ex):.*|(?:pylint|flake8|mypy|noqa|type|pragma)\b\s*[:\-].*|"
    r"(?:eslint|jshint|jscs|jslint|prettier|istanbul|c8|exported)\b.*|eslint-\S+.*|@ts-\S+.*|"
    r"global\s+[\w$]+(?:\s*[,:]\s*[\w$]+)*\s*|SPDX-License-Identifier:.*|<reference\b.*|"
    r"@(?:license|preserve|flow|format|jsx|jest-environment|vitest-environment|since)\b.*|(?:TODO|FIXME|XXX|HACK)\b.*|"
    r"all rights reserved\.?|[=\-~*#/]{3,})$", re.I)
"""A comment line that says nothing about what the file does: tool pragmas, licence tags, TODOs and rules."""

LICENCE = re.compile(r"^(?:copyright\b|\(c\)|©|licen[cs]e (?:for|notice|information)\b)|copyright (?:\(c\)|©|\d{4})|"
                     r"licensed under|permission is hereby granted|all rights reserved|without (?:any )?warranty|"
                     r"free software|spdx-license-identifier|/licen[cs]es?/|above copyright notice|"
                     r"required by applicable law|distributed under the licen[cs]e|"
                     r"[|(]\s*(?:MIT|BSD|ISC|Apache|GPL|LGPL|MPL)\b[\w .-]*\)?\s*$|\b(?:MIT|BSD|ISC|Apache|GPL)\s+licen[cs]e\b|\blicen[cs]e\b.*\b(?:below|above|follows)\b|"
                     r"^this (?:file|code|module) (?:is|was) (?:directly |mostly |largely )?(?:taken|copied|adapted|"
                     r"vendored|ported|from)\b", re.I)
"""A comment paragraph that is a copyright or licence notice, or says where copied code came from."""

CHANGELOG = re.compile(r"^(?:changes (?:from|since|to)\b|change ?log\b|history\s*:|release notes\b|version history\b)", re.I)
"""A comment paragraph that starts a list of changes: the header's description, if any, came before it."""


# Input: text (str)
# Output: str
# Processing: A short fingerprint of a file's text, to tell when a summary is out of date.
# Changed by: Claude Code
# Date: 2026-11-18
def fingerprint(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:12]


# Input: text (str)
# Output: str
# Processing: The first sentence of a passage (not cut at "e.g."); past SUMMARY_WORDS words, cut at its last clause that fits, else with "…".
# Changed by: Claude
# Date: 2026-12-21
def first_sentence(text: str) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    for stop in re.finditer(r"(?<=[.!?])\s", flat):  # not after "e.g." or "i.e.", which do not end a sentence
        if not ABBREVIATION.search(flat[:stop.start()]):
            flat = flat[:stop.start()]
            break
    words = flat.split(" ")
    if len(words) <= SUMMARY_WORDS:
        return flat
    kept = " ".join(words[:SUMMARY_WORDS])
    clauses = [m.start() for m in re.finditer(r"[,;:]\s|\s[—–-]\s|\s\(", kept) if len(kept[:m.start()].split()) >= 4
               and kept[:m.start()].count("(") == kept[:m.start()].count(")")]  # never inside brackets
    if clauses:  # a whole clause reads better than a sentence cut mid-phrase
        return kept[:clauses[-1]].rstrip(",;: ")
    return " ".join(words[:SUMMARY_WORDS - 1]).rstrip(",;:") + "…"


# Input: doc (str)
# Output: str
# Processing: A docstring without the parts that say nothing (module name, underlines, copyright, licence, TODO paragraphs, code ticks), starting with its verb.
# Changed by: Claude
# Date: 2026-12-21
def clean_doc(doc: str) -> str:
    kept = []
    for line in doc.strip().splitlines():
        bare = line.strip()
        if re.fullmatch(r"[~=\-^*#`'\"]{3,}", bare) or (re.fullmatch(r"[\w.]+", bare) and not kept):
            continue
        if re.match(r":(copyright|license|author)s?:", bare, re.I):
            break
        kept.append(line)
    paragraphs = []
    for para in re.split(r"\n\s*\n", "\n".join(kept).strip()):
        if CHANGELOG.match(para.strip()):
            break
        if useful_paragraph(para):
            paragraphs.append(para)
    text = code_marks("\n\n".join(paragraphs)).strip()
    # "This module handles X" / "It provides X" -> "Handles X" / "Provides X"
    return re.sub(r"^(?:This (?:module|file|package|script)|It)\s+(?!is\b|are\b|was\b)(\w)", lambda m: m.group(1).upper(), text)


# Input: text (str)
# Output: str
# Processing: Text without the code marks of Markdown and reST: ``name``, `name` and :class:`~a.Name` become plain names.
# Changed by: Claude
# Date: 2026-12-21
def code_marks(text: str) -> str:
    text = re.sub(r":[\w:]+:`~?([^`\n]+)`", r"\1", text)
    return re.sub(r"(``?)([^`\n]+?)\1", r"\2", text)


# Input: para (str)
# Output: bool
# Processing: Whether a comment or docstring paragraph says what the file does: not a licence, TODO, pragma or header field.
# Changed by: Claude
# Date: 2026-12-21
def useful_paragraph(para: str) -> bool:
    lines = [line.strip() for line in para.strip().splitlines() if line.strip()]
    if not lines or LICENCE.search(" ".join(lines)) or HEADER_FIELD.match(lines[0]):
        return False
    if len(re.findall(r"[A-Za-z]{2,}", re.sub(r"\S*://\S*", "", " ".join(lines)))) < 2:
        return False  # a bare link or a single word is not a description
    return any(not NOISE_LINE.match(line) for line in lines)


# Input: text (str)
# Output: str
# Processing: The first paragraph of the file's leading comments that says what it does, past shebangs, directives, pragmas, licences and TODOs.
# Changed by: Claude
# Date: 2026-12-21
def leading_comment(text: str) -> str:
    paragraphs: list[list[str]] = [[]]
    blocks = [0]  # which comment block each paragraph is in: a licence anywhere in a block drops all of it
    closing = None  # the mark that ends the block comment being read
    todo = False  # the line before was a TODO note
    for number, line in enumerate(text.splitlines()[:80]):
        bare = line.strip()
        if closing is None:
            if number == 0 and bare.startswith("#!") or re.fullmatch(r"""['"]use \w+['"];?""", bare):
                continue  # a shebang or a "use strict" directive comes before the real header
            if bare.startswith("/*"):
                bare = bare.lstrip("/*").strip()
                if "*/" in bare:
                    bare = bare.split("*/")[0]
                else:
                    closing = "*/"
                paragraphs.append([])
                blocks.append(blocks[-1] + 1)
            elif bare.startswith(("#", "//")):
                bare = bare.lstrip("#/!").strip()
            elif not bare:
                paragraphs.append([])
                blocks.append(blocks[-1] + 1)
                continue
            else:
                break  # the first line of code ends the header
        else:
            if "*/" in bare:
                bare, closing = bare.split("*/")[0], None
            bare = re.sub(r"^\*+\s?", "", bare).strip()
        if m := re.match(r"@(?:fileoverview|file|overview|description|summary)\b\s*(.*)", bare, re.I):
            bare = m.group(1)  # JSDoc file tags carry the description itself
        elif re.match(r"@\w+", bare):
            bare = ""  # other JSDoc tags (@author, @module, @param) say nothing about the purpose
        if todo and bare[:1].islower():
            continue  # the rest of a TODO note wrapped onto the next line
        todo = bool(TODO_LINE.match(bare))
        if not bare or NOISE_LINE.match(bare):
            paragraphs.append([])
            blocks.append(blocks[-1])
        else:
            paragraphs[-1].append(bare)
        if closing is None and "*/" in line:
            paragraphs.append([])  # a block comment ends its paragraph
            blocks.append(blocks[-1] + 1)
    licensed = {block for para, block in zip(paragraphs, blocks) if LICENCE.search(" ".join(para))}
    for para, block in zip(paragraphs, blocks):
        if para and CHANGELOG.match(para[0]):
            break
        if para and block not in licensed and useful_paragraph("\n".join(para)):
            words = code_marks(" ".join(para))
            return words[0].upper() + words[1:]
    return ""


# Input: path (str)
# Output: str
# Processing: A file's name as one lower-case word, to match against what it defines: _app_dirs.py -> appdirs.
# Changed by: Claude
# Date: 2026-12-21
def stem_key(path: str) -> str:
    return re.sub(r"[^a-z0-9]", "", path.rsplit("/", 1)[-1].split(".")[0].lower())


# Input: path (str), tree (ast.Module)
# Output: str
# Processing: The docstring of the file's main definition: the one named like the file, else its only public class or function.
# Changed by: Claude
# Date: 2026-12-21
def main_python_doc(path: str, tree: ast.Module) -> str:
    defs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and not n.name.startswith("_")]
    key = stem_key(path)
    named = [n for n in defs if key and re.sub(r"[^a-z0-9]", "", n.name.lower()) == key]
    classes = [n for n in defs if isinstance(n, ast.ClassDef)]
    main = named[0] if named else classes[0] if len(classes) == 1 else defs[0] if len(defs) == 1 else None
    return clean_doc(ast.get_docstring(main) or "") if main is not None else ""


# Input: path (str), text (str)
# Output: str
# Processing: The doc comment right above the file's main definition: module.exports, the default export, the only export, or the function named like the file.
# Changed by: Claude
# Date: 2026-12-21
def main_js_doc(path: str, text: str) -> str:
    lines = text.splitlines()
    key = stem_key(path)
    exports = [i for i, line in enumerate(lines) if re.match(r"\s*export\s+(?:async\s+)?(?:function|class|const)\b", line)]
    for i, line in enumerate(lines):
        name = re.match(r"\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|var)\s+([\w$]+)", line)
        if (re.match(r"\s*(?:module\.)?exports\s*=|\s*export\s+default\b", line) or exports == [i]
                or name and key and re.sub(r"[^a-z0-9]", "", name.group(1).lower()) == key):
            start = i
            while start > 0 and not lines[start - 1].strip() and i - start < 2:
                start -= 1  # a blank line may sit between the comment and the code
            while start > 0 and re.match(r"\s*(?://|/\*|\*)", lines[start - 1]):
                start -= 1
            if start < i and (comment := leading_comment("\n".join(lines[start:i]))):
                return comment
    return ""


# Input: text (str)
# Output: str
# Processing: What a tiny file that only loads or re-exports other modules hands on ("Loads a or b, depending on NODE_ENV"), else "".
# Changed by: Claude
# Date: 2026-12-21
def loader_summary(text: str) -> str:
    code = [line.strip() for line in text.splitlines() if line.strip() and not re.match(r"(?://|/\*|\*|#)", line.strip())]
    if not code or len(code) > 12 or re.search(r"\bfunction\b|=>|\bclass\b", text):
        return ""
    modules = list(dict.fromkeys(re.findall(r"""(?:require\(|from\s+|import\s+)['"]([^'"]+)['"]""", text)))
    plain = [line for line in code if not re.match(r"""(?:['"]use \w+['"];?|[{}]\s*(?:else\s*\{)?|if\s*\(.*|import\b.*|export\b.*|(?:module\.)?exports\b.*|(?:const|var|let)\s+[\w${}, ]+=\s*require\(.*)$""", line)]
    if not modules or plain:
        return ""
    env = re.search(r"process\.env\.(\w+)", text)
    if env and len(modules) > 1:
        return f"Loads {' or '.join(modules[:2])}, depending on {env.group(1)}"
    return f"{'Loads' if 'require(' in text else 'Re-exports'} {listing(modules[:3])}" + (f" and {len(modules) - 3} more" if len(modules) > 3 else "")


# Input: path (str), text (str)
# Output: str
# Processing: For a command-line script (a shebang, or a cli/bin file), its usage line: "Command line: tool <in> <out>", else "".
# Changed by: Claude
# Date: 2026-12-21
def usage_summary(path: str, text: str) -> str:
    if not (text.startswith("#!") or "/bin/" in "/" + path or stem_key(path) == "cli"):
        return ""
    m = re.search(r"""usage:\s*([^'"`\n\\]{3,80})""", text, re.I)
    return f"Command line: {m.group(1).strip()}" if m else ""


# Input: names (list[str])
# Output: str
# Processing: "a, b and c" from a list of names.
# Changed by: Claude Code
# Date: 2026-11-18
def listing(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


HEADER_FIELD = re.compile(r"^\s*(?:[*#/!<\-]+\s*)?(Input|Output|Processing|Changed by|Date)\s*:\s*(.*)$")
"""One field of a file header written as Input / Output / Processing / Changed by / Date, in any comment style."""


# Input: text (str), path (str)
# Output: str
# Processing: The file's purpose from its leading Input/Output/Processing header: the Processing, or the Output when that is a description (not a type) and the Processing runs too long; "" without one.
# Changed by: Claude
# Date: 2026-12-21
def header_purpose(text: str, path: str = "") -> str:
    comment: list[str] = []  # the file's leading comment, one entry per line, without comment marks
    closing = None  # the mark that ends the block comment being read
    for line in text.splitlines()[:60]:
        bare = line.strip()
        if closing is None:
            start = next((pair for pair in (("/*", "*/"), ("<!--", "-->"), ('"""', '"""'), ("'''", "'''"))
                          if bare.startswith(pair[0])), None)
            if start:
                bare = bare[len(start[0]):]
                if start[1] not in bare:
                    closing = start[1]
                comment.append(bare.split(start[1])[0])
            elif bare.startswith(("#", "//")) or not bare or bare.lower().startswith("<!doctype"):
                comment.append(bare.lstrip("#/!").strip() if not bare.startswith("#!") else "")
            else:
                break  # the first line of code: a header only counts at the top of the file
        else:
            if closing in bare:
                bare, closing = bare.split(closing)[0], None
            comment.append(re.sub(r"^\*+\s?", "", bare))
    fields: dict[str, list[str]] = {}
    current = None
    # one-line headers ("// Input: a  Output: b  Processing: c") carry every field on the same line
    comment = [part for line in comment for part in re.split(r"\s{2,}(?=(?:Output|Processing|Changed by|Date)\s*:)", line)]
    for line in comment:
        if m := HEADER_FIELD.match(line):
            current = m.group(1) if m.group(1) not in fields else None
            if current:
                fields[current] = [m.group(2).strip()]
        elif current and line.strip():
            fields[current].append(line.strip())
        else:
            current = None
    found = {}
    for key in ("Processing", "Output"):
        words = " ".join(fields.get(key, [])).strip()
        words = re.sub(r"\s*(\*/|-->)\s*$", "", words).strip()
        if words and not re.fullmatch(r"(none|n/a|-)\.?", words, re.I):
            found[key] = words[0].upper() + words[1:]
    output = found.get("Output", "")
    # The Output says what the file gives (a description, not a type like "dict[str, Any]"); the Processing says how.
    process = found.get("Processing", "")
    too_long = len(re.split(r"(?<=[.!?])\s", re.sub(r"\s+", " ", process), maxsplit=1)[0].split()) > SUMMARY_WORDS
    if len(re.findall(r"[A-Za-z]{2,}", output)) >= 4 and not re.search(r"[\[\]|]", output) and (not process or too_long) \
            and not re.search(r"(^|/)(tests?/|test_)|[._-](test|spec)\.", path):  # a test's Output is what the runner prints
        return first_sentence(output)
    return first_sentence(found["Processing"]) if "Processing" in found else first_sentence(output) if output else ""


# Input: path (str), text (str)
# Output: str
# Processing: A free one-line summary of a file: its header's purpose, docstring or leading comment, its main definition's doc, what it loads or its usage line, else its definitions.
# Changed by: Claude
# Date: 2026-12-21
def free_summary(path: str, text: str) -> str:
    if purpose := header_purpose(text, path):
        return first_sentence(purpose)
    language = codegen.language_of(path) or path.rsplit(".", 1)[-1]
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        if tree is not None:
            doc = clean_doc(ast.get_docstring(tree) or "")
            if doc:
                return first_sentence(doc)
            if comment := leading_comment(text):
                return first_sentence(comment)
            if main := main_python_doc(path, tree):
                return first_sentence(main)
            if usage := usage_summary(path, text):
                return first_sentence(usage)
            names = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                     and not n.name.startswith("_")]
            if names:
                return f"Defines {listing(names[:4])}" + (f" and {len(names) - 4} more" if len(names) > 4 else "")
            settings = [t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                        for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
                        if isinstance(t, ast.Name) and t.id.isupper()]
            if settings:
                return f"Settings: {listing(settings[:4])}" + (f" and {len(settings) - 4} more" if len(settings) > 4 else "")
            if path.endswith("__init__.py"):
                folder = path.rsplit("/", 2)[-2] if "/" in path else "this"
                exported = [a.asname or a.name for n in tree.body if isinstance(n, ast.ImportFrom) for a in n.names
                            if a.name != "*"]
                return f"Sets up the {folder} package" + (f" and exposes {listing(exported[:3])}" if exported else "")
            if path.endswith("__main__.py"):
                folder = path.rsplit("/", 2)[-2] if "/" in path else "this"
                return f"Runs the {folder} package from the command line"
        else:  # newer syntax than this Python reads: fall back to the docstring and top-level names by pattern
            doc = re.match(r'\s*(?:#[^\n]*\n\s*)*[rRuU]?("""|\'\'\')([\s\S]*?)\1', text)
            if doc and clean_doc(doc.group(2)):
                return first_sentence(clean_doc(doc.group(2)))
            names = list(dict.fromkeys(re.findall(r"^(?:async\s+)?(?:def|class)\s+([A-Za-z]\w*)", text, re.M)))
            if names:
                return f"Defines {listing(names[:4])}" + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    else:
        if comment := leading_comment(text) or main_js_doc(path, text):
            return first_sentence(comment)
        if words := loader_summary(text) or usage_summary(path, text):
            return first_sentence(words)
        names = re.findall(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class)\s+([A-Za-z_$][\w$]*)",
                           text, re.M)
        names += re.findall(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\(|function\b)",
                            text, re.M)
        if names:
            unique = list(dict.fromkeys(names))
            return f"Defines {listing(unique[:4])}" + (f" and {len(unique) - 4} more" if len(unique) > 4 else "")
        if path.endswith((".html", ".htm")) and (m := re.search(r"<title>([^<]+)</title>", text, re.I)):
            return f"Web page: {m.group(1).strip()}"
    lines = len(text.splitlines())
    return f"{lines} lines of {language}" if lines else "Empty file"


# Input: text (str)
# Output: str
# Processing: Markdown reduced to plain words: links and images to their text, no bold, code ticks, list bullets or leading emoji.
# Changed by: Claude Code
# Date: 2026-11-27
def plain_markdown(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)          # ![alt](img)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)           # [text](url)
    text = re.sub(r"(\*\*|__|\*|_|`)(\S(?:.*?\S)?)\1", r"\2", text)   # **bold**, _em_, `code`
    text = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", text, flags=re.M)  # list bullets
    text = re.sub(r"^[^\w(\"'“]+", "", text.strip())                 # leading emoji and symbols
    return re.sub(r"\s+", " ", text).strip()


# Input: ctx (Context)
# Output: str
# Processing: A free one-line description of the project from its README, package.json or pyproject, as plain words (the README's first paragraph, or its first list item when it opens with a list).
# Changed by: Claude Code
# Date: 2026-11-27
def free_about(ctx: Context) -> str:
    for name in ("package.json",):
        path = ctx.root / name
        if path.is_file():
            try:
                description = json.loads(path.read_text(encoding="utf-8")).get("description")
            except (ValueError, AttributeError):
                description = None
            if description:
                return first_sentence(description)
    pyproject = ctx.root / "pyproject.toml"
    if pyproject.is_file():
        m = re.search(r'^description\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8", errors="replace"), re.M)
        if m:
            return first_sentence(m.group(1))
    for name in ("README.md", "README", "readme.md", "README.txt"):
        path = ctx.root / name
        if path.is_file():
            for para in re.split(r"\n\s*\n", path.read_text(encoding="utf-8", errors="replace")):
                para = para.strip()
                if not para or para.startswith(("#", "!", "[", "<", "```", "|")):
                    continue
                if re.match(r"(?:[-*+]|\d+[.)])\s", para):  # the README opens with a list: its first item
                    para = para.splitlines()[0]
                line = first_sentence(plain_markdown(para))
                if line:
                    return line
    return ""


# Input: ctx (Context), target (str)
# Output: list[Any]
# Processing: The file blocks on the whiteboard at or under a path ("" is the whole project).
# Changed by: Claude Code
# Date: 2026-11-18
def file_blocks(ctx: Context, target: str) -> list[Any]:
    found = []
    for block in ctx.board.blocks.values():
        if block.kind != "file" or not block.path:
            continue
        path = block.path.strip("/")
        if not target or path == target or path.startswith(target + "/"):
            found.append(block)
    return sorted(found, key=lambda b: b.path)


# Input: ctx (Context), files (dict[str, str]), about (str), want_about (bool), provider (str | None)
# Output: tuple[dict[str, str], dict[str, Any]]
# Processing: One AI call wording summaries for many files at once (and the project line if asked).
# Changed by: Claude Code
# Date: 2026-11-18
def ai_summaries(ctx: Context, files: dict[str, str], about: str, want_about: bool,
                 provider: str | None) -> tuple[dict[str, str], dict[str, Any]]:
    parts = [f"### {path}\n{text[:AI_FILE_CHARS]}" for path, text in files.items()]
    ask_about = (' Also include the key "_project" with one line (at most 20 words) on what the whole project is.'
                 if want_about else "")
    prompt = (f"Project: {about or '(not described yet)'}\n\nFor each file below, write one line of at most "
              f"{SUMMARY_WORDS - 2} words saying what it does, for a developer new to the project.{ask_about} "
              "Reply with only a JSON object mapping each file path to its line.\n\n" + "\n\n".join(parts))
    reply = ctx.ws.llm_result(prompt, "You summarise code files in plain English. You reply with JSON only.",
                              provider=provider)
    text = reply.get("text", "")
    try:
        found = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except ValueError:
        ctx.notes.append("the AI's summaries could not be read; kept the free ones")
        return {}, reply.get("usage", {})
    return {str(k): first_sentence(str(v)) for k, v in found.items() if isinstance(v, (str, int, float))}, \
        reply.get("usage", {})


# Input: ctx (Context), target (str), provider (str | None), refresh (Any)
# Output: dict[str, Any]
# Processing: Give file blocks a one-line summary (and the project a line), only where missing or out of date; with a provider, free parser lines are upgraded by the AI.
# Changed by: Claude Code
# Date: 2026-11-21
@operation("code.summary", command="/summary")
def summary(ctx: Context, target: str = "", provider: str | None = None, refresh: Any = False) -> dict[str, Any]:
    """Gives each file a one-line summary shown on its tile; free by default, one AI call with --provider."""
    path = project_path(ctx, target or "")
    path = "" if path == "." else path
    ctx.require(path or None, "read")
    blocks = file_blocks(ctx, path)
    if path and not blocks and not (ctx.root / path).exists():
        raise OpError("NOT_FOUND", f"{path} is not in the project")
    stale: dict[str, str] = {}
    counts = {"cached": 0, "free": 0, "ai": 0}
    for block in blocks:
        file = ctx.root / block.path
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8", errors="replace")
        mark = fingerprint(text)
        upgrade = bool(provider) and block.meta.get("summary_by") == "parser"  # the AI replaces free lines
        if block.meta.get("summary_hash") == mark and block.meta.get("summary") and not flag(refresh) and not upgrade:
            counts["cached"] += 1
            continue
        if block.meta.get("summary_by") not in (None, "parser") and block.meta.get("summary_hash") == mark:
            counts["cached"] += 1  # a person's or agent's line is kept until the file changes
            continue
        stale[block.path] = text
        if not upgrade:
            block.meta.update(summary=free_summary(block.path, text), summary_hash=mark, summary_by="parser")
        counts["free"] += 1
    about = "" if ctx.board.view.get("about_by") == "parser" and provider else ctx.board.view.get("about") or ""
    usage: dict[str, Any] = {}
    if provider and (stale or not about):
        paths = list(stale)
        for start in range(0, max(len(paths), 1), AI_BATCH):
            chunk = {p: stale[p] for p in paths[start:start + AI_BATCH]}
            lines, used = ai_summaries(ctx, chunk, about, want_about=not about and start == 0, provider=provider)
            for key, value in used.items():
                usage[key] = usage.get(key, 0) + (value if isinstance(value, int) else 0)
            if lines.get("_project") and not about:
                about = lines["_project"]
                ctx.board.view["about"], ctx.board.view["about_by"] = about, provider
            for block in blocks:
                if block.path in chunk and lines.get(block.path):
                    block.meta.update(summary=lines[block.path], summary_by=provider)
                    counts["ai"] += 1
                    counts["free"] -= 1
    if not ctx.board.view.get("about"):
        free = free_about(ctx)
        if free:
            ctx.board.view["about"] = about = free
            ctx.board.view["about_by"] = "parser"
    return {"about": ctx.board.view.get("about", ""), "files": {b.path: b.meta.get("summary") for b in blocks},
            "counts": counts, "usage": usage}


# Input: ctx (Context), target (str), text (str)
# Output: dict[str, Any]
# Processing: Store a summary someone wrote (a person, or an agent that has read the file), no AI call.
# Changed by: Claude Code
# Date: 2026-11-18
@operation("code.summary_set", command="/summary set")
def summary_set(ctx: Context, target: str, text: str) -> dict[str, Any]:
    """Stores your own one-line summary for a file (an agent that read it pays no extra tokens)."""
    path = project_path(ctx, target)
    ctx.require(path, "read")
    block = ctx.board.block_for_path(path)
    if block is None:
        raise OpError("NOT_FOUND", f"{path} is not on the whiteboard; /project import or /blocks view it first")
    file = ctx.root / path
    mark = fingerprint(file.read_text(encoding="utf-8", errors="replace")) if file.is_file() else None
    line = first_sentence(text)
    if not line:
        raise OpError("INVALID_ARGS", "give the summary text")
    block.meta.update(summary=line, summary_hash=mark, summary_by=ctx.actor)
    return {"file": path, "summary": line}


# Input: ctx (Context), text (str)
# Output: dict[str, Any]
# Processing: Set the one line saying what the whole project is, shown above every whiteboard; an empty line clears it so a fresh one can be written.
# Changed by: Claude Code
# Date: 2026-11-21
@operation("project.describe", command="/project describe")
def describe(ctx: Context, text: str = "") -> dict[str, Any]:
    """Sets the one line saying what the whole project is, shown at the top of the whiteboard."""
    ctx.require(None, "read")
    if text.startswith('"'):  # whiteboard files carry awkward text as a JSON string
        try:
            text = str(json.loads(text))
        except ValueError:
            pass
    line = re.sub(r"\s+", " ", text).strip()
    if line:
        ctx.board.view["about"] = line[:200]
        ctx.board.view["about_by"] = "person" if ctx.actor == USER else ctx.actor
    else:  # cleared: the next build or summary pass may write a fresh line
        ctx.board.view.pop("about", None)
        ctx.board.view.pop("about_by", None)
    return {"about": ctx.board.view.get("about", "")}


# -- Line by line ------------------------------------------------------------------

# Input: node (ast.AST)
# Output: str
# Processing: The parameter list of a function, for "Define f taking a and b".
# Changed by: Claude Code
# Date: 2026-11-18
def parameters(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    names = [a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs if a.arg not in ("self", "cls")]
    if node.args.vararg:
        names.append("*" + node.args.vararg.arg)
    if node.args.kwarg:
        names.append("**" + node.args.kwarg.arg)
    return f" taking {listing(names)}" if names else ""


# Input: text (str)
# Output: dict[int, tuple[str, str]]
# Processing: Python lines worded through the syntax tree: {line: (english, "rule" | "continues")}; docstrings drop module-name lines and underlines.
# Changed by: Claude Code
# Date: 2026-11-21
def python_lines(text: str) -> dict[int, tuple[str, str]]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    out: dict[int, tuple[str, str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.stmt):
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            words = f"Define {'async ' if isinstance(node, ast.AsyncFunctionDef) else ''}{node.name}{parameters(node)}"
            for deco in node.decorator_list:
                out[deco.lineno] = (f"Mark {node.name} with {short(deco)}", "rule")
        elif isinstance(node, ast.ClassDef):
            bases = [short(b) for b in node.bases]
            words = f"Define the {node.name} type" + (f", built on {listing(bases)}" if bases else "")
            for deco in node.decorator_list:
                out[deco.lineno] = (f"Mark {node.name} with {short(deco)}", "rule")
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            words = "Describe it: " + first_sentence(clean_doc(node.value.value) or node.value.value)
        else:
            words = sentence(node)
        out[node.lineno] = (words, "rough" if words.startswith("Run ") else "rule")
        body = getattr(node, "body", None)
        last = (body[0].lineno - 1) if isinstance(body, list) and body and isinstance(body[0], ast.stmt) \
            else (node.end_lineno or node.lineno)
        for number in range(node.lineno + 1, last + 1):
            out.setdefault(number, ("(continues the line above)", "continues"))
    return out


PY_CLAUSES = (
    (re.compile(r"^elif\s+(.+):$"), lambda m: f"Otherwise, if {m.group(1)}"),
    (re.compile(r"^else\s*:$"), lambda m: "Otherwise"),
    (re.compile(r"^except\s*:$"), lambda m: "If anything fails"),
    (re.compile(r"^except\s+\(?([^)]+?)\)?(?:\s+as\s+\w+)?\s*:$"), lambda m: f"If that fails with {m.group(1)}"),
    (re.compile(r"^finally\s*:$"), lambda m: "Whatever happened, finish with"),
)
"""Python clause lines that are not statements of their own."""

# Input: value (str)
# Output: str
# Processing: A property or argument value in a few plain words: an object, a list, a function, or the value itself.
# Changed by: Claude Code
# Date: 2026-11-21
def value_words(value: str) -> str:
    value = value.strip().rstrip(",").strip()
    if value in ("", "{", "({"):
        return "the following"
    if value == "[":
        return "this list"
    if re.match(r"^(async\s*)?\(?[\w$, ]*\)?\s*=>", value):
        return "a function"
    return value[:60] + ("…" if len(value) > 60 else "")


# Input: deps (str)
# Output: str
# Processing: When a React hook runs again, from its dependency list.
# Changed by: Claude Code
# Date: 2026-11-21
def deps_words(deps: str) -> str:
    names = [d.strip() for d in deps.split(",") if d.strip()]
    if not names:
        return "End; this runs once, when the component first shows"
    return f"End; this runs again whenever {listing(names)} change{'s' if len(names) == 1 else ''}"


JS_EXTRA = (
    (re.compile(r"^['\"]use (client|server|strict)['\"]$"),
     lambda m: {"client": "Mark this file to run in the browser", "server": "Mark this file to run on the server",
                "strict": "Use strict mode"}[m.group(1)]),
    (re.compile(r"^(?:export\s+)?interface\s+([\w$]+)(?:\s+extends\s+([\w$., ]+))?"),
     lambda m: f"Describe the shape of {m.group(1)}" + (f", adding to {m.group(2).strip()}" if m.group(2) else "")),
    (re.compile(r"^(?:export\s+)?type\s+([\w$]+)(?:<[^>]*>)?\s*=\s*(.*)$"),
     lambda m: f"Name the type {m.group(1)}: {value_words(m.group(2))}"),
    (re.compile(r"^(?:const|let)\s+([\w$]+)\s*=\s*\(\s*await\s+import\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\)(?:\.(\w+))?$"),
     lambda m: f"Load {m.group(1)} from {m.group(2)} only when it is needed"),
    (re.compile(r"^const\s+\[\s*([\w$]+)\s*,\s*([\w$]+)\s*\]\s*=\s*(?:React\.)?useState(?:<[^>]*>)?\((.*)\)$"),
     lambda m: f"Keep {m.group(1)} in the component's state, starting as {value_words(m.group(3)) or 'nothing'} ({m.group(2)} changes it)"),
    (re.compile(r"^(?:const\s+([\w$]+)\s*=\s*)?(?:React\.)?useEffect\("),
     lambda m: "When the component shows (and when its inputs change), do this"),
    (re.compile(r"^const\s+([\w$]+)\s*=\s*(?:React\.)?useCallback\("),
     lambda m: f"Define {m.group(1)}, kept the same between renders"),
    (re.compile(r"^const\s+([\w$]+)\s*=\s*(?:React\.)?useRef(?:<[^>]*>)?\((.*)\)$"),
     lambda m: f"Keep a reference named {m.group(1)} (starts as {value_words(m.group(2)) or 'empty'})"),
    (re.compile(r"^const\s+([\w$]+)\s*=\s*(?:React\.)?useMemo\("),
     lambda m: f"Work out {m.group(1)} and remember it until its inputs change"),
    (re.compile(r"^return\s*\($"), lambda m: "Show the following"),
    (re.compile(r"^<\/([\w.$-]+)>$"), lambda m: f"(end of {m.group(1)})"),
    (re.compile(r"^<([A-Za-z][\w.$-]*)\b([^>]*?)(\/?)>$"),
     lambda m: f"Show {'a ' if m.group(1)[0].islower() else ''}{m.group(1)}"
               + (f" ({', '.join(re.findall(r'([A-Za-z-]+)=', m.group(2))[:3])})" if re.search(r'[A-Za-z-]+=', m.group(2)) else "")),
    (re.compile(r"^<([A-Za-z][\w.$-]*)\b"), lambda m: f"Show {'a ' if m.group(1)[0].islower() else ''}{m.group(1)}"),
    (re.compile(r"^(?:export\s+)?(?:const|let)\s+([\w$]+)\s*=\s*(?:React\.)?forwardRef\b"),
     lambda m: f"Define the {m.group(1)} component (it passes its ref through)"),
    (re.compile(r"^(?:export\s+)?(?:default\s+)?(async\s+)?function\*?\s+([\w$]+)\s*\(([^)]*)(\))?"),
     lambda m: f"Define {'async ' if m.group(1) else ''}{m.group(2)}"
               + (f" taking {m.group(3).strip()}" if m.group(4) and m.group(3).strip() else "")),
    (re.compile(r"^>\s*\(\(\s*\{([^}]*)\}\s*,\s*ref\s*\)\s*=>"),
     lambda m: f"It takes {listing([x.strip().lstrip('.') for x in m.group(1).split(',') if x.strip()][:4])} and a ref, and shows"),
    (re.compile(r"^\}\s*:\s*([\w$.<>\[\]]+)\)"), lambda m: f"(these inputs are described by {m.group(1)})"),
    (re.compile(r"^import\s*$|^import\s+(?:type\s+)?$"), lambda m: "Bring in the following"),
    (re.compile(r"^\}?\s*from\s+['\"]([^'\"]+)['\"]$"), lambda m: f"…from {m.group(1)}"),
    (re.compile(r"^export\s*\{\s*([^}]*)\s*\}?$"), lambda m: f"Share {m.group(1).strip() or 'these'} with other files"),
    (re.compile(r"^\{?\.\.\.([\w$.]+)\}?,?$"), lambda m: f"Pass along everything in {m.group(1)}"),
    (re.compile(r"^\{\s*([\w$.?]+)\s*\}$"), lambda m: f"Show {m.group(1).replace('?.', '.')}"),
    (re.compile(r"^\{?\s*([\w$.?!]+)\s*&&\s*\(?$"), lambda m: f"Only if {m.group(1)}, show"),
    (re.compile(r"^([\w$.?!]+)\s*&&\s*(['\"`].+['\"`]),?$"), lambda m: f"If {m.group(1)}, add {m.group(2)}"),
    (re.compile(r"^\/?>$"), lambda m: None),
    (re.compile(r"^(['\"`])(.*)\1,?$"), lambda m: f"Item: {m.group(2)[:60]}"),
    (re.compile(r"^(null|undefined|true|false|-?\d[\d.]*),?$"), lambda m: f"Item: {m.group(1)}"),
    (re.compile(r"^([\w$]+),$"), lambda m: f"Item: {m.group(1)}"),
    (re.compile(r"^(?:React\.)?(ElementRef|ComponentPropsWithoutRef|ComponentProps|HTMLAttributes|ReactNode)\b"),
     lambda m: "(type details)"),
    (re.compile(r"^(?!case\b|default\b)['\"]?([\w$-]+)['\"]?\??\s*:\s*(.*?),?$"),
     lambda m: f"{m.group(1)}: {value_words(m.group(2))}"),
    (re.compile(r"^(await\s+)?([\w$]+(?:\??\.[\w$]+)+)\((.*)\)$"),
     lambda m: f"{'Wait for ' if m.group(1) else 'Call '}{m.group(2).replace('?.', '.')}"
               + (f" with {value_words(m.group(3))}" if m.group(3).strip() else "")),
    (re.compile(r"^(?:export\s+)?(?:const|let|var)\s+([\w$]+)(?:\s*:\s*[^=]+)?\s*=\s*(.*)$"),
     lambda m: f"Set {m.group(1)} to {value_words(m.group(2))}"),    (re.compile(r"^([\w$]+(?:\??\.[\w$]+)+)$"), lambda m: f"Show {m.group(1).replace('?.', '.')}"),
)
"""TypeScript, React and JSX line shapes, tried before the general JavaScript rules."""


JS_RULES = (
    (re.compile(r"^(?:export\s+)?(?:default\s+)?(async\s+)?function\*?\s*([\w$]*)\s*\(([^)]*)\)"),
     lambda m: f"Define {'async ' if m.group(1) else ''}{m.group(2) or 'a function'}"
               + (f" taking {m.group(3).strip()}" if m.group(3).strip() else "")),
    (re.compile(r"^(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*=\s*(async\s*)?\(?([^)=]*)\)?\s*=>"),
     lambda m: f"Define {'async ' if m.group(2) else ''}{m.group(1)}"
               + (f" taking {m.group(3).strip()}" if m.group(3).strip() else "")),
    (re.compile(r"^(?:export\s+)?(?:default\s+)?class\s+([\w$]+)(?:\s+extends\s+([\w$.]+))?"),
     lambda m: f"Define the {m.group(1)} type" + (f", built on {m.group(2)}" if m.group(2) else "")),
    (re.compile(r"^import\s+(.+?)\s+from\s+['\"]([^'\"]+)['\"]"), lambda m: f"Bring in {m.group(1)} from {m.group(2)}"),
    (re.compile(r"^import\s+['\"]([^'\"]+)['\"]"), lambda m: f"Load {m.group(1)}"),
    (re.compile(r"^(?:const|let|var)\s+(\{[^}]*\}|\[[^\]]*\])\s*=\s*(.+)$"), lambda m: f"Take {m.group(1)} out of {m.group(2)}"),
    (re.compile(r"^export\s+(?:default\s+)?([\w$]+)$"), lambda m: f"Share {m.group(1)} with other files"),
    (re.compile(r"^(?:async\s+)?(?!(?:if|for|while|switch|catch|return|function|await|typeof|new)\b)([\w$]+)\s*\(([^)]*)\)$"),
     lambda m: f"Define the {m.group(1)} method"
               + (f" taking {m.group(2).strip()}" if m.group(2).strip() else "")),
)
"""JavaScript and TypeScript line shapes the brace-language rules do not cover."""


# Input: raw (str), language (str)
# Output: tuple[str | None, str]
# Processing: One line in plain English by rule: (english, "rule" | "rough" | "skip"). TypeScript, React and JSX shapes are tried first.
# Changed by: Claude Code
# Date: 2026-11-21
def rule_line(raw: str, language: str) -> tuple[str | None, str]:
    text = raw.strip()
    if not text:
        return None, "skip"
    if language == "python":
        if text.startswith("#"):
            return "Note: " + text.lstrip("# ").strip(), "rule"
        for pattern, word in PY_CLAUSES:
            if m := pattern.match(text):
                return word(m), "rule"
        if re.fullmatch(r"[)\]}]+[,:]?", text):
            return None, "skip"
        try:
            node = ast.parse(text.rstrip(":") + ("\n    pass" if text.endswith(":") else "")).body[0]
        except (SyntaxError, IndexError):
            return None, "unknown"
        words = sentence(node)
        return words, "rough" if words.startswith("Run ") else "rule"
    if text.startswith("//"):
        return "Note: " + text.lstrip("/ ").strip(), "rule"
    if text.startswith(("/*", "*", "*/")):
        cleaned = text.strip("/* ").strip()
        return ("Note: " + cleaned, "rule") if cleaned else (None, "skip")
    if m := re.fullmatch(r"\}\s*,\s*\[([^\]]*)\]\s*\)\s*;?", text):  # the end of a React hook: when it runs again
        return deps_words(m.group(1)), "rule"
    body = re.sub(r"(?<!:)//.*$", "", text).strip().strip("{};").strip()
    if not body or re.fullmatch(r"[)\]}]+[,;)]*", body) or re.fullmatch(r"[,)\]}\s]+", body):
        return None, "skip"
    for pattern, word in (*JS_EXTRA, *JS_RULES):
        if m := pattern.match(body):
            words = word(m)
            return (words, "rule") if words else (None, "skip")
    words = brace_sentence(body)
    return words, "rough" if words.startswith("Run:") else "rule"


# Input: language (str), line (str)
# Output: str
# Processing: The cache key of one line: the same line anywhere in the project shares its wording.
# Changed by: Claude Code
# Date: 2026-11-18
def line_key(language: str, line: str) -> str:
    return hashlib.sha1(f"{language}\n{line.strip()}".encode("utf-8", "replace")).hexdigest()[:16]


# Input: ctx (Context)
# Output: dict[str, str]
# Processing: The saved AI wordings of lines.
# Changed by: Claude Code
# Date: 2026-11-18
def load_translations(ctx: Context) -> dict[str, str]:
    path = ctx.root / STATE_DIR / TRANSLATIONS
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# Input: ctx (Context), cache (dict[str, str])
# Output: None
# Processing: Save the AI wordings of lines (the state folder is git-ignored, so each person has their own).
# Changed by: Claude Code
# Date: 2026-11-18
def save_translations(ctx: Context, cache: dict[str, str]) -> None:
    folder = ctx.root / STATE_DIR
    folder.mkdir(exist_ok=True)
    (folder / TRANSLATIONS).write_text(json.dumps(cache, indent=0, sort_keys=True), encoding="utf-8")


# Input: ctx (Context), file (str), start (Any), end (Any), provider (str | None)
# Output: dict[str, Any]
# Processing: Put a plain-English sentence beside each line: rules first, the cache next, an AI last.
# Changed by: Claude Code
# Date: 2026-11-18
@operation("code.translate", command="/translate", mutates=False)
def translate(ctx: Context, file: str, start: Any = None, end: Any = None,
              provider: str | None = None) -> dict[str, Any]:
    """Translates a file line by line into plain English; rules are free, the AI only words the rest."""
    path = project_path(ctx, file)
    ctx.require(path, "read")
    if not (ctx.root / path).is_file():
        raise OpError("NOT_FOUND", f"{path} is not a file in the project")
    text = (ctx.root / path).read_text(encoding="utf-8", errors="replace")
    language = codegen.language_of(path) or "text"
    lines = text.splitlines()
    first = max(1, integer(start, "start")) if start is not None else 1
    last = min(len(lines), integer(end, "end")) if end is not None else len(lines)
    if first > last and lines:
        raise OpError("INVALID_ARGS", f"{path} has lines 1-{len(lines)}")
    tree = python_lines(text) if language == "python" else {}
    cache = load_translations(ctx)
    rows: list[dict[str, Any]] = []
    for number in range(first, last + 1):
        raw = lines[number - 1]
        if not raw.strip():
            rows.append({"line": number, "code": raw, "english": None, "source": "blank"})
            continue
        english, source = tree.get(number, (None, "unknown"))
        if english is None or source == "unknown":
            english, source = rule_line(raw, language)
        if source in ("rough", "unknown") and line_key(language, raw) in cache:
            english, source = cache[line_key(language, raw)], "cache"
        rows.append({"line": number, "code": raw, "english": english, "source": source})
    usage: dict[str, Any] = {}
    wanted = list(dict.fromkeys(r["code"].strip() for r in rows if r["source"] in ("rough", "unknown")))
    if provider and wanted:
        worded: dict[str, str] = {}
        for begin in range(0, len(wanted), AI_LINES):
            chunk = wanted[begin:begin + AI_LINES]
            numbered = "\n".join(f"{i + 1}. {line}" for i, line in enumerate(chunk))
            reply = ctx.ws.llm_result(
                f"These are {len(chunk)} lines from {path} ({language}). Say what each line does in one short "
                f"plain-English sentence for a developer. Reply with only a JSON array of {len(chunk)} strings.\n\n"
                + numbered, "You explain code line by line in plain English. You reply with JSON only.",
                provider=provider)
            for key, value in reply.get("usage", {}).items():
                usage[key] = usage.get(key, 0) + (value if isinstance(value, int) else 0)
            reply_text = reply.get("text", "")
            try:
                sentences = json.loads(reply_text[reply_text.index("["): reply_text.rindex("]") + 1])
            except ValueError:
                ctx.notes.append("the AI's wording could not be read; kept the rule wording")
                continue
            if len(sentences) == len(chunk):
                worded.update({line: str(s).strip() for line, s in zip(chunk, sentences)})
        for row in rows:
            if row["source"] in ("rough", "unknown") and row["code"].strip() in worded:
                row["english"], row["source"] = worded[row["code"].strip()], "ai"
                cache[line_key(language, row["code"])] = row["english"]
        if worded and not ctx.dry_run:
            save_translations(ctx, cache)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["source"]] = counts.get(row["source"], 0) + 1
    worded_lines = sum(v for k, v in counts.items() if k not in ("blank", "skip", "continues"))
    free = sum(counts.get(k, 0) for k in ("rule", "cache"))
    return {"file": path, "language": language, "lines": rows, "counts": counts, "usage": usage,
            "free_share": round(free / worded_lines, 2) if worded_lines else 1.0,
            "needs_ai": len(wanted) if not provider else 0}
