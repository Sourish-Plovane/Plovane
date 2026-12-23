# v8.1 re-run (2026-12-22) of the v8 grid: pooled saving, all tasks (saved = 1 - plovane/scratch; negative = Plovane cost more)

3 turns per task in both arms; small files (80 lines or fewer) read whole. Miss models: v7d = grep-first recovery, per-task draws; old = whole-file recovery, one draw stream.

ml/serving/outline.py md5 seen during the runs: 1060379a7b4a4d5ae97d2f32982959a4, 4906f8790412b7dd014aa2199d2e8b1c, 9d7a5fe8ef475ea5089ab3f31269d83f, d887f156938ca284fd4504c952a72a93

## synthetic, scratch = whole

| mode | misses | model | all | Plovane misses |
|---|---|---|---|---|
| outline | 0% | none | 38.8% | 0 |
| outline | 5% | v7d | 37.6% | 31 |
| outline | 5% | old | 36.9% | 40 |
| outline | 20% | v7d | 33.2% | 148 |
| outline | 20% | old | 33.0% | 145 |
| symbol | 0% | none | 42.6% | 0 |
| symbol | 5% | v7d | 41.5% | 31 |
| symbol | 5% | old | 40.8% | 40 |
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
| symbol | 5% | v7d | 6.1% | 31 |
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

## v8.1 re-run notes (2026-12-22)

Same driver and settings as v8 (grid.py unchanged; no flag tuned, held-out not looked at before the run). No paid AI (API keys unset), PLOVANE_LIVE_GITHUB=0.
Code since v8 (b61f352): commits touched only ml/serving/llm.py (keys) and ml/evaluation/whiteboard_accuracy; ml/serving/outline.py has an uncommitted working-tree edit (md5 9d7a5fe8..., was d887f156... in v8) that was being changed during the first launch (5 md5s seen).
The synthetic parts were then re-run with outline.py stable at 9d7a5fe8 for every cell; this summary uses that re-run plus the real-repo parts.

Result: 65 of 80 rows identical to v8 in every field (all 60 real-repo rows: dev and held-out, every mode and miss model). The 15 synthetic rows that differ move by 0.1-0.2 points in a phase column and at most 0.1 in the headline "everything" column (4 cells, all -0.1); per-cell comparison in compare_v8.json.

Cause of the synthetic drift: measurement, not code and not randomness. read_lines/read_symbol replies carry the absolute file path ("file": ...) and bench.py counts their tokens, so the Plovane side costs slightly more when the --work folder path is longer (same project, two folders: +27 input tokens per read_lines step, scratch side unchanged). Checks: the same cell run alone in a short folder reproduces v8 exactly on the current outline.py under PYTHONHASHSEED 0-7; library search replies are identical across fresh engine loads; generated projects are byte-identical apart from the root path in plovane-bench.json. Real repos are priced from inside the repo folder (relative paths), so they are unaffected.
