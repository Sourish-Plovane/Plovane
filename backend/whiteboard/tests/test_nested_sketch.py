"""Nested sketch: the LLM only groups and names files; tested with fake LLMs only (no model calls)."""

from __future__ import annotations

import json

import pytest

from backend.whiteboard.ops import nested_sketch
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
    assert groups["api"].more and groups["store"].more and groups["store"].name == "Storage"  # 2+ files always open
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
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_lazy_zoom_builds_child_only_when_asked(monkeypatch) -> None:
    monkeypatch.setattr(nested_sketch, "FILE_LEVEL", 1)  # small groups drawn by the model here, not as files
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
        diagram.zoom("api/boot")  # one file and no function lister: nothing more inside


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
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_summaries_are_lazy_per_level(monkeypatch) -> None:
    monkeypatch.setattr(nested_sketch, "FILE_LEVEL", 1)  # small groups drawn by the model here, not as files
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


# Input: path (str)
# Output: list[dict]
# Processing: A fake function lister: models.py has User and Order (Order uses User), session.py one function, main.py 14.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def fake_functions(path: str) -> list[dict]:
    if path.endswith("models.py"):
        return [{"name": "User", "lines": 5, "calls": []}, {"name": "Order", "lines": 9, "calls": ["User"]}]
    if path.endswith("main.py"):
        return [{"name": f"step_{i}", "lines": i + 1, "calls": [f"step_{i + 1}"]} for i in range(14)]
    return [{"name": "connect", "lines": 3, "calls": []}]


# Input: none
# Output: None
# Processing: Levels nest groups -> files -> functions: a small group opens to its files (real names, no model call), a file to its functions with call arrows, a one-function file not at all.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_groups_open_to_files_then_functions() -> None:
    llm = FakeLLM(GOOD)
    diagram = Diagram(llm, FILES, EDGES, functions=fake_functions)
    top = diagram.top()
    assert all(g.more for g in top.groups if len(g.files) > 1)
    files = diagram.zoom("store")
    assert len(llm.prompts) == 1 and (files.kind, files.source) == ("files", "files")
    assert [(g.name, g.kind, g.more) for g in files.groups] == [("models.py", "file", True), ("session.py", "file", False)]
    inside = diagram.zoom(f"store/{files.groups[0].id}")
    assert (inside.kind, [g.name for g in inside.groups]) == ("functions", ["User", "Order"])
    assert inside.edges == {("order", "user"): 1}
    with pytest.raises(ValueError):
        diagram.zoom(f"store/{files.groups[1].id}")  # one function: nothing more inside
    api = diagram.zoom("api")
    main = next(g for g in api.groups if g.name == "main.py")
    many = diagram.zoom(f"api/{main.id}")
    assert len(many.groups) == MAX_GROUPS and many.groups[-1].name == "3 more functions"
    assert "step_0" not in [g.name for g in many.groups]  # the smallest went into "more"
    assert len(llm.prompts) == 1


# Input: none
# Output: None
# Processing: Same-named files are told apart by their folder; a one-file group in a model level is named by its file.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_file_boxes_use_real_file_names() -> None:
    paths = ["a/__init__.py", "b/__init__.py", "b/x.py", "c/only.py", "c/two.py"]
    llm = FakeLLM('group ab "Packages" @a @b\ngroup one "The single one" @c/only.py\ngroup two "Other" @c/two.py')
    diagram = Diagram(llm, paths, [])
    names = {g.id: g.name for g in diagram.top().groups}
    assert names["one"] == "only.py" and names["two"] == "two.py"
    assert sorted(g.name for g in diagram.zoom("ab").groups) == ["a/__init__.py", "b/__init__.py", "x.py"]


# Input: none
# Output: None
# Processing: An answer given as JSON (whole, fenced, or cut short mid-object) is read like group lines.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_json_answers_are_read() -> None:
    whole = json.dumps({"groups": [{"id": "api", "name": "HTTP API", "prefixes": ["app/routes", "app/main.py"]},
                                   {"id": "store", "name": "Storage", "files": ["app/db"]},
                                   {"id": "tests", "name": "Tests", "prefix": "tests/"}]})
    level = draw_level(FakeLLM("```json\n" + whole + "\n```"), FILES, EDGES)
    assert (level.source, level.tries) == ("llm", 1) and {g.id for g in level.groups} == {"api", "store", "tests"}
    cut = draw_level(FakeLLM(whole[:whole.index('"prefix"') + 3]), FILES, EDGES)
    assert cut.source == "repaired" and {"api", "store"} <= {g.id for g in cut.groups}
    assert sorted(p for g in cut.groups for p in g.files) == sorted(file_map(FILES))


# Input: none
# Output: None
# Processing: A first answer repair fixes while keeping nearly all of it is used with no retry; file names the model made up leave group names.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_near_miss_repaired_at_once_and_fake_file_names_dropped() -> None:
    near = GOOD.replace('"Storage"', '"payment.py handlers"') + '\ngroup ghost "Ghost" @app/services/billing.py'
    llm = FakeLLM(near)
    level = draw_level(llm, FILES, EDGES)
    assert (level.source, level.tries, len(llm.prompts)) == ("repaired", 1, 1)
    names = {g.id: g.name for g in level.groups}
    assert "ghost" not in names and names["store"] == "handlers" and names["api"] == "HTTP API"


# Input: none
# Output: None
# Processing: Two groups with the same long one-word name get unique names within the limits (this looped forever before).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_unique_names_with_long_one_word_names() -> None:
    from backend.whiteboard.ops.nested_sketch import MAX_NAME_CHARS, Group, unique_names

    groups = [Group(f"g{i}", "BackgroundNotificationTasksModuleNativeAndroid", []) for i in range(3)]
    unique_names(groups)
    names = [g.name for g in groups]
    assert len(set(names)) == 3 and all(len(n) <= MAX_NAME_CHARS for n in names)


# Input: none
# Output: None
# Processing: Check tidy_edges hides nothing within the limit, and over it drops a weaker arrow implied by a stronger two-step path first.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_tidy_edges_drops_implied_arrows_first():
    edges = {("a", "b"): 3, ("b", "c"): 2, ("a", "c"): 1, ("c", "d"): 1}
    assert nested_sketch.tidy_edges(edges, limit=4) == (edges, {})
    shown, hidden = nested_sketch.tidy_edges(edges, limit=3)
    assert hidden == {("a", "c"): 1} and set(shown) == {("a", "b"), ("b", "c"), ("c", "d")}
    strong = {("a", "b"): 1, ("b", "c"): 1, ("a", "c"): 5, ("x", "y"): 1}  # a -> c carries more than its path: kept
    shown, hidden = nested_sketch.tidy_edges(strong, limit=3)
    assert ("a", "c") in shown and len(shown) == 3 and {"x", "y"} <= {n for pair in shown for n in pair}


# Input: none
# Output: None
# Processing: Check over the limit with nothing implied, the strongest arrows stay, every linked box keeps one, and hidden_of counts the rest per box.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_tidy_edges_caps_and_keeps_every_box_linked():
    edges = {("hub", f"n{i}"): 10 - i for i in range(8)} | {(f"n{i}", "hub"): 1 for i in range(8)}
    edges[("lone", "other")] = 1
    shown, hidden = nested_sketch.tidy_edges(edges, limit=10)
    assert len(shown) == 10 and set(shown) | set(hidden) == set(edges) and not set(shown) & set(hidden)
    assert ("lone", "other") in shown and all(("hub", f"n{i}") in shown for i in range(8)) and ("n0", "hub") in shown
    assert nested_sketch.hidden_of(hidden, "hub") == {"out": 0, "out_count": 0, "in": 7, "in_count": 7}
    assert nested_sketch.hidden_of(hidden, "n7") == {"out": 1, "out_count": 1, "in": 0, "in_count": 0}
    assert nested_sketch.hidden_of(hidden, "lone") == {}
