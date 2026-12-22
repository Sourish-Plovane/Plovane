"""Nested sketch: static analysis finds the files and imports, an LLM only groups them and names the groups.

The LLM answers one level at a time, one line per group, in this grammar::

    group api "HTTP API" @app/routes @app/server.py +
    group store "Storage" @app/db
    group misc "Small helpers" @app/util_ @app/version.py
    ^auth

* ``group ID "Name" @prefix ...`` puts every file whose path starts with a prefix in the group (the longest
  matching prefix wins, so ``@app`` and ``@app/routes`` can share a level). ``+`` at the end means the group
  has more inside: it is zoomed later, lazily, with its own small prompt.
* ``^ID`` names a sibling group outside this one that these files talk to (inside-a-group levels only).
  Edges are counted from the imports, never taken from the LLM, so a stub is only checked, not trusted.

The answer is checked strictly (every file in exactly one group, at most 12 groups, unique ids, names of at
most 4 words). Problems come back as short lines the driver sends with a retry; after two failed retries the
level falls back to grouping by folder, so a drawing always appears.
"""

from __future__ import annotations

import shlex
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

MAX_GROUPS = 12
MAX_NAME_WORDS = 4
MAX_RETRIES = 2
LEAF_FILES = 6  # a fallback group with more files than this is zoomable
MAX_FILE_LINES = 60  # above this many files a prompt lists folders with counts instead of files
MAX_FOLDER_LINES = 60
MAX_EDGE_LINES = 30
MAX_SUMMARY_CHARS = 70
ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789_-")

GRAMMAR = ('Answer with one line per group and nothing else:\n'
           'group ID "Name" @path/prefix [@more/prefixes ...] [+]\n'
           '- ID: lowercase letters, digits, - or _; unique.  Name: at most 4 words, in quotes.\n'
           '- A file belongs to the group with the longest @prefix it starts with; every file listed must '
           'belong to exactly one group.\n'
           f'- At most {MAX_GROUPS} groups. End a line with + if the group is big enough to open later.\n'
           '- Group by what the code is for (API, storage, UI, tests, config), not only by folder.')
STUB_RULE = '- You may add ^ID lines naming sibling groups (listed above) that these files talk to.'

LLM = Callable[[str], str]
Summarize = Callable[[str], str]
"""Path -> one-line summary, asked only for the files a prompt shows (see fill_summaries)."""


@dataclass
class Group:
    id: str
    name: str
    prefixes: list[str]
    more: bool = False
    files: list[str] = field(default_factory=list)
    stubs: dict[str, int] = field(default_factory=dict)  # sibling id -> import count, both directions


@dataclass
class Level:
    groups: list[Group]
    edges: dict[tuple[str, str], int]  # (group id, group id) -> imports between them
    source: str  # "llm" or "fallback"
    tries: int
    errors: list[str]
    parent: str | None = None


# Input: files (iterable of str paths or {"path", "summary"} dicts)
# Output: dict[str, str]
# Processing: Normalise the file list to an ordered path -> one-line summary map.
# Changed by: Claude
# Date: 2026-12-21
def file_map(files: Iterable[Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in files:
        if isinstance(item, str):
            out[item] = ""
        else:
            out[str(item["path"])] = " ".join(str(item.get("summary") or "").split())
    return dict(sorted(out.items()))


# Input: text (str)
# Output: int
# Processing: Rough token count (about four characters a token), for keeping prompts bounded.
# Changed by: Claude
# Date: 2026-12-21
def tokens(text: str) -> int:
    return (len(text) + 3) // 4


# Input: text (str)
# Output: tuple[list[Group], list[str], list[str]]
# Processing: Parse an answer into groups and ^stub ids, collecting one error line per line not understood.
# Changed by: Claude
# Date: 2026-12-21
def parse(text: str) -> tuple[list[Group], list[str], list[str]]:
    groups: list[Group] = []
    stubs: list[str] = []
    errors: list[str] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#", "```")):
            continue
        if line.startswith("^"):
            stub = line[1:].split()[0] if line[1:].split() else ""
            (stubs.append(stub) if stub else errors.append(f"line {number}: ^ needs a sibling id"))
            continue
        try:
            parts = shlex.split(line)
        except ValueError:
            errors.append(f"line {number}: unbalanced quotes: {line[:60]}")
            continue
        if len(parts) < 4 or parts[0] != "group" or '"' not in line:
            errors.append(f'line {number} not understood (want: group ID "Name" @prefix [+]): {line[:60]}')
            continue
        more = parts[-1] == "+"
        rest = parts[3:-1] if more else parts[3:]
        bad = [p for p in rest if not p.startswith("@") or len(p) < 2]
        if bad or not rest:
            errors.append(f"line {number}: after the name only @prefixes and a final + are allowed: {line[:60]}")
            continue
        groups.append(Group(parts[1], parts[2].strip(), [p[1:] for p in rest], more))
    return groups, stubs, errors


# Input: groups (list[Group]), paths (list[str])
# Output: tuple[dict[str, str], list[str], list[str]]
# Processing: Assign each path to the group with its longest matching prefix; report uncovered paths and ties.
# Changed by: Claude
# Date: 2026-12-21
def assign(groups: list[Group], paths: list[str]) -> tuple[dict[str, str], list[str], list[str]]:
    owner: dict[str, str] = {}
    missing: list[str] = []
    ties: list[str] = []
    for path in paths:
        best = [(len(p), g.id) for g in groups for p in g.prefixes if path.startswith(p)]
        if not best:
            missing.append(path)
            continue
        top = max(length for length, _ in best)
        ids = sorted({gid for length, gid in best if length == top})
        if len(ids) > 1:
            ties.append(f"{path} (in {', '.join(ids)})")
        owner[path] = ids[0]
    return owner, missing, ties


# Input: text (str), paths (list[str]), siblings (dict[str, list[str]] | None)
# Output: tuple[list[Group], list[str]]
# Processing: Parse and strictly validate an answer; return groups with their files, and errors fit for a retry.
# Changed by: Claude
# Date: 2026-12-21
def validate(text: str, paths: list[str], siblings: dict[str, list[str]] | None = None) -> tuple[list[Group], list[str]]:
    groups, stubs, errors = parse(text)
    if not groups and not errors:
        errors.append("no group lines found")
    if len(groups) > MAX_GROUPS:
        errors.append(f"{len(groups)} groups; use at most {MAX_GROUPS} (merge small ones, mark big ones with +)")
    if len(groups) == 1 and len(paths) > 1:
        errors.append("one group covers everything; split it into 2 or more groups")
    seen: set[str] = set()
    for g in groups:
        if not g.id or set(g.id) - ID_CHARS:
            errors.append(f"id {g.id!r}: use lowercase letters, digits, - or _")
        if g.id in seen:
            errors.append(f"id {g.id!r} is used twice")
        seen.add(g.id)
        if not g.name or len(g.name.split()) > MAX_NAME_WORDS:
            errors.append(f"group {g.id}: name {g.name!r} must be 1 to {MAX_NAME_WORDS} words")
    owner, missing, ties = assign(groups, paths)
    if missing:
        errors.append(f"{len(missing)} files in no group, e.g. {', '.join(missing[:5])}")
    if ties:
        errors.append(f"{len(ties)} files match two groups equally, e.g. {'; '.join(ties[:3])}")
    for g in groups:
        g.files = [p for p in paths if owner.get(p) == g.id]
        if not g.files:
            errors.append(f"group {g.id}: no file starts with {' or '.join('@' + p for p in g.prefixes)}")
        elif g.more and len(g.files) == 1:
            errors.append(f"group {g.id} has one file; drop the +")
    unknown = [s for s in stubs if s not in (siblings or {})]
    if unknown:
        errors.append(f"^{', ^'.join(unknown)}: not a sibling group" + ("" if siblings else " (this level has none)"))
    return groups, errors


# Input: owner (dict[str, str]), edges (iterable of (src, dst) paths)
# Output: dict[tuple[str, str], int]
# Processing: Count imports between different owners, ignoring files that are not owned.
# Changed by: Claude
# Date: 2026-12-21
def count_edges(owner: dict[str, str], edges: Iterable[tuple[str, str]]) -> dict[tuple[str, str], int]:
    counts: Counter = Counter()
    for src, dst in edges:
        a, b = owner.get(src), owner.get(dst)
        if a and b and a != b:
            counts[(a, b)] += 1
    return dict(counts)


# Input: path (str), depth (int)
# Output: str
# Processing: The folder of a path cut to at most depth segments ("." for a top-level file).
# Changed by: Claude
# Date: 2026-12-21
def folder(path: str, depth: int) -> str:
    parts = path.split("/")[:-1][:depth]
    return "/".join(parts) or "."


# Input: paths (list[str])
# Output: int
# Processing: The deepest folder depth whose folder count still fits MAX_FOLDER_LINES.
# Changed by: Claude
# Date: 2026-12-21
def fitting_depth(paths: list[str]) -> int:
    depth = 1
    while depth < 8 and len({folder(p, depth + 1) for p in paths}) <= MAX_FOLDER_LINES:
        if {folder(p, depth + 1) for p in paths} == {folder(p, depth) for p in paths}:
            break
        depth += 1
    return depth


# Input: files (dict[str, str]), edges (list[tuple[str, str]]), parent (Group | None), siblings (dict[str, list[str]] | None)
# Output: str
# Processing: A compact prompt: files with summaries (or folders with counts when many), folder import counts, sibling counts, grammar.
# Changed by: Claude
# Date: 2026-12-21
def build_prompt(files: dict[str, str], edges: list[tuple[str, str]], parent: Group | None = None,
                 siblings: dict[str, list[str]] | None = None) -> str:
    paths = list(files)
    head = (f'Split the group "{parent.name}" ({len(paths)} files) into named parts.' if parent else
            f"Split this project ({len(paths)} code files) into named parts for a whiteboard diagram.")
    lines = [head, ""]
    depth = fitting_depth(paths)
    if len(paths) <= MAX_FILE_LINES:
        lines.append("Files (path: summary):")
        lines += [f"{p}: {files[p][:MAX_SUMMARY_CHARS]}".rstrip(": ") for p in paths]
    else:
        by_folder: dict[str, list[str]] = defaultdict(list)
        for p in paths:
            by_folder[folder(p, depth)].append(p)
        lines.append("Folders (files, a sample summary):")
        for name, members in sorted(by_folder.items()):
            sample = next((files[p] for p in members if files[p]), "")
            lines.append(f"{name}/ ({len(members)}) {sample[:MAX_SUMMARY_CHARS]}".rstrip())
    inside = set(paths)
    owner = {p: folder(p, depth) for p in paths}
    pairs = sorted(count_edges(owner, [e for e in edges if e[0] in inside and e[1] in inside]).items(),
                   key=lambda kv: (-kv[1], kv[0]))[:MAX_EDGE_LINES]
    if pairs:
        lines += ["", "Imports between folders (from -> to: count):"]
        lines += [f"{a} -> {b}: {n}" for (a, b), n in pairs]
    if siblings:
        lines += ["", "Sibling groups outside (id: imports with these files):"]
        for sid, n in sorted(stub_counts(inside, siblings, edges).items()):
            lines.append(f"{sid}: {n}")
    lines += ["", GRAMMAR] + ([STUB_RULE] if siblings else [])
    return "\n".join(lines)


# Input: inside (set[str]), siblings (dict[str, list[str]]), edges (iterable of (src, dst))
# Output: dict[str, int]
# Processing: Imports in either direction between the inside files and each sibling group.
# Changed by: Claude
# Date: 2026-12-21
def stub_counts(inside: set[str], siblings: dict[str, list[str]], edges: Iterable[tuple[str, str]]) -> dict[str, int]:
    where = {p: sid for sid, members in siblings.items() for p in members}
    counts: Counter = Counter({sid: 0 for sid in siblings})
    for src, dst in edges:
        if src in inside and dst in where:
            counts[where[dst]] += 1
        elif dst in inside and src in where:
            counts[where[src]] += 1
    return dict(counts)


# Input: paths (list[str])
# Output: list[Group]
# Processing: Deterministic fallback: one group per next folder below the common root, small ones merged, alphabetical ranges if flat.
# Changed by: Claude
# Date: 2026-12-21
def by_folder(paths: list[str]) -> list[Group]:
    common = paths[0].split("/")[:-1] if paths else []
    for p in paths[1:]:
        parts = p.split("/")[:-1]
        while common and parts[:len(common)] != common:
            common = common[:-1]
    root = "/".join(common) + "/" if common else ""
    buckets: dict[str, list[str]] = defaultdict(list)
    for p in paths:
        rest = p[len(root):]
        buckets[root + rest.split("/")[0] + "/" if "/" in rest else p].append(p)
    folders = sorted(((k, v) for k, v in buckets.items() if k.endswith("/")), key=lambda kv: (-len(kv[1]), kv[0]))
    loose = sorted(p for k, v in buckets.items() if not k.endswith("/") for p in v)
    groups: list[Group] = []
    keep = folders[:MAX_GROUPS - 1 - (1 if loose else 0)] if len(folders) + bool(loose) > MAX_GROUPS else folders
    for prefix, members in keep:
        groups.append(Group(slugify(prefix.rstrip("/").split("/")[-1]), prefix.rstrip("/").split("/")[-1][:40],
                            [prefix], len(members) > LEAF_FILES, sorted(members)))
    other = [kv for kv in folders if kv not in keep]
    if loose and not folders:  # a flat folder: alphabetical ranges of whole paths
        size = -(-len(loose) // MAX_GROUPS)
        for i in range(0, len(loose), max(size, 1)):
            chunk = loose[i:i + size]
            first, last = chunk[0].split("/")[-1], chunk[-1].split("/")[-1]
            groups.append(Group(f"files-{i // size + 1}", f"{first[:12]} to {last[:12]}" if len(chunk) > 1 else first[:30],
                                chunk, len(chunk) > LEAF_FILES, chunk))
    elif loose or other:
        members = sorted(loose + [p for _, v in other for p in v])
        groups.append(Group("other", "Other files", [k for k, _ in other] + loose, len(members) > LEAF_FILES, members))
    ids = Counter(g.id for g in groups)
    for i, g in enumerate(groups):
        if ids[g.id] > 1:
            g.id = f"{g.id}-{i + 1}"
    return groups


# Input: text (str)
# Output: str
# Processing: A group id from a folder name: lowercase, other characters turned into dashes.
# Changed by: Claude
# Date: 2026-12-21
def slugify(text: str) -> str:
    out = "".join(c if c in ID_CHARS else "-" for c in text.lower()).strip("-")
    return out[:30] or "group"


# Input: fmap (dict[str, str] path -> summary, filled in place), summarize (Summarize | None)
# Output: None
# Processing: Summarise only what build_prompt shows: every file when they are listed, else files until each folder has one sample.
# Changed by: Claude
# Date: 2026-12-22
def fill_summaries(fmap: dict[str, str], summarize: Summarize | None) -> None:
    if summarize is None:
        return
    paths = list(fmap)
    if len(paths) <= MAX_FILE_LINES:
        wanted = [p for p in paths if not fmap[p]]
    else:
        depth, sampled, wanted = fitting_depth(paths), set(), []
        for p in paths:
            if fmap[p]:
                sampled.add(folder(p, depth))
        for p in paths:
            if folder(p, depth) in sampled:
                continue
            fmap[p] = " ".join(str(summarize(p) or "").split())
            if fmap[p]:
                sampled.add(folder(p, depth))
    for p in wanted:
        fmap[p] = " ".join(str(summarize(p) or "").split())


# Input: llm (callable prompt -> text, or None for no model), files (paths or dicts), edges (iterable of (src, dst)), parent (Group | None), siblings (dict | None), summarize (Summarize | None)
# Output: Level
# Processing: Ask the LLM for one level (summarising only this level's shown files), retry twice with the errors, else fall back to folders; counts edges and stubs.
# Changed by: Claude
# Date: 2026-12-22
def draw_level(llm: LLM | None, files: Iterable[Any], edges: Iterable[tuple[str, str]], parent: Group | None = None,
               siblings: dict[str, list[str]] | None = None, summarize: Summarize | None = None) -> Level:
    fmap = file_map(files)
    if parent is not None:
        keep = set(parent.files)
        fmap = {p: s for p, s in fmap.items() if p in keep}
    if llm is not None:
        fill_summaries(fmap, summarize)
    paths, edge_list = list(fmap), list(edges)
    prompt = build_prompt(fmap, edge_list, parent, siblings) if llm is not None else ""
    errors: list[str] = []
    groups: list[Group] = []
    tries = 0
    for tries in range(1, MAX_RETRIES + 2) if llm is not None else ():
        ask = prompt if tries == 1 else (prompt + "\n\nYour last answer had these problems; answer again:\n- "
                                         + "\n- ".join(errors[:10]))
        try:
            reply = llm(ask)
        except Exception as exc:  # a failing model is treated like a bad answer
            reply, errors = "", [f"model call failed: {type(exc).__name__}"]
            continue
        groups, errors = validate(reply or "", paths, siblings)
        if not errors:
            break
    source = "llm" if groups and not errors else "fallback"
    if source == "fallback":
        groups = by_folder(paths)
    owner = {p: g.id for g in groups for p in g.files}
    if siblings:
        for g in groups:
            g.stubs = {k: v for k, v in stub_counts(set(g.files), siblings, edge_list).items() if v}
    return Level(groups, count_edges(owner, edge_list), source, tries, errors, parent.id if parent else None)


class Diagram:
    """A nested diagram drawn lazily: the top level on first use, a group's inside only when it is opened."""

    # Input: llm (callable, or None to group by folder with no model), files (paths or dicts), edges (iterable of (src, dst)), summarize (Summarize | None)
    # Output: None
    # Processing: Keep the static analysis results; no LLM call, and no summary, until a level is asked for.
    # Changed by: Claude
    # Date: 2026-12-22
    def __init__(self, llm: LLM | None, files: Iterable[Any], edges: Iterable[tuple[str, str]],
                 summarize: Summarize | None = None) -> None:
        self.llm, self.files, self.edges, self.summarize = llm, list(files), list(edges), summarize
        self.levels: dict[str, Level] = {}

    # Input: none
    # Output: Level
    # Processing: The top level, drawn once and cached.
    # Changed by: Claude
    # Date: 2026-12-21
    def top(self) -> Level:
        if "" not in self.levels:
            self.levels[""] = draw_level(self.llm, self.files, self.edges, summarize=self.summarize)
        return self.levels[""]

    # Input: where (str, group ids joined by "/", e.g. "api/routes")
    # Output: Level
    # Processing: Open a group: draw its inside (with its siblings as stubs) the first time, then reuse it.
    # Changed by: Claude
    # Date: 2026-12-21
    def zoom(self, where: str) -> Level:
        if where in self.levels:
            return self.levels[where]
        *up, gid = where.split("/")
        level = self.zoom("/".join(up)) if up else self.top()
        group = next((g for g in level.groups if g.id == gid), None)
        if group is None:
            raise KeyError(f"no group {gid!r} in {'/'.join(up) or 'top level'}")
        if not group.more:
            raise ValueError(f"group {gid!r} has nothing more inside; show its files")
        siblings = {g.id: g.files for g in level.groups if g.id != gid}
        self.levels[where] = draw_level(self.llm, self.files, self.edges, parent=group, siblings=siblings,
                                         summarize=self.summarize)
        return self.levels[where]
