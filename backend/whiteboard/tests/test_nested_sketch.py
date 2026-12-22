"""Nested sketch: the LLM only groups and names files; tested with fake LLMs only (no model calls)."""

from __future__ import annotations

import pytest

from backend.whiteboard.ops.nested_sketch import (MAX_GROUPS, Diagram, build_prompt, draw_level, file_map, tokens,
                                                  validate)

FILES = [{"path": "app/routes/orders.py", "summary": "Order endpoints"},
         {"path": "app/routes/users.py", "summary": "User endpoints"},
         {"path": "app/routes/auth.py", "summary": "Login and tokens"},
         {"path": "app/db/models.py", "summary": "SQL tables"},
         {"path": "app/db/session.py", "summary": "Database session"},
         {"path": "app/main.py", "summary": "Creates the Flask app"},
         {"path": "tests/test_orders.py", "summary": "Order tests"}]
EDGES = [("app/routes/orders.py", "app/db/models.py"), ("app/routes/users.py", "app/db/models.py"),
         ("app/routes/auth.py", "app/db/session.py"), ("app/main.py", "app/routes/orders.py"),
         ("tests/test_orders.py", "app/routes/orders.py"), ("app/routes/orders.py", "app/routes/auth.py")]
GOOD = '''group api "HTTP API" @app/routes @app/main.py +
group store "Storage" @app/db
group tests "Tests" @tests/'''


class FakeLLM:
    """Replays scripted answers in order (the last one repeats) and records every prompt."""

    # Input: answers (str, ...)
    # Output: None
    # Processing: Keep the scripted answers and an empty prompt log.
    # Changed by: Claude
    # Date: 2026-12-21
    def __init__(self, *answers: str) -> None:
        self.answers, self.prompts = list(answers), []

    # Input: prompt (str)
    # Output: str
    # Processing: Record the prompt and return the next scripted answer.
    # Changed by: Claude
    # Date: 2026-12-21
    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answers[min(len(self.prompts), len(self.answers)) - 1]


# Input: none
# Output: None
# Processing: A good answer is used as is: groups own their files, edges are counted from imports.
# Changed by: Claude
# Date: 2026-12-21
def test_good_answer_is_used() -> None:
    llm = FakeLLM(GOOD)
    level = draw_level(llm, FILES, EDGES)
    assert (level.source, level.tries, level.errors) == ("llm", 1, [])
    groups = {g.id: g for g in level.groups}
    assert groups["api"].files == ["app/main.py", "app/routes/auth.py", "app/routes/orders.py", "app/routes/users.py"]
    assert groups["api"].more and not groups["store"].more and groups["store"].name == "Storage"
    assert level.edges == {("api", "store"): 3, ("tests", "api"): 1}
    assert "app/routes/orders.py: Order endpoints" in llm.prompts[0] and "group ID" in llm.prompts[0]


# Input: none
# Output: None
# Processing: The validator catches each rule and says what to fix; longest prefix wins without a tie.
# Changed by: Claude
# Date: 2026-12-21
def test_validator_rules() -> None:
    paths = list(file_map(FILES))
    _, errors = validate('group a "One" @app\ngroup a "Way too many words here" @tests/\nnonsense line', paths)
    text = "\n".join(errors)
    assert "line 3 not understood" in text and "used twice" in text and "1 to 3 words" in text
    _, errors = validate('group a "A" @app/routes\ngroup b "B" @app/db', paths)
    assert any("2 files in no group" in e and "app/main.py" in e for e in errors)
    _, errors = validate('group a "A" @app\ngroup b "B" @app\ngroup t "T" @tests', paths)
    assert any("match two groups equally" in e for e in errors)
    groups, errors = validate('group a "A" @app\ngroup r "R" @app/routes\ngroup t "T" @tests', paths)
    assert errors == [] and len({g.id: g for g in groups}["r"].files) == 3
    many = "\n".join(f'group g{i} "G" @{p}' for i, p in enumerate(paths * 2))
    assert any(f"use at most {MAX_GROUPS}" in e for e in validate(many, paths)[1])
    assert any("not a sibling" in e for e in validate(GOOD + "\n^nope", paths, {"x": ["y.py"]})[1])


# Input: none
# Output: None
# Processing: A malformed answer is retried with its errors in the prompt, and the fixed answer is used.
# Changed by: Claude
# Date: 2026-12-21
def test_malformed_then_fixed_on_retry() -> None:
    llm = FakeLLM("Here are the groups:\napi = routes", GOOD)
    level = draw_level(llm, FILES, EDGES)
    assert (level.source, level.tries) == ("llm", 2)
    assert "Your last answer had these problems" in llm.prompts[1] and "not understood" in llm.prompts[1]


# Input: none
# Output: None
# Processing: An answer that never validates (or a model that raises) falls back to folders after 3 tries.
# Changed by: Claude
# Date: 2026-12-21
def test_always_bad_falls_back_to_folders() -> None:
    llm = FakeLLM('group only "Everything" @')
    level = draw_level(llm, FILES, EDGES)
    assert (level.source, level.tries, len(llm.prompts)) == ("fallback", 3, 3)
    assert {g.name for g in level.groups} == {"app", "tests"}
    assert sorted(p for g in level.groups for p in g.files) == sorted(file_map(FILES))

    # Input: prompt (str)
    # Output: str
    # Processing: A model that always fails.
    # Changed by: Claude
    # Date: 2026-12-21
    def broken(prompt: str) -> str:
        raise RuntimeError("offline")
    assert draw_level(broken, FILES, EDGES).source == "fallback"


# Input: none
# Output: None
# Processing: Opening a group calls the LLM only then, with that group's files and sibling counts; reopening is cached.
# Changed by: Claude
# Date: 2026-12-21
def test_lazy_zoom_builds_child_only_when_asked() -> None:
    inner = 'group routes "Route handlers" @app/routes\ngroup boot "App setup" @app/main.py\n^store'
    llm = FakeLLM(GOOD, inner)
    diagram = Diagram(llm, FILES, EDGES)
    assert llm.prompts == []
    diagram.top()
    assert len(llm.prompts) == 1
    child = diagram.zoom("api")
    assert len(llm.prompts) == 2 and child.source == "llm" and child.parent == "api"
    prompt = llm.prompts[1]
    assert "app/db/models.py" not in prompt and "tests/test_orders.py" not in prompt
    assert "store: 3" in prompt and "tests: 1" in prompt and "^ID" in prompt
    routes = {g.id: g for g in child.groups}["routes"]
    assert routes.stubs == {"store": 3, "tests": 1}
    assert child.edges == {("boot", "routes"): 1}
    diagram.zoom("api")
    assert len(llm.prompts) == 2
    with pytest.raises(ValueError):
        diagram.zoom("store")


# Input: none
# Output: None
# Processing: For 300 files the top prompt lists folders with counts and stays small; a group's prompt is smaller still.
# Changed by: Claude
# Date: 2026-12-21
def test_prompt_size_bounded_for_300_files() -> None:
    files = [{"path": f"pkg{i % 15}/sub{i % 4}/module_{i}.py", "summary": "Does a thing " * 20} for i in range(300)]
    edges = [(files[i]["path"], files[(i * 7) % 300]["path"]) for i in range(300)]
    prompt = build_prompt(file_map(files), edges)
    assert tokens(prompt) < 2500 and "module_17.py" not in prompt and "pkg3/sub" in prompt
    llm = FakeLLM("\n".join(f'group p{i} "Package {i}" @pkg{i}/ +' for i in range(10))
                  + '\ngroup rest "Other packages" @pkg1 +')
    diagram = Diagram(llm, files, edges)
    assert diagram.top().source == "llm"
    diagram.zoom("p3")
    assert tokens(llm.prompts[1]) < tokens(llm.prompts[0]) < 2500
    fallback = draw_level(FakeLLM("bad"), files, edges)
    assert fallback.source == "fallback" and len(fallback.groups) <= MAX_GROUPS
    assert sum(len(g.files) for g in fallback.groups) == 300


# Input: none
# Output: None
# Processing: Summaries are asked only for the files a level's prompt shows, never with no model, and at most one sample per folder when many.
# Changed by: Claude
# Date: 2026-12-22
def test_summaries_are_lazy_per_level() -> None:
    asked: list[str] = []

    # Input: path (str)
    # Output: str
    # Processing: A fake summariser that records which files it was asked about.
    # Changed by: Claude
    # Date: 2026-12-22
    def summarize(path: str) -> str:
        asked.append(path)
        return f"about {path.rsplit('/', 1)[-1]}"

    paths = [f["path"] for f in FILES]
    Diagram(None, paths, EDGES, summarize=summarize).top()
    assert asked == []  # folders need no summaries
    inner = 'group routes "Route handlers" @app/routes\ngroup boot "App setup" @app/main.py'
    llm = FakeLLM(GOOD, inner)
    diagram = Diagram(llm, paths, EDGES, summarize=summarize)
    diagram.top()
    assert sorted(asked) == sorted(paths) and "about orders.py" in llm.prompts[0]
    asked.clear()
    diagram.zoom("api")
    assert sorted(asked) == ["app/main.py", "app/routes/auth.py", "app/routes/orders.py", "app/routes/users.py"]
    many = [f"pkg{i % 15}/sub{i % 4}/module_{i}.py" for i in range(300)]
    asked.clear()
    Diagram(FakeLLM("bad"), many, [], summarize=summarize).top()
    assert len(asked) <= 60 and len(set(asked)) == len(asked)


# Input: none
# Output: None
# Processing: An answer still flawed after the retries is repaired when it grouped most files: bad ids, a missed file, an empty group, long names.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_flawed_answer_is_repaired_not_dropped() -> None:
    flawed = ('Here you go:\n- group API! "HTTP API and every route handler" @./app/routes +\n'
              '- group store "Storage" @APP/DB\ngroup ghost "Ghost" @nope/\ngroup tests "Tests" @tests/test_ord')
    level = draw_level(FakeLLM(flawed), FILES, EDGES)
    assert (level.source, level.tries) == ("repaired", 3) and level.errors
    groups = {g.id: g for g in level.groups}
    assert set(groups) == {"api", "store", "tests"} and groups["api"].name == "HTTP API"
    assert "app/main.py" in groups["api"].files + groups["store"].files  # the missed file joins its folder's group
    assert sorted(p for g in level.groups for p in g.files) == sorted(file_map(FILES))
