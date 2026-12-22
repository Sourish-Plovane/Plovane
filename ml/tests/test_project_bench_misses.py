"""The miss model of the project benchmark (Bench.missed): v5-v7c defaults kept, real_v4's opt-in recovery and draws."""

from __future__ import annotations

from pathlib import Path

import pytest

from ml.evaluation.project_bench.bench import Bench
from ml.evaluation.project_bench.real_repos import RealBench, functions
from ml.evaluation.token_savings import Cost, Tools

LONG = "def target(a, b):\n" + "".join(f"    a = a + {i}\n" for i in range(8)) + "    return a + b\n" + "".join(
    f"\n\ndef filler_{i}(a, b):\n    total = a + b\n    total = total * 2\n    return total - {i}\n" for i in range(60))
TARGET_LINES = [1, 10]


# Input: tmp_path (Path)
# Output: Path
# Processing: Write a repository with one long Python file (target() first, then many fillers) and return its folder.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "core.py").write_text(LONG)
    return repo


# Input: **options
# Output: Bench
# Processing: A grep-first Bench (3 turns, read_symbol) with a characters-per-token counter and the given miss options.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def bench(**options) -> Bench:
    return Bench(None, Tools(lambda text: max(1, len(text) // 4)), small_file_lines=80, scratch="grep", turns=3,
                 symbol=True, **options)


# Input: tmp_path (Path)
# Output: None
# Processing: With no miss options a miss rereads the whole file, as in v5-v7c.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_default_miss_rereads_whole_file(tmp_path):
    repo = make_repo(tmp_path)
    b = bench(miss_rate=1.0)
    assert (b.miss_recovery, b.miss_draw) == ("whole", "stream")
    assert b.missed(repo, "core.py", TARGET_LINES, "target") == b.read_whole(repo, "core.py")
    assert b.misses == 1


# Input: tmp_path (Path)
# Output: None
# Processing: Under miss_recovery="baseline" a miss costs exactly the scratch agent's read of the same function (grep and a window), much less than the whole file; under a whole-file scratch it is the whole file again.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_baseline_recovery_matches_the_scratch_read(tmp_path):
    repo = make_repo(tmp_path)
    b = bench(miss_rate=1.0, miss_recovery="baseline")
    recovery = b.missed(repo, "core.py", TARGET_LINES, "Owner.target")  # qualified names grep their bare name
    assert recovery == b.scratch_read(repo, "core.py", None, TARGET_LINES, "target")
    assert 0 < recovery.priced < b.read_whole(repo, "core.py").priced / 2
    whole_scratch = Bench(None, b.tools, small_file_lines=80, scratch="whole", miss_rate=1.0, miss_recovery="baseline")
    assert whole_scratch.missed(repo, "core.py", TARGET_LINES, "target") == b.read_whole(repo, "core.py")
    assert b.missed(repo, "core.py") == b.read_whole(repo, "core.py")  # no lines known: nothing to window


# Input: none
# Output: None
# Processing: Under miss_draw="task" the k-th read of a task gets the same draw whatever was drawn before; under "stream" an extra earlier read shifts every later draw.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_task_draws_do_not_shift(tmp_path):
    repo = make_repo(tmp_path)

    # Input: b (Bench), extra (bool)
    # Output: list[bool]
    # Processing: Whether each of 40 tasks' first read missed, after one extra read in the first task if asked.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def pattern(b: Bench, extra: bool) -> list[bool]:
        out = []
        for i in range(40):
            b.miss_task, b.miss_index = f"repo:1:{i}", 0
            if extra and i == 0:
                b.missed(repo, "core.py", TARGET_LINES, "target")
            out.append(b.missed(repo, "core.py", TARGET_LINES, "target").total > 0)
        return out

    task = pattern(bench(miss_rate=0.5, miss_draw="task"), False)
    assert task[1:] == pattern(bench(miss_rate=0.5, miss_draw="task"), True)[1:]
    assert pattern(bench(miss_rate=0.5), False) != pattern(bench(miss_rate=0.5), True)
    assert 5 < sum(task) < 35


# Input: tmp_path (Path)
# Output: None
# Processing: The miss options never touch the scratch arm, change nothing at miss rate 0, and the new model only lowers Plovane's price.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_miss_options_leave_scratch_alone(tmp_path):
    repo = make_repo(tmp_path)

    # Input: options (dict)
    # Output: list
    # Processing: Price 30 tasks of seed 1 under these Bench options.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def tasks(**options) -> list:
        return RealBench(bench(**options)).run("repo", repo, 1)

    assert functions(repo)
    old, new = tasks(miss_rate=0.5), tasks(miss_rate=0.5, miss_recovery="baseline", miss_draw="task")
    assert [t.step.scratch for t in old] == [t.step.scratch for t in new]
    none = [t.step.plovane for t in tasks()]
    assert none == [t.step.plovane for t in tasks(miss_recovery="baseline", miss_draw="task")]
    stream_baseline = tasks(miss_rate=0.5, miss_recovery="baseline")
    assert all(b.step.plovane.priced <= w.step.plovane.priced for b, w in zip(stream_baseline, old))  # same draws
    assert sum((t.step.plovane for t in stream_baseline), Cost()).priced < sum((t.step.plovane for t in old), Cost()).priced


# Input: none
# Output: None
# Processing: An unknown miss model is refused.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_unknown_miss_model_is_refused():
    with pytest.raises(ValueError):
        bench(miss_recovery="grep")
    with pytest.raises(ValueError):
        bench(miss_draw="per-call")


# Input: tmp_path (Path)
# Output: None
# Processing: On a generated project (bench.py), task draws are keyed per maintenance task: the same tasks miss whether or not reads are added before them, the scratch arm never changes, and baseline recovery never costs more than the whole file.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_generated_project_task_draws_and_baseline_recovery(tmp_path):
    import random

    from ml.evaluation.project_bench.generator import generate

    project = generate("python", "small", 1, tmp_path, profile="realistic")
    root = Path(project.root)

    # Input: burn (int), options (dict)
    # Output: list
    # Processing: The maintenance steps of seed 1 after burning this many numbers of the miss stream first.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def steps(burn: int = 0, **options) -> list:
        b = bench(miss_rate=0.3, **options)
        for _ in range(burn):
            b.miss_rng.random()
        found = b.maintenance(project, random.Random(f"{project.name}:1"), f"{project.name}:1")
        assert b.miss_task is None
        return found

    task = steps(miss_draw="task")
    assert [s.plovane for s in task] == [s.plovane for s in steps(burn=7, miss_draw="task")]
    assert [s.scratch for s in task] == [s.scratch for s in steps()]
    baseline = steps(miss_draw="task", miss_recovery="baseline")
    assert all(b.plovane.priced <= w.plovane.priced for b, w in zip(baseline, task))
    assert sum(s.plovane.priced for s in baseline) < sum(s.plovane.priced for s in task)
    assert root.exists()


# Input: none
# Output: None
# Processing: The v8 grid runs each mode at 0% once and at 5% and 20% under both miss models; find_callers only on real repositories.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_v8_grid_settings():
    from ml.evaluation.project_bench.grid import settings

    real, synthetic = settings("real"), settings("synthetic")
    assert len(real) == 15 and len(synthetic) == 10
    assert not any(s["mode"] == "symbol_callers" for s in synthetic)
    assert {s["miss_model"] for s in real if not s["miss_rate"]} == {"none"}
    assert {(s["miss_rate"], s["miss_model"]) for s in real if s["mode"] == "outline"} == \
        {(0.0, "none"), (0.05, "v7d"), (0.05, "old"), (0.2, "v7d"), (0.2, "old")}
