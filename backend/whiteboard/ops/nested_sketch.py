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
most 3 words). Problems come back as short lines the driver sends with a retry; after two failed retries the
best answer is repaired (ids fixed, missed files homed by folder, small groups merged, names trimmed) when the model
still grouped most files, else the level falls back to grouping by folder, so a valid drawing always appears.
An answer the model gave as JSON ({"groups": [{"id", "name", "prefixes"}]}, even cut short) is read too, and a
first answer that repair can fix while keeping nearly all of the model's own grouping is used without a retry.

Levels nest groups -> files -> functions: a group of at most FILE_LEVEL files opens to one box per file (no model
call, named by the real file name), a one-file group is that file's box, and a file opens to its functions and
classes (with call arrows) when a function lister is given. Every group of two or more files can be opened.
"""

from __future__ import annotations

import json
import re
import shlex
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

MAX_GROUPS = 12
MAX_ARROWS = 15  # a level draws at most this many arrows; the rest are counted on the boxes (hover)
MAX_NAME_WORDS = 3
MAX_NAME_CHARS = 40
MIN_REPAIR_COVER = 0.5  # a repaired answer must have grouped at least this share of the files itself
DANGLING = {"and", "or", "of", "for", "the", "to", "with", "in", "a", "an", "&", "+", "-", "/"}  # never end a cut name
BULLET = re.compile(r"^(?:[-*\u2022]\s+|\d+[.)]\s+)")
MAX_RETRIES = 2
ACCEPT_REPAIR_COVER = 0.9  # a first answer repair can fix with this share grouped by the model is used without a retry
FILE_LEVEL = MAX_GROUPS  # a group with at most this many files opens to one box per file
CODE_NAME = re.compile(r"[\w\-]+\.(?:py|pyi|js|jsx|mjs|cjs|ts|tsx|go|rs|java|rb|php|cs|kt|swift|c|cc|cpp|h|hpp)\b", re.I)
LEAF_FILES = 6  # a fallback group with more files than this is zoomable
MAX_FILE_LINES = 60  # above this many files a prompt lists folders with counts instead of files
MAX_FOLDER_LINES = 60
MAX_EDGE_LINES = 30
MAX_SUMMARY_CHARS = 70
ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789_-")

GRAMMAR = ('Answer with one line per group and nothing else:\n'
           'group ID "Name" @path/prefix [@more/prefixes ...] [+]\n'
           f'- ID: lowercase letters, digits, - or _; unique.  Name: at most {MAX_NAME_WORDS} words, in quotes.\n'
           '- A file belongs to the group with the longest @prefix it starts with; every file listed must '
           'belong to exactly one group.\n'
           f'- At most {MAX_GROUPS} groups. End a line with + if the group is big enough to open later.\n'
           '- Group by what the code is for (API, storage, UI, tests, config), not only by folder.')
STUB_RULE = '- You may add ^ID lines naming sibling groups (listed above) that these files talk to.'

LLM = Callable[[str], str]
Summarize = Callable[[str], str]
"""Path -> one-line summary, asked only for the files a prompt shows (see fill_summaries)."""
Functions = Callable[[str], list[dict[str, Any]]]
"""Path -> the file's functions and classes in source order: {"name", "lines", "calls": [names it uses]}."""


@dataclass
class Group:
    id: str
    name: str
    prefixes: list[str]
    more: bool = False
    files: list[str] = field(default_factory=list)
    stubs: dict[str, int] = field(default_factory=dict)  # sibling id -> import count, both directions
    kind: str = "group"  # "group" of files, one "file", or a "function" (or class) inside a file


@dataclass
class Level:
    groups: list[Group]
    edges: dict[tuple[str, str], int]  # (group id, group id) -> imports between them
    source: str  # "llm" or "fallback"
    tries: int
    errors: list[str]
    parent: str | None = None
    kind: str = "groups"  # "groups" (of files), "files" (one box per file) or "functions" (inside one file)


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
    text = json_lines(text) or text
    for number, raw in enumerate(text.splitlines(), 1):
        line = BULLET.sub("", raw.strip().strip("`").strip())
        if not line or line.startswith("#"):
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
        groups.append(Group(parts[1], " ".join(parts[2].split()), [clean_prefix(p[1:]) for p in rest], more))
    return groups, stubs, errors


# Input: text (str) a model answer
# Output: str | None
# Processing: An answer given as JSON (whole, fenced or cut short) turned into group lines: every complete {"id", "name", "prefixes"|"files"|"paths"} object, and "stubs"; None when it is not JSON.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def json_lines(text: str) -> str | None:
    body = str(text or "").strip()
    start = min((i for i in (body.find("{"), body.find("[")) if i >= 0), default=-1)
    if start < 0 or re.search(r"^\s*group\s", body, re.M):
        return None
    try:
        doc = json.loads(body[start:body.rfind("}" if body[start] == "{" else "]") + 1])
    except ValueError:
        doc = None
    items: list[Any] = []
    stubs: list[Any] = []
    if isinstance(doc, dict):
        items = doc.get("groups") if isinstance(doc.get("groups"), list) else []
        stubs = doc.get("stubs") if isinstance(doc.get("stubs"), list) else []
    elif isinstance(doc, list):
        items = doc
    else:  # cut short or broken: keep every flat object that still parses
        for chunk in re.findall(r"\{[^{}]*\}", body[start:]):
            try:
                items.append(json.loads(chunk))
            except ValueError:
                continue
    lines: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        found = next((item[k] for k in ("prefixes", "files", "paths", "prefix", "path") if item.get(k)), [])
        prefixes = [str(p).strip() for p in ([found] if isinstance(found, str) else found) if str(p).strip()]
        name = " ".join(str(item.get("name") or item.get("title") or item.get("id") or "").replace('"', "").split())
        gid = slugify(str(item.get("id") or name or "group"))
        if prefixes and " " not in "".join(prefixes):
            more = " +" if item.get("more") or item.get("open") else ""
            lines.append(f'group {gid} "{name or gid}" ' + " ".join("@" + p.lstrip("@") for p in prefixes) + more)
    lines += [f"^{slugify(str(s))}" for s in stubs if str(s).strip()]
    return "\n".join(lines) if lines else None


# Input: prefix (str)
# Output: str
# Processing: A path prefix as files are listed: no leading "./" or "/", no trailing glob stars.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def clean_prefix(prefix: str) -> str:
    text = prefix.strip().strip(",;").rstrip("*")
    while text.startswith(("./", "/")):
        text = text[2:] if text.startswith("./") else text[1:]
    return text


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
        if not g.name or len(g.name.split()) > MAX_NAME_WORDS or len(g.name) > MAX_NAME_CHARS:
            errors.append(f"group {g.id}: name {g.name!r} must be 1 to {MAX_NAME_WORDS} words, "
                          f"at most {MAX_NAME_CHARS} characters")
    owner, missing, ties = assign(groups, paths)
    if missing:
        errors.append(f"{len(missing)} files in no group, e.g. {', '.join(missing[:5])}")
    if ties:
        errors.append(f"{len(ties)} files match two groups equally, e.g. {'; '.join(ties[:3])}")
    for g in groups:
        g.files = [p for p in paths if owner.get(p) == g.id]
        if not g.files:
            errors.append(f"group {g.id}: no file starts with {' or '.join('@' + p for p in g.prefixes)[:120]}")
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


# Input: edges (dict[(a, b)] -> count, one entry per directed box pair, parallel links already merged), limit (int)
# Output: (shown, hidden): two dicts of the same shape that split edges; shown has at most limit entries
# Processing: Within the limit nothing is hidden; over it, drop arrows implied by a two-step path of drawn arrows at least as strong (weakest first, so reachability stays), then keep each linked box's strongest arrow and fill by count.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def tidy_edges(edges: dict[tuple[str, str], int], limit: int = MAX_ARROWS
               ) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str], int]]:
    shown = {k: v for k, v in edges.items() if k[0] != k[1]}
    if len(shown) <= limit:
        return dict(sorted(shown.items())), {}
    rank = lambda kv: (-kv[1], kv[0])  # noqa: E731  strongest first, ties by ids (stable output)
    for (a, c), n in sorted(shown.items(), key=rank, reverse=True):  # weakest first
        if len(shown) <= limit:
            break
        outs = {b for (x, b) in shown if x == a and b != c}
        if any(min(shown[(a, b)], shown.get((b, c), 0)) >= n for b in outs if (b, c) in shown):
            del shown[(a, c)]  # a -> b -> c is drawn and carries at least as much
    if len(shown) > limit:
        ordered, keep, covered = sorted(shown.items(), key=rank), {}, set()
        for (a, b), n in ordered:  # every box that still has a link keeps its strongest arrow
            if (a not in covered or b not in covered) and len(keep) < limit:
                keep[(a, b)] = n
                covered |= {a, b}
        for k, n in ordered:
            if len(keep) >= limit:
                break
            keep.setdefault(k, n)
        shown = keep
    hidden = {k: v for k, v in edges.items() if k not in shown and k[0] != k[1]}
    return dict(sorted(shown.items())), dict(sorted(hidden.items()))


# Input: hidden (dict[(a, b)] -> count), box (str)
# Output: dict[str, int]: {"out", "out_count", "in", "in_count"}, or {} when none of this box's links is hidden
# Processing: How many of a box's links were not drawn as arrows (and how many imports or calls they carry), for the hover note.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def hidden_of(hidden: dict[tuple[str, str], int], box: str) -> dict[str, int]:
    out = [n for (a, _), n in hidden.items() if a == box]
    into = [n for (_, b), n in hidden.items() if b == box]
    if not out and not into:
        return {}
    return {"out": len(out), "out_count": sum(out), "in": len(into), "in_count": sum(into)}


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
        name = prefix.rstrip("/").split("/")[-1]
        groups.append(Group(slugify(name), tidy_name(name.replace("_", " "), "folder"), [prefix],
                            len(members) > LEAF_FILES, sorted(members)))
    other = [kv for kv in folders if kv not in keep]
    if loose and not folders:  # a flat folder: alphabetical ranges of whole paths
        size = -(-len(loose) // MAX_GROUPS)
        for i in range(0, len(loose), max(size, 1)):
            chunk = loose[i:i + size]
            groups.append(Group(f"files-{i // size + 1}", range_name(chunk), chunk, len(chunk) > LEAF_FILES, chunk))
    elif loose or other:
        members = sorted(loose + [p for _, v in other for p in v])
        seg = root.rstrip("/").split("/")[-1].replace("_", " ")
        name = f"Other {seg} files" if seg and len(seg.split()) == 1 else "Other files"
        groups.append(Group("other", tidy_name(name, "Other files"), [k for k, _ in other] + loose,
                            len(members) > LEAF_FILES, members))
    unique_ids(groups)
    unique_names(groups)
    return groups


# Input: chunk (list[str]) paths sorted by name
# Output: str
# Processing: A short name for an alphabetical run of files: "auth–views" from the first words of its first and last file names, "auth 10–19" from the first word they differ in, the bare file name for a single file.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def range_name(chunk: list[str]) -> str:
    stems = [p.split("/")[-1] for p in (chunk[0], chunk[-1])]
    if len(chunk) == 1:
        return tidy_name(stems[0], "file")
    first, last = ([w for w in re.split(r"[_\-.\s]+", stem.rsplit(".", 1)[0].lower()) if w] or ["file"]
                   for stem in stems)
    if first[0] != last[0]:
        return tidy_name(f"{first[0][:16]}\u2013{last[0][:16]}", "files")
    at = next((i for i, (a, b) in enumerate(zip(first, last)) if a != b), None)
    if at is None:
        return tidy_name(f"{first[0]} files", "files")
    return tidy_name(f"{first[0]} {first[at][:12]}\u2013{last[at][:12]}", "files")


# Input: name (str), default (str)
# Output: str
# Processing: A group name of 1 to MAX_NAME_WORDS words and at most MAX_NAME_CHARS characters, cut at word boundaries, never ending on 'and', 'of' and the like (a single long word cut at its last _ - . break, else with an ellipsis); default when nothing is left.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def tidy_name(name: str, default: str = "group") -> str:
    words = str(name or "").replace('"', "").replace(";", " ").replace("->", " ").split()[:MAX_NAME_WORDS]
    while len(words) > 1 and (len(" ".join(words)) > MAX_NAME_CHARS or words[-1].lower() in DANGLING):
        words.pop()
    text = " ".join(words)
    if len(text) > MAX_NAME_CHARS:
        cut = max(text.rfind(c, 0, MAX_NAME_CHARS) for c in "_-.")
        text = text[:cut] if cut >= MAX_NAME_CHARS // 2 else text[:MAX_NAME_CHARS - 1] + "\u2026"
    return text or tidy_name(default) if default else text


# Input: groups (list[Group])
# Output: None
# Processing: Make ids valid and unique in place (slugified; a repeat gets -2, -3, ...).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def unique_ids(groups: list[Group]) -> None:
    seen: set[str] = set()
    for g in groups:
        base = slugify(g.id)
        gid, n = base, 2
        while gid in seen:
            gid, n = f"{base[:26]}-{n}", n + 1
        seen.add(gid)
        g.id = gid


# Input: groups (list[Group])
# Output: None
# Processing: Make names unique in place (case-blind): a repeat gets a number, its last word dropped if it would pass the word limit and the rest cut so the number always fits (a long one-word name never loops).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def unique_names(groups: list[Group]) -> None:
    seen: set[str] = set()
    for g in groups:
        g.name = tidy_name(g.name, g.id.replace("-", " ").replace("_", " "))
        name, n = g.name, 2
        while name.lower() in seen:
            words = " ".join(g.name.split()[:MAX_NAME_WORDS - 1])[:MAX_NAME_CHARS - len(str(n)) - 1].rstrip()
            name, n = f"{words} {n}".strip(), n + 1
        seen.add(name.lower())
        g.name = name


# Input: prefixes (list[str]), paths (list[str])
# Output: list[str]
# Processing: Prefixes that match files: as given, else ignoring case, else found after a dropped leading folder ("routes/" for "app/routes/x.py"); a prefix that still matches nothing is dropped.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def resolve_prefixes(prefixes: list[str], paths: list[str]) -> list[str]:
    out: list[str] = []
    for prefix in prefixes:
        if any(p.startswith(prefix) for p in paths):
            out.append(prefix)
            continue
        low = prefix.lower()
        found = sorted({p[:len(low)] for p in paths if p.lower().startswith(low)})
        if not found and low:
            found = sorted({p[:i + 1 + len(low)] for p in paths for i in [("/" + p.lower()).find("/" + low)]
                            if i > 0})
        out += [f for f in found if f not in out]
    return out


# Input: groups (list[Group]) with files, path (str)
# Output: Group | None
# Processing: The group owning most files in the path's nearest folder that has any owned file, or None.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def nearest_group(groups: list[Group], path: str) -> Group | None:
    parts = path.split("/")[:-1]
    for depth in range(len(parts), 0, -1):
        here = "/".join(parts[:depth]) + "/"
        best = max(groups, key=lambda g: sum(1 for f in g.files if f.startswith(here)), default=None)
        if best is not None and any(f.startswith(here) for f in best.files):
            return best
    return None


# Input: text (str) an answer that failed validation, paths (list[str])
# Output: tuple[list[Group], float]
# Processing: Repair an answer: readable lines only, prefixes resolved, ids fixed, ties to the first group, empty groups dropped, missed files homed with their nearest folder's group (else "Other files"), the smallest groups merged so at most MAX_GROUPS remain, names trimmed and unique; also the share of files the model grouped itself.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def repair(text: str, paths: list[str]) -> tuple[list[Group], float]:
    parsed, _, _ = parse(text or "")
    groups = [Group(g.id, g.name, resolve_prefixes(g.prefixes, paths), g.more) for g in parsed]
    groups = [g for g in groups if g.prefixes]
    unique_ids(groups)
    order = {g.id: i for i, g in enumerate(groups)}
    owner: dict[str, str] = {}
    for path in paths:
        best = [(-len(p), order[g.id], g.id) for g in groups for p in g.prefixes if path.startswith(p)]
        if best:
            owner[path] = min(best)[2]
    for g in groups:
        g.files = [p for p in paths if owner.get(p) == g.id]
    groups = [g for g in groups if g.files]
    cover = len(owner) / len(paths) if paths else 0.0
    if not groups:
        return [], cover
    rest: list[str] = []
    for path in paths:
        if path not in owner:
            home = nearest_group(groups, path)
            (home.files.append(path) if home is not None else rest.append(path))
    groups.sort(key=lambda g: -len(g.files))
    if len(groups) + bool(rest) > MAX_GROUPS:
        keep = MAX_GROUPS - 1
        rest += [p for g in groups[keep:] for p in g.files]
        groups = groups[:keep]
    if rest:
        groups.append(Group("other", "Other files", sorted(rest), False, sorted(rest)))
    for g in groups:
        g.files = sorted(set(g.files))
        g.more = len(g.files) > 1 and (g.more or len(g.files) > LEAF_FILES)
    unique_ids(groups)
    unique_names(groups)
    return groups, cover


# Input: groups (list[Group]), paths (list[str])
# Output: list[str]
# Processing: What makes a level invalid: a file in no group or two, unknown files, empty or too many groups, bad or repeated ids, names past the word or character limit, + on a one-file group that is not a file's box, one group holding several files.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def level_problems(groups: list[Group], paths: list[str]) -> list[str]:
    problems: list[str] = []
    counts = Counter(p for g in groups for p in g.files)
    wanted = set(paths)
    if set(counts) != wanted or any(n > 1 for n in counts.values()):
        problems.append("files not in exactly one group")
    if not groups or len(groups) > MAX_GROUPS or (len(groups) == 1 and len(paths) > 1):
        problems.append(f"{len(groups)} groups")
    if len({g.id for g in groups}) != len(groups) or any(not g.id or set(g.id) - ID_CHARS for g in groups):
        problems.append("bad or repeated ids")
    for g in groups:
        if not g.files:
            problems.append(f"group {g.id} is empty")
        if not g.name or len(g.name.split()) > MAX_NAME_WORDS or len(g.name) > MAX_NAME_CHARS:
            problems.append(f"group {g.id}: name {g.name!r}")
        if g.more and len(g.files) < 2 and g.kind != "file":  # a file opens to its functions
            problems.append(f"group {g.id}: + with one file")
    return problems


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
# Processing: Ask the LLM for one level (summarising only this level's shown files), retry with the errors unless repair keeps nearly all of the answer, else repair, else folders; names checked against the real files; counts edges and stubs.
# Changed by: Claude Opus 5.5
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
    replies: list[str] = []
    tries, early = 0, False
    for tries in range(1, MAX_RETRIES + 2) if llm is not None else ():
        ask = prompt if tries == 1 else (prompt + "\n\nYour last answer had these problems; answer again:\n- "
                                         + "\n- ".join(errors[:10]))
        try:
            reply = llm(ask)
        except Exception as exc:  # a failing model is treated like a bad answer
            reply, errors = "", [f"model call failed: {type(exc).__name__}"]
            continue
        reply = reply if isinstance(reply, str) else ""
        replies.append(reply)
        groups, errors = validate(reply, paths, siblings)
        if not errors:
            break
        fixed, cover = repair(reply, paths)
        if cover >= ACCEPT_REPAIR_COVER and not level_problems(fixed, paths):
            groups, errors, early = fixed, errors + ["repaired without a retry"], True
            break
    source = "repaired" if early else "llm" if groups and not errors else "fallback"
    if source == "llm":
        unique_names(groups)
    elif source == "fallback":
        for reply in reversed(replies):  # the latest answer first: it saw the most feedback
            fixed, cover = repair(reply, paths)
            if cover >= MIN_REPAIR_COVER and not level_problems(fixed, paths):
                groups, source = fixed, "repaired"
                break
    if source == "fallback" or level_problems(groups, paths):
        groups, source = by_folder(paths), "fallback"
    for g in groups:
        g.more = len(g.files) > 1  # two or more files always open: to smaller groups, or to the files themselves
    honest_names(groups)
    owner = {p: g.id for g in groups for p in g.files}
    if siblings:
        for g in groups:
            g.stubs = {k: v for k, v in stub_counts(set(g.files), siblings, edge_list).items() if v}
    return Level(groups, count_edges(owner, edge_list), source, tries, errors, parent.id if parent else None)


# Input: groups (list[Group]) with files
# Output: None
# Processing: Names that match real files, in place: a file name the model put in a group's name that is not one of that group's files is taken out (the folder or id named instead if nothing is left); names stay unique.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def honest_names(groups: list[Group]) -> None:
    for g in groups:
        own = {p.split("/")[-1].lower() for p in g.files}
        if all(t.lower() in own for t in CODE_NAME.findall(g.name)):
            continue
        kept = " ".join(CODE_NAME.sub(lambda m: m.group(0) if m.group(0).lower() in own else " ", g.name).split())
        home = folder(g.files[0], 8).split("/")[-1] if g.files and len({folder(p, 8) for p in g.files}) == 1 else ""
        g.name = tidy_name(kept if re.search(r"\w", kept) and kept.lower() not in DANGLING else "",
                           (home if home != "." else "") or g.id.replace("-", " ").replace("_", " "))
    unique_names(groups)


# Input: path (str), paths (list[str]) the files shown beside it
# Output: str
# Processing: A file's box name: its file name, with as many parent folders as it takes to tell it from a same-named file beside it, cut to MAX_NAME_CHARS from the left.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def file_label(path: str, paths: list[str]) -> str:
    parts = path.split("/")
    for depth in range(1, len(parts) + 1):
        tail = "/".join(parts[-depth:])
        if sum(1 for p in paths if p == tail or p.endswith("/" + tail)) <= 1:
            break
    tail = "/".join(parts[-depth:]).replace('"', "")
    tail = tail if len(tail.split()) <= MAX_NAME_WORDS else "_".join(tail.split())
    return tail if len(tail) <= MAX_NAME_CHARS else "\u2026" + tail[-(MAX_NAME_CHARS - 1):]


# Input: groups (list[Group]) one level's groups, functions (Functions | None)
# Output: None
# Processing: In place: a one-file group becomes that file's box (named by its real file name, opening to its functions when it has two or more); every group of two or more files opens.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def mark_files(groups: list[Group], functions: Functions | None) -> None:
    shown = [p for g in groups for p in g.files]
    for g in groups:
        if g.kind == "function":
            continue
        if len(g.files) == 1:
            g.kind, g.name = "file", file_label(g.files[0], shown)
            g.more = functions is not None and len(units_of(functions, g.files[0])) >= 2
        else:
            g.kind, g.more = "group", len(g.files) > 1
    unique_names(groups)


# Input: functions (Functions), path (str)
# Output: list[dict[str, Any]]
# Processing: A file's functions and classes as the lister gives them, [] when it fails or answers nonsense.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def units_of(functions: Functions, path: str) -> list[dict[str, Any]]:
    try:
        found = functions(path) or []
    except Exception:  # noqa: BLE001  (a file that cannot be read simply has no functions to open)
        return []
    return [u for u in found if isinstance(u, dict) and str(u.get("name") or "").strip()]


# Input: parent (Group) with two or more files, edges (iterable of (src, dst)), siblings (dict | None), functions (Functions | None)
# Output: Level
# Processing: A group opened to its files: one box per file, named by the real file name, with import counts and stubs; no model call.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def file_level(parent: Group, edges: Iterable[tuple[str, str]], siblings: dict[str, list[str]] | None,
               functions: Functions | None) -> Level:
    paths, edge_list = sorted(parent.files), list(edges)
    groups = [Group(file_label(p, paths), file_label(p, paths), [p], False, [p], kind="file") for p in paths]
    unique_ids(groups)
    mark_files(groups, functions)
    if siblings:
        for g in groups:
            g.stubs = {k: v for k, v in stub_counts(set(g.files), siblings, edge_list).items() if v}
    owner = {p: g.id for g in groups for p in g.files}
    return Level(groups, count_edges(owner, edge_list), "files", 0, [], parent.id, kind="files")


# Input: parent (Group) one file's box, functions (Functions)
# Output: Level
# Processing: A file opened to its functions and classes: one box each (the biggest MAX_GROUPS - 1 and one "Other functions" box when there are more), with an arrow where one uses another; no model call.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def function_level(parent: Group, functions: Functions) -> Level:
    path = parent.files[0]
    units = units_of(functions, path)
    keep = units
    if len(units) > MAX_GROUPS:
        biggest = sorted(range(len(units)), key=lambda i: (-int(units[i].get("lines") or 0), i))[:MAX_GROUPS - 1]
        keep = [units[i] for i in sorted(biggest)]
    groups = [Group(str(u["name"]), tidy_name(str(u["name"]), "function"), [path], False, [path], kind="function")
              for u in keep]
    unique_ids(groups)
    rest = [u for u in units if not any(u is k for k in keep)]
    if rest:
        groups.append(Group("other", tidy_name(f"{len(rest)} more functions"), [path], False, [path], kind="function"))
        unique_ids(groups)
    unique_names(groups)
    by_name = {str(u["name"]): g.id for u, g in zip(keep, groups)}
    by_name.update({str(u["name"]): groups[-1].id for u in rest})
    edges: Counter = Counter()
    for u in units:
        src = by_name[str(u["name"])]
        for called in dict.fromkeys(str(c) for c in (u.get("calls") or [])):
            dst = by_name.get(called)
            if dst and dst != src:
                edges[(src, dst)] += 1
    return Level(groups, dict(edges), "functions", 0, [], parent.id, kind="functions")


class Diagram:
    """A nested diagram drawn lazily: the top level on first use, a group's inside only when it is opened."""

    # Input: llm (callable, or None to group by folder with no model), files (paths or dicts), edges (iterable of (src, dst)), summarize (Summarize | None), functions (Functions | None)
    # Output: None
    # Processing: Keep the static analysis results; no LLM call, no summary and no function list until a level is asked for.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, llm: LLM | None, files: Iterable[Any], edges: Iterable[tuple[str, str]],
                 summarize: Summarize | None = None, functions: Functions | None = None) -> None:
        self.llm, self.files, self.edges, self.summarize = llm, list(files), list(edges), summarize
        self.functions = functions
        self.levels: dict[str, Level] = {}

    # Input: none
    # Output: Level
    # Processing: The top level, drawn once and cached, its one-file groups shown as their files.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def top(self) -> Level:
        if "" not in self.levels:
            level = draw_level(self.llm, self.files, self.edges, summarize=self.summarize)
            mark_files(level.groups, self.functions)
            self.levels[""] = level
        return self.levels[""]

    # Input: where (str, group ids joined by "/", e.g. "api/routes")
    # Output: Level
    # Processing: Open a group the first time, then reuse it: a file to its functions, a group of at most FILE_LEVEL files to its files, a bigger one to model-drawn groups (siblings as stubs).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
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
        siblings = {g.id: g.files for g in level.groups if g.id != gid and g.kind != "function"}
        if group.kind == "file" and self.functions is not None:
            inner = function_level(group, self.functions)
        elif len(group.files) <= FILE_LEVEL:
            inner = file_level(group, self.edges, siblings, self.functions)
        else:
            inner = draw_level(self.llm, self.files, self.edges, parent=group, siblings=siblings,
                               summarize=self.summarize)
            mark_files(inner.groups, self.functions)
        self.levels[where] = inner
        return inner
