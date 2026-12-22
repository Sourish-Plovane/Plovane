"""v8 grid: every Plovane reading mode against both scratch agents, at 0/5/20% misses under both miss models.

Runs the existing pricing (``bench.Bench`` on generated realistic projects, ``real_repos.RealBench`` on the 12 real
repositories) unchanged; this file only loops over the settings and collects pooled savings. Nothing is tuned.

    python -m ml.evaluation.project_bench.grid --bench synthetic --scratch grep --part /tmp/part.json
    python -m ml.evaluation.project_bench.grid --merge part1.json part2.json ... --out results/v8_grid

Modes: ``outline`` (outline + read_lines), ``symbol`` (read_symbol), ``symbol_callers`` (read_symbol plus
find_callers; real repositories only: the generated projects have no add-parameter task, so ``bench.py`` has no
``--plovane-callers``). Miss models: ``v7d`` (``miss_recovery="baseline"``, ``miss_draw="task"``) and ``old``
(whole-file recovery, one draw stream). At 0% misses the two models are identical, so it is run once.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

TURNS = 3
MISS_RATES = (0.0, 0.05, 0.2)
MISS_MODELS = {"v7d": {"miss_recovery": "baseline", "miss_draw": "task"},
               "old": {"miss_recovery": "whole", "miss_draw": "stream"}}
MODES = {"outline": {"symbol": False, "callers": False}, "symbol": {"symbol": True, "callers": False},
         "symbol_callers": {"symbol": True, "callers": True}}
OUTLINE_PY = Path(__file__).resolve().parents[2] / "serving" / "outline.py"


# Input: bench_kind (str)
# Output: list[dict[str, Any]]
# Processing: The grid's settings for one bench: each mode (callers only on real repositories), each miss rate, and at a non-zero rate each miss model.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def settings(bench_kind: str) -> list[dict[str, Any]]:
    out = []
    for mode, opts in MODES.items():
        if opts["callers"] and bench_kind != "real":
            continue
        for rate in MISS_RATES:
            for model in (("none",) if not rate else tuple(MISS_MODELS)):
                out.append({"mode": mode, "miss_rate": rate, "miss_model": model})
    return out


# Input: none
# Output: str
# Processing: The md5 of ml/serving/outline.py, recorded before and after a run (another agent may edit it).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def outline_version() -> str:
    return hashlib.md5(OUTLINE_PY.read_bytes()).hexdigest()


# Input: scratch (str), setting (dict), engine, tools
# Output: Bench
# Processing: A Bench for one grid cell: small files read whole up to 80 lines, 3 turns, the cell's mode, miss rate and model.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def make_bench(scratch: str, setting: dict, engine, tools):
    from ml.evaluation.project_bench.bench import Bench

    model = MISS_MODELS.get(setting["miss_model"], {})
    return Bench(engine, tools, small_file_lines=80, scratch=scratch, turns=TURNS, miss_rate=setting["miss_rate"],
                 symbol=MODES[setting["mode"]]["symbol"], **model)


# Input: scratch (str), projects_dir (Path)
# Output: list[dict]
# Processing: Price the 18 realistic generated projects (3 languages, 3 sizes, seeds 1-2) under every synthetic cell; searches and test verdicts are shared across cells, as bench.py shares them across reading rules.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def run_synthetic(scratch: str, projects_dir: Path) -> list[dict]:
    from ml.evaluation.project_bench.bench import LANGUAGES, PHASES, SIZES, generate, summarise
    from ml.evaluation.token_savings import OUTPUT_PRICE_RATIO, Tools, load_counter
    from ml.serving.engine import get_engine

    os.environ.setdefault("PLOVANE_LIVE_GITHUB", "0")
    count, tokenizer = load_counter()
    engine, tools = get_engine(), Tools(count)
    projects = [(generate(language, size, seed, projects_dir, profile="realistic"), seed)
                for size in SIZES for language in LANGUAGES for seed in (1, 2)]
    rows, shared = [], None
    for setting in settings("synthetic"):
        started, before = time.time(), outline_version()
        bench = make_bench(scratch, setting, engine, tools)
        if shared:
            bench.searches, bench.verdicts = shared.searches, shared.verdicts
        shared = bench
        reports = [bench.run(project, seed) for project, seed in projects]
        summary = summarise(reports, bench, {"tokenizer": tokenizer, "output_price_ratio": OUTPUT_PRICE_RATIO})
        rows.append({"bench": "synthetic", "split": "all", "scratch": scratch, **setting,
                     "pooled": summary["overall_pooled"], "mean": summary["overall"], "misses": bench.misses,
                     "projects": len(reports), "outline_md5": [before, outline_version()],
                     "seconds": round(time.time() - started)})
        print(json.dumps({k: rows[-1][k] for k in ("scratch", "mode", "miss_rate", "miss_model", "misses")}
                         | {"everything_pooled": rows[-1]["pooled"]["everything"]}), flush=True)
    assert set(PHASES) <= set(rows[0]["pooled"])
    return rows


# Input: scratch (str), repos_dir (Path)
# Output: list[dict]
# Processing: Price the 12 real repositories (seeds 1-2, 30 tasks each) under every real cell, pooled per split (dev, held-out) as real_repos.summarise groups them.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def run_real(scratch: str, repos_dir: Path) -> list[dict]:
    from ml.evaluation.project_bench.real_repos import RealBench, copy_repo, split, summarise, working_dir
    from ml.evaluation.token_savings import Tools, load_counter

    groups = split()
    names = groups["dev"] + groups["held-out"]
    repos_dir = repos_dir.resolve()
    repos_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        copy_repo(name, repos_dir)
    count, _ = load_counter()
    tools = Tools(count)
    rows = []
    with working_dir(repos_dir):
        for setting in settings("real"):
            started, before = time.time(), outline_version()
            bench = make_bench(scratch, setting, None, tools)
            real = RealBench(bench, callers=MODES[setting["mode"]]["callers"])
            by_repo = {name: [t for seed in (1, 2) for t in real.run(name, Path(name), seed)] for name in names}
            summary = summarise(by_repo, groups)
            for group in ("dev", "held-out"):
                g = summary["groups"][group]
                rows.append({"bench": "real", "split": group, "scratch": scratch, **setting, "pooled": g["pooled"],
                             "mean": g["mean"], "unlocated": g["unlocated"], "tasks": g["tasks"],
                             "misses": bench.misses, "outline_md5": [before, outline_version()],
                             "seconds": round(time.time() - started)})
            print(json.dumps({k: rows[-1][k] for k in ("scratch", "mode", "miss_rate", "miss_model", "misses")}
                             | {g: summary["groups"][g]["pooled"]["all"] for g in ("dev", "held-out")}), flush=True)
    return rows


# Input: rows (list[dict])
# Output: str
# Processing: REPORT.md: one table per bench and scratch agent, a row per mode and miss setting, pooled saving of all tasks per split.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def markdown(rows: list[dict]) -> str:
    lines = ["# v8 grid: pooled saving, all tasks (saved = 1 - plovane/scratch; negative = Plovane cost more)", "",
             f"{TURNS} turns per task in both arms; small files (80 lines or fewer) read whole. Miss models: v7d = "
             "grep-first recovery, per-task draws; old = whole-file recovery, one draw stream.", ""]
    md5s = sorted({m for r in rows for m in r["outline_md5"]})
    lines += [f"ml/serving/outline.py md5 seen during the runs: {', '.join(md5s)}", ""]
    for bench, key in (("synthetic", "everything"), ("real", "all")):
        for scratch in ("whole", "grep"):
            chosen = [r for r in rows if r["bench"] == bench and r["scratch"] == scratch]
            if not chosen:
                continue
            splits = sorted({r["split"] for r in chosen}, key=lambda s: ("dev", "held-out", "all").index(s))
            lines += [f"## {bench}, scratch = {scratch}", "",
                      "| mode | misses | model | " + " | ".join(splits) + " | Plovane misses |",
                      "|---|---|---|" + "---|" * len(splits) + "---|"]
            seen = []
            for r in chosen:
                cell = (r["mode"], r["miss_rate"], r["miss_model"])
                if cell in seen:
                    continue
                seen.append(cell)
                same = {s["split"]: s for s in chosen if (s["mode"], s["miss_rate"], s["miss_model"]) == cell}
                lines.append(f"| {r['mode']} | {round(100 * r['miss_rate'])}% | {r['miss_model']} | " +
                             " | ".join(f"{same[s]['pooled'][key]}%" for s in splits) + f" | {r['misses']} |")
            lines.append("")
    return "\n".join(lines)


# Input: argv (list[str] | None)
# Output: None
# Processing: CLI: run one bench and scratch agent into a part file, or merge part files into summary.json and REPORT.md.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="v8 grid over reading modes, scratch agents and miss models.")
    parser.add_argument("--bench", choices=("synthetic", "real"))
    parser.add_argument("--scratch", choices=("whole", "grep"))
    parser.add_argument("--work", help="where generated projects or copied repositories go")
    parser.add_argument("--part", help="part file to write")
    parser.add_argument("--merge", nargs="+", help="part files to merge")
    parser.add_argument("--out", default="ml/evaluation/project_bench/results/v8_grid")
    args = parser.parse_args(argv)
    if args.merge:
        rows = [r for p in args.merge for r in json.loads(Path(p).read_text())]
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        meta = {"turns": TURNS, "small_file_lines": 80, "miss_rates": MISS_RATES, "miss_models": MISS_MODELS,
                "modes": MODES, "synthetic": "18 realistic projects (python/javascript/typescript x small/medium/large x "
                                             "seeds 1-2); no dev/held-out split is defined for them",
                "real": "12 repositories, split as real_repos.split(); seeds 1-2, 30 tasks each"}
        (out / "summary.json").write_text(json.dumps({**meta, "rows": rows}, indent=2))
        (out / "REPORT.md").write_text(markdown(rows))
        print(markdown(rows))
        return
    run = run_synthetic if args.bench == "synthetic" else run_real
    rows = run(args.scratch, Path(args.work))
    Path(args.part).write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
