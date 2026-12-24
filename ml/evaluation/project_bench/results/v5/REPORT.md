# Project benchmark v5: stress tests of the v4 result

18 realistic-profile projects (same as v4), small files read whole up to 80 lines. Saved = 1 - plovane/scratch: **negative means Plovane cost more**. See ../README.md (v5) for the assumptions.

| run | flags | writing code | build total | maintenance | everything (mean) | everything (pooled) | Plovane misses |
|---|---|---|---|---|---|---|---|
| v4 baselines (scratch reads whole files; Plovane exact) | `none` | +9.7% | +9.5% | +40.3% | **+17.5%** | +15.7% | 0 |
| + per-turn context, 3 turns/task, both arms | `--turns 3` | +19.9% | +19.6% | +47.5% | **+30.1%** | +28.5% | 0 |
| stronger scratch (grep + windows + memory) + context; Plovane outline + read_lines as v4 | `--scratch grep --turns 3` | -8.0% | -7.9% | -61.3% | **-19.2%** | -16.6% | 0 |
| stronger scratch + context; Plovane uses read_symbol for the named function | `--scratch grep --turns 3 --plovane-symbol` | -8.0% | -7.9% | +32.3% | **+0.6%** | -2.1% | 0 |
| imperfect Plovane: 20% of targeted reads miss, then whole file | `--miss-rate 0.2` | +9.7% | +9.5% | +22.5% | **+12.8%** | +12.4% | 147 |
| both: stronger scratch + context + 20% misses (outline + read_lines) | `--scratch grep --turns 3 --miss-rate 0.2` | -8.0% | -7.9% | -122.5% | **-32.4%** | -25.9% | 147 |
| both: stronger scratch + context + read_symbol + 20% misses | `--scratch grep --turns 3 --plovane-symbol --miss-rate 0.2` | -8.0% | -7.9% | -28.9% | **-12.5%** | -11.5% | 147 |
| sensitivity: as above with 5% misses | `--scratch grep --turns 3 --plovane-symbol --miss-rate 0.05` | -8.0% | -7.9% | +14.3% | **-3.0%** | -5.0% | 40 |
