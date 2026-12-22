# Project benchmark results, 2026-12-21

18 generated projects (Python, JavaScript, TypeScript; small, medium and large; seeds 1 and 2), priced offline with the Qwen2.5-Coder tokenizer, output at 5x input.
Command: `python -m ml.evaluation.project_bench.bench --sizes small medium large --seeds 1 2 --small-file-lines 0 80 150 300`.

**Read the sign carefully:** saved = 1 - plovane/scratch, so a NEGATIVE number means working with Plovane cost MORE.

| small files read whole up to | configs | helpers | writing code | maintenance | everything |
|---|---|---|---|---|---|
| never | -29.0% | -31.9% | +9.6% | -11.3% | +1.4% |
| 80 / 150 / 300 lines | -29.0% | -31.9% | 0.0% | 0.0% | -2.3% |

What it says:
- On these projects Plovane roughly breaks even overall (+1.4% to -2.3%).
- Outlines help when writing code (+9.6%) but hurt maintenance of small files (-11.3%); reading files under 80 lines whole removes both effects, because every generated file is under 80 lines.
- Helpers and configs cost more. Biggest causes (steps_small150.json): 138 searches whose advice was "write" (search paid for nothing), and "use" picks for helpers short enough to write directly. 100 "use" advices, 51 passed the helper's tests.
- Next: the bench searches for helpers of 5+ lines, while the server tells agents to search only above ~15 lines. Matching that rule, and skipping searches for tiny configs, should remove most of the loss.

Files: REPORT.md (all tables), summary_small{0,80,150,300}.json, steps_small150.json (every step priced).

## v2: following the server's "over ~15 lines" rule (2026-12-21)

The bench now does what the server's instructions tell an agent: search for a helper only when its hand-written version would be over 15 non-blank lines, and pass that length as own_lines; skip the template search for configs of 15 lines or fewer (same rule, as the server gives no separate number for configs). The threshold is the server's stated one, not tuned on these results.
Same 18 projects, small files read whole up to 80 lines. Command: `--sizes small medium large --seeds 1 2 --small-file-lines 80`. Files: v2/REPORT.md, v2/summary_small80.json.

| run | configs | helpers | build total | maintenance | everything |
|---|---|---|---|---|---|
| v1 (search helpers of 5+ lines, every listed config) | -29.0% | -31.9% | -3.2% | 0.0% | -2.3% |
| v2 (search only over 15 lines, with own_lines) | -27.3% | -1.4% | -0.8% | 0.0% | -0.6% |

What it says, honestly:
- The helper loss almost disappears, but because the agent now almost never searches: only parse_csv_line (22 lines in Python, 16 in JS/TS) is over 15 lines, so 8 searches instead of hundreds, and all 8 were advised "write" (the remaining -1.4% is those 8 wasted searches). No helper was reused, so the library saved nothing here either.
- Configs still cost more (-27.3%). Dockerfiles (7-8 lines) are now written directly, but the CI workflow and compose file (22-29 lines) still take a template, and search plus adapting it costs more than typing the file.
- Overall Plovane is now close to break-even and slightly negative (-0.6%) on these projects: the catalogue's helpers are too short for the library to pay off, and the benchmark does not yet show a saving from reuse.
