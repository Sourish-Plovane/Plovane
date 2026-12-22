"""The project benchmark: catalogue, generator and pricing (offline, with a fake library)."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from ml.evaluation.project_bench.bench import CONFIG_MIN_LINES, MIN_LINES, Bench
from ml.evaluation.project_bench.catalog import BY_KEY, HELPERS, reference, typescript
from ml.evaluation.project_bench.generator import generate
from ml.evaluation.project_bench.verify import check
from ml.evaluation.token_savings import Tools


# Input: none
# Output: None
# Processing: Every helper has cases, distinct keys and both reference versions.
# Changed by: Claude Code
# Date: 2026-12-21
def test_catalogue_is_complete():
    assert len({h.key for h in HELPERS}) == len(HELPERS) >= 30
    for helper in HELPERS:
        assert helper.cases and helper.python.strip() and helper.javascript.strip()
        assert f"function {helper.js_name}(" in typescript(helper)


# Input: none
# Output: None
# Processing: A sample of reference helpers pass their own cases in all three languages.
# Changed by: Claude Code
# Date: 2026-12-21
@pytest.mark.parametrize("key", ["slugify", "deep_merge", "parse_csv_line", "semver_compare"])
@pytest.mark.parametrize("language", ["python", "javascript", "typescript"])
def test_reference_helpers_pass_their_cases(key, language):
    code, name = reference(BY_KEY[key], language)
    assert check(code, name, language, BY_KEY[key].cases)["ok"]


# Input: none
# Output: None
# Processing: Wrong code, a missing function and an endless loop all fail the check.
# Changed by: Claude Code
# Date: 2026-12-21
def test_check_rejects_wrong_code():
    cases = BY_KEY["chunk"].cases
    assert not check("def chunk(items, size):\n    return [items]\n", "chunk", "python", cases)["ok"]
    assert not check("def other():\n    pass\n", "chunk", "python", cases)["ok"]
    assert check("function chunk(a, n) { while (true) {} }", "chunk", "javascript", cases)["why"] == "timed out"


# Input: tmp_path (Path)
# Output: None
# Processing: The generator is deterministic and its Python project's own tests pass.
# Changed by: Claude Code
# Date: 2026-12-21
def test_generated_python_project_runs(tmp_path):
    first = generate("python", "small", 3, tmp_path / "a")
    second = generate("python", "small", 3, tmp_path / "b")
    assert [f.path for f in first.files] == [f.path for f in second.files]
    root = Path(first.root)
    assert (root / "plovane-bench.json").exists()
    roles = {f.role for f in first.files}
    assert {"config", "helper", "model", "repository", "service", "routes", "test"} <= roles
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=root,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout[-2000:]


@dataclass
class FakeEntry:
    id: str
    name: str
    code: str
    language: str
    signature: str = "f(x)"


class FakeEngine:
    """Answers every helper search with one entry: the reference code, or broken code."""

    # Input: broken (bool)
    # Output: None
    # Processing: Remember whether to hand out broken code.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def __init__(self, broken: bool):
        self.broken = broken
        self.by_id: dict[str, FakeEntry] = {}

    # Input: query (str), language (str), k (int), brief (bool)
    # Output: dict
    # Processing: One strong recommendation for the helper the query asks for.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def search(self, query, language=None, k=3, brief=True):
        helper = next((h for h in HELPERS if h.query == query), None)
        if helper is None:
            return {"ok": True, "data": {"recommendations": []}}
        code, name = reference(helper, language)
        if self.broken:
            code = code.replace("return", "return None and", 1) if language == "python" else f"function {name}() {{ return 42; }}"
        entry = FakeEntry(f"fake:{helper.key}:{language}", name, code, language)
        self.by_id[entry.id] = entry
        return {"ok": True, "data": {"recommendations": [{"id": entry.id, "use": name, "fit": "strong"}],
                                     "advice": {"do": "use", "id": entry.id, "p_right": 0.93}}}

    # Input: query (str), language (str)
    # Output: dict
    # Processing: The search_helpers reply: the same result with advice "use".
    # Changed by: Claude Code
    # Date: 2026-12-21
    def search_helpers(self, query, language):
        return self.search(query, language)


# Input: tmp_path (Path)
# Output: None
# Processing: Reuse that passes the tests is cheaper than writing; reuse that fails costs more.
# Changed by: Claude Code
# Date: 2026-12-21
def test_helper_reuse_counts_only_when_tests_pass(tmp_path):
    project = generate("python", "small", 1, tmp_path)  # has parse_csv_line, the one helper over 15 lines
    spec = next(f for f in project.files if f.role == "helper" and f.helper == "parse_csv_line")
    tools = Tools(lambda text: max(1, len(text) // 4))
    good = Bench(FakeEngine(broken=False), tools).helper_step(project, spec)
    bad = Bench(FakeEngine(broken=True), tools).helper_step(project, spec)
    assert good.note.startswith("use: reused") and good.plovane.priced < good.scratch.priced
    assert "failed its tests" in bad.note and bad.plovane.priced > bad.scratch.priced


# Input: tmp_path (Path)
# Output: None
# Processing: A whole project prices every file and some maintenance; the small-file rule never reads more than scratch.
# Changed by: Claude Code
# Date: 2026-12-21
def test_whole_project_is_priced(tmp_path):
    project = generate("javascript", "small", 2, tmp_path)
    tools = Tools(lambda text: max(1, len(text) // 4))
    report = Bench(FakeEngine(broken=False), tools, small_file_lines=10_000).run(project, seed=1)
    phases = {s.phase for s in report.steps}
    assert {"config", "helper", "code"} <= phases and phases & {"edit", "add-field", "add-endpoint"}
    for step in report.steps:
        if step.phase in ("edit", "add-endpoint"):
            assert step.plovane.input <= step.scratch.input  # with every file "small", Plovane reads the same files
    json.dumps(report.totals())


class RecordingEngine(FakeEngine):
    """A FakeEngine that remembers every search it was asked for."""

    # Input: none
    # Output: None
    # Processing: Hand out working code and start an empty list of queries.
    # Changed by: Claude
    # Date: 2026-12-21
    def __init__(self):
        super().__init__(broken=False)
        self.asked: list[str] = []

    # Input: query (str), language (str)
    # Output: dict
    # Processing: Record the query, then answer as FakeEngine does.
    # Changed by: Claude
    # Date: 2026-12-21
    def search_helpers(self, query, language):
        self.asked.append(query)
        return super().search_helpers(query, language)


# Input: tmp_path (Path)
# Output: None
# Processing: As the server advises, helpers and configs of 15 lines or fewer are written without a search; longer ones are searched.
# Changed by: Claude
# Date: 2026-12-21
def test_only_long_helpers_and_configs_are_searched(tmp_path):
    assert MIN_LINES == CONFIG_MIN_LINES == 15  # the server's "more than about 15 lines", not a tuned number
    project = generate("python", "small", 1, tmp_path)
    engine = RecordingEngine()
    bench = Bench(engine, Tools(lambda text: max(1, len(text) // 4)))
    for spec in project.files:
        if spec.role == "helper":
            step = bench.helper_step(project, spec)
            code, _ = reference(BY_KEY[spec.helper], "python")
            long = len([line for line in code.splitlines() if line.strip()]) > MIN_LINES
            assert (BY_KEY[spec.helper].query in engine.asked) == long
            if not long:
                assert step.note == "short: written by hand" and step.plovane.priced == step.scratch.priced
        elif spec.role == "config":
            before = len(engine.asked)
            step = bench.config_step(project, spec)
            text = (Path(project.root) / spec.path).read_text()
            if len([line for line in text.splitlines() if line.strip()]) <= CONFIG_MIN_LINES:
                assert len(engine.asked) == before and step.plovane.priced == step.scratch.priced
    assert "parse_csv_line" in [h["helper"] for h in bench.helper_log]
    dockerfile = next(f for f in project.files if f.path == "Dockerfile")
    assert bench.config_step(project, dockerfile).note == "short: written by hand"
