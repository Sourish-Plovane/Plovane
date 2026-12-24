"""The real-repo maintenance benchmark (ml/evaluation/project_bench/real_repos.py), on small made-up repositories."""

from __future__ import annotations

from pathlib import Path

from ml.evaluation.project_bench.bench import Bench
from ml.evaluation.project_bench.real_repos import (REPOS, RealBench, Target, functions, js_functions, python_functions,
                                                    split)
from ml.evaluation.token_savings import Cost, Tools

FILLER = "".join(f"\n\ndef filler_{i}(a, b):\n    total = a + b\n    total = total * 2\n    return total - {i}\n"
                 for i in range(14))


# Input: root (Path)
# Output: Path
# Processing: Write a small Python repository: a long file with compute() and Box.grow(), and a caller file.
# Changed by: Claude
# Date: 2026-12-22
def make_python_repo(root: Path) -> Path:
    repo = root / "pyrepo"
    repo.mkdir()
    (repo / "core.py").write_text(
        "def compute(x, y):\n    z = x + y\n    z = z * 3\n    z = z - 1\n    return z\n\n\n"
        "class Box:\n    def grow(self, n):\n        self.size = n\n        self.size += 1\n        return self.size\n"
        + FILLER)
    (repo / "use.py").write_text(
        "from core import compute, Box\n\n\ndef main():\n    a = compute(1, 2)\n    b = compute(3, 4)\n"
        "    box = Box()\n    box.grow(5)\n    return a + b\n")
    return repo


# Input: none
# Output: Bench
# Processing: A Bench with the v6 grep-first flags and a characters-per-token counter.
# Changed by: Claude
# Date: 2026-12-22
def grep_bench(turns: int = 3, scratch: str = "grep") -> Bench:
    return Bench(None, Tools(lambda text: max(1, len(text) // 4)), small_file_lines=80, scratch=scratch, turns=turns,
                 symbol=True)


# Input: tasks (list)
# Output: list[tuple]
# Processing: What identifies a run of tasks: kind, target and both arms' priced cost.
# Changed by: Claude
# Date: 2026-12-22
def fingerprint(tasks: list) -> list[tuple]:
    return [(t.kind, t.target, t.step.scratch.priced, t.step.plovane.priced) for t in tasks]


# Input: tmp_path (Path)
# Output: None
# Processing: The same seed draws and prices the same tasks; another seed draws other tasks.
# Changed by: Claude
# Date: 2026-12-22
def test_tasks_are_deterministic_by_seed(tmp_path):
    repo = make_python_repo(tmp_path)
    first = RealBench(grep_bench()).run("pyrepo", repo, 1)
    again = RealBench(grep_bench()).run("pyrepo", repo, 1)
    other = RealBench(grep_bench()).run("pyrepo", repo, 2)
    assert len(first) == 30 and fingerprint(first) == fingerprint(again)
    assert [t.target for t in first] != [t.target for t in other]
    assert {t.kind for t in first} == {"edit", "add-param", "add-function"}


# Input: tmp_path (Path)
# Output: None
# Processing: Every task charges both arms the same writes: each arm's output is its reads' output plus the shared write.
# Changed by: Claude
# Date: 2026-12-22
def test_both_arms_pay_the_same_writes(tmp_path):
    repo = make_python_repo(tmp_path)
    for scratch in ("grep", "whole"):
        for t in RealBench(grep_bench(turns=1, scratch=scratch)).run("pyrepo", repo, 1):
            reads_s = sum(t.scratch.values(), Cost())
            reads_p = sum(t.plovane.values(), Cost())
            assert t.write.output > 0 and t.write.input == 0
            assert t.step.scratch.output - reads_s.output == t.write.output == t.step.plovane.output - reads_p.output


# Input: tmp_path (Path)
# Output: None
# Processing: Adding a parameter pays the same repository grep in both arms, reads every call site in both, and edits each call.
# Changed by: Claude
# Date: 2026-12-22
def test_caller_finding_is_priced_in_both_arms(tmp_path):
    repo = make_python_repo(tmp_path)
    target = next(t for t in functions(repo) if t.name == "compute")
    for scratch in ("grep", "whole"):
        real = RealBench(grep_bench(scratch=scratch))
        task = real.task_add_param("pyrepo", repo, target, None)
        assert task.callers == 2  # the two compute(...) calls in use.py; the import and the def are not call sites
        assert task.scratch["find"] == task.plovane["find"] and task.scratch["find"].total > 0
        assert task.scratch["callers"].input > 0 and task.plovane["callers"].input > 0
        one_edit = real.edit_call("core.py", "def compute(x, y):", "def compute(extra, x, y):").output
        assert task.write.output > 2 * one_edit  # the signature plus an Edit per call site


# Input: tmp_path (Path)
# Output: None
# Processing: With --plovane-callers off nothing changes; on, Plovane pays find_callers and exact-span reads instead of grep and windows, scratch and the writes stay the same.
# Changed by: Claude
# Date: 2026-12-22
def test_plovane_callers_flag(tmp_path):
    repo = make_python_repo(tmp_path)
    (repo / "use.py").write_text((repo / "use.py").read_text() + "\n\ndef later():\n    return compute(\n        5,\n        6,\n    )\n")
    target = next(t for t in functions(repo) if t.name == "compute")
    off = RealBench(grep_bench()).task_add_param("pyrepo", repo, target, None)
    default = RealBench(grep_bench(), callers=False).task_add_param("pyrepo", repo, target, None)
    on = RealBench(grep_bench(), callers=True).task_add_param("pyrepo", repo, target, None)
    assert off.plovane == default.plovane and off.scratch == default.scratch
    assert off.plovane["find"] == off.scratch["find"]
    assert on.scratch == off.scratch and on.write == off.write and on.plovane["target"] == off.plovane["target"]
    assert on.callers == 3 and on.plovane_callers == 3
    assert on.plovane["find"] != off.plovane["find"] and on.plovane["find"].input > 0 and on.plovane["find"].output > 0
    assert 0 < on.plovane["callers"].input < off.plovane["callers"].input  # exact spans, not 10-line windows
    assert sum(on.plovane.values(), Cost()).priced < sum(off.plovane.values(), Cost()).priced
    first = fingerprint(RealBench(grep_bench()).run("pyrepo", repo, 1))
    assert first == fingerprint(RealBench(grep_bench(), callers=False).run("pyrepo", repo, 1))
    with_callers = RealBench(grep_bench(), callers=True).run("pyrepo", repo, 1)
    assert [f[:3] for f in fingerprint(with_callers)] == [f[:3] for f in first]  # same tasks, same scratch prices


# Input: none
# Output: None
# Processing: The dev/held-out split is fixed, disjoint, covers every repository and halves each language.
# Changed by: Claude
# Date: 2026-12-22
def test_split_is_fixed_and_balanced():
    groups = split()
    assert groups == split()
    assert groups["dev"] == ["debug", "fs-extra", "semver", "click", "jinja2", "requests"]
    assert not set(groups["dev"]) & set(groups["held-out"]) and set(groups["dev"]) | set(groups["held-out"]) == set(REPOS)
    for language in ("python", "javascript"):
        assert sum(REPOS[n][0] == language for n in groups["dev"]) == sum(REPOS[n][0] == language for n in groups["held-out"])


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: A target the outline does not list (forced here, as the outline now lists class methods) costs Plovane the failed read_symbol, then grep and windows.
# Changed by: Claude
# Date: 2026-12-22
def test_unlisted_js_method_falls_back_to_grep(tmp_path, monkeypatch):
    repo = tmp_path / "jsrepo"
    repo.mkdir()
    body = "".join(f"    step{i}() {{\n      this.n += {i};\n      this.n *= 2;\n      return this.n;\n    }}\n" for i in range(18))
    (repo / "index.js").write_text(f"module.exports = class Thing {{\n{body}}};\n")
    targets = js_functions("index.js", (repo / "index.js").read_text())
    assert [t.name for t in targets][:2] == ["step0", "step1"] and targets[0].lines == (2, 6)
    real = RealBench(grep_bench())
    target = targets[5]
    assert real.locate(repo, target) is not None  # the outline lists class methods now
    monkeypatch.setattr(real, "locate", lambda root, t: None)
    assert real.locate(repo, target) is None
    cost, unlocated = real.plovane_target(repo, target)
    text = (repo / "index.js").read_text().splitlines()
    assert unlocated and cost.input > real.bench.grep_window("index.js", text, list(target.lines), target.name).input


# Input: none
# Output: None
# Processing: Python targets come from the parser, methods of nested classes included, named Class.method for read_symbol.
# Changed by: Claude
# Date: 2026-12-22
def test_python_targets_come_from_the_parser():
    source = "class A:\n    class B:\n        def deep(self):\n            pass\n\n    def m(self):\n        pass\n\ndef f():\n    pass\n"
    found = python_functions("x.py", source)
    assert [(t.qualified, t.lines, t.member) for t in found] == [
        ("B.deep", (3, 4), True), ("A.m", (6, 7), True), ("f", (9, 10), False)]
    assert isinstance(found[0], Target)
