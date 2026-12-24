# v8 grid: pooled saving, all tasks (saved = 1 - plovane/scratch; negative = Plovane cost more)

3 turns per task in both arms; small files (80 lines or fewer) read whole. Miss models: v7d = grep-first recovery, per-task draws; old = whole-file recovery, one draw stream.

ml/serving/outline.py md5 seen during the runs: d887f156938ca284fd4504c952a72a93 (commit 56a91f6: TS enums/namespaces, more JS/TS members, Python defs under if/try). A first launch on the earlier working-tree outline (md5 15eff590...) was stopped when that commit landed and every cell was re-run; every row here was priced with d887f156 at its start and end.

Command: `python -m ml.evaluation.project_bench.grid --bench {synthetic,real} --scratch {whole,grep} --work DIR --part FILE`, then `--merge`. Synthetic = 18 realistic generated projects (no dev/held-out split is defined for them; column "all", phase "everything"). Real = 12 repositories, dev / held-out as real_repos.split(), seeds 1-2, 30 tasks each (column per split, all task kinds). Modes: outline = outline + read_lines; symbol = read_symbol; symbol_callers = read_symbol + find_callers (real only: bench.py has no add-parameter task, so `--plovane-callers` exists only in real_repos.py and was not ported). `--miss-recovery` and `--miss-draw` were ported to bench.py (tested in ml/tests/test_project_bench_misses.py; defaults unchanged).

Reproduces: real grep symbol_callers 20% v7d = 21.6 / 30.0 and old = -50.4 / -37.4 (v7d table: 21.6 / 30.0, -50.5 / -37.5); synthetic grep symbol 0% = 6.5 (v6 pooled 6.5). The 7 cells that finished on the earlier outline before the restart came out identical on the committed one (real repos have no TypeScript; generated projects define no functions under if/try). Plovane misses are counted over both real splits together. Whole-file scratch is also charged 3 turns (v7's +70.4% whole-file figure used 1 turn).


## synthetic, scratch = whole

| mode | misses | model | all | Plovane misses |
|---|---|---|---|---|
| outline | 0% | none | 38.8% | 0 |
| outline | 5% | v7d | 37.6% | 31 |
| outline | 5% | old | 37.0% | 40 |
| outline | 20% | v7d | 33.2% | 148 |
| outline | 20% | old | 33.0% | 145 |
| symbol | 0% | none | 42.7% | 0 |
| symbol | 5% | v7d | 41.5% | 31 |
| symbol | 5% | old | 40.9% | 40 |
| symbol | 20% | v7d | 37.1% | 148 |
| symbol | 20% | old | 36.9% | 145 |

## synthetic, scratch = grep

| mode | misses | model | all | Plovane misses |
|---|---|---|---|---|
| outline | 0% | none | 0.1% | 0 |
| outline | 5% | v7d | -0.2% | 31 |
| outline | 5% | old | -2.8% | 40 |
| outline | 20% | v7d | -1.6% | 148 |
| outline | 20% | old | -9.2% | 145 |
| symbol | 0% | none | 6.5% | 0 |
| symbol | 5% | v7d | 6.2% | 31 |
| symbol | 5% | old | 3.5% | 40 |
| symbol | 20% | v7d | 4.8% | 148 |
| symbol | 20% | old | -2.8% | 145 |

## real, scratch = whole

| mode | misses | model | dev | held-out | Plovane misses |
|---|---|---|---|---|---|
| outline | 0% | none | 80.6% | 80.7% | 0 |
| outline | 5% | v7d | 77.0% | 77.3% | 26 |
| outline | 5% | old | 76.9% | 76.2% | 40 |
| outline | 20% | v7d | 61.6% | 62.0% | 151 |
| outline | 20% | old | 64.5% | 63.7% | 137 |
| symbol | 0% | none | 86.2% | 85.7% | 0 |
| symbol | 5% | v7d | 82.6% | 82.3% | 26 |
| symbol | 5% | old | 82.5% | 81.2% | 40 |
| symbol | 20% | v7d | 67.1% | 66.9% | 151 |
| symbol | 20% | old | 70.1% | 68.7% | 137 |
| symbol_callers | 0% | none | 87.1% | 87.4% | 0 |
| symbol_callers | 5% | v7d | 83.5% | 84.0% | 26 |
| symbol_callers | 5% | old | 83.4% | 82.9% | 40 |
| symbol_callers | 20% | v7d | 68.0% | 68.6% | 151 |
| symbol_callers | 20% | old | 71.0% | 70.3% | 137 |

## real, scratch = grep

| mode | misses | model | dev | held-out | Plovane misses |
|---|---|---|---|---|---|
| outline | 0% | none | -0.3% | 10.6% | 0 |
| outline | 5% | v7d | -2.2% | 8.6% | 26 |
| outline | 5% | old | -19.6% | -10.1% | 40 |
| outline | 20% | v7d | -11.9% | -0.9% | 151 |
| outline | 20% | old | -83.9% | -68.3% | 137 |
| symbol | 0% | none | 28.6% | 33.7% | 0 |
| symbol | 5% | v7d | 26.7% | 31.7% | 26 |
| symbol | 5% | old | 9.3% | 13.0% | 40 |
| symbol | 20% | v7d | 17.0% | 22.2% | 151 |
| symbol | 20% | old | -55.1% | -45.2% | 137 |
| symbol_callers | 0% | none | 33.2% | 41.5% | 0 |
| symbol_callers | 5% | v7d | 31.3% | 39.4% | 26 |
| symbol_callers | 5% | old | 13.9% | 20.7% | 40 |
| symbol_callers | 20% | v7d | 21.6% | 30.0% | 151 |
| symbol_callers | 20% | old | -50.4% | -37.4% | 137 |
