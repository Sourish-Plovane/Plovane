"""Fairness audit of the project benchmark: both arms are charged the same work, offline, with a fake library.

saved = 1 - plovane/scratch, so a step where Plovane does extra work must cost Plovane more, never less.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from ml.evaluation.project_bench.bench import (CONFIG_MIN_LINES, CONFIG_QUERIES, MIN_LINES, PHASES, TEST_RUN_TOKENS,
                                               Bench)
from ml.evaluation.project_bench.catalog import BY_KEY, HELPERS, reference
from ml.evaluation.project_bench.generator import generate
from ml.evaluation.token_savings import Cost, Tools

TOOLS = Tools(lambda text: max(1, len(text) // 4))
CONFIG_TEMPLATE = "name: unrelated\non: workflow_dispatch\njobs:\n  nothing:\n    runs-on: windows-latest\n"
"""A template that shares almost nothing with any generated config file."""


@dataclass
class FakeEntry:
    id: str
    name: str
    code: str
    language: str
    signature: str = "f(x)"


class FakeEngine:
    """Answers helper searches with the reference (or broken) code, config searches with one template."""

    # Input: do (str), broken (bool), template (str)
    # Output: None
    # Processing: Remember the advice to give, whether helper code is broken and the config template.
    # Changed by: Claude
    # Date: 2026-12-21
    def __init__(self, do: str = "use", broken: bool = False, template: str = CONFIG_TEMPLATE):
        self.do, self.broken, self.template = do, broken, template
        self.by_id: dict[str, FakeEntry] = {}
        self.asked: list[str] = []

    # Input: query (str), language (str)
    # Output: dict
    # Processing: One strong recommendation with the configured advice, recording the query.
    # Changed by: Claude
    # Date: 2026-12-21
    def search_helpers(self, query, language):
        self.asked.append(query)
        helper = next((h for h in HELPERS if h.query == query), None)
        if helper is not None:
            code, name = reference(helper, language)
            if self.broken:
                code = (code.replace("return", "return None and", 1) if language == "python"
                        else f"function {name}() {{ return 42; }}")
            entry = FakeEntry(f"fake:{helper.key}:{language}", name, code, language)
        elif any(query == q for q, _ in CONFIG_QUERIES.values()):
            entry = FakeEntry(f"fake:config:{language}", "template", self.template, language)
        else:
            return {"ok": True, "data": {"recommendations": []}}
        self.by_id[entry.id] = entry
        return {"ok": True, "data": {"recommendations": [{"id": entry.id, "use": entry.name, "fit": "strong"}],
                                     "advice": {"do": self.do, "id": entry.id, "p_right": 0.9}}}


class FreeReading(Bench):
    """A Bench where every read is free, so only the writing work of each arm is left."""

    # Input: root (Path), path (str)
    # Output: Cost
    # Processing: No cost for reading a whole file.
    # Changed by: Claude
    # Date: 2026-12-21
    def read_whole(self, root, path):
        return Cost()

    # Input: root (Path), path (str)
    # Output: Cost
    # Processing: No cost for reading an outline.
    # Changed by: Claude
    # Date: 2026-12-21
    def read_outline(self, root, path):
        return Cost()

    # Input: root (Path), path (str), lines (list[int]), name (str)
    # Output: Cost
    # Processing: No cost for reading some lines.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def read_part(self, root, path, lines, name=""):
        return Cost()


# Input: tmp_path_factory (pytest fixture)
# Output: Project
# Processing: One small Python project (it has parse_csv_line, a helper over MIN_LINES) shared by the tests.
# Changed by: Claude
# Date: 2026-12-21
@pytest.fixture(scope="module")
def py_project(tmp_path_factory):
    return generate("python", "small", 1, tmp_path_factory.mktemp("audit_py"))


# Input: tmp_path_factory (pytest fixture)
# Output: Project
# Processing: One medium JavaScript project shared by the tests.
# Changed by: Claude
# Date: 2026-12-21
@pytest.fixture(scope="module")
def js_project(tmp_path_factory):
    return generate("javascript", "medium", 2, tmp_path_factory.mktemp("audit_js"))


# Input: project (Project)
# Output: FileSpec
# Processing: The project's first helper file whose reference version is over MIN_LINES non-blank lines.
# Changed by: Claude
# Date: 2026-12-21
def long_helper(project):
    for spec in project.files:
        if spec.role == "helper":
            code, _ = reference(BY_KEY[spec.helper], project.language)
            if len([line for line in code.splitlines() if line.strip()]) > MIN_LINES:
                return spec
    pytest.skip("no helper over MIN_LINES in this project")


# Input: language (str), size (str), tmp_path (Path)
# Output: None
# Processing: Generated projects, a large one per language included, pass their own tests and are built in order.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("size", ["small", "large"])
@pytest.mark.parametrize("language", ["python", "javascript", "typescript"])
def test_sampled_projects_pass_their_own_tests(language, size, tmp_path):
    project = generate(language, size, 1, tmp_path)
    root = Path(project.root)
    built: list[str] = []
    for spec in project.files:
        assert all(dep in built for dep in spec.deps), f"{spec.path} builds on a file not yet written"
        assert set(spec.detail_deps) <= set(spec.deps)
        if spec.role == "helper":  # the file the scratch arm writes is the reference the checks use
            assert reference(BY_KEY[spec.helper], language)[0].strip() in (root / spec.path).read_text()
        built.append(spec.path)
    if size == "large":
        assert len(project.files) >= 120
    cmd = ([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"] if language == "python"
           else ["node", "--test"])
    done = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    if language == "python":
        assert re.search(r"\b[1-9]\d* passed", done.stdout)
    else:
        assert re.search(r"pass [1-9]\d*", done.stdout) and re.search(r"fail 0\b", done.stdout)


# Input: py_project, js_project (Project)
# Output: None
# Processing: With reading free, every code and maintenance step charges both arms exactly the same writing.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("which", ["py_project", "js_project"])
def test_both_arms_charge_the_same_writing(which, request):
    project = request.getfixturevalue(which)
    report = FreeReading(FakeEngine(), TOOLS).run(project, seed=3)
    checked = 0
    for step in report.steps:
        if step.phase in ("code", "edit", "add-field", "add-endpoint"):
            assert step.scratch == step.plovane, (step.phase, step.path)
            checked += 1
        assert step.scratch.priced > 0, (step.phase, step.path)
    assert checked > len(project.files) // 2


# Input: py_project, js_project (Project), small (int)
# Output: None
# Processing: The small-file rule reads small files whole in the Plovane arm, never more than scratch reads.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("small", [0, 80, 10_000])
@pytest.mark.parametrize("which", ["py_project", "js_project"])
def test_small_file_rule_is_applied_fairly(which, small, request):
    project = request.getfixturevalue(which)
    report = Bench(FakeEngine(), TOOLS, small_file_lines=small).run(project, seed=3)
    for step in report.steps:
        if step.phase not in ("code", "edit", "add-field", "add-endpoint"):
            continue
        if small == 10_000:  # every file is "small": the Plovane arm reads exactly what scratch reads
            assert step.plovane == step.scratch, (step.phase, step.path)
    if small:
        bench = Bench(FakeEngine(), TOOLS, small_file_lines=small)
        root = Path(project.root)
        for spec in project.files:
            text = (root / spec.path).read_text()
            if len(text.splitlines()) <= small:
                assert bench.read_outline(root, spec.path) == bench.read_whole(root, spec.path)


# Input: py_project (Project)
# Output: None
# Processing: A taken helper that fails its tests is charged the search, the take, one test run and writing it.
# Changed by: Claude
# Date: 2026-12-21
def test_failed_use_is_charged_write_and_test(py_project):
    spec = long_helper(py_project)
    good = Bench(FakeEngine("use", broken=False), TOOLS).helper_step(py_project, spec)
    bad = Bench(FakeEngine("use", broken=True), TOOLS).helper_step(py_project, spec)
    assert good.scratch == bad.scratch
    assert good.note.startswith("use: reused") and "failed its tests" in bad.note
    extra = bad.plovane + Cost(-good.plovane.input, -good.plovane.output)  # same search and take in both
    assert extra == Cost(TEST_RUN_TOKENS // 2, TEST_RUN_TOKENS // 2) + bad.scratch
    assert bad.plovane.priced > bad.scratch.priced


# Input: py_project (Project)
# Output: None
# Processing: "check" advice: reading the result is charged, and a wrong result is still written by hand.
# Changed by: Claude
# Date: 2026-12-21
def test_check_advice_charges_reading_and_writing(py_project):
    spec = long_helper(py_project)
    kept = Bench(FakeEngine("check", broken=False), TOOLS).helper_step(py_project, spec)
    wrong = Bench(FakeEngine("check", broken=True), TOOLS).helper_step(py_project, spec)
    assert kept.note.startswith("check: kept") and "not right" in wrong.note
    assert wrong.plovane.output >= wrong.scratch.output and wrong.plovane.priced > wrong.scratch.priced
    write_advice = Bench(FakeEngine("write"), TOOLS).helper_step(py_project, spec)
    assert write_advice.plovane.priced > write_advice.scratch.priced  # a wasted search is never free


# Input: py_project, js_project (Project)
# Output: None
# Processing: Short helpers and configs are written by hand in both arms at the same price, with no search.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("which", ["py_project", "js_project"])
def test_short_files_cost_the_same_in_both_arms(which, request):
    project = request.getfixturevalue(which)
    engine = FakeEngine()
    bench = Bench(engine, TOOLS)
    root = Path(project.root)
    for spec in project.files:
        if spec.role not in ("helper", "config"):
            continue
        before = len(engine.asked)
        step = bench.helper_step(project, spec) if spec.role == "helper" else bench.config_step(project, spec)
        text = (root / spec.path).read_text()
        assert step.scratch == Cost(output=bench.n(text))  # scratch always pays exactly for writing the file
        if spec.role == "helper":
            code, _ = reference(BY_KEY[spec.helper], project.language)
            short = len([line for line in code.splitlines() if line.strip()]) <= MIN_LINES
        else:
            short = (len([line for line in text.splitlines() if line.strip()]) <= CONFIG_MIN_LINES
                     or (project.language, spec.path) not in CONFIG_QUERIES)
        if short:
            assert step.plovane == step.scratch and len(engine.asked) == before, spec.path
        else:
            assert len(engine.asked) == before + 1, spec.path


# Input: js_project (Project)
# Output: None
# Processing: Every step belongs to a phase, and each phase total (and "everything") is the sum of its steps.
# Changed by: Claude
# Date: 2026-12-21
def test_phase_totals_equal_sum_of_steps(js_project):
    report = Bench(FakeEngine(), TOOLS, small_file_lines=0).run(js_project, seed=1)
    named = {kind for kinds in PHASES.values() if kinds for kind in kinds}
    assert {s.phase for s in report.steps} <= named
    assert set(PHASES["build total"]) | set(PHASES["maintenance"]) == named
    for label, kinds in PHASES.items():
        chosen = [s for s in report.steps if kinds is None or s.phase in kinds]
        scratch = sum((s.scratch for s in chosen), Cost())
        plovane = sum((s.plovane for s in chosen), Cost())
        got = report.totals(kinds)
        assert got["steps"] == len(chosen), label
        assert (got["scratch_tokens"], got["plovane_tokens"]) == (scratch.total, plovane.total), label
        assert got["scratch_priced"] == round(scratch.priced) and got["plovane_priced"] == round(plovane.priced)
        want = round(100 * (1 - plovane.priced / scratch.priced), 1) if scratch.priced else 0.0
        assert got["saved_priced_pct"] == want, label
    build, maintain, every = (report.totals(PHASES[k]) for k in ("build total", "maintenance", "everything"))
    assert build["steps"] + maintain["steps"] == every["steps"] == len(report.steps)
    assert build["scratch_tokens"] + maintain["scratch_tokens"] == every["scratch_tokens"]
    assert build["plovane_tokens"] + maintain["plovane_tokens"] == every["plovane_tokens"]
    json.dumps(report.totals())


# Input: py_project (Project)
# Output: None
# Processing: A config template that turns out too far off must still charge taking it, not only search + write.
# Changed by: Claude
# Date: 2026-12-21
def test_too_far_off_template_charges_the_take(py_project, monkeypatch):
    import ml.evaluation.project_bench.bench as bench_module

    monkeypatch.setattr(bench_module, "CONFIG_MIN_LINES", 0)  # generated configs are under the server's number: search anyway
    root = Path(py_project.root)
    bench = Bench(FakeEngine("use"), TOOLS)
    long_configs = [s for s in py_project.files if s.role == "config" and (py_project.language, s.path) in CONFIG_QUERIES]
    if not long_configs:
        pytest.skip("no config with a template query")
    for spec in long_configs:
        step = bench.config_step(py_project, spec)
        if "too far off" not in step.note:
            continue
        query, kind = CONFIG_QUERIES[(py_project.language, spec.path)]
        lines = len([ln for ln in (root / spec.path).read_text().splitlines() if ln.strip()])
        reply = bench.search(query, kind, own_lines=lines)
        look = Cost(input=bench.n(json.dumps(reply)),
                    output=bench.call("search_helpers", query=query, language=kind, path=spec.path, own_lines=lines))
        entry = bench.engine.by_id[reply["data"]["advice"]["id"]]
        seen = Cost(input=bench.n(entry.code))  # what was written into the file, read before editing it
        # With path, a "use" is written in the search call itself (data.written): its reply, no use_helper call.
        take = Cost(input=TOOLS.use_reply(entry.name, entry.signature))
        assert step.plovane.priced >= (look + take + seen + step.scratch).priced  # search + take + read + write
        return
    pytest.skip("no template was too far off")
