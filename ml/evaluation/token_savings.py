"""How many tokens the library saves an agent, measured, not assumed.

Two experiments, both against the real recommender:

1. Gold tasks. For each labelled query (ml/data/queries.jsonl) the agent
   needs one function. Without the library it writes the function: its
   tokens are output. With the library it searches (brief results are input),
   and if the right entry is in the top k it calls use_helper (a few output
   tokens); if not, it pays for the search and then writes the function anyway.

2. Real projects. For every function in a project's source files, the
   project-level cost of writing it is its tokens. A function the library
   already holds (embedding similarity at or above SAME_THRESHOLD) is taken
   with one search plus one use_helper instead. Projects the library was
   harvested from must not be measured: ``library_sources`` lists them.

Output tokens are priced at OUTPUT_PRICE_RATIO input tokens (Claude's list
prices: $15 vs $3 per million on Sonnet, $75 vs $15 on Opus), so the report
gives raw tokens and price-weighted tokens side by side.

    python -m ml.evaluation.token_savings --gold 120 --project api=/path/to/repo ...
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from ml.config import DATA_DIR

OUTPUT_PRICE_RATIO = 5.0
from ml.serving.outline import LANGUAGES as OUTLINE_LANGUAGES

SOURCE_SUFFIXES = set(OUTLINE_LANGUAGES)
"""Every file type the outline reads (Python, JS/TS, C/C++/CUDA, Java, C#, Dart, Go, Rust, Kotlin, Swift, Scala,
PHP, Ruby, Lua)."""
GREP_LINES = 100
"""Most matching lines a grep reply carries (content mode, line numbers on)."""
READ_WINDOW = 80
"""Lines a careful agent reads at a time from where grep says a definition starts."""
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "dist", "build", ".venv", "venv", "tests", "test",
             ".next", "vendor", "third_party", "site-packages"}


# Input: none
# Output: tuple[Callable[[str], int], str]
# Processing: A real code tokenizer when one is cached locally, else a characters-per-token estimate; returns it and its name.
# Changed by: Claude Code
# Date: 2026-12-15
def load_counter() -> tuple[Callable[[str], int], str]:
    try:
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        return (lambda text: len(enc.encode(text, disallowed_special=()))), "tiktoken cl100k_base"
    except Exception:
        pass
    try:
        from transformers import AutoTokenizer

        tok = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-Coder-7B-Instruct", local_files_only=True)
        return (lambda text: len(tok.encode(text, add_special_tokens=False))), "Qwen2.5-Coder BPE"
    except Exception:
        return (lambda text: max(1, round(len(text) / 3.5))), "estimate: 3.5 characters per token"


@dataclass
class Cost:
    """Tokens one approach spends on one task."""

    input: int = 0
    output: int = 0

    # Input: none
    # Output: int
    # Processing: Input plus output tokens.
    # Changed by: Claude Code
    # Date: 2026-12-15
    @property
    def total(self) -> int:
        return self.input + self.output

    # Input: none
    # Output: float
    # Processing: Tokens weighted by price: output counts OUTPUT_PRICE_RATIO times.
    # Changed by: Claude Code
    # Date: 2026-12-15
    @property
    def priced(self) -> float:
        return self.input + OUTPUT_PRICE_RATIO * self.output

    # Input: other (Cost)
    # Output: Cost
    # Processing: Sum of two costs.
    # Changed by: Claude Code
    # Date: 2026-12-15
    def __add__(self, other: "Cost") -> "Cost":
        return Cost(self.input + other.input, self.output + other.output)


@dataclass
class TaskResult:
    """One task, both ways."""

    task: str
    language: str
    hit: bool
    rank: int | None
    scratch: Cost
    library: Cost
    group: str = ""
    seconds: float = 0.0
    known: Cost | None = None  # navigation only: the agent knew the name and called read_symbol
    grep: Cost | None = None  # navigation only: no library, name known: grep for it, then read a window from there
    valid: bool | None = None  # navigation only: the outline's line range starts at the name and ends the block
    lines: int = 0  # gold only: length of the helper the task asks for


@dataclass
class Tools:
    """Measured token sizes of the agent's tool calls, for one tokenizer."""

    count: Callable[[str], int]

    # Input: query (str), language (str)
    # Output: int
    # Processing: Output tokens of a search_helpers call.
    # Changed by: Claude Code
    # Date: 2026-12-15
    def search_call(self, query: str, language: str) -> int:
        return self.count(json.dumps({"name": "search_helpers", "input": {"query": query, "language": language}}))

    # Input: block_id (str), path (str)
    # Output: int
    # Processing: Output tokens of a use_helper call.
    # Changed by: Claude Code
    # Date: 2026-12-15
    def use_call(self, block_id: str, path: str = "src/utils.py") -> int:
        return self.count(json.dumps({"name": "use_helper", "input": {"block_id": block_id, "path": path}}))

    # Input: name (str), signature (str | None)
    # Output: int
    # Processing: Input tokens of a use_helper reply.
    # Changed by: Claude Code
    # Date: 2026-12-15
    def use_reply(self, name: str, signature: str | None) -> int:
        return self.count(json.dumps({"ok": True, "inserted": True, "name": name, "signature": signature,
                                      "file": "src/utils.py", "lines_added": 20, "license": "MIT"}))


# Input: entry_code (str), envelope (dict), gold_id (str), query (str), language (str), tools (Tools), k (int)
# Output: tuple[bool, int | None, Cost, Cost]
# Processing: Cost of one task written from scratch and with the library, from the real search reply.
# Changed by: Claude Code
# Date: 2026-12-15
def price_task(entry_code: str, envelope: dict[str, Any], gold_id: str, query: str, language: str,
               tools: Tools, k: int) -> tuple[bool, int | None, Cost, Cost]:
    scratch = Cost(output=tools.count(entry_code))
    ids = [r.get("block_id") or r["id"] for r in envelope["data"]["recommendations"]][:k]
    rank = ids.index(gold_id) + 1 if gold_id in ids else None
    library = Cost(input=tools.count(json.dumps(envelope)), output=tools.search_call(query, language))
    if rank is not None:
        top = envelope["data"]["recommendations"][rank - 1]
        library = library + Cost(input=tools.use_reply(top.get("name") or top["use"], top.get("signature")),
                                 output=tools.use_call(gold_id))
    else:
        library = library + scratch
    return rank is not None, rank, scratch, library


# Input: engine, rows (list[dict]), tools (Tools), k (int), brief (bool)
# Output: list[TaskResult]
# Processing: Run every gold query through the real search and price it both ways.
# Changed by: Claude Code
# Date: 2026-12-15
def gold_tasks(engine, rows: list[dict], tools: Tools, *, k: int = 5, brief: bool = True) -> list[TaskResult]:
    results = []
    for row in rows:
        entry = engine.by_id.get(row["entry_id"])
        if entry is None:
            continue
        started = time.time()
        envelope = engine.search(row["query"], language=row["language"], k=k, brief=brief)
        hit, rank, scratch, library = price_task(entry.code, envelope, entry.id, row["query"],
                                                 row["language"], tools, k)
        results.append(TaskResult(task=row["query"], language=row["language"], hit=hit, rank=rank,
                                  scratch=scratch, library=library, group=entry.category,
                                  seconds=round(time.time() - started, 2),
                                  lines=len(entry.code.strip().splitlines())))
    return results


SW = "actions_starter-workflows:"
FA = "fastapi_full-stack-fastapi-template:"
TEMPLATE_TASKS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("CI that runs pytest and flake8 on every push for a Python app", "yaml", (SW + "python-app.yml", SW + "python-package.yml")),
    ("build and test a Node.js project on several Node versions in CI", "yaml", (SW + "node.js.yml",)),
    ("publish my Python package to PyPI when I create a release", "yaml", (SW + "python-publish.yml",)),
    ("publish an npm package when a release is made", "yaml", (SW + "npm-publish.yml", SW + "npm-publish-github-packages.yml")),
    ("build a Docker image in CI on every push", "yaml", (SW + "docker-image.yml", SW + "docker-publish.yml")),
    ("run CodeQL code scanning on pull requests", "yaml", (SW + "codeql.yml",)),
    ("deploy a Next.js site to GitHub Pages", "yaml", (SW + "nextjs.yml",)),
    ("build and test a Go module in CI", "yaml", (SW + "go.yml",)),
    ("cargo build and cargo test a Rust crate on push", "yaml", (SW + "rust.yml",)),
    ("build a Java project with Maven in CI", "yaml", (SW + "maven.yml",)),
    ("lint Python code with pylint on every push", "yaml", (SW + "pylint.yml",)),
    ("deploy a container to Google Cloud Run from CI", "yaml", (SW + "google-cloudrun-docker.yml", SW + "google-cloudrun-source.yml")),
    ("review dependency changes on pull requests", "yaml", (SW + "dependency-review.yml",)),
    ("deploy a static HTML site to GitHub Pages", "yaml", (SW + "static.yml",)),
    ("docker compose with postgres, adminer and a backend service", "yaml", (FA + "compose.yml", FA + "compose.override.yml")),
    ("Dockerfile for a Python FastAPI backend", "dockerfile", (FA + "backend/Dockerfile",)),
)
"""Write-a-config-file tasks, phrased as a person would ask, with every library template that does the job."""


# Input: engine, tools (Tools), k (int)
# Output: list[TaskResult]
# Processing: Price each config-file task: write the file by hand, or search and use_helper a template.
# Changed by: Claude Code
# Date: 2026-12-16
def template_tasks(engine, tools: Tools, *, k: int = 3) -> list[TaskResult]:
    results = []
    for query, language, accepted in TEMPLATE_TASKS:
        entries = [engine.by_id[i] for i in accepted if i in engine.by_id]
        if not entries:
            continue
        started = time.time()
        envelope = engine.search(query, language=language, k=k, brief=True)
        ids = [r.get("block_id") or r["id"] for r in envelope["data"]["recommendations"]][:k]
        found = next((i for i in ids if i in accepted), entries[0].id)
        entry = engine.by_id[found]
        hit, rank, scratch, library = price_task(entry.code, envelope, found, query, language, tools, k)
        results.append(TaskResult(task=query, language=language, hit=hit, rank=rank, scratch=scratch,
                                  library=library, group="config-template", seconds=round(time.time() - started, 2),
                                  lines=len(entry.code.strip().splitlines())))
    return results


# Input: root (Path)
# Output: list[Path]
# Processing: The project's own source files, skipping tests, builds and vendored code.
# Changed by: Claude Code
# Date: 2026-12-15
def source_files(root: Path) -> list[Path]:
    files = []
    for path in sorted(root.rglob("*")):
        if path.suffix not in SOURCE_SUFFIXES or not path.is_file():
            continue
        if any(part in SKIP_DIRS or part.startswith(".") for part in path.relative_to(root).parts[:-1]):
            continue
        if path.stat().st_size > 400_000 or path.name.endswith((".min.js", ".d.ts")):
            continue
        files.append(path)
    return files


@dataclass
class ProjectResult:
    """One real project: what writing it costs, both ways."""

    name: str
    files: int
    functions: int
    reused: int
    scratch: Cost = field(default_factory=Cost)
    library: Cost = field(default_factory=Cost)
    reused_names: list[str] = field(default_factory=list)


# Input: engine, name (str), root (Path), tools (Tools), threshold (float)
# Output: ProjectResult
# Processing: Price writing a whole project from scratch against taking what the library already holds.
# Changed by: Claude Code
# Date: 2026-12-15
def project(engine, name: str, root: Path, tools: Tools, *, threshold: float) -> ProjectResult:
    from ml.ingest.extract import extract
    from ml.serving.engine import brief_envelope

    result = ProjectResult(name=name, files=0, functions=0, reused=0)
    for path in source_files(root):
        source = path.read_text(errors="replace")
        report = engine.check_file(source, str(path))
        if "error" in report:
            continue
        result.files += 1
        file_cost = tools.count(source)
        result.scratch = result.scratch + Cost(output=file_cost)
        units = {u.name: u for u in extract(source, str(path)) if not u.is_template}
        saved_output = 0
        extra = Cost()
        for fn in report["functions"]:
            result.functions += 1
            best = fn.get("best_match")
            unit = units.get(fn["name"])
            if not best or unit is None or best["similarity"] < threshold:
                continue
            body = tools.count(unit.code)
            # The agent finds it by describing it: one brief search reply carrying it.
            query = (unit.docstring or "").splitlines()[0] if unit.docstring else fn["name"]
            reply = {"ok": True, "data": {"recommendations": [best]}}
            look = Cost(input=tools.count(json.dumps(brief_envelope(reply))) * 3,
                        output=tools.search_call(query, report["language"]))
            take = Cost(input=tools.use_reply(best["name"], best.get("signature")),
                        output=tools.use_call(best["block_id"]))
            if (look + take).priced >= OUTPUT_PRICE_RATIO * body:
                continue
            saved_output += body
            extra = extra + look + take
            result.reused += 1
            result.reused_names.append(f"{path.name}:{fn['name']} -> {best['block_id']}")
        result.library = result.library + Cost(output=file_cost - saved_output) + extra
    return result


# Input: outline (dict[str, Any])
# Output: list[dict[str, Any]]
# Processing: Every definition in a file outline, class members included.
# Changed by: Claude Code
# Date: 2026-12-15
def definitions(outline: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for item in outline.get("items", []):
        out.append(item)
        out.extend(item.get("members", []))
    return out


# Input: name (str), path (Path), lines (list[int]), text (list[str]), every_file (list), root (Path), tools (Tools)
# Output: Cost
# Processing: The no-library way to reach a known function: grep the project for its name, then read windows from its first line.
# Changed by: Claude Code
# Date: 2026-12-16
def grep_and_read(name: str, path: Path, lines: list[int], text: list[str], every_file: list, root: Path,
                  tools: Tools) -> Cost:
    import re

    word = re.compile(rf"\b{re.escape(name)}\b")
    hits = [f"{p.relative_to(root)}:{n}:{line.strip()[:200]}" for p, body in every_file
            for n, line in enumerate(body, 1) if word.search(line)][:GREP_LINES]
    grep_call = tools.count(json.dumps({"name": "Grep", "input": {"pattern": name, "path": str(root), "-n": True,
                                                                  "output_mode": "content"}}))
    start, end = lines
    reads = max(1, -(-(end - start + 1) // READ_WINDOW))  # windows needed to reach the end of the definition
    window = "\n".join(text[start - 1:start - 1 + reads * READ_WINDOW])
    read_calls = reads * tools.count(json.dumps({"name": "Read", "input": {"file_path": str(path), "offset": start,
                                                                            "limit": READ_WINDOW}}))
    return Cost(input=tools.count("\n".join(hits)) + tools.count(window), output=grep_call + read_calls)


# Input: item (dict[str, Any]), text (list[str]), language (str)
# Output: bool
# Processing: Whether an outline range looks right: its first line names the definition and its last line closes it.
# Changed by: Claude Code
# Date: 2026-12-16
def span_ok(item: dict[str, Any], text: list[str], language: str) -> bool:
    from ml.serving.outline import symbol_name

    start, end = item["lines"]
    if language == "python":
        return True  # ranges come from the Python parser itself
    if not (1 <= start <= end <= len(text)):
        return False
    head = " ".join(text[start - 1:start + 2])  # a signature may wrap onto the next lines
    last = text[end - 1].strip()
    closes = last.startswith(("}", "end")) or last.endswith(("}", "};", "end", ";")) or start == end
    return symbol_name(item["sig"]) in head and closes


# Input: name (str), root (Path), tools (Tools), per_project (int), seed (int)
# Output: list[TaskResult]
# Processing: Price "change one existing function" tasks: whole-file read against outline plus that function's lines.
# Changed by: Claude Code
# Date: 2026-12-15
def navigation(name: str, root: Path, tools: Tools, *, per_project: int = 40, seed: int = 0) -> list[TaskResult]:
    from ml.serving.outline import outline_file, outline_text, read_lines, symbol_name

    targets = []
    for path in source_files(root):
        outline = outline_file(path)
        for item in definitions(outline):
            start, end = item["lines"]
            if end - start >= 4 and not item["sig"].startswith(("class ", "type ")):
                targets.append((path, outline, item))
    random.Random(seed).shuffle(targets)
    texts = {path: path.read_text(errors="replace").splitlines() for path in {t[0] for t in targets[:per_project]}}
    every_file = [(p, p.read_text(errors="replace").splitlines()) for p in source_files(root)]
    results = []
    for path, outline, item in targets[:per_project]:
        source = path.read_text(errors="replace")
        part = read_lines(path, *item["lines"])
        edit = tools.count(part["code"])  # the agent writes the changed function back: same both ways
        read_call = tools.count(json.dumps({"name": "Read", "input": {"file_path": str(path)}}))
        scratch = Cost(input=tools.count(source), output=read_call + edit)
        outline_call = tools.count(json.dumps({"name": "outline_code", "input": {"path": str(path)}}))
        lines_call = tools.count(json.dumps({"name": "read_lines", "input": {
            "path": str(path), "start": item["lines"][0], "end": item["lines"][1]}}))
        library = Cost(input=tools.count(json.dumps({"outline": outline_text(outline)})) + tools.count(json.dumps(part)),
                       output=outline_call + lines_call + edit)
        symbol_call = tools.count(json.dumps({"name": "read_symbol", "input": {
            "path": str(path), "name": symbol_name(item["sig"])}}))
        known = Cost(input=tools.count(json.dumps(part)), output=symbol_call + edit)
        grep = grep_and_read(symbol_name(item["sig"]), path, item["lines"], texts[path], every_file, root, tools) \
            + Cost(output=edit)
        results.append(TaskResult(task=f"{path.name}:{item['sig'][:60]}", language=outline["language"],
                                  hit=True, rank=None, scratch=scratch, library=library, group=name,
                                  known=known, grep=grep, valid=span_ok(item, texts[path], outline["language"])))
    return results


# Input: tasks (list[TaskResult])
# Output: str
# Processing: The language most of a project's tasks are in.
# Changed by: Claude Code
# Date: 2026-12-15
def main_language(tasks: list[TaskResult]) -> str:
    return statistics.mode(t.language for t in tasks)


# Input: costs (Iterable[tuple[Cost, Cost]])
# Output: dict[str, float]
# Processing: Total and price-weighted savings of library over scratch, in percent.
# Changed by: Claude Code
# Date: 2026-12-15
def savings(costs: Iterable[tuple[Cost, Cost]]) -> dict[str, float]:
    scratch = library = Cost()
    for s, lib in costs:
        scratch, library = scratch + s, library + lib
    pct = lambda a, b: round(100 * (1 - b / a), 1) if a else 0.0
    return {
        "scratch_tokens": scratch.total, "library_tokens": library.total,
        "saved_tokens_pct": pct(scratch.total, library.total),
        "saved_priced_pct": pct(scratch.priced, library.priced),
        "scratch_output": scratch.output, "library_output": library.output,
        "saved_output_pct": pct(scratch.output, library.output),
    }


POLICY_LINES = (10, 15, 20, 30)
"""Line counts for the "search only for helpers longer than N lines" policy the MCP instructions give agents."""


# Input: results (list[TaskResult])
# Output: dict[str, Any]
# Processing: Summary of the gold-task experiment, overall and by language and category.
# Changed by: Claude Code
# Date: 2026-12-15
def summarise_gold(results: list[TaskResult]) -> dict[str, Any]:
    if not results:
        return {}
    by = lambda key: {
        value: {"tasks": len(group), "hit_rate": round(sum(r.hit for r in group) / len(group), 3),
                **savings((r.scratch, r.library) for r in group)}
        for value in sorted({key(r) for r in results})
        for group in [[r for r in results if key(r) == value]]
    }
    per_task = [100 * (1 - r.library.priced / r.scratch.priced) for r in results if r.scratch.priced]
    return {
        "tasks": len(results),
        "hit_rate_at_k": round(sum(r.hit for r in results) / len(results), 3),
        "hit_rate_at_1": round(sum(r.rank == 1 for r in results) / len(results), 3),
        "median_task_saving_priced_pct": round(statistics.median(per_task), 1),
        "mean_seconds_per_search": round(statistics.mean(r.seconds for r in results), 2),
        **savings((r.scratch, r.library) for r in results),
        "by_language": by(lambda r: r.language),
        "by_category": by(lambda r: r.group),
        "search_only_above": {
            str(n): {"tasks_searched": sum(r.lines > n for r in results),
                     **savings((r.scratch, r.library if r.lines > n else r.scratch) for r in results)}
            for n in POLICY_LINES
        },
    }


# Input: argv (list[str] | None)
# Output: None
# Processing: Command line: run the experiments and write a JSON report.
# Changed by: Claude Code
# Date: 2026-12-15
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--gold", type=int, default=0, help="how many gold queries to run (0 = none)")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--full", action="store_true", help="search replies carry code (the old default)")
    parser.add_argument("--project", action="append", default=[], help="name=path of a real project")
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--write", action="store_true", help="price writing each project with library reuse")
    parser.add_argument("--templates", action="store_true", help="price writing config files (CI, Docker) from templates")
    parser.add_argument("--nav", type=int, default=0, help="edit-a-function tasks per project (0 = none)")
    parser.add_argument("--out", default="token_savings.json")
    args = parser.parse_args(argv)

    from ml.serving.engine import SAME_THRESHOLD, get_engine

    count, tokenizer = load_counter()
    tools = Tools(count)
    engine = get_engine() if (args.gold or args.write or args.templates) else None
    report: dict[str, Any] = {"tokenizer": tokenizer, "output_price_ratio": OUTPUT_PRICE_RATIO,
                              "k": args.k, "brief": not args.full, "library_size": len(engine.entries) if engine else None}
    if args.templates:
        results = template_tasks(engine, tools, k=args.k)
        report["templates"] = {"tasks": len(results), "hit_rate_at_k": round(sum(r.hit for r in results) / max(1, len(results)), 3),
                               **savings((r.scratch, r.library) for r in results)}
        report["template_tasks"] = [asdict(r) for r in results]
    if args.gold:
        rows = [json.loads(line) for line in (DATA_DIR / "queries.jsonl").open()]
        random.Random(0).shuffle(rows)
        results = gold_tasks(engine, rows[: args.gold], tools, k=args.k, brief=not args.full)
        report["gold"] = summarise_gold(results)
        report["gold_tasks"] = [asdict(r) for r in results]
    projects = []
    nav: list[TaskResult] = []
    for spec in args.project:
        name, _, path = spec.partition("=")
        if args.nav:
            nav.extend(navigation(name, Path(path).expanduser(), tools, per_project=args.nav))
        if not args.write:
            continue
        res = project(engine, name, Path(path).expanduser(), tools,
                      threshold=args.threshold or SAME_THRESHOLD)
        projects.append({"name": res.name, "files": res.files, "functions": res.functions,
                         "reused": res.reused, **savings([(res.scratch, res.library)]),
                         "reused_examples": res.reused_names[:15]})
        print(json.dumps({k: v for k, v in projects[-1].items() if k != "reused_examples"}), flush=True)
    if nav:
        by_project = {}
        for task in nav:
            by_project.setdefault(task.group, []).append(task)
        report["navigation"] = {
            "tasks": len(nav), **savings((t.scratch, t.library) for t in nav),
            "by_project": {k: {"tasks": len(v), "language": main_language(v),
                               **savings((t.scratch, t.library) for t in v),
                               "known_name": savings((t.scratch, t.known) for t in v)}
                           for k, v in by_project.items()},
            "projects_mean_saved_priced_pct": round(statistics.mean(
                savings((t.scratch, t.library) for t in v)["saved_priced_pct"] for v in by_project.values()), 1),
            "known_name": {
                **savings((t.scratch, t.known) for t in nav),
                "projects_mean_saved_priced_pct": round(statistics.mean(
                    savings((t.scratch, t.known) for t in v)["saved_priced_pct"] for v in by_project.values()), 1),
            },
            "by_language": {lang: {"projects": len(groups), "mean_saved_priced_pct": round(statistics.mean(
                                savings((t.scratch, t.library) for t in g)["saved_priced_pct"] for g in groups), 1),
                                "known_name_mean_saved_priced_pct": round(statistics.mean(
                                savings((t.scratch, t.known) for t in g)["saved_priced_pct"] for g in groups), 1)}
                            for lang in sorted({main_language(v) for v in by_project.values()})
                            for groups in [[v for v in by_project.values() if main_language(v) == lang]]},
        }
    if projects:
        report["projects"] = projects
        report["projects_mean_saved_priced_pct"] = round(
            statistics.mean(p["saved_priced_pct"] for p in projects), 1)
    Path(args.out).write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k not in ("gold_tasks", "projects", "template_tasks")}, indent=2))


if __name__ == "__main__":
    main()
