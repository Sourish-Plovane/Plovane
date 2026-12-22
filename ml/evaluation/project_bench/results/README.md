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

## v3: why config templates lost, and the server's new rule for configs (2026-12-21)

**Why configs lost in v2.** Every config search in v2 ended "too far off: wrote it", and v2 charged that as search + typing the file, leaving out what an agent pays before it knows (the audit, `ml/tests/test_project_bench_audit.py`, pinned this). One 29-line Python CI workflow, in Qwen2.5-Coder tokens:

| step | tokens |
|---|---|
| typing the file (scratch) | 231 out |
| search_helpers call + brief reply | ~45 out + 144 in |
| reading the template (get_helper, or the file use_helper wrote) | 314 in (starter workflow with comments) |
| use_helper reply | ~30 in |
| Edits turning the template into the file (each Edit quotes the old lines and writes the new ones) | 492 out; 213 out even leaving the template's comments and blank lines alone |

The reply is already small (one result); the cost is structural. Even a right template saves at most the lines that need no change, and each Edit re-types the line it replaces. The compose template the library finds has one service of the three asked for, so it is always rewritten.

**Fix in the product.** `ml/serving/decision.py` now prices a template (yaml, dockerfile, toml entries) as read once and then edited: a quarter of its lines rewritten (`TEMPLATE_ADAPT_SHARE`, how starter workflows are built), each quoted and rewritten (`EDIT_QUOTES = 2`). From those costs and the measured search cost it derives `TEMPLATE_MIN_LINES` = 43, the length at which even a certainly-right template only breaks even. The server's instructions (`backend/mcp_server/server.py`) now say to type configs shorter than that and to search (with own_lines) only for longer ones. Nothing is fitted to this benchmark's numbers.

**Fix in the bench.** `config_step` now charges what an agent pays: the search (with path, as for helpers), reading the template (get_helper on "check"; reading the file use_helper wrote on "use"), use_helper, then Edits priced with old and new lines (`Bench.adapt`), or typing the file when that is cheaper. Either way the search and the read are paid. `CONFIG_MIN_LINES` comes from the server's number. Summaries add a pooled ratio (all projects' tokens summed) beside the per-project mean.

Same 18 projects, same command as v2. Files: v3/REPORT.md, v3/summary_small80.json, v3/summary_small80_configs_searched_over15.json (v3 pricing with v2's 15-line rule for configs).

| run | configs | helpers | build total | maintenance | everything | everything, pooled |
|---|---|---|---|---|---|---|
| v2 (configs over 15 lines searched; a template too far off was not charged) | -27.3% | -1.4% | -0.8% | 0.0% | -0.6% | n/a |
| v3 pricing, configs still searched over 15 lines | -39.0% | -1.4% | -1.1% | 0.0% | -0.7% | -0.6% |
| v3 (server rule: configs under 43 lines typed) | 0.0% | -1.4% | -0.1% | 0.0% | -0.1% | -0.1% |

What it says, honestly:
- Charged correctly, config templates lost more than v2 showed (-39% rather than -27%). With the new rule all generated configs (7-29 lines) are typed, so configs cost the same as scratch: the loss is removed, not turned into a saving. The benchmark still shows no saving from the template library; a gain could only come from configs of 43+ lines with a close template, which these projects do not have.
- Overall Plovane is now at break-even (-0.1%). The remaining loss is the 8 parse_csv_line searches, all advised "write".
- Still assumed: on "check", the agent judges perfectly by reading (helpers and configs alike) whether to keep the result; per-project percentages are averaged in the headline, with the pooled ratio shown beside it.
- Seen in passing, not fixed: for the Python CI query the advice now picks clojure.yml (short, "possible", 45%) over python-app.yml (longer, so dearer to read). A wrong-language template judged 45% likely right is a p_right weakness in ml/ranking/name_match.py.
