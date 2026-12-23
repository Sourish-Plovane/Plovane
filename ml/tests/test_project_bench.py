"""The project benchmark: catalogue, generator and pricing (offline, with a fake library)."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

import ml.evaluation.project_bench.bench as bench_module
from ml.evaluation.project_bench.bench import CONFIG_MIN_LINES, MIN_LINES, Bench
from ml.evaluation.project_bench.catalog import BY_KEY, HELPERS, reference, typescript
from ml.evaluation.project_bench.generator import generate
from ml.evaluation.project_bench.verify import check
from ml.evaluation.token_savings import Tools
from ml.serving.decision import TEMPLATE_MIN_LINES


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
# Processing: As the server advises, helpers of 15 lines or fewer and configs under its template number are written without a search; longer ones are searched.
# Changed by: Claude
# Date: 2026-12-21
def test_only_long_helpers_and_configs_are_searched(tmp_path):
    assert MIN_LINES == 15  # the server's "more than about 15 lines", not a tuned number
    assert CONFIG_MIN_LINES == TEMPLATE_MIN_LINES - 1  # the server's number for configs, derived from token costs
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


class TemplateEngine:
    """Answers every config search with one template and the given advice."""

    # Input: template (str), do (str)
    # Output: None
    # Processing: Remember the template to hand out and the advice to give.
    # Changed by: Claude
    # Date: 2026-12-21
    def __init__(self, template: str, do: str):
        self.template, self.do = template, do
        self.by_id: dict[str, FakeEntry] = {}

    # Input: query (str), language (str)
    # Output: dict
    # Processing: One template result with the configured advice.
    # Changed by: Claude
    # Date: 2026-12-21
    def search_helpers(self, query, language):
        entry = FakeEntry("fake:template", "ci.yml", self.template, language)
        self.by_id[entry.id] = entry
        return {"ok": True, "data": {"recommendations": [{"id": entry.id, "use": "ci.yml"}],
                                     "advice": {"do": self.do, "id": entry.id, "p_right": 0.5}}}


# Input: tmp_path (Path)
# Output: tuple
# Processing: A small Python project, its CI workflow spec and the workflow's text.
# Changed by: Claude
# Date: 2026-12-21
def ci_workflow(tmp_path):
    project = generate("python", "small", 1, tmp_path)
    spec = next(f for f in project.files if f.path == ".github/workflows/ci.yml")
    return project, spec, (Path(project.root) / spec.path).read_text()


# Input: tmp_path (Path)
# Output: None
# Processing: A template that is the file but for one line is read once and edited: search, read, take and one small Edit.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("do", ["use", "check"])
def test_close_template_is_read_once_and_edited(tmp_path, do, monkeypatch):
    monkeypatch.setattr(bench_module, "CONFIG_MIN_LINES", 0)  # the workflow is under the server's number: search anyway
    project, spec, text = ci_workflow(tmp_path)
    template = text.replace('branches: [ "main" ]', "branches: [ $default-branch ]", 1)
    tools = Tools(lambda t: max(1, len(t) // 4))
    bench = Bench(TemplateEngine(template, do), tools)
    step = bench.config_step(project, spec)
    assert "edited" in step.note
    edit = bench.adapt(template, text, spec.path)
    assert 0 < edit.output < bench.n(text)  # one changed line, quoted and rewritten
    assert step.plovane.input >= bench.n(template)  # the agent saw the template once (get_helper or the file)
    assert step.plovane.input < 2 * bench.n(template) + 200  # and only once
    assert step.plovane.priced < step.scratch.priced


# Input: tmp_path (Path)
# Output: None
# Processing: A template unlike the file still costs the search and reading it before the agent writes the file itself.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("do", ["use", "check"])
def test_far_template_costs_search_and_read_then_write(tmp_path, do, monkeypatch):
    monkeypatch.setattr(bench_module, "CONFIG_MIN_LINES", 0)
    project, spec, text = ci_workflow(tmp_path)
    template = "name: other\non: workflow_dispatch\njobs:\n  x:\n    runs-on: windows-latest\n"
    tools = Tools(lambda t: max(1, len(t) // 4))
    bench = Bench(TemplateEngine(template, do), tools)
    step = bench.config_step(project, spec)
    assert "too far off" in step.note
    assert step.plovane.output >= step.scratch.output  # the whole file was typed anyway
    assert step.plovane.input >= bench.n(template)  # after reading the template
    assert step.plovane.priced > step.scratch.priced


# Input: none
# Output: None
# Processing: Each Edit quotes the lines it replaces, so replacing lines costs more than only inserting new ones.
# Changed by: Claude
# Date: 2026-12-21
def test_adapt_quotes_the_old_lines():
    bench = Bench(TemplateEngine("", "use"), Tools(lambda t: max(1, len(t) // 4)))
    same = bench.adapt("a\nb\nc", "a\nb\nc", "f.yml")
    replaced = bench.adapt("a\n" + "x" * 80 + "\nc", "a\nb\nc", "f.yml")
    added = bench.adapt("a\nc", "a\nb\nc", "f.yml")
    assert same.output == 0 and replaced.output > added.output > 0


# ---------------------------------------------------------------- realistic profile


# Input: tmp_path (Path)
# Output: None
# Processing: A realistic Python project is deterministic, has files of every role and its own (many) tests pass.
# Changed by: Claude
# Date: 2026-12-21
def test_realistic_python_project_runs(tmp_path):
    first = generate("python", "medium", 2, tmp_path / "a", profile="realistic")
    second = generate("python", "medium", 2, tmp_path / "b", profile="realistic")
    root = Path(first.root)
    assert [(root / f.path).read_text() for f in first.files] == \
        [(Path(second.root) / f.path).read_text() for f in second.files]
    assert first.profile == "realistic" and first.name.endswith("-real")
    assert max(len((root / f.path).read_text().splitlines()) for f in first.files) > 400
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=root,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-2000:]
    assert int(done.stdout.strip().splitlines()[-1].split()[0]) > 100  # every grown feature and route is tested


# Input: tmp_path (Path), language (str)
# Output: None
# Processing: Realistic JavaScript and TypeScript projects pass their own tests under node --test.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("language", ["javascript", "typescript"])
def test_realistic_script_project_runs(tmp_path, language):
    import shutil

    if not shutil.which("node"):
        pytest.skip("node is not installed")
    project = generate(language, "small", 2, tmp_path, profile="realistic")
    done = subprocess.run(["node", "--test"], cwd=project.root, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-2000:]


# Input: tmp_path (Path), profile (str)
# Output: tuple[dict[int, int], list[int]]
# Processing: File-length percentiles (and all lengths) of the 18 projects the v4 results use, in one profile.
# Changed by: Claude
# Date: 2026-12-21
def generated_percentiles(tmp_path: Path, profile: str) -> tuple[dict[int, int], list[int]]:
    from ml.evaluation.project_bench.sizes import MEASURED_PERCENTILES, MIN_FILE_LINES, percentile

    counts = []
    for language in ("python", "javascript", "typescript"):
        for size in ("small", "medium", "large"):
            for seed in (1, 2):
                project = generate(language, size, seed, tmp_path, profile=profile)
                for path in dict.fromkeys(f.path for f in project.files if f.role != "config"):
                    lines = len((Path(project.root) / path).read_text().splitlines())
                    if lines >= MIN_FILE_LINES:
                        counts.append(lines)
    return {q: percentile(counts, q) for q in MEASURED_PERCENTILES}, counts


# Input: tmp_path (Path)
# Output: None
# Processing: Realistic file lengths follow the percentiles measured in real projects; the default stays short.
# Changed by: Claude
# Date: 2026-12-21
def test_realistic_file_lengths_match_measured(tmp_path):
    from ml.evaluation.project_bench.sizes import MEASURED_PERCENTILES

    got, _ = generated_percentiles(tmp_path / "real", "realistic")
    for q in (25, 50, 75, 90, 95):
        assert 0.8 <= got[q] / MEASURED_PERCENTILES[q] <= 1.25, (q, got[q], MEASURED_PERCENTILES[q])
    assert 0.7 <= got[99] / MEASURED_PERCENTILES[99] <= 1.3, (got[99], MEASURED_PERCENTILES[99])
    _, default = generated_percentiles(tmp_path / "default", "default")
    assert max(default) < 80  # the default profile is what results v1-v3 measured


# Input: tmp_path (Path)
# Output: None
# Processing: A helper sharing a utility module is priced by its own lines, and reusing it still saves.
# Changed by: Claude
# Date: 2026-12-21
def test_grouped_helper_is_priced_by_its_own_lines(tmp_path):
    project = generate("python", "small", 1, tmp_path, profile="realistic")
    spec = next(f for f in project.files if f.role == "helper" and f.helper == "parse_csv_line")
    assert spec.path.endswith("utils/web.py") and spec.lines
    tools = Tools(lambda text: max(1, len(text) // 4))
    step = Bench(FakeEngine(broken=False), tools).helper_step(project, spec)
    module = (Path(project.root) / spec.path).read_text()
    own = "\n".join(module.splitlines()[spec.lines[0] - 1:spec.lines[1]])
    assert "def parse_csv_line" in own and "def parse_query" not in own
    assert step.scratch.output == max(1, len(own + "\n") // 4) < len(module) // 4
    assert step.note.startswith("use: reused") and step.plovane.priced < step.scratch.priced


# Input: tmp_path (Path)
# Output: None
# Processing: In the realistic profile edits land on functions, so they fall in the larger files more often.
# Changed by: Claude
# Date: 2026-12-21
def test_realistic_edits_land_in_larger_files(tmp_path):
    project = generate("javascript", "medium", 1, tmp_path, profile="realistic")
    root = Path(project.root)
    report = Bench(FakeEngine(broken=False), Tools(lambda text: max(1, len(text) // 4)), small_file_lines=80).run(project)
    length = {f.path: len((root / f.path).read_text().splitlines()) for f in project.files}
    edited = [length[s.path] for s in report.steps if s.phase == "edit"]
    candidates = [length[f.path] for f in project.files if f.role in ("service", "routes", "model", "shared", "repository")]
    assert edited and sum(edited) / len(edited) > sum(candidates) / len(candidates)
    assert report.lines == sum(len((root / p).read_text().splitlines()) for p in dict.fromkeys(f.path for f in project.files))


# Input: tmp_path (Path)
# Output: None
# Processing: The per-turn context charge adds (turns - 1) times each arm's input to that arm, the same rule for both.
# Changed by: Claude
# Date: 2026-12-21
def test_context_charge_is_the_same_for_both_arms(tmp_path):
    from ml.evaluation.token_savings import Cost

    project = generate("python", "small", 1, tmp_path, profile="realistic")
    tools = Tools(lambda text: max(1, len(text) // 4))
    plain = Bench(FakeEngine(broken=False), tools, small_file_lines=80).run(project, seed=1)
    charged = Bench(FakeEngine(broken=False), tools, small_file_lines=80, turns=3).run(project, seed=1)
    assert len(plain.steps) == len(charged.steps)
    for before, after in zip(plain.steps, charged.steps):
        assert after.scratch == before.scratch + Cost(input=2 * before.scratch.input)
        assert after.plovane == before.plovane + Cost(input=2 * before.plovane.input)
    step = bench_module.Step("edit", "x", Cost(100, 10), Cost(100, 10))
    Bench(FakeEngine(broken=False), tools, turns=4).with_context(step)
    assert step.scratch == step.plovane == Cost(400, 10)


# Input: tmp_path (Path), language (str)
# Output: None
# Processing: On every single edit of a realistic project the grep-first scratch agent reads no more than a whole-file read.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("language", ["python", "javascript"])
def test_grep_baseline_never_costs_more_than_whole_file(tmp_path, language):
    project = generate(language, "small", 1, tmp_path, profile="realistic")
    tools = Tools(lambda text: max(1, len(text) // 4))
    whole = Bench(FakeEngine(broken=False), tools, small_file_lines=80).run(project, seed=1)
    grep = Bench(FakeEngine(broken=False), tools, small_file_lines=80, scratch="grep").run(project, seed=1)
    edits = [(a, b) for a, b in zip(whole.steps, grep.steps) if a.phase == "edit"]
    assert edits and any(b.scratch.priced < a.scratch.priced for a, b in edits)
    for a, b in zip(whole.steps, grep.steps):
        assert (a.phase, a.path) == (b.phase, b.path)
        assert b.scratch.priced <= a.scratch.priced, (a.phase, a.path, a.note)
        assert b.plovane == a.plovane  # the scratch option leaves the Plovane arm alone


# Input: tmp_path (Path)
# Output: None
# Processing: Within one task the grep scratch agent does not pay twice for the same file.
# Changed by: Claude
# Date: 2026-12-21
def test_grep_baseline_remembers_files_within_a_task(tmp_path):
    from ml.evaluation.token_savings import Cost

    project = generate("python", "medium", 1, tmp_path, profile="realistic")
    root = Path(project.root)
    bench = Bench(FakeEngine(broken=False), Tools(lambda text: max(1, len(text) // 4)), scratch="grep")
    path = max((f.path for f in project.files if f.role == "service"),
               key=lambda p: len((root / p).read_text().splitlines()))
    seen: set[str] = set()
    first = bench.scratch_read(root, path, seen)
    assert first.total > 0 and bench.scratch_read(root, path, seen) == Cost()
    assert first.input < bench.read_whole(root, path).input  # definition grep of a long file: less than the file


# Input: tmp_path (Path)
# Output: None
# Processing: Misses are drawn from the seed: same seed same costs and count, another seed differs, rate 0 never misses, misses only add cost.
# Changed by: Claude
# Date: 2026-12-21
def test_miss_probability_is_deterministic_by_seed(tmp_path):
    project = generate("typescript", "small", 1, tmp_path, profile="realistic")
    tools = Tools(lambda text: max(1, len(text) // 4))

    # Input: rate (float), seed (int)
    # Output: tuple[list, int]
    # Processing: Plovane's step costs and miss count for one miss rate and seed.
    # Changed by: Claude
    # Date: 2026-12-21
    def priced(rate: float, seed: int) -> tuple[list, int]:
        bench = Bench(FakeEngine(broken=False), tools, small_file_lines=80, miss_rate=rate, miss_seed=seed)
        return [s.plovane for s in bench.run(project, seed=1).steps], bench.misses

    exact, none = priced(0.0, 0)
    one, misses = priced(0.2, 7)
    assert none == 0 and priced(0.2, 7) == (one, misses)
    assert misses > 0 and priced(0.2, 8)[0] != one
    assert all(b.priced >= a.priced for a, b in zip(exact, one)) and sum(b.priced for b in one) > sum(a.priced for a in exact)
    always, count = priced(1.0, 0)
    reads = sum(1 for a, b in zip(exact, always) if b != a)
    assert count >= reads > 0


# Input: tmp_path (Path)
# Output: None
# Processing: With --plovane-symbol an edit reads the named function with read_symbol, cheaper than outline + read_lines.
# Changed by: Claude
# Date: 2026-12-21
def test_named_edit_uses_read_symbol(tmp_path):
    project = generate("python", "medium", 1, tmp_path, profile="realistic")
    tools = Tools(lambda text: max(1, len(text) // 4))
    outline = Bench(FakeEngine(broken=False), tools, small_file_lines=80).run(project, seed=1)
    named = Bench(FakeEngine(broken=False), tools, small_file_lines=80, symbol=True).run(project, seed=1)
    pairs = [(a, b) for a, b in zip(outline.steps, named.steps) if a.phase == "edit" and a.plovane != b.plovane]
    assert pairs and all(b.plovane.priced < a.plovane.priced for a, b in pairs)
