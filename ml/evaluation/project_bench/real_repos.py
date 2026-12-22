"""Price maintenance tasks on REAL code, with and without Plovane (results/real).

v1-v6 priced generated projects. This module prices the same kinds of change on real projects copied from this
machine: six Python packages from site-packages and six JavaScript packages with real (unbundled) source from
frontend/desktop/node_modules. No TypeScript package with real .ts source is available locally (only .d.ts files),
so TypeScript is not measured.

Every price comes from :class:`~ml.evaluation.project_bench.bench.Bench`, so the reading rules are exactly the v5/v6
ones and the same flags apply (``--scratch grep``, ``--turns 3``, ``--plovane-symbol``, ``--miss-rate``).

**Targets are found without Plovane.** Functions come from Python's own parser (``ast``: functions and methods whose
parent is the module or a class) and, for JavaScript, from this module's own patterns (function declarations,
``const f = function/arrow``, ``a.b = function``, class and object methods), ends found by bracket matching on the
code with strings and comments blanked. Only definitions of at least 4 lines are used (as ``Bench.functions``).
Plovane's outline is NOT used to choose targets: when it does not list the target (JS class methods, nested
classes), the Plovane agent pays for the outline or read_symbol that failed and then greps the file and reads windows
from the definition, as the scratch agent does ("unlocated" in the results).

**Tasks** (30 per repository per seed, seeds 1 and 2; kind drawn uniformly from the three; the target function drawn
uniformly over all the repository's functions, weighted by nothing, so files with more functions get more tasks):

- ``edit``: change code inside the function. Both arms read what the change needs (scratch: ``Bench.scratch_read``;
  Plovane: ``Bench.read_for_change``) and write one Edit that quotes and rewrites a quarter of its lines (at least 1,
  at most 20) from a seeded place in its body.
- ``add-param``: add a parameter and update every caller. Both arms read the function as for ``edit``, then find its
  callers with ONE repository-wide ``grep -n`` for the name (Plovane has no find-callers tool, so its agent greps
  too: the same cost in both arms). Every hit line with ``name(`` that is not a definition is a call site; each is
  read with 10 lines of context (scratch: Read offset/limit, or under the whole-file scratch the caller's whole file
  once; Plovane: read_lines; no misses, the line numbers come from grep). Writes: one Edit for the signature line
  and one per call site, the same in both arms. Dunder methods and JS constructors are not drawn for this kind.
  With ``--plovane-callers`` (opt-in; off reproduces v7/v7b) Plovane uses its find_callers tool instead: it pays the
  find_callers call and reply (``ml.serving.references``: one line per call site with the call's exact span and the
  enclosing function), then read_lines only each call's span (its parentheses, not a 10-line window). Scratch is
  unchanged (one grep, 10-line windows), and the writes stay the grep call sites' Edits in both arms.
- ``add-function``: add a function next to a related one (the drawn one). Both arms look over the file's definitions
  (scratch: grep of definition lines, ``Bench.grep_definitions``; Plovane: outline_code) and read the related
  function, then write a new function of the same size with one Edit anchored on its last line.

Misses (``--miss-rate``, flag sets ``*_miss*``): by default as v5-v7c, each targeted Plovane read misses by the next
number of one seeded stream per repository and seed, and a miss then reads the whole file. Two opt-in options
(results real_v4) change that model; with both off v7c reproduces exactly:

- ``--miss-recovery baseline``: after a miss the agent recovers as the scratch agent reads the same function (grep
  the name, then windows from the definition; ``Bench.scratch_read``), on top of the read that missed. Under the
  default ``whole`` a miss rereads the whole file, which on real files (semver.js 1,600+ lines, click's core.py
  3,000+) costs several times a whole grep-first task, and is something neither arm otherwise does.
- ``--miss-draw task``: the k-th targeted read of task i misses by a draw keyed on (seed, repository, i, k), so the
  same tasks miss under every flag set and every outline version (common random numbers). Under ``stream`` one
  extra or one fewer targeted read (e.g. a JS method the outline newly lists) reshuffles every later miss.

Split: within each language the repositories are shuffled with a fixed seed (``SPLIT_SEED``) and the first half is
dev, the rest held-out. The rules above were fixed on dev before held-out was run.

    python -m ml.evaluation.project_bench.real_repos --out ml/evaluation/project_bench/results/real
"""

from __future__ import annotations

import ast
import json
import math
import os
import random
import re
import shutil
import statistics
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from ml.evaluation.project_bench.bench import EDIT_TASKS, Bench, Step
from ml.evaluation.token_savings import GREP_LINES, OUTPUT_PRICE_RATIO, READ_WINDOW, Cost, Tools, definitions, load_counter

PY_SITE = Path("/opt/miniconda3/lib/python3.11/site-packages")
NODE_MODULES = Path(__file__).resolve().parents[3] / "frontend" / "desktop" / "node_modules"
REPOS: dict[str, tuple[str, Path]] = {
    "click": ("python", PY_SITE / "click"),
    "flask": ("python", PY_SITE / "flask"),
    "jinja2": ("python", PY_SITE / "jinja2"),
    "requests": ("python", PY_SITE / "requests"),
    "rich": ("python", PY_SITE / "rich"),
    "urllib3": ("python", PY_SITE / "urllib3"),
    "debug": ("javascript", NODE_MODULES / "debug"),
    "fs-extra": ("javascript", NODE_MODULES / "fs-extra"),
    "graceful-fs": ("javascript", NODE_MODULES / "graceful-fs"),
    "http-cache-semantics": ("javascript", NODE_MODULES / "http-cache-semantics"),
    "http2-wrapper": ("javascript", NODE_MODULES / "http2-wrapper"),
    "semver": ("javascript", NODE_MODULES / "semver"),
}
"""The real projects: every local Python package asked for, and the JS packages with the most real source."""
SPLIT_SEED = "realbench-split-2026-12-22"
"""Fixed before any result was seen: shuffles each language's repositories into dev and held-out halves."""
SUFFIXES = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript"}
SKIP_PARTS = {"node_modules", "__pycache__", ".git"}
KINDS = ("edit", "add-param", "add-function")
CALLER_CONTEXT = 10
"""Lines read around each call site (5 above, the call, 4 below), in both arms."""
EDIT_SHARE = 4
"""An edit rewrites one line in EDIT_SHARE of the function (at least 1, at most EDIT_MAX_LINES)."""
EDIT_MAX_LINES = 20
MIN_SPAN = 3
"""A target spans at least MIN_SPAN + 1 lines, as ``Bench.functions``."""
SMALL_FILE_LINES = 80
"""Plovane reads files this short whole, as in results v4-v6 (``--small-file-lines 80``)."""
FLAG_SETS: dict[str, dict[str, Any]] = {
    "none": {},
    "grep_t3": {"scratch": "grep", "turns": 3},
    "grep_t3_symbol": {"scratch": "grep", "turns": 3, "symbol": True},
    "grep_t3_miss20": {"scratch": "grep", "turns": 3, "miss_rate": 0.2},
    "grep_t3_symbol_miss20": {"scratch": "grep", "turns": 3, "symbol": True, "miss_rate": 0.2},
    "grep_t3_symbol_miss5": {"scratch": "grep", "turns": 3, "symbol": True, "miss_rate": 0.05},
}
"""The v5/v6 rows, by name: the same Bench options as the bench.py flags."""
JS_NAME = r"[A-Za-z_$][\w$]*"
JS_FUNCTION = rf"(?:async\s+)?(?:function\b|\([^()]*\)\s*=>|{JS_NAME}\s*=>)"
JS_PATTERNS = [
    re.compile(rf"^(?P<indent>[ \t]*)(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*(?P<name>{JS_NAME})\s*\(", re.M),
    re.compile(rf"^(?P<indent>[ \t]*)(?:export\s+)?(?:const|let|var)\s+(?P<name>{JS_NAME})\s*=\s*{JS_FUNCTION}", re.M),
    re.compile(rf"^(?P<indent>[ \t]*)(?:{JS_NAME}\.)+(?P<name>{JS_NAME})\s*=\s*{JS_FUNCTION}", re.M),
    re.compile(rf"^(?P<indent>[ \t]+)(?P<name>{JS_NAME})\s*:\s*{JS_FUNCTION}", re.M),
    re.compile(rf"^(?P<indent>[ \t]+)(?:(?:static|async|get|set)\s+|\*\s*)*(?P<name>#?{JS_NAME})\s*\([^;{{}}\n]*\)\s*\{{[ \t]*$", re.M),
]
"""How this module finds JS functions, independently of Plovane's outline."""
JS_NOT_NAMES = {"if", "for", "while", "switch", "catch", "function", "return", "with", "else", "do", "try"}
DEFINITION_LINE = re.compile(r"^\s*(async\s+def|def|class|function)\b|^\s*(export\s+)?(const|let|var)\s+\w+\s*=\s*(async\s+)?(function|\()"
                             r"|^\s*(static\s+|async\s+)*#?[\w$]+\s*\([^;]*\)\s*\{\s*$")


@dataclass(frozen=True)
class Target:
    """One function found in a real file."""

    path: str  # relative to the repository root
    name: str  # bare name, what grep looks for
    qualified: str  # Class.method for Python methods (what read_symbol is given), else the name
    lines: tuple[int, int]
    member: bool = False


@dataclass
class TaskPrice:
    """One priced task: each arm's reads by part, and the writes both arms pay."""

    kind: str
    repo: str
    target: str
    scratch: dict[str, Cost]
    plovane: dict[str, Cost]
    write: Cost
    callers: int = 0
    unlocated: bool = False
    plovane_callers: int = 0  # call sites find_callers listed (--plovane-callers), else the grep's
    step: Step | None = field(default=None, repr=False)


# Input: names (list[str] | None)
# Output: dict[str, list[str]]
# Processing: Split the repositories into dev and held-out halves within each language with the fixed SPLIT_SEED.
# Changed by: Claude
# Date: 2026-12-22
def split(names: list[str] | None = None) -> dict[str, list[str]]:
    names = sorted(names or REPOS)
    out: dict[str, list[str]] = {"dev": [], "held-out": []}
    for language in sorted({REPOS[n][0] for n in names}):
        group = [n for n in names if REPOS[n][0] == language]
        random.Random(f"{SPLIT_SEED}:{language}").shuffle(group)
        half = len(group) // 2
        out["dev"] += sorted(group[:half])
        out["held-out"] += sorted(group[half:])
    return out


# Input: root (Path)
# Output: list[str]
# Processing: Every Python or JavaScript source file under a folder (relative POSIX paths, sorted), skipping dependencies, caches, .d.ts and minified files.
# Changed by: Claude
# Date: 2026-12-22
def source_files(root: Path) -> list[str]:
    found = []
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if not path.is_file() or path.suffix not in SUFFIXES or SKIP_PARTS & set(rel.parts):
            continue
        if path.name.endswith((".d.ts", ".min.js")):
            continue
        found.append(rel.as_posix())
    return sorted(found)


# Input: name (str), dest (Path)
# Output: Path
# Processing: Copy one repository's source files into dest/name (replacing an older copy) and return that folder.
# Changed by: Claude
# Date: 2026-12-22
def copy_repo(name: str, dest: Path) -> Path:
    source = REPOS[name][1]
    target = dest / name
    if target.exists():
        shutil.rmtree(target)
    for rel in source_files(source):
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / rel, target / rel)
    return target


# Input: path (str), source (str)
# Output: list[Target]
# Processing: Functions and methods (parent: the module or a class) of a Python file, from Python's parser.
# Changed by: Claude
# Date: 2026-12-22
def python_functions(path: str, source: str) -> list[Target]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found: list[Target] = []

    # Input: body (list[ast.stmt]), owner (str)
    # Output: None
    # Processing: Collect the functions of one body; recurse into classes with the class as owner.
    # Changed by: Claude
    # Date: 2026-12-22
    def walk(body: list[ast.stmt], owner: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualified = f"{owner}.{node.name}" if owner else node.name
                found.append(Target(path, node.name, qualified, (node.lineno, node.end_lineno), bool(owner)))
            elif isinstance(node, ast.ClassDef):
                walk(node.body, node.name)

    walk(tree.body, "")
    return found


# Input: path (str), source (str)
# Output: list[Target]
# Processing: Functions and methods of a JavaScript file from this module's patterns, each ended by bracket matching on blanked code.
# Changed by: Claude
# Date: 2026-12-22
def js_functions(path: str, source: str) -> list[Target]:
    from ml.serving.outline import js_code, js_end

    code = js_code(source)  # strings, comments and regexes blanked: same length, line numbers kept
    found: dict[int, Target] = {}
    for kind, pattern in enumerate(JS_PATTERNS):
        for m in pattern.finditer(source):
            name = m.group("name").lstrip("#")
            at = m.start() + len(m.group("indent"))
            if name in JS_NOT_NAMES or (code[at] == " " and not source[at].isspace()):
                continue  # a keyword, or the match is inside a string or comment
            if kind == 4 and re.search(r"\bfunction\b|=>", m.group(0)):
                continue  # a call passing a callback, f(a, function () {, not a method
            line = source.count("\n", 0, m.start()) + 1
            arrow = "=>" in m.group(0) and "function" not in m.group(0)
            braced = source[m.end():].lstrip().startswith("{")  # an arrow with a block body ends at its brace
            end = js_end(code, m.start(), declaration=not arrow or braced)
            found.setdefault(line, Target(path, name, name, (line, end), member=kind == 4))
    return [found[line] for line in sorted(found)]


# Input: root (Path)
# Output: list[Target]
# Processing: Every function of at least MIN_SPAN + 1 lines in a repository, in file and line order.
# Changed by: Claude
# Date: 2026-12-22
def functions(root: Path) -> list[Target]:
    out = []
    for rel in source_files(root):
        source = (root / rel).read_text(errors="replace")
        finder = python_functions if SUFFIXES[Path(rel).suffix] == "python" else js_functions
        out += [t for t in finder(rel, source) if t.lines[1] - t.lines[0] >= MIN_SPAN]
    return out


# Input: target (Target)
# Output: bool
# Processing: Whether a function can be given a new parameter with callers to update (not a dunder, not a constructor).
# Changed by: Claude
# Date: 2026-12-22
def can_take_param(target: Target) -> bool:
    return not (target.name.startswith("__") and target.name.endswith("__")) and target.name != "constructor"


# Input: path (str)
# Output: Iterator[None]
# Processing: Run with the working folder set to path (so file paths in tool calls and replies are repository-relative), then go back.
# Changed by: Claude
# Date: 2026-12-22
@contextmanager
def working_dir(path: Path) -> Iterator[None]:
    before = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


class RealBench:
    """Prices maintenance tasks on one real repository with a configured Bench (the v5/v6 reading rules)."""

    # Input: bench (Bench), callers (bool)
    # Output: None
    # Processing: Keep the Bench whose reading rules and flags price both arms, whether Plovane finds callers with find_callers, and an empty file cache.
    # Changed by: Claude
    # Date: 2026-12-22
    def __init__(self, bench: Bench, callers: bool = False):
        self.bench = bench
        self.callers = callers
        self.texts: dict[tuple[str, str], list[str]] = {}
        self.unlocated = 0

    # Input: root (Path), path (str)
    # Output: list[str]
    # Processing: A file's lines, cached.
    # Changed by: Claude
    # Date: 2026-12-22
    def lines(self, root: Path, path: str) -> list[str]:
        key = (str(root), path)
        if key not in self.texts:
            self.texts[key] = (root / path).read_text(errors="replace").splitlines()
        return self.texts[key]

    # Input: root (Path), target (Target)
    # Output: list[int] | None
    # Processing: The line range Plovane's outline gives the target (same name, same first line), or None when the outline does not list it.
    # Changed by: Claude
    # Date: 2026-12-22
    def locate(self, root: Path, target: Target) -> list[int] | None:
        from ml.serving.outline import symbol_name

        _, outline = self.bench.file(root, target.path)
        for item in definitions(outline):
            if item["lines"][0] == target.lines[0] and symbol_name(item["sig"]).lstrip("#") == target.name:
                return list(item["lines"])
        return None

    # Input: root (Path), target (Target)
    # Output: tuple[Cost, bool]
    # Processing: Plovane reading a function to change it (Bench.read_for_change on the outline's range); when the outline lacks it, the failed outline or read_symbol, then grep and windows. Returns the cost and whether it was unlocated.
    # Changed by: Claude
    # Date: 2026-12-22
    def plovane_target(self, root: Path, target: Target) -> tuple[Cost, bool]:
        from ml.serving.outline import read_symbol

        b = self.bench
        text = self.lines(root, target.path)
        if b.is_small("\n".join(text)):
            return b.read_whole(root, target.path), False
        found = self.locate(root, target)
        if found:
            return b.read_for_change(root, target.path, found, target.qualified), False
        if b.symbol:
            reply = read_symbol(root / target.path, target.qualified)
            tried = Cost(input=b.n(json.dumps(reply)), output=b.n(json.dumps({"name": "read_symbol", "input": {"path": target.path, "name": target.qualified}})))
        else:
            tried = b.read_outline(root, target.path)
        return tried + b.grep_window(target.path, text, list(target.lines), target.name), True

    # Input: root (Path), target (Target), whole_seen (set[str])
    # Output: Cost
    # Processing: The scratch agent reading a function to change it (Bench.scratch_read: whole file, or grep and windows).
    # Changed by: Claude
    # Date: 2026-12-22
    def scratch_target(self, root: Path, target: Target, whole_seen: set[str]) -> Cost:
        whole_seen.add(target.path)
        return self.bench.scratch_read(root, target.path, set(), list(target.lines), target.name)

    # Input: path (str), old (str), new (str)
    # Output: Cost
    # Processing: Output tokens of one Edit call quoting old and writing new.
    # Changed by: Claude
    # Date: 2026-12-22
    def edit_call(self, path: str, old: str, new: str) -> Cost:
        return Cost(output=self.bench.call("Edit", file_path=path, old_string=old, new_string=new))

    # Input: root (Path), target (Target), rng (random.Random)
    # Output: Cost
    # Processing: The Edit of an edit task: a quarter of the function's lines (1 to EDIT_MAX_LINES) from a seeded place in its body, quoted and rewritten.
    # Changed by: Claude
    # Date: 2026-12-22
    def edit_write(self, root: Path, target: Target, rng: random.Random) -> Cost:
        start, end = target.lines
        size = end - start + 1
        k = min(EDIT_MAX_LINES, size - 1, max(1, math.ceil(size / EDIT_SHARE)))
        first = rng.randint(start + 1, end - k + 1)  # inside the body, below the signature line
        block = "\n".join(self.lines(root, target.path)[first - 1:first - 1 + k])
        return self.edit_call(target.path, block, block)

    # Input: root (Path), target (Target)
    # Output: tuple[Cost, list[tuple[str, int, str]]]
    # Processing: One repository-wide grep -n for the name (cost) and the call sites among its hits: lines with name( that are not definitions.
    # Changed by: Claude
    # Date: 2026-12-22
    def find_callers(self, root: Path, target: Target) -> tuple[Cost, list[tuple[str, int, str]]]:
        word = re.compile(rf"(?<![\w$]){re.escape(target.name)}(?![\w$])")
        call = re.compile(rf"(?<![\w$]){re.escape(target.name)}\s*\(")
        hits = []
        for rel in source_files(root):
            for n, line in enumerate(self.lines(root, rel), 1):
                if word.search(line):
                    hits.append((rel, n, line))
        hits = hits[:GREP_LINES]
        shown = "\n".join(f"{rel}:{n}:{line.strip()[:200]}" for rel, n, line in hits)
        cost = Cost(input=self.bench.n(shown),
                    output=self.bench.call("Grep", pattern=target.name, path=".", **{"-n": True}, output_mode="content"))
        sites = [(rel, n, line) for rel, n, line in hits
                 if call.search(line) and not DEFINITION_LINE.search(line)
                 and not (rel == target.path and n == target.lines[0])]
        return cost, sites

    # Input: root (Path), path (str), line (int)
    # Output: tuple[int, int]
    # Processing: The CALLER_CONTEXT lines around a call site (5 above to 4 below), clipped to the file.
    # Changed by: Claude
    # Date: 2026-12-22
    def context(self, root: Path, path: str, line: int) -> tuple[int, int]:
        start = max(1, line - CALLER_CONTEXT // 2)
        return start, min(len(self.lines(root, path)), start + CALLER_CONTEXT - 1)

    # Input: root (Path), sites (list[tuple[str, int, str]]), whole_seen (set[str])
    # Output: tuple[Cost, Cost]
    # Processing: Reading every call site in both arms: scratch Reads the lines around it (or, reading whole files, each caller file once); Plovane read_lines them.
    # Changed by: Claude
    # Date: 2026-12-22
    def read_callers(self, root: Path, sites: list[tuple[str, int, str]], whole_seen: set[str]) -> tuple[Cost, Cost]:
        from ml.serving.outline import read_lines

        b = self.bench
        scratch, plovane = Cost(), Cost()
        for rel, n, _ in sites:
            start, end = self.context(root, rel, n)
            if b.scratch_mode == "grep":
                window = "\n".join(self.lines(root, rel)[start - 1:end])
                scratch = scratch + Cost(input=b.n(window), output=b.call("Read", file_path=rel, offset=start,
                                                                         limit=CALLER_CONTEXT))
            elif rel not in whole_seen:
                whole_seen.add(rel)
                scratch = scratch + b.read_whole(root, rel)
            part = read_lines(root / rel, start, end)
            plovane = plovane + Cost(input=b.n(json.dumps(part)), output=b.call("read_lines", path=rel, start=start, end=end))
        return scratch, plovane

    # Input: root (Path), target (Target)
    # Output: tuple[Cost, Cost, int]
    # Processing: Plovane finding callers with find_callers (the call out, the reply in), then read_lines of each call's exact span; returns both costs and the number of call sites it listed.
    # Changed by: Claude
    # Date: 2026-12-22
    def plovane_callers(self, root: Path, target: Target) -> tuple[Cost, Cost, int]:
        from ml.serving.outline import read_lines
        from ml.serving.references import call_sites, find_callers

        b = self.bench
        reply = find_callers(root, target.name)
        asked = json.dumps({"name": "find_callers", "input": {"path": ".", "name": target.name}})  # Bench.call takes name itself
        find = Cost(input=b.n(json.dumps(reply)), output=b.n(asked))
        reads = Cost()
        for site in call_sites(root, target.name) or []:
            start, end = site["lines"]
            part = read_lines(root / site["path"], start, end)
            reads = reads + Cost(input=b.n(json.dumps(part)), output=b.call("read_lines", path=site["path"], start=start, end=end))
        return find, reads, reply.get("count", 0)

    # Input: repo (str), root (Path), target (Target), rng (random.Random)
    # Output: TaskPrice
    # Processing: Price an edit task: read the function both ways, write the same Edit.
    # Changed by: Claude
    # Date: 2026-12-22
    def task_edit(self, repo: str, root: Path, target: Target, rng: random.Random) -> TaskPrice:
        write = self.edit_write(root, target, rng)
        plovane, unlocated = self.plovane_target(root, target)
        return TaskPrice("edit", repo, f"{target.path}:{target.qualified}", {"target": self.scratch_target(root, target, set())},
                         {"target": plovane}, write, unlocated=unlocated)

    # Input: repo (str), root (Path), target (Target), rng (random.Random)
    # Output: TaskPrice
    # Processing: Price adding a parameter: read the function, grep the repository for callers (same in both arms), read each call site, Edit the signature and every call.
    # Changed by: Claude
    # Date: 2026-12-22
    def task_add_param(self, repo: str, root: Path, target: Target, rng: random.Random) -> TaskPrice:
        whole_seen: set[str] = set()
        scratch_target = self.scratch_target(root, target, whole_seen)
        plovane, unlocated = self.plovane_target(root, target)
        find, sites = self.find_callers(root, target)
        scratch_calls, plovane_calls = self.read_callers(root, sites, whole_seen)
        plovane_find, plovane_sites = find, len(sites)
        if self.callers:  # --plovane-callers: find_callers and exact spans replace Plovane's grep and windows
            plovane_find, plovane_calls, plovane_sites = self.plovane_callers(root, target)
        head = self.lines(root, target.path)[target.lines[0] - 1]
        write = self.edit_call(target.path, head.strip(), head.strip().replace("(", "(extra, ", 1))
        for rel, _, line in sites:
            old = line.strip()
            new = re.sub(rf"({re.escape(target.name)}\s*\()(\s*\))?", lambda m: m.group(1) + ("value)" if m.group(2) else "value, "),
                         old, count=1)
            write = write + self.edit_call(rel, old, new)
        return TaskPrice("add-param", repo, f"{target.path}:{target.qualified}",
                         {"target": scratch_target, "find": find, "callers": scratch_calls},
                         {"target": plovane, "find": plovane_find, "callers": plovane_calls},
                         write, callers=len(sites), unlocated=unlocated, plovane_callers=plovane_sites)

    # Input: repo (str), root (Path), target (Target), rng (random.Random)
    # Output: TaskPrice
    # Processing: Price adding a function next to a related one: see the file's definitions, read the related function, write a new one of its size after it.
    # Changed by: Claude
    # Date: 2026-12-22
    def task_add_function(self, repo: str, root: Path, target: Target, rng: random.Random) -> TaskPrice:
        b = self.bench
        text = self.lines(root, target.path)
        start, end = target.lines
        code = "\n".join(text[start - 1:end])
        write = self.edit_call(target.path, text[end - 1], text[end - 1] + "\n\n" + code)
        if b.scratch_mode == "grep" and len(text) > READ_WINDOW:  # definition lines, then the related function's windows
            scratch = {"look": b.grep_definitions(root, target.path, text),
                       "target": b.scratch_read(root, target.path, None, list(target.lines), target.name)}
        else:  # one read of the whole file shows both
            scratch = {"look": b.scratch_read(root, target.path, None, list(target.lines), target.name)}
        if b.is_small("\n".join(text)):
            return TaskPrice("add-function", repo, f"{target.path}:{target.qualified}", scratch,
                             {"look": b.read_whole(root, target.path)}, write)
        found = self.locate(root, target)
        look = b.read_outline(root, target.path)
        if found is None:
            read = b.grep_window(target.path, text, list(target.lines), target.name)
        elif b.symbol:
            read = b.read_named(root, target.path, found, target.qualified)
        else:
            read = b.read_part(root, target.path, found, target.name)
        return TaskPrice("add-function", repo, f"{target.path}:{target.qualified}", scratch,
                         {"look": look, "target": read}, write, unlocated=found is None)

    # Input: repo (str), root (Path), seed (int)
    # Output: list[TaskPrice]
    # Processing: Draw EDIT_TASKS tasks for one repository and seed (kind uniform, function uniform) and price each, telling the Bench which task it prices (per-task miss draws); each becomes a Step with the turns charge applied.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def run(self, repo: str, root: Path, seed: int) -> list[TaskPrice]:
        b = self.bench
        b.miss_rng = random.Random(f"miss:{b.miss_seed}:{repo}:{seed}")  # same draws whatever else ran before
        pool = functions(root)
        param_pool = [t for t in pool if can_take_param(t)]
        rng = random.Random(f"real:{repo}:{seed}")
        tasks = []
        for index in range(EDIT_TASKS):
            b.miss_task, b.miss_index = f"{repo}:{seed}:{index}", 0  # used only under miss_draw="task"
            kind = rng.choice(KINDS)
            chosen = param_pool if kind == "add-param" else pool
            if not chosen:
                continue
            target = rng.choice(chosen)
            price = {"edit": self.task_edit, "add-param": self.task_add_param,
                     "add-function": self.task_add_function}[kind](repo, root, target, rng)
            self.unlocated += price.unlocated
            scratch = sum(price.scratch.values(), Cost()) + price.write
            plovane = sum(price.plovane.values(), Cost()) + price.write
            price.step = b.with_context(Step(kind, target.path, scratch, plovane, note=target.qualified))
            tasks.append(price)
        b.miss_task = None
        return tasks


# Input: tasks (list[TaskPrice])
# Output: dict[str, Any]
# Processing: Priced totals of some tasks and the saving (negative: Plovane cost more).
# Changed by: Claude
# Date: 2026-12-22
def totals(tasks: list[TaskPrice]) -> dict[str, Any]:
    scratch = sum((t.step.scratch for t in tasks), Cost())
    plovane = sum((t.step.plovane for t in tasks), Cost())
    saved = 100 * (1 - plovane.priced / scratch.priced) if scratch.priced else 0.0
    return {"tasks": len(tasks), "scratch_priced": round(scratch.priced), "plovane_priced": round(plovane.priced),
            "saved_priced_pct": round(saved, 1)}


# Input: by_repo (dict[str, list[TaskPrice]]), groups (dict[str, list[str]])
# Output: dict[str, Any]
# Processing: Per-repository totals by kind, and for each group the pooled saving (tokens summed) and the mean of per-repository savings.
# Changed by: Claude
# Date: 2026-12-22
def summarise(by_repo: dict[str, list[TaskPrice]], groups: dict[str, list[str]]) -> dict[str, Any]:
    kinds = {"all": KINDS, **{k: (k,) for k in KINDS}}
    repos = {}
    for repo, tasks in by_repo.items():
        repos[repo] = {"language": REPOS[repo][0] if repo in REPOS else "?",
                       "unlocated": sum(t.unlocated for t in tasks), "call_sites": sum(t.callers for t in tasks),
                       "plovane_call_sites": sum(t.plovane_callers for t in tasks),
                       **{k: totals([t for t in tasks if t.kind in ks]) for k, ks in kinds.items()}}
    out = {}
    for group, names in groups.items():
        names = [n for n in names if n in by_repo]
        if not names:
            continue
        everything = [t for n in names for t in by_repo[n]]
        out[group] = {"repos": names,
                      "pooled": {k: totals([t for t in everything if t.kind in ks])["saved_priced_pct"] for k, ks in kinds.items()},
                      "mean": {k: round(statistics.mean(repos[n][k]["saved_priced_pct"] for n in names), 1) for k in kinds},
                      "unlocated": sum(repos[n]["unlocated"] for n in names), "tasks": len(everything)}
    return {"repos": repos, "groups": out}


# Input: results (dict[str, dict]), meta (dict)
# Output: str
# Processing: REPORT.md: the rules in brief, a table per flag set (dev, held-out, all; pooled and mean) and per repository.
# Changed by: Claude
# Date: 2026-12-22
def markdown(results: dict[str, dict], meta: dict) -> str:
    lines = ["# Real-repo maintenance benchmark", "",
             f"{len(meta['repos'])} real repositories (dev: {', '.join(meta['split']['dev'])}; held-out: "
             f"{', '.join(meta['split']['held-out'])}), {meta['tasks_per_repo']} tasks per repository per seed, seeds "
             f"{meta['seeds']}, tokenizer {meta['tokenizer']}, output priced {OUTPUT_PRICE_RATIO}x input. "
             "Saved = 1 - plovane/scratch: **negative means Plovane cost more.** Rules: module docstring of "
             "ml/evaluation/project_bench/real_repos.py.", "",
             "## Pooled (all tokens summed) by flag set", "",
             "| flags | group | edit | add-param | add-function | all | all (mean of repos) | unlocated |", "|---|---|---|---|---|---|---|---|"]
    for flags, summary in results.items():
        for group in ("dev", "held-out", "all"):
            g = summary["groups"].get(group)
            if g:
                p = g["pooled"]
                lines.append(f"| `{flags}` | {group} | {p['edit']}% | {p['add-param']}% | {p['add-function']}% | "
                             f"**{p['all']}%** | {g['mean']['all']}% | {g['unlocated']}/{g['tasks']} |")
    for flags, summary in results.items():
        lines += ["", f"## Per repository: `{flags}`", "",
                  "| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for repo, r in summary["repos"].items():
            where = "dev" if repo in meta["split"]["dev"] else "held-out"
            lines.append(f"| {repo} ({r['language']}) | {where} | {r['edit']['saved_priced_pct']}% | "
                         f"{r['add-param']['saved_priced_pct']}% | {r['add-function']['saved_priced_pct']}% | "
                         f"**{r['all']['saved_priced_pct']}%** | {r['all']['tasks']} | {r['call_sites']} | {r['unlocated']} |")
    return "\n".join(lines) + "\n"


# Input: argv (list[str] | None)
# Output: None
# Processing: CLI: copy the repositories into scratch, price every flag set on the chosen split (with the chosen miss model), write summary.json and REPORT.md.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Price maintenance tasks on real repositories.")
    parser.add_argument("--scratch-dir", default="/private/tmp/claude-502/s/590046611490/scratchpad/realbench")
    parser.add_argument("--out", default="ml/evaluation/project_bench/results/real")
    parser.add_argument("--seeds", nargs="+", type=int, default=[1, 2])
    parser.add_argument("--split", choices=("dev", "held-out", "all"), default="all")
    parser.add_argument("--flags", nargs="+", default=list(FLAG_SETS), choices=list(FLAG_SETS))
    parser.add_argument("--plovane-callers", action="store_true",
                        help="Plovane finds callers with find_callers and reads each call's exact span (scratch unchanged)")
    parser.add_argument("--miss-recovery", choices=("whole", "baseline"), default="whole",
                        help="after a miss: reread the whole file (v5-v7c) or read the function as the scratch agent does")
    parser.add_argument("--miss-draw", choices=("stream", "task"), default="stream",
                        help="miss draws: one stream per repository and seed (v5-v7c) or keyed per task and read")
    args = parser.parse_args(argv)
    groups = split()
    names = groups["dev"] + groups["held-out"] if args.split == "all" else groups[args.split]
    scratch_dir = Path(args.scratch_dir).resolve()
    scratch_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        copy_repo(name, scratch_dir)
    count, tokenizer = load_counter()
    tools = Tools(count)
    out = Path(args.out).resolve()
    results: dict[str, dict] = {}
    with working_dir(scratch_dir):  # tool calls and replies carry repository-relative paths, as an agent in the repo sends
        for flags in args.flags:
            bench = Bench(None, tools, small_file_lines=SMALL_FILE_LINES, miss_recovery=args.miss_recovery,
                          miss_draw=args.miss_draw, **FLAG_SETS[flags])
            real = RealBench(bench, callers=args.plovane_callers)
            by_repo = {name: [t for seed in args.seeds for t in real.run(name, Path(name), seed)] for name in names}
            results[flags] = {**summarise(by_repo, {**groups, "all": names}), "plovane_misses": bench.misses}
            print(json.dumps({"flags": flags, **{g: v["pooled"]["all"] for g, v in results[flags]["groups"].items()}}), flush=True)
    meta = {"repos": names, "split": groups, "split_seed": SPLIT_SEED, "seeds": args.seeds, "tasks_per_repo": EDIT_TASKS,
            "tokenizer": tokenizer, "output_price_ratio": OUTPUT_PRICE_RATIO, "small_file_lines": SMALL_FILE_LINES,
            "caller_context": CALLER_CONTEXT, "flag_sets": FLAG_SETS, "plovane_callers": args.plovane_callers,
            "miss_recovery": args.miss_recovery, "miss_draw": args.miss_draw,
            "sources": {n: str(REPOS[n][1]) for n in names},
            "files": {n: len(source_files(scratch_dir / n)) for n in names},
            "lines": {n: sum(len((scratch_dir / n / f).read_text(errors="replace").splitlines())
                             for f in source_files(scratch_dir / n)) for n in names},
            "functions": {n: len(functions(scratch_dir / n)) for n in names}}
    out.mkdir(parents=True, exist_ok=True)
    tag = "" if args.split == "all" else f"_{args.split}"
    (out / f"summary{tag}.json").write_text(json.dumps({**meta, "results": results}, indent=2))
    (out / f"REPORT{tag}.md").write_text(markdown(results, meta))
    print(markdown(results, meta))


if __name__ == "__main__":
    main()
