"""Nested sketch, property style: 200 seeded random projects, each answered by a fake model with realistic flaws.

Flaws: bad ids, files in two groups or none, more than 12 groups, empty groups, prefixes that do not match (./, case,
a dropped root folder), overlong or cut names, prose and bullets, ^stubs to itself, + everywhere, truncated output,
models that raise or answer None. Whatever comes back, every level drawn (top and every zoom, 3 levels deep) must be
valid: every file in exactly one group, 1 to 12 groups, unique valid ids, names of 1 to 3 words and 40 characters,
and an opened group's inside holds exactly its files in 2 or more groups (so zooming always makes progress).
"""

from __future__ import annotations

import random
from collections import Counter

import pytest

from backend.whiteboard.ops import nested_draw
from backend.whiteboard.ops.nested_sketch import (MAX_GROUPS, MAX_NAME_CHARS, MAX_NAME_WORDS, Diagram, Level,
                                                  draw_level, level_problems)

WORDS = ["api", "core", "db", "models", "routes", "utils", "auth", "web", "ui", "tests", "config", "jobs",
         "very_long_folder_name_that_keeps_going_on_and_on", "My Docs", "Src", "plugins", "a", "x1"]
NAMES = ["HTTP API", "Storage", "Tests", "Web client and server side rendering helpers", "Utils", "",
         "Authenticat", "Data", "Background jobs", "Config", "A really long single wordwithoutanybreaksatall",
         "Core; logic -> more", "UI"]


# Input: rng (random.Random)
# Output: list[str]
# Processing: A random project's code paths: folders 0 to 4 deep, sometimes flat, sometimes one long folder.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def random_paths(rng: random.Random) -> list[str]:
    shape = rng.choice(["tree", "tree", "flat", "deep", "wide"])
    count = rng.choice([1, 2, 3, 7, 20, 60, 150, 400])
    paths: set[str] = set()
    while len(paths) < count:
        if shape == "flat":
            depth = 0
        elif shape == "deep":
            depth = rng.randint(3, 5)
        else:
            depth = rng.randint(0, 3)
        top = [f"pkg{rng.randint(0, 30)}"] if shape == "wide" else []
        folders = top + [rng.choice(WORDS) for _ in range(depth)]
        name = f"{rng.choice(WORDS)}_{rng.randint(0, 999)}{rng.choice(['.py', '.js', '.ts'])}"
        paths.add("/".join(folders + [name]))
    return sorted(paths)


# Input: rng (random.Random), paths (list[str])
# Output: str
# Processing: One flawed answer: a plausible grouping by folder, then a random mix of realistic mistakes.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def flawed_answer(rng: random.Random, paths: list[str]) -> str:
    folders = sorted({"/".join(p.split("/")[:rng.randint(1, 2)]) for p in paths})
    picks = rng.sample(folders, min(len(folders), rng.randint(1, 16)))
    lines = []
    for i, prefix in enumerate(picks):
        gid = rng.choice([f"g{i}", f"G {i}", "Api!", "api", "", "x" * 40, f"grp_{i}"])
        name = rng.choice(NAMES)
        pre = rng.choice([prefix, "./" + prefix, "/" + prefix, prefix.upper(), prefix.split("/")[-1], prefix + "*",
                          "nothing/here", prefix])
        extra = f" @{rng.choice(paths)}" if rng.random() < 0.3 else ""
        plus = " +" if rng.random() < 0.5 else ""
        lines.append(f'group {gid or "g"} "{name}" @{pre}{extra}{plus}')
    flaws = rng.sample(["twice", "empty", "many", "prose", "bullets", "stub", "dup", "cut", "fence", "catchall"],
                       rng.randint(0, 4))
    if "twice" in flaws and lines:
        lines.append(lines[0].replace("group ", "group again", 1))
    if "empty" in flaws:
        lines.append('group ghost "Ghost" @does/not/exist +')
    if "many" in flaws:
        lines += [f'group m{i} "Many {i}" @{rng.choice(paths)}' for i in range(rng.randint(13, 25))]
    if "prose" in flaws:
        lines.insert(0, "Sure! Here is how I would group this project:")
    if "bullets" in flaws:
        lines = [f"{i + 1}. {line}" if i % 2 else f"- {line}" for i, line in enumerate(lines)]
    if "stub" in flaws:
        lines += ["^g0", "^", "^self"]
    if "dup" in flaws and lines:
        lines.append(lines[-1])
    if "fence" in flaws:
        lines = ["```text"] + lines + ["```"]
    if "catchall" in flaws:
        lines.append('group all "Everything" @')
    text = "\n".join(lines)
    if "cut" in flaws and text:
        text = text[:rng.randint(0, len(text))]
    return text


# Input: rng (random.Random)
# Output: list[dict]
# Processing: A random file's functions: 0 to 30 of them, some names repeated or very long, calls to each other and to names that are not there.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def random_functions(rng: random.Random) -> list[dict]:
    names = [rng.choice(["run", "save", "load", "Handler", "x" * 60, "do_the_thing_and_more", f"f{i}"]) for i in
             range(rng.choice([0, 1, 2, 5, 12, 13, 30]))]
    return [{"name": n, "lines": rng.randint(1, 80), "calls": rng.sample(names + ["ghost"], min(3, len(names)))}
            for n in names]


class FlawedLLM:
    """A fake model: seeded flawed answers, sometimes a raise or None, now and then a valid answer by chance."""

    # Input: seed (int)
    # Output: None
    # Processing: Keep a seeded random source and count the calls.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, seed: int) -> None:
        self.rng, self.calls = random.Random(seed), 0

    # Input: prompt (str)
    # Output: str | None
    # Processing: A flawed answer about the files listed in the prompt (or the whole project when folders are listed).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __call__(self, prompt: str) -> str | None:
        self.calls += 1
        roll = self.rng.random()
        if roll < 0.04:
            raise TimeoutError("model timed out")
        if roll < 0.07:
            return None
        listed = [line.split(":")[0].rstrip("/").split(" (")[0] for line in prompt.splitlines()
                  if line and "/" in line.split(" ")[0] and "->" not in line]
        return flawed_answer(self.rng, listed or ["a/b.py"])


# Input: level (Level), paths (list[str])
# Output: None
# Processing: Assert one level is a valid drawing of exactly these files.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def check(level: Level, paths: list[str]) -> None:
    assert level_problems(level.groups, paths) == [], (level.source, [(g.id, g.name, len(g.files)) for g in level.groups])
    assert 1 <= len(level.groups) <= MAX_GROUPS
    assert Counter(p for g in level.groups for p in g.files) == Counter(paths)
    for g in level.groups:
        assert 1 <= len(g.name.split()) <= MAX_NAME_WORDS and len(g.name) <= MAX_NAME_CHARS
        assert '"' not in g.name and ";" not in g.name
        assert len(nested_draw.clean_name(g.name)) <= MAX_NAME_CHARS
    assert len({g.name.lower() for g in level.groups}) == len(level.groups)
    assert level.source in ("llm", "repaired", "fallback", "files", "functions")


SEEDS = range(200)


# Input: seed (int)
# Output: None
# Processing: One random project and flawed model: the top level and every openable group 4 levels down (groups, files, functions) stay valid.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
@pytest.mark.parametrize("seed", SEEDS)
def test_flawed_sketches_always_give_valid_levels(seed: int) -> None:
    rng = random.Random(seed)
    paths = random_paths(rng)
    edges = [(rng.choice(paths), rng.choice(paths)) for _ in range(len(paths))]
    llm = FlawedLLM(seed)
    diagram = Diagram(llm, paths, edges, functions=lambda path: random_functions(random.Random(path)))
    top = diagram.top()
    check(top, paths)
    frontier = [("", g) for g in top.groups]
    opened = 0
    while frontier and opened < 16:
        up, group = frontier.pop(0)
        if not group.more:
            continue
        where = f"{up}/{group.id}" if up else group.id
        inside = diagram.zoom(where)
        opened += 1
        if inside.kind == "functions":
            assert group.kind == "file" and 2 <= len(inside.groups) <= MAX_GROUPS
            assert len({g.id for g in inside.groups}) == len(inside.groups) and not any(g.more for g in inside.groups)
            assert all(1 <= len(g.name.split()) <= MAX_NAME_WORDS and len(g.name) <= MAX_NAME_CHARS for g in inside.groups)
            assert set(inside.edges) <= {(a.id, b.id) for a in inside.groups for b in inside.groups}
            continue
        check(inside, group.files)
        assert len(inside.groups) >= 2 and all(len(g.files) < len(group.files) for g in inside.groups)
        assert all(g.name == g.files[0].split("/")[-1] or "/" in g.name or g.name.startswith("\u2026")
                   for g in inside.groups if g.kind == "file")  # file boxes carry their real file name
        if where.count("/") < 3:
            frontier += [(where, g) for g in inside.groups]
    assert llm.calls <= 3 * (1 + opened)


# Input: none
# Output: None
# Processing: Across the 200 seeds the repair actually rescues model answers (not everything falls back to folders).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_repair_is_used_across_seeds() -> None:
    sources: Counter = Counter()
    for seed in SEEDS:
        rng = random.Random(seed)
        paths = random_paths(rng)
        sources[draw_level(FlawedLLM(seed), paths, []).source] += 1
    assert sources["repaired"] >= 20 and sources["fallback"] >= 5, sources
