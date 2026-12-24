"""Price building and then maintaining a whole generated project, written from scratch or with Plovane.

The agent is replayed, not run: every step is priced from the real files, the real library search and the
real outline, so the benchmark costs nothing and gives the same answer every time. Two ways of working:

**Scratch.** Each file is its own task. The agent reads every file it builds on in full, then writes the
new file. Helpers and config files are written by hand. Later changes read whole files.

**Plovane.** For files it builds on, the agent reads the outline (signatures with line ranges), and reads in
full only the files whose details it needs (a model's fields). It follows the server's instructions: only for a
general-purpose helper whose own version would be over ``MIN_LINES`` (about 15) lines does it search the library,
passing that length as own_lines; when the advice is "use" it takes the result with use_helper, and **the taken code must pass the helper's tests as it is**, run for real
(:mod:`verify`). If it fails, the agent paid for the search and the attempt, and writes the helper anyway.
For a CI workflow, Dockerfile or compose file over ``CONFIG_MIN_LINES`` lines (the server's number for configs) it
searches for a template (also passing own_lines). On "check" it reads the template (get_helper); on "use" the template lands in the file and it
reads the file. Having seen it, it either edits it into the project's file (each Edit quotes the old lines and writes
the new ones) and keeps it, or, when that costs more than typing the file, writes the file itself: either way it has
paid for the search and the read. Later changes read an outline and the lines of
the functions they change.

Tokens are priced as in the published study: output costs OUTPUT_PRICE_RATIO times input.

Opt-in stress options (results v5; all off by default, so v1-v4 reproduce exactly):

- ``--scratch grep``: a stronger scratch agent, as Claude Code works. To change a known function it greps the file for
  the name (``grep -n``: the call out, the matching lines in) and reads windows of ``READ_WINDOW`` lines from where the
  definition starts (Read with offset/limit); for a file it only builds on it greps the definition lines (a
  poor man's outline, without line ranges). Files of ``READ_WINDOW`` lines or fewer are read whole. Within one task it
  never reads a file twice.
- ``--turns N``: a task takes N turns, and everything read is re-sent as input on each later turn, so each read
  token is charged ``N - 1`` more times, in both arms alike (full input price: no prompt-caching discount).
- ``--plovane-symbol``: the task names the function (the grep agent above relies on that), so the Plovane agent does
  what the server says for a known name: read_symbol(path, name), not outline + read_lines.
- ``--miss-rate P``: the Plovane agent's read_lines is wrong with probability P (seeded by ``--miss-seed``): it
  paid for the wrong lines, then reads the whole file.
- ``miss_recovery="baseline"`` (``--miss-recovery``, real_v4; default ``"whole"`` keeps v5-v7c): after a miss the Plovane
  agent recovers the way the scratch agent reads the same function (``scratch_read``: grep and windows under
  ``--scratch grep``, the whole file otherwise), not by always reading the whole file.
- ``miss_draw="task"`` (``--miss-draw``, real_v4; default ``"stream"`` keeps v5-v7c): the k-th targeted read of a task
  misses by a draw keyed on (miss seed, task key, k), set by the caller in ``miss_task``, so the same tasks miss under
  every flag set and code version; ``"stream"`` takes the next number of one seeded stream per project, so one extra
  or one fewer targeted read anywhere reshuffles every later miss.

    python -m ml.evaluation.project_bench.bench --sizes small medium large --seeds 1 2 --out results/
"""

from __future__ import annotations

import difflib
import json
import os
import random
import statistics
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ml.evaluation.project_bench.catalog import BY_KEY, reference
from ml.evaluation.project_bench.generator import LANGUAGES, PROFILES, SIZES, FileSpec, Project, generate
from ml.evaluation.project_bench.verify import check
from ml.evaluation.token_savings import GREP_LINES, OUTPUT_PRICE_RATIO, READ_WINDOW, Cost, Tools, load_counter
from ml.serving.decision import TEMPLATE_MIN_LINES

MIN_LINES = 15
"""The server's stated rule (backend/mcp_server/server.py instructions): search only before writing a general-purpose
function "that would take you more than about 15 lines"; write tiny functions yourself, as a search costs more
than they do. A helper is searched for only when its hand-written version has more than this many non-blank lines.
Taken from the server's guidance, not tuned on the benchmark's results."""
CONFIG_MIN_LINES = TEMPLATE_MIN_LINES - 1
"""Config files at or under this many non-blank lines are typed without searching, as the server says
(backend/mcp_server/server.py: "Type it yourself if it would be under about {TEMPLATE_MIN_LINES} lines"). The number
comes from ml.serving.decision, derived from token costs: the search, use_helper, reading the template and Edits that
quote and rewrite its project-specific lines cost more than typing a file this short, even when the template is
right. (Before v3 the bench used the helpers' 15 lines; the server then gave no number for configs.)"""
TEST_RUN_TOKENS = 60
"""Tokens of one extra test run and reading its failure, paid only when a taken helper fails."""
EDIT_TASKS = 30
"""Maintenance tasks per project."""
TURNS_PER_TASK = 3
"""Turns of one task under ``--turns`` in results v5: look (read what is needed), change (Edit or Write), check
(run the tests). An assumption, not measured; the same for both arms."""
MISS_RATE = 0.2
"""Chance that the Plovane agent's first read_lines misses, under ``--miss-rate`` in results v5. The navigation study
(ml/evaluation/study_2026_12/data/nav_results.json) found the symbol in 1718 of 1725 tasks (0.4% misses), but that is
the tool resolving a name it was given, not an agent choosing the right lines from an outline, so the conservative
20% is used instead."""

DEFINITION_PATTERN = r"^\s*(export |async |static )*(def|class|function|interface|type) "
"""What the grep-first scratch agent searches a file for to see its definitions (charged as the call's text)."""

CONFIG_QUERIES = {
    ("python", ".github/workflows/ci.yml"): ("CI that runs pytest and flake8 on every push for a Python app", "yaml"),
    ("javascript", ".github/workflows/ci.yml"): ("build and test a Node.js project on several Node versions in CI", "yaml"),
    ("typescript", ".github/workflows/ci.yml"): ("build and test a Node.js project on several Node versions in CI", "yaml"),
    ("python", "Dockerfile"): ("Dockerfile for a Python web backend", "dockerfile"),
    ("javascript", "Dockerfile"): ("Dockerfile for a Node.js web server", "dockerfile"),
    ("typescript", "Dockerfile"): ("Dockerfile for a Node.js web server", "dockerfile"),
    ("python", "docker-compose.yml"): ("docker compose with postgres, adminer and a backend service", "yaml"),
    ("javascript", "docker-compose.yml"): ("docker compose with postgres, adminer and a backend service", "yaml"),
    ("typescript", "docker-compose.yml"): ("docker compose with postgres, adminer and a backend service", "yaml"),
}
"""Config files the agent looks for a template for, and how it asks."""


@dataclass
class Step:
    """One priced step of building or changing the project."""

    phase: str  # config | helper | code | edit | add-field | add-endpoint
    path: str
    scratch: Cost
    plovane: Cost
    note: str = ""


@dataclass
class ProjectReport:
    """Every step of one project, and their totals."""

    name: str
    language: str
    size: str
    files: int
    lines: int
    steps: list[Step] = field(default_factory=list)

    # Input: phases (tuple[str, ...] | None)
    # Output: dict[str, Any]
    # Processing: Totals and the priced saving for some phases (all when None).
    # Changed by: Claude Code
    # Date: 2026-12-21
    def totals(self, phases: tuple[str, ...] | None = None) -> dict[str, Any]:
        chosen = [s for s in self.steps if phases is None or s.phase in phases]
        scratch = sum((s.scratch for s in chosen), Cost())
        plovane = sum((s.plovane for s in chosen), Cost())
        saved = 100 * (1 - plovane.priced / scratch.priced) if scratch.priced else 0.0
        return {"steps": len(chosen), "scratch_priced": round(scratch.priced), "plovane_priced": round(plovane.priced),
                "scratch_tokens": scratch.total, "plovane_tokens": plovane.total, "saved_priced_pct": round(saved, 1)}


class Bench:
    """Prices projects against one library engine, caching searches and test runs across projects."""

    # Input: engine, tools (Tools), small_file_lines (int), scratch (str), turns (int), miss_rate (float), miss_seed (int), symbol (bool), miss_recovery (str), miss_draw (str)
    # Output: None
    # Processing: Keep the engine, the token counter, the small-file rule, the v5 stress options, the real_v4 miss model options and empty caches.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, engine, tools: Tools, small_file_lines: int = 0, scratch: str = "whole", turns: int = 1,
                 miss_rate: float = 0.0, miss_seed: int = 0, symbol: bool = False, miss_recovery: str = "whole",
                 miss_draw: str = "stream"):
        if miss_recovery not in ("whole", "baseline") or miss_draw not in ("stream", "task"):
            raise ValueError(f"unknown miss model: {miss_recovery}, {miss_draw}")
        self.miss_recovery = miss_recovery  # "whole" (v5-v7c): a miss reads the whole file; "baseline": as scratch reads it
        self.miss_draw = miss_draw  # "stream" (v5-v7c): one seeded stream per project; "task": keyed on miss_task
        self.miss_task: str | None = None  # the task being priced, set by the caller under miss_draw="task"
        self.miss_index = 0  # targeted reads drawn so far in that task
        self.engine = engine
        self.scratch_mode = scratch  # "whole" (v1-v4) or "grep" (grep, then windows; remembers files within a task)
        self.turns = turns  # turns per task: what is read is re-sent turns - 1 more times (1 = not charged, v1-v4)
        self.miss_rate, self.miss_seed = miss_rate, miss_seed
        self.symbol = symbol  # the task names the function: Plovane calls read_symbol instead of outline + read_lines
        self.miss_rng = random.Random(f"miss:{miss_seed}")
        self.misses = 0
        self.small = small_file_lines  # files this short are read whole instead of outlined (0 = never)
        self.tools = tools
        self.searches: dict[tuple[str, str, int | None], dict] = {}
        self.verdicts: dict[tuple[str, str, str], dict] = {}
        self.helper_log: list[dict] = []

    # Input: query (str), language (str), own_lines (int | None)
    # Output: dict
    # Processing: The search_helpers reply (results and advice, weighed against an own_lines-long own version) for a query, cached.
    # Changed by: Claude
    # Date: 2026-12-21
    def search(self, query: str, language: str, own_lines: int | None = None) -> dict:
        key = (query, language, own_lines)
        if key not in self.searches and hasattr(self.engine, "search_helpers"):  # a stand-in engine (tests)
            self.searches[key] = self.engine.search_helpers(query, language)
        if key not in self.searches:
            from ml.serving import federated

            # What search_helpers returns (results plus data.advice), without the live GitHub look.
            self.searches[key] = federated.search(query, language=language, k=3, online=False, own_lines=own_lines,
                                                  engine=self.engine)
        return self.searches[key]

    # Input: text (str)
    # Output: int
    # Processing: Tokens in a text.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def n(self, text: str) -> int:
        return self.tools.count(text)

    # Input: name (str), **inputs
    # Output: int
    # Processing: Output tokens of one tool call.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def call(self, name: str, **inputs) -> int:
        return self.n(json.dumps({"name": name, "input": inputs}))

    # Input: root (Path), path (str)
    # Output: tuple[str, dict]
    # Processing: A file's text and its outline.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def file(self, root: Path, path: str) -> tuple[str, dict]:
        from ml.serving.outline import outline_file

        full = root / path
        return full.read_text(errors="replace"), outline_file(full)

    # Input: root (Path), path (str)
    # Output: Cost
    # Processing: Reading a whole file: the Read call out, the file in.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def read_whole(self, root: Path, path: str) -> Cost:
        text = (root / path).read_text(errors="replace")
        return Cost(input=self.n(text), output=self.call("Read", file_path=path))

    # Input: root (Path), path (str)
    # Output: Cost
    # Processing: Reading a file's outline: the outline_code call out, the outline in.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def read_outline(self, root: Path, path: str) -> Cost:
        from ml.serving.outline import outline_text

        text, outline = self.file(root, path)
        if not outline.get("items") or self.is_small(text):
            return self.read_whole(root, path)  # nothing to outline (a config, a test of top-level calls): read it
        return Cost(input=self.n(json.dumps({"outline": outline_text(outline)})), output=self.call("outline_code", path=path))

    # Input: text (str)
    # Output: bool
    # Processing: Whether the small-file rule says to read this file whole.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def is_small(self, text: str) -> bool:
        return bool(self.small) and len(text.splitlines()) <= self.small

    # Input: root (Path), path (str), lines (list[int]), name (str)
    # Output: Cost
    # Processing: Reading what a change needs: the outline and the changed lines (read_symbol when the task names the function and --plovane-symbol is on), or the whole file if small.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def read_for_change(self, root: Path, path: str, lines: list[int], name: str = "") -> Cost:
        if self.is_small((root / path).read_text(errors="replace")):
            return self.read_whole(root, path)
        if self.symbol and name:
            return self.read_named(root, path, lines, name)
        return self.read_outline(root, path) + self.read_part(root, path, lines, name)

    # Input: root (Path), path (str), lines (list[int]), name (str)
    # Output: Cost
    # Processing: read_symbol(path, name); if it returns another definition of that name, read_lines of the right one after it.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def read_named(self, root: Path, path: str, lines: list[int], name: str) -> Cost:
        from ml.serving.outline import read_symbol

        reply = read_symbol(root / path, name)
        cost = Cost(input=self.n(json.dumps(reply)), output=self.n(json.dumps({"name": "read_symbol", "input": {"path": path, "name": name}})))
        if [reply.get("start"), reply.get("end")] != list(lines):
            return cost + self.read_part(root, path, lines, name)  # the name was ambiguous: read the right lines too
        return cost + self.missed(root, path, lines, name)

    # Input: root (Path), path (str), lines (list[int] | None), name (str)
    # Output: Cost
    # Processing: Under --miss-rate, whether this targeted read missed (miss_draw): if so, the recovery's cost (miss_recovery: the whole file, or the scratch agent's read of the same lines).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def missed(self, root: Path, path: str, lines: list[int] | None = None, name: str = "") -> Cost:
        if not self.miss_rate:
            return Cost()
        if self.miss_draw == "task" and self.miss_task is not None:
            draw = random.Random(f"miss:{self.miss_seed}:{self.miss_task}:{self.miss_index}").random()
            self.miss_index += 1
        else:
            draw = self.miss_rng.random()
        if draw >= self.miss_rate:
            return Cost()
        self.misses += 1
        if self.miss_recovery == "baseline" and lines:
            # The agent falls back to what the grep-first (or whole-file) baseline does for the same function: it
            # already knows the name, so it greps it and reads windows from the definition, as scratch_read prices.
            return self.scratch_read(root, path, None, list(lines), name.split(".")[-1])
        return self.read_whole(root, path)

    # Input: root (Path), path (str), lines (list[int]), name (str)
    # Output: Cost
    # Processing: Reading some lines of a file with read_lines, plus a miss's recovery (name: the function, for a grep-first recovery).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def read_part(self, root: Path, path: str, lines: list[int], name: str = "") -> Cost:
        from ml.serving.outline import read_lines

        part = read_lines(root / path, *lines)
        cost = Cost(input=self.n(json.dumps(part)), output=self.call("read_lines", path=path, start=lines[0], end=lines[1]))
        return cost + self.missed(root, path, lines, name)  # a miss: these were the wrong lines (same size), then the recovery

    # Input: root (Path), path (str), seen (set[str] | None), lines (list[int] | None), name (str)
    # Output: Cost
    # Processing: How the scratch agent reads a file: whole (v1-v4), or with --scratch grep a definition grep or grep-and-window, nothing if read earlier in the task.
    # Changed by: Claude
    # Date: 2026-12-21
    def scratch_read(self, root: Path, path: str, seen: set[str] | None = None, lines: list[int] | None = None,
                     name: str = "") -> Cost:
        if self.scratch_mode != "grep":
            return self.read_whole(root, path)
        if seen is not None:
            if path in seen:
                return Cost()  # already in context this task
            seen.add(path)
        text = (root / path).read_text(errors="replace").splitlines()
        if len(text) <= READ_WINDOW:
            return self.read_whole(root, path)  # a window would be the whole file
        if lines is None:
            return self.grep_definitions(root, path, text)
        return self.grep_window(path, text, lines, name)

    # Input: path (str), text (list[str]), lines (list[int]), name (str)
    # Output: Cost
    # Processing: grep -n the file for a function's name, then Read windows of READ_WINDOW lines from where it starts to its end.
    # Changed by: Claude
    # Date: 2026-12-21
    def grep_window(self, path: str, text: list[str], lines: list[int], name: str) -> Cost:
        import re

        word = re.compile(rf"\b{re.escape(name)}\b") if name else None
        hits = [f"{n}:{line.strip()[:200]}" for n, line in enumerate(text, 1) if word and word.search(line)][:GREP_LINES]
        grep = self.call("Grep", pattern=name, path=path, **{"-n": True}, output_mode="content")
        start, end = lines
        reads = max(1, -(-(end - start + 1) // READ_WINDOW))
        window = "\n".join(text[start - 1:start - 1 + reads * READ_WINDOW])
        read = reads * self.call("Read", file_path=path, offset=start, limit=READ_WINDOW)
        return Cost(input=self.n("\n".join(hits)) + self.n(window), output=grep + read)

    # Input: root (Path), path (str), text (list[str])
    # Output: Cost
    # Processing: grep -n a file for its definition lines (each definition's first line, no ranges), or read it whole when it has none.
    # Changed by: Claude
    # Date: 2026-12-21
    def grep_definitions(self, root: Path, path: str, text: list[str]) -> Cost:
        from ml.evaluation.token_savings import definitions

        _, outline = self.file(root, path)
        starts = sorted({item["lines"][0] for item in definitions(outline)})
        if not starts:
            return self.read_whole(root, path)
        hits = [f"{n}:{text[n - 1].strip()[:200]}" for n in starts if n <= len(text)]
        grep = self.call("Grep", pattern=DEFINITION_PATTERN, path=path, **{"-n": True}, output_mode="content")
        return Cost(input=self.n("\n".join(hits)), output=grep)

    # Input: step (Step)
    # Output: Step
    # Processing: Charge both arms for re-sending what they read on each later turn of the task (turns - 1 times its input).
    # Changed by: Claude
    # Date: 2026-12-21
    def with_context(self, step: Step) -> Step:
        if self.turns > 1:
            extra = self.turns - 1
            step.scratch = step.scratch + Cost(input=extra * step.scratch.input)
            step.plovane = step.plovane + Cost(input=extra * step.plovane.input)
        return step

    # ------------------------------------------------------------ build

    # Input: project (Project), spec (FileSpec)
    # Output: Step
    # Processing: Price writing one ordinary file: read what it builds on, write it.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def code_step(self, project: Project, spec: FileSpec) -> Step:
        root = Path(project.root)
        text = (root / spec.path).read_text(errors="replace")
        write = Cost(output=self.n(text))
        scratch, plovane = write, write
        seen: set[str] = set()
        for dep in spec.deps:
            scratch = scratch + (self.read_whole(root, dep) if dep in spec.detail_deps
                                 else self.scratch_read(root, dep, seen))
            plovane = plovane + (self.read_whole(root, dep) if dep in spec.detail_deps else self.read_outline(root, dep))
        return Step("code", spec.path, scratch, plovane)

    # Input: project (Project), spec (FileSpec)
    # Output: Step
    # Processing: Price one helper file: write it by hand, or search, take, test, and fall back to writing.
    # Changed by: Claude
    # Date: 2026-12-21
    def helper_step(self, project: Project, spec: FileSpec) -> Step:
        helper = BY_KEY[spec.helper]
        language = project.language
        code, name = reference(helper, language)
        text = (Path(project.root) / spec.path).read_text(errors="replace")
        if spec.lines:  # realistic profile: the helper shares a utility module; writing it is writing its own lines
            text = "\n".join(text.splitlines()[spec.lines[0] - 1:spec.lines[1]]) + "\n"
        write = Cost(output=self.n(text))
        lines = len([line for line in code.splitlines() if line.strip()])
        if lines <= MIN_LINES:  # the server says: write tiny functions yourself, a search costs more
            return Step("helper", spec.path, write, write, note="short: written by hand")
        reply = self.search(helper.query, language, own_lines=lines)
        recs = reply.get("data", {}).get("recommendations", [])
        # search_helpers with path: a "use" is written into the file in the same call (data.written).
        look = Cost(input=self.n(json.dumps(reply)),
                    output=self.call("search_helpers", query=helper.query, language=language, path=spec.path,
                                     own_lines=lines))
        top = recs[0] if recs else None
        record = {"helper": helper.key, "language": language, "top": top.get("id") if top else None,
                  "fit": top.get("fit") if top else None}
        oracle = False
        for rank, rec in enumerate(recs[:3]):
            entry = self.engine.by_id.get(rec.get("block_id") or rec.get("id"))
            verdict = self.verdict(entry, helper, language) if entry else {"ok": False, "why": "unknown id"}
            if rank == 0:
                record["passes"] = verdict["ok"]
                record["why"] = verdict.get("why", "")
            oracle = oracle or verdict["ok"]
        record["any_top3_passes"] = oracle
        self.helper_log.append(record)
        advice = reply.get("data", {}).get("advice") or {}
        record["advice"] = advice.get("do")
        entry = self.engine.by_id.get(advice.get("id")) if advice.get("id") else None
        if advice.get("do") not in ("use", "check") or entry is None:
            return Step("helper", spec.path, write, look + write, note=f"advice {advice.get('do')}: wrote it")
        verdict = self.verdict(entry, helper, language)
        record["advised_passes"] = verdict["ok"]
        if advice["do"] == "use":
            written = Cost(input=self.tools.use_reply(entry.name, entry.signature))  # data.written, same call
            if verdict["ok"]:
                return Step("helper", spec.path, write, look + written, note=f"use: reused {entry.id}")
            # The project's tests run either way; a failing helper costs one extra run and reading the failure.
            tested = Cost(input=TEST_RUN_TOKENS // 2, output=TEST_RUN_TOKENS // 2)
            return Step("helper", spec.path, write, look + written + tested + write,
                        note=f"use: took {entry.id}, failed its tests ({verdict.get('why', '')[:80]}): wrote it")
        read = Cost(input=self.n(entry.code), output=self.call("get_helper", block_id=entry.id))
        if verdict["ok"]:
            take = Cost(input=self.tools.use_reply(entry.name, entry.signature), output=self.tools.use_call(entry.id, spec.path))
            return Step("helper", spec.path, write, look + read + take, note=f"check: kept {entry.id}")
        return Step("helper", spec.path, write, look + read + write, note=f"check: read {entry.id}, not right: wrote it")

    # Input: entry (Entry), helper (Helper), language (str)
    # Output: dict
    # Processing: Whether a library entry passes a helper's tests (cached).
    # Changed by: Claude Code
    # Date: 2026-12-21
    def verdict(self, entry, helper, language: str) -> dict:
        key = (entry.id, helper.key, language)
        if key not in self.verdicts:
            run_as = language if entry.language in ("javascript", "typescript") and language != "python" else entry.language
            if (language == "python") != (entry.language == "python"):
                self.verdicts[key] = {"ok": False, "why": f"wrong language ({entry.language})"}
            else:
                self.verdicts[key] = check(entry.code, entry.name, run_as, helper.cases)
        return self.verdicts[key]

    # Input: project (Project), spec (FileSpec)
    # Output: Step
    # Processing: Price one config file as an agent does it: write it, or search, read the template (get_helper or the file use_helper wrote), then edit it or rewrite it, whichever is cheaper.
    # Changed by: Claude
    # Date: 2026-12-21
    def config_step(self, project: Project, spec: FileSpec) -> Step:
        text = (Path(project.root) / spec.path).read_text(errors="replace")
        write = Cost(output=self.n(text))
        ask = CONFIG_QUERIES.get((project.language, spec.path))
        lines = len([line for line in text.splitlines() if line.strip()])
        if not ask:
            return Step("config", spec.path, write, write, note="written by hand")
        if lines <= CONFIG_MIN_LINES:  # tiny: typing it costs less than a search
            return Step("config", spec.path, write, write, note="short: written by hand")
        query, kind = ask
        reply = self.search(query, kind, own_lines=lines)
        # search_helpers with path, as for helpers: a "use" is written into the file in the same call.
        look = Cost(input=self.n(json.dumps(reply)),
                    output=self.call("search_helpers", query=query, language=kind, path=spec.path, own_lines=lines))
        advice = reply.get("data", {}).get("advice") or {}
        entry = self.engine.by_id.get(advice.get("id")) if advice.get("id") else None
        if advice.get("do") not in ("use", "check") or entry is None:
            return Step("config", spec.path, write, look + write, note=f"advice {advice.get('do')}: wrote it")
        taken = Cost(input=self.tools.use_reply(entry.name, entry.signature))  # data.written, or use_helper's reply
        if advice["do"] == "use":  # written into the file unseen: the agent reads what landed there
            seen = Cost(input=self.n(entry.code), output=self.call("Read", file_path=spec.path))
            before = look + taken + seen
            edit = self.adapt(entry.code, text, spec.path)
            if edit.priced <= write.priced:
                return Step("config", spec.path, write, before + edit, note=f"use: template {entry.id} edited")
            return Step("config", spec.path, write, before + write, note=f"use: template {entry.id} too far off: rewrote it")
        seen = Cost(input=self.n(entry.code), output=self.call("get_helper", block_id=entry.id))  # check: read it first
        edit = self.adapt(entry.code, text, spec.path)
        take = taken + Cost(output=self.tools.use_call(entry.id, spec.path))
        if (take + edit).priced <= write.priced:
            return Step("config", spec.path, write, look + seen + take + edit, note=f"check: template {entry.id} edited")
        return Step("config", spec.path, write, look + seen + write, note=f"check: read {entry.id}, too far off: wrote it")

    # Input: template (str), target (str), path (str)
    # Output: Cost
    # Processing: Output tokens of the Edit calls turning a template into the target file: per changed block (blank and comment lines kept), the old lines quoted and the new lines written.
    # Changed by: Claude
    # Date: 2026-12-21
    def adapt(self, template: str, target: str, path: str) -> Cost:
        # The template's blank and comment lines can stay as they are: only the lines that do something are edited.
        old = [line for line in template.splitlines() if line.strip() and not line.lstrip().startswith("#")]
        new = [line for line in target.splitlines() if line.strip()]
        matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
        out = 0
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "insert" and i1 > 0:  # Edit needs a line to anchor an insertion: quote the one before
                i1, j1 = i1 - 1, j1 - 1
            if tag != "equal":
                out += self.n(json.dumps({"name": "Edit", "input": {"file_path": path, "old_string": "\n".join(old[i1:i2]),
                                                                    "new_string": "\n".join(new[j1:j2])}}))
        return Cost(output=out)

    # ------------------------------------------------------------ maintain

    # Input: project (Project), rng (random.Random), task_key (str)
    # Output: list[Step]
    # Processing: Price EDIT_TASKS later changes: edit a function, add a field to an entity, add an endpoint; under miss_draw="task" each task's misses are keyed on task_key and its index.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def maintenance(self, project: Project, rng: random.Random, task_key: str = "") -> list[Step]:
        from ml.serving.outline import read_lines, symbol_name

        root = Path(project.root)
        by_role: dict[str, list[FileSpec]] = {}
        for spec in project.files:
            by_role.setdefault(spec.role, []).append(spec)
        steps = []
        kinds = ["edit"] * 3 + ["add-field", "add-endpoint"]
        editable = by_role["service"] + by_role["routes"] + by_role["model"] + by_role["shared"]
        if project.profile == "realistic":  # a change lands on a function, so files with more code get more changes
            everywhere = [(spec, item) for spec in editable + by_role["repository"]
                          for item in self.functions(root, spec.path)]
        for index in range(EDIT_TASKS):
            self.miss_task, self.miss_index = f"{task_key}:{index}", 0  # read only under miss_draw="task"
            kind = rng.choice(kinds)
            if kind == "edit":
                if project.profile == "realistic":
                    spec, item = rng.choice(everywhere)
                else:
                    spec = rng.choice(editable)
                    items = self.functions(root, spec.path)
                    if not items:
                        continue
                    item = rng.choice(items)
                change = Cost(output=self.n(read_lines(root / spec.path, *item["lines"])["code"]) + self.call("Edit", file_path=spec.path))
                scratch_read = self.scratch_read(root, spec.path, set(), item["lines"], symbol_name(item["sig"]))
                steps.append(Step("edit", spec.path, scratch_read + change,
                                  self.read_for_change(root, spec.path, item["lines"], symbol_name(item["sig"])) + change,
                                  note=item["sig"][:60]))
            elif kind == "add-field":
                entity = rng.choice(by_role["model"]).entity
                touched = [s for s in project.files if s.entity == entity and s.role in ("model", "service", "routes", "test")]
                scratch = plovane = Cost()
                seen: set[str] = set()
                for spec in touched:
                    # What changes: the model's class or field list, the service's prepare(), the test sample.
                    items = self.functions(root, spec.path)
                    target = self.pick(items, ("class ", "prepare", "FIELDS", "make", "validate")) if spec.role in ("model", "service") else None
                    text = (root / spec.path).read_text(errors="replace")
                    if spec.role == "routes":
                        part_cost, write = Cost(), 0  # routes pass every field through: read the outline only to check
                        plovane = plovane + self.read_outline(root, spec.path)
                        scratch = scratch + self.scratch_read(root, spec.path, seen)
                        continue
                    if target:
                        code = read_lines(root / spec.path, *target["lines"])["code"]
                        write = self.n(code) // 4 + self.call("Edit", file_path=spec.path)  # a few lines change
                        plovane = plovane + self.read_for_change(root, spec.path, target["lines"], symbol_name(target["sig"]))
                        scratch = scratch + self.scratch_read(root, spec.path, seen, target["lines"],
                                                              symbol_name(target["sig"]))
                    else:
                        write = self.n(text) // 8 + self.call("Edit", file_path=spec.path)
                        plovane = plovane + self.read_whole(root, spec.path)
                        scratch = scratch + (Cost() if spec.path in seen else self.read_whole(root, spec.path))
                        seen.add(spec.path)
                    scratch, plovane = scratch + Cost(output=write), plovane + Cost(output=write)
                steps.append(Step("add-field", entity, scratch, plovane, note=f"{len(touched)} files"))
            else:
                route = rng.choice(by_role["routes"])
                service = next(s for s in project.files if s.entity == route.entity and s.role == "service")
                items = self.functions(root, route.path)
                example = self.pick(items, ("create", "update")) or (items[0] if items else None)
                new_handler = self.n(read_lines(root / route.path, *example["lines"])["code"]) if example else 80
                svc_items = self.functions(root, service.path)
                svc_example = self.pick(svc_items, ("change", "create")) or (svc_items[0] if svc_items else None)
                new_rule = self.n(read_lines(root / service.path, *svc_example["lines"])["code"]) if svc_example else 80
                write = Cost(output=new_handler + new_rule + 2 * self.call("Edit", file_path=route.path))
                scratch = write
                for spec, ex in ((route, example), (service, svc_example)):
                    scratch = scratch + self.scratch_read(root, spec.path, set(), ex["lines"] if ex else None,
                                                          symbol_name(ex["sig"]) if ex else "")
                plovane = write
                plovane = plovane + (self.read_for_change(root, route.path, example["lines"], symbol_name(example["sig"])) if example
                                     else self.read_outline(root, route.path))
                plovane = plovane + (self.read_for_change(root, service.path, svc_example["lines"],
                                                           symbol_name(svc_example["sig"])) if svc_example
                                     else self.read_outline(root, service.path))
                steps.append(Step("add-endpoint", route.path, scratch, plovane))
        self.miss_task = None
        return steps

    # Input: root (Path), path (str)
    # Output: list[dict]
    # Processing: The definitions in a file worth changing (at least four lines), class members included.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def functions(self, root: Path, path: str) -> list[dict]:
        from ml.evaluation.token_savings import definitions

        _, outline = self.file(root, path)
        return [i for i in definitions(outline) if i["lines"][1] - i["lines"][0] >= 3]

    # Input: items (list[dict]), words (tuple[str, ...])
    # Output: dict | None
    # Processing: The first definition whose signature contains one of the words, in the words' order.
    # Changed by: Claude Code
    # Date: 2026-12-21
    @staticmethod
    def pick(items: list[dict], words: tuple[str, ...]) -> dict | None:
        for word in words:
            for item in items:
                if word in item["sig"]:
                    return item
        return None

    # ------------------------------------------------------------ whole project

    # Input: project (Project), seed (int)
    # Output: ProjectReport
    # Processing: Price building the project file by file, then maintaining it (maintenance tasks keyed on project and seed for per-task miss draws).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def run(self, project: Project, seed: int = 0) -> ProjectReport:
        root = Path(project.root)
        paths = dict.fromkeys(f.path for f in project.files)  # helpers sharing a utility module count it once
        lines = sum(len((root / path).read_text(errors="replace").splitlines()) for path in paths)
        report = ProjectReport(project.name, project.language, project.size, len(project.files), lines)
        self.miss_rng = random.Random(f"miss:{self.miss_seed}:{project.name}:{seed}")  # same draws in any project order
        for spec in project.files:
            if spec.role == "config":
                report.steps.append(self.config_step(project, spec))
            elif spec.role == "helper":
                report.steps.append(self.helper_step(project, spec))
            else:
                report.steps.append(self.code_step(project, spec))
        report.steps.extend(self.maintenance(project, random.Random(f"{project.name}:{seed}"), f"{project.name}:{seed}"))
        report.steps = [self.with_context(step) for step in report.steps]
        return report


PHASES = {"configs": ("config",), "helpers": ("helper",), "writing code": ("code",),
          "build total": ("config", "helper", "code"), "maintenance": ("edit", "add-field", "add-endpoint"),
          "everything": None}


# Input: reports (list[ProjectReport]), bench (Bench), meta (dict)
# Output: dict[str, Any]
# Processing: Per-project results, their mean and the pooled ratio (all tokens summed), by size and language, with the helper reuse log.
# Changed by: Claude
# Date: 2026-12-21
def summarise(reports: list[ProjectReport], bench: Bench, meta: dict) -> dict[str, Any]:
    projects = []
    for r in reports:
        projects.append({"name": r.name, "language": r.language, "size": r.size, "files": r.files, "lines": r.lines,
                         **{phase: r.totals(kinds) for phase, kinds in PHASES.items()}})
    grouped: dict[str, Any] = {}
    for label, key in (("by_size", "size"), ("by_language", "language")):
        out = {}
        for value in sorted({p[key] for p in projects}):
            chosen = [p for p in projects if p[key] == value]
            out[value] = {"projects": len(chosen), "mean_lines": round(statistics.mean(p["lines"] for p in chosen)),
                          **{phase: round(statistics.mean(p[phase]["saved_priced_pct"] for p in chosen), 1) for phase in PHASES}}
        grouped[label] = out
    log = bench.helper_log
    helpers = {
        "searched": len(log),
        "top_strong": sum(1 for h in log if h["fit"] == "strong"),
        "top_passes_tests": sum(1 for h in log if h.get("passes")),
        "strong_and_passes": sum(1 for h in log if h["fit"] == "strong" and h.get("passes")),
        "strong_but_fails": sum(1 for h in log if h["fit"] == "strong" and not h.get("passes")),
        "any_top3_passes": sum(1 for h in log if h.get("any_top3_passes")),
        "advice_use": sum(1 for h in log if h.get("advice") == "use"),
        "advice_use_passes": sum(1 for h in log if h.get("advice") == "use" and h.get("advised_passes")),
        "advice_check": sum(1 for h in log if h.get("advice") == "check"),
        "advice_check_passes": sum(1 for h in log if h.get("advice") == "check" and h.get("advised_passes")),
        "advice_write": sum(1 for h in log if h.get("advice") == "write"),
    }
    distinct = {}
    for h in log:
        distinct[(h["helper"], h["language"])] = h
    pooled = {}
    for phase in PHASES:  # all projects' tokens added up: large projects weigh more than in the per-project mean
        scratch = sum(p[phase]["scratch_priced"] for p in projects)
        plovane = sum(p[phase]["plovane_priced"] for p in projects)
        pooled[phase] = round(100 * (1 - plovane / scratch), 1) if scratch else 0.0
    return {**meta, "projects": projects, **grouped,
            "overall": {phase: round(statistics.mean(p[phase]["saved_priced_pct"] for p in projects), 1) for phase in PHASES},
            "overall_pooled": pooled,
            "helper_reuse": helpers,
            "helper_reuse_distinct": sorted(distinct.values(), key=lambda h: (h["language"], h["helper"]))}


# Input: summary (dict)
# Output: str
# Processing: A short Markdown report of the results, the pooled ratio under the per-project mean.
# Changed by: Claude
# Date: 2026-12-21
def markdown(summary: dict) -> str:
    lines = ["# Project benchmark: building and maintaining whole projects", "",
             f"{len(summary['projects'])} generated projects, tokenizer {summary['tokenizer']}, output priced "
             f"{summary['output_price_ratio']}x input. Saved = price-weighted tokens saved by working with Plovane.", "",
             "| | " + " | ".join(PHASES) + " |", "|---|" + "---|" * len(PHASES)]
    for label in ("by_size", "by_language"):
        for value, row in summary[label].items():
            lines.append(f"| {value} ({row['projects']}, ~{row['mean_lines']} lines) | " +
                         " | ".join(f"{row[p]}%" for p in PHASES) + " |")
    lines.append("| **all** | " + " | ".join(f"**{summary['overall'][p]}%**" for p in PHASES) + " |")
    if summary.get("overall_pooled"):
        lines.append("| all, pooled tokens | " + " | ".join(f"{summary['overall_pooled'][p]}%" for p in PHASES) + " |")
    h = summary["helper_reuse"]
    lines += ["", f"Helper searches: {h['searched']}. Advice: use {h['advice_use']} (passed the helper's tests "
              f"{h['advice_use_passes']}), check {h['advice_check']} (passed {h['advice_check_passes']}), write "
              f"{h['advice_write']}. Top result a strong fit {h['top_strong']} times, of which {h['strong_and_passes']} "
              f"passed; some top-3 result passes {h['any_top3_passes']}.", ""]
    return "\n".join(lines)


# Input: argv (list[str] | None)
# Output: None
# Processing: CLI: generate projects, price them, write JSON and Markdown results (miss-model flags as real_repos.py).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Price building and maintaining generated projects.")
    parser.add_argument("--languages", nargs="+", default=list(LANGUAGES))
    parser.add_argument("--sizes", nargs="+", default=list(SIZES))
    parser.add_argument("--seeds", nargs="+", type=int, default=[1])
    parser.add_argument("--projects", default="generated_projects", help="where to write the generated projects")
    parser.add_argument("--out", default="ml/evaluation/project_bench/results")
    parser.add_argument("--small-file-lines", nargs="+", type=int, default=[0, 150],
                        help="policies to compare: read files up to this many lines whole (0 = always outline)")
    parser.add_argument("--profile", choices=PROFILES, default="default",
                        help="default: every file short (results v1-v3); realistic: file lengths as measured in real "
                             "projects (results v4)")
    parser.add_argument("--scratch", choices=("whole", "grep"), default="whole",
                        help="scratch agent: whole = reads whole files (v1-v4); grep = greps, reads windows, remembers "
                             "files within a task (v5)")
    parser.add_argument("--turns", type=int, default=1,
                        help=f"turns per task; what is read is re-sent each later turn, both arms (v5 uses {TURNS_PER_TASK})")
    parser.add_argument("--miss-rate", type=float, default=0.0,
                        help=f"chance Plovane's read_lines misses and it reads the whole file (v5 uses {MISS_RATE})")
    parser.add_argument("--miss-seed", type=int, default=0)
    parser.add_argument("--miss-recovery", choices=("whole", "baseline"), default="whole",
                        help="after a miss: reread the whole file (v5-v7c) or read the function as the scratch agent does (v7d)")
    parser.add_argument("--miss-draw", choices=("stream", "task"), default="stream",
                        help="miss draws: one stream per project and seed (v5-v7c) or keyed per maintenance task and read (v7d)")
    parser.add_argument("--plovane-symbol", action="store_true",
                        help="the task names the function (as --scratch grep assumes): Plovane calls read_symbol, as the "
                             "server instructs, instead of outline + read_lines (v5)")
    args = parser.parse_args(argv)
    os.environ.setdefault("PLOVANE_LIVE_GITHUB", "0")  # no live GitHub fallback: the library alone, repeatable

    from ml.serving.engine import get_engine

    count, tokenizer = load_counter()
    engine, tools = get_engine(), Tools(count)
    projects = [(generate(language, size, seed, Path(args.projects), profile=args.profile), seed)
                for size in args.sizes for language in args.languages for seed in args.seeds]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    shared: Bench | None = None
    report_md = []
    for small in args.small_file_lines:
        bench = Bench(engine, tools, small_file_lines=small, scratch=args.scratch, turns=args.turns,
                      miss_rate=args.miss_rate, miss_seed=args.miss_seed, symbol=args.plovane_symbol,
                      miss_recovery=args.miss_recovery, miss_draw=args.miss_draw)
        if shared:  # same searches and test verdicts: only the reading rule changes
            bench.searches, bench.verdicts = shared.searches, shared.verdicts
        shared = bench
        reports = []
        started = time.time()
        for project, seed in projects:
            report = bench.run(project, seed)
            reports.append(report)
            print(json.dumps({"small_file_lines": small, "project": report.name, "lines": report.lines,
                              "build": report.totals(PHASES["build total"])["saved_priced_pct"],
                              "maintenance": report.totals(PHASES["maintenance"])["saved_priced_pct"],
                              "everything": report.totals()["saved_priced_pct"]}), flush=True)
        summary = summarise(reports, bench, {"tokenizer": tokenizer, "output_price_ratio": OUTPUT_PRICE_RATIO,
                                             "min_lines": MIN_LINES, "config_min_lines": CONFIG_MIN_LINES,
                                             "edit_tasks": EDIT_TASKS, "profile": args.profile,
                                             "small_file_lines": small, "seconds": round(time.time() - started),
                                             **({"scratch": args.scratch, "turns": args.turns, "miss_rate": args.miss_rate,
                                                 "miss_seed": args.miss_seed, "plovane_misses": bench.misses,
                                                 "plovane_symbol": args.plovane_symbol,
                                                 **({"miss_recovery": args.miss_recovery, "miss_draw": args.miss_draw}
                                                    if (args.miss_recovery, args.miss_draw) != ("whole", "stream") else {})}
                                                if (args.scratch, args.turns, args.miss_rate, args.plovane_symbol)
                                                != ("whole", 1, 0.0, False) else {})})
        tag = f"small{small}"
        (out / f"summary_{tag}.json").write_text(json.dumps(summary, indent=2))
        (out / f"steps_{tag}.json").write_text(json.dumps([{"project": r.name, "steps": [asdict(s) for s in r.steps]}
                                                            for r in reports]))
        report_md.append(f"## Small files read whole: {'never' if not small else f'up to {small} lines'}\n\n" + markdown(summary))
    (out / "REPORT.md").write_text("\n".join(report_md))
    print("\n".join(report_md))


if __name__ == "__main__":
    main()
