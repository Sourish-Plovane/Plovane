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

## v4: realistic file sizes (2026-12-21)

**Why.** In v1-v3 every generated file was under 80 lines and most helpers under 15, so outlines, read_lines and reuse of long code never had anything to work on: the honest result was break-even. Real code bases are not like that. The new `--profile realistic` (default unchanged, so v1-v3 reproduce byte for byte) generates projects whose file lengths follow those measured in real projects.

**What was measured** (`ml/evaluation/project_bench/sizes.py`, re-run with `python -m ml.evaluation.project_bench.sizes`): line counts of 462 .py/.js/.ts files of 3+ lines from requests, flask, click, werkzeug, jinja2 and urllib3 (site-packages), this repo's backend/ and frontend/ (vendored code excluded), and 21 npm packages in frontend/desktop/node_modules (got's dependencies; react/react-dom left out as they ship only bundles).

| percentile | 10 | 25 | 50 | 75 | 90 | 95 | 99 |
|---|---|---|---|---|---|---|---|
| measured, real projects (lines) | 24 | 79 | 172 | 385 | 684 | 1034 | 1549 |
| generated, realistic profile (these 18 projects) | 27 | 79 | 168 | 355 | 690 | 915 | 1323 |
| generated, default profile (v1-v3) | all files under 80 lines | | | | | | |

**How projects grow** (`realistic.py`). Each entity draws a seeded *maturity* from Beta(0.9, 1.2). Maturity decides how many everyday columns it has picked up (notes, owner email, priority, labels, discount...; up to 9 of 12), which per-field features it has (field checks, set/get/clear, set-for-many, finders, ordering, summaries, rankings, search, frequencies, status transitions) and which entity features (details, validation preview, report, sorting, bulk, CSV export, filter queries, completeness, audit log, CSV import, compare/duplicate, permissions, cache, events, archive, history, duplicate merging). Each adds working code with docstrings to the repository, service, routes and model, and tests (unit tests plus an API test per route). Helpers live in five utility modules (text, collections, validation, formatting, web) instead of one file each. The Beta shape is the only fitted number, fitted to the measured percentiles by a small grid search, not to any benchmark result. All 18 projects pass their own tests (87 to 1801 tests each, pytest or node --test).

**Bench changes needed by the profile, nothing else:** a helper sharing a module is priced by its own lines; a project's line count counts each file once; under the realistic profile a maintenance edit picks a function uniformly across services, routes, models, repositories and shared files, so larger files get proportionally more edits (the default profile still picks a file first, as before). Pricing rules are the same as v3.

Command: `python -m ml.evaluation.project_bench.bench --profile realistic --sizes small medium large --seeds 1 2 --small-file-lines 80`. Files: v4/REPORT.md, v4/summary_small80.json, v4/steps_small80.json. Saved = 1 - plovane/scratch, so **a negative number means Plovane cost more**.

| run | mean lines per project | configs | helpers | writing code | build total | maintenance | everything (mean) | everything (pooled) |
|---|---|---|---|---|---|---|---|---|
| v3 (default profile) | 2,360 | 0.0% | -1.4% | 0.0% | -0.1% | 0.0% | -0.1% | -0.1% |
| v4 (realistic profile) | 17,723 | 0.0% | -1.4% | +9.8% | +9.5% | +40.4% | +17.5% | +15.7% |

By size (mean per project, everything): small +21.7%, medium +17.5%, large +13.3%. By language: Python +15.8%, JavaScript +18.3%, TypeScript +18.4%.

What it says, honestly:
- With realistic file sizes Plovane saves, mainly by reading outlines and the lines a change needs instead of whole files. Maintenance saves the most (edits 49.5%, new endpoints 46.6%, new fields 26.0%); writing new files saves 9.9%, because typing the new file (output, priced 5x) dominates and is the same either way. 2 of 340 edits cost more with Plovane (outline plus lines dearer than the whole file).
- Large projects save less overall than small ones (+13.3% vs +21.7%) only because the bench prices a fixed 30 maintenance tasks per project, so building weighs more in large projects. The pooled figure (+15.7%) weights large projects by their tokens.
- The library still saves nothing: helpers and configs are unchanged from v3 (only parse_csv_line is over 15 lines; all 8 searches advised "write", -1.4% on helpers). The saving here is all outline/read_lines.
- Assumptions that favour Plovane and are not measured: the scratch agent reads every file it builds on in full every time (no memory of files already in context), and the Plovane agent reads exactly the outline and the right lines, with no wasted look-ups. Both are the same as in v1-v3, but bigger files make them matter more.
- The grown code is template-generated: regular, with many small functions per file. Real large files have longer, more varied functions, which would make outlines relatively cheaper than here. That is not measured either. The generated tail is also slightly short of the real one (p95 915 vs 1034, p99 1323 vs 1549), which leans conservative.

## v5: stress-testing the v4 saving (2026-12-22)

**Why.** v4's +17.5% rests on two assumptions that favour Plovane: the scratch agent reads every file it touches in full, and the Plovane agent reads exactly the right lines first time. v5 adds opt-in flags to `bench.py` that remove each one; with no flags the bench is unchanged (checked: the HEAD bench and the new one give byte-identical steps and summary on the same generated projects. The v4 row below differs from the published v4 by at most 1 point only because the outline header carries the projects' folder path, and these runs wrote projects to a different folder).

**Assumptions, plainly:**
- `--scratch grep` (stronger scratch, like Claude Code): the task names the function to change. The agent greps the file for that name (cost: the Grep call out, the matching lines in) and Reads windows of 80 lines from where the definition starts until its end (Read with offset/limit). For files it only builds on (writing new code, checking routes) it greps their definition lines (each definition's first line, no ranges or docstrings): a free, poor man's outline. Files of 80 lines or fewer are read whole. It never reads a file twice within one task (in this bench no task re-reads a file, so this memory changes nothing).
- `--turns 3` (context charge, both arms the same): a task takes 3 turns (look, change, check). What is read in a task is re-sent as input on each later turn, so every input token of a step is charged 2 more times, in both arms. Priced at the full input price: no prompt-caching discount (with caching, re-sent tokens cost about a tenth, and this charge would shrink). Not measured: an assumption.
- `--plovane-symbol`: since the grep agent is told the function's name, the Plovane agent is too, and does what the server instructs for a known name: `read_symbol(path, name)` instead of outline + read_lines (if the name is ambiguous and the first match is the wrong definition, it then reads the right lines too).
- `--miss-rate 0.2`: each targeted Plovane read (read_lines or read_symbol) misses with probability 0.2, drawn from a seeded RNG per project (`--miss-seed`, default 0); a miss pays for the wrong lines and then reads the whole file. The navigation study (study_2026_12/data/nav_results.json) found the named symbol in 1718 of 1725 tasks (0.4% misses), but that is the tool resolving a given name, not an agent picking lines from an outline, so the task's conservative 20% is used; 5% is shown as a sensitivity. The grep arm is never charged a miss.

Command: `python -m ml.evaluation.project_bench.bench --profile realistic --sizes small medium large --seeds 1 2 --small-file-lines 80` plus the flags shown. Files: v5/REPORT.md, v5/summary_*.json (one per row), v5/steps_grep_context3_symbol_miss20.json. Saved = 1 - plovane/scratch, so **a negative number means Plovane cost more**.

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

What it says, honestly:
- **The v4 headline does not survive a grep-first baseline.** Against an agent that greps and reads 80-line windows, outline + read_lines loses badly (-19.2% overall, maintenance -61%: an outline of a 500-line file costs more than a grep plus one window). The v4 saving came from the whole-file baseline, not from outlines being cheaper than what a careful agent does.
- Writing new code is -8% against the grep agent in every grep row: grepping definition lines is cheaper than Plovane's outline (which carries line ranges and docstrings). Whether the outline's extra content saves later look-ups is not modelled.
- When Plovane is given the same knowledge (the function's name) and uses read_symbol as the server says, maintenance saves +32% even against the grep agent, but overall is break-even (+0.6% mean, -2.1% pooled) because of the -8% on writing code.
- Imperfect Plovane: 20% misses with whole-file recovery cut the v4 result from +17.5% to +12.8% against the original baseline. Combined with the strong baseline it is -12.5% (read_symbol) or -32.4% (outline). At 5% misses the strongest Plovane variant is -3.0%.
- The per-turn context charge alone raises the v4 saving (+30.1%), since it multiplies input, which is what Plovane saves; it is applied identically to both arms.
- **Defensible claim from this bench:** against a whole-file reader Plovane saves 13-30%; against a careful grep-first agent it is roughly break-even at best (read_symbol, few misses) and loses with outline + read_lines. The library (helpers, configs) still saves nothing here. Next: make writing-code cheaper (an outline without docstrings or ranges for build-on files) and prefer read_symbol whenever the name is known.

## v6: compact outline reply (2026-12-22)

outline_code now returns one line per definition, `start-end name(args)` (no path, def, self, types, defaults or doc lines; at most 3 parameter names), 0.73x the tokens of grepping definition lines on 39 real files (was 1.92x). The server now says to call read_symbol directly when the name is known. Same v5 grep commands (unchanged bench): writing code -8.1% → +0.9%; grep+3 turns -19.3% → -0.1%; with read_symbol +0.6% → **+8.7%** (pooled +6.5%); with 20% misses -32.5% → -13.2% (outline) and -12.6% → -4.5% (read_symbol); read_symbol with 5% misses -3.1% → +5.0%.

Honest claim: against a grep-first agent, Plovane now breaks even with outline + read_lines and saves about 6-9% when it uses read_symbol for a named function. Agents still lose when 20% of targeted reads miss. Files: v6/REPORT.md, v6/summary_*.json.

## v7: the same pricing on real code (2026-12-22)

`ml/evaluation/project_bench/real_repos.py` prices maintenance on 12 real repositories copied from this machine. Dev: requests, click, jinja2 (Python); debug, fs-extra, semver (JavaScript). Held-out: flask, rich, urllib3; graceful-fs, http-cache-semantics, http2-wrapper. A fixed seed made the split before any result. No TypeScript: no local package has real .ts source. Functions (≥4 lines) are found without Plovane and drawn uniformly; 30 tasks per repository per seed (seeds 1, 2): edit (rewrite a quarter of the lines), add a parameter (repo-wide grep in both arms, 10 lines around each call), add a function next to a related one. Reading uses the v5/v6 rules and flags unchanged; when Plovane's outline misses the target it pays the failed call, then greps. Command: `python -m ml.evaluation.project_bench.real_repos`.

Pooled, against a grep-first agent with 3 turns: outline + read_lines +2.5% (dev -0.6%, held-out +5.8%); read_symbol **+24.9%** (dev +26.9%, held-out +22.7%); read_symbol with 5% misses +6.9%; with 20% misses Plovane loses (-47.8% read_symbol, -70.2% outline). Against a whole-file reader +70.4%.

Caveats: tasks write small diffs (no new-file phase), so reads weigh more than in v4-v6; a miss rereads a whole real file, so misses hurt more; the outline misses JS class methods, nested functions and `X.prototype.f = function` (137 of 720 tasks fall back to grep), which is why the JS repos gain little.

## v7b: outline lists JS class and object members (2026-12-22)

The JS outline and read_symbol now list class methods (static, get/set, async, #private, field arrows), object-literal methods (incl. `module.exports = {...}`), `X.prototype.f` / `exports.f` / `this.f` assignments and named nested functions. They find 301 of 304 real-repo JS targets (was 205); grep fallbacks 137 → 0. v7 pooled, dev / held-out: read_symbol 26.9 → 28.6 / 22.7 → **33.7**; outline 1 -0.6 → -0.1 / 5.8 → 10.9; read_symbol with 5% misses 7.9 → 9.3 / 5.8 → 13.0; with 20% misses -61.3 → -55.2 / -33.2 → -45.2 (worse on held-out, not investigated). The range-accuracy checker was corrected for members (a comma or an unopened closing bracket ends an object/class member; checked by hand on react's `isMounted`, 704-706): old and new outlines both score 0 wrong. Summary: results/real_v2/summary.json.

## v7c: find_callers (2026-12-22)

New MCP tool find_callers(path, name), backed by ml/serving/references.py: each call site as one line `path:line[-end]  call line  @enclosing start-end`. Python is parsed; JS uses the blanked-code scanner, so strings, comments and the definition are skipped. On real repos the reply is 0.61x (dev) / 0.50x (held-out) the tokens of `grep -n`. Priced with opt-in `--plovane-callers`: Plovane pays the call and reply, then read_lines each call's exact span; scratch keeps one grep and 10-line windows; writes are the same in both arms. Rules were fixed on dev before held-out. Add-param saving with read_symbol, dev / held-out: 21.4 → 36.1 / 24.9 → **46.2**. All tasks: 28.6 → 33.3 / 33.7 → **41.5**; outline 1 -0.1 → 4.5 / 10.9 → 18.7; read_symbol with 5% misses 9.3 → 13.9 / 13.0 → 20.7; with 20% misses -55.2 → -50.5 / -45.2 → -37.5 (Plovane still loses). With the flag off, v7b reproduces exactly. find_callers lists 450 call sites where grep found 482 (in fs-extra it lists more, 42 vs 24); Plovane reads every site it lists. Results: results/real_v3.

## v7d: how a miss is priced on real code (2026-12-22)

**Why.** With 20% misses read_symbol lost on real repos (v7c: dev -50.5%, held-out -37.5%), and v7b's better JS outline made held-out worse. Two causes, both in the miss model:
1. **Whole-file recovery.** A miss charged the wasted read and then the whole file, three times over with `--turns 3`. On real files that is several times a whole grep-first task (semver.js 1,600+ lines, click's core.py 3,000+). On dev, 66 misses added 1.29M input tokens against a scratch arm of 1.54M. Neither arm otherwise reads a long file whole: the grep-first agent reads 80-line windows, and the Plovane agent, when it misses, already knows the function's name and line range.
2. **Stream draws.** Misses took the next number from one seeded stream per repository and seed, so one extra or one fewer targeted read reshuffled every later miss. v7b's outline found 110 held-out JS targets that had been grep fallbacks (which never drew a miss); they became exposed (http-cache-semantics, one 951-line file: -16.6% in v7, -43.3% in v7c; http2-wrapper -13.8% to -41.8%).

**Change (opt-in; defaults reproduce v7c exactly).** `--miss-recovery baseline`: after a miss Plovane pays the wasted read plus exactly what the grep-first agent pays for the same function. `--miss-draw task`: the k-th targeted read of task i misses by a draw keyed on (miss seed, repository, seed, i, k), so the same tasks miss under every flag set and code version. Miss rates, the turns charge and the scratch arm are unchanged; scratch never misses.

All runs: `--plovane-callers`, grep-first scratch, 3 turns; pooled saving, dev / held-out.

| model | read_symbol + 20% misses | outline + 20% misses | read_symbol + 5% misses |
|---|---|---|---|
| v7c (whole file, stream draws) | -50.5 / -37.5 | -79.2 / -60.3 | 13.9 / 20.7 |
| whole file, task draws (dev only) | -65.7 | -94.4 | 14.5 |
| grep-first recovery, stream draws (dev only) | 22.7 | -6.0 | 30.1 |
| **grep-first recovery, task draws** | **21.6 / 30.0** | **-7.1 / 7.2** | **31.3 / 39.5** |
| no misses (unchanged) | 33.3 / 41.5 | 4.5 / 18.7 | — |

**Miss-seed spread** (dev, read_symbol + 20% misses, task draws, seeds 0-4): whole-file recovery -73.3% to -47.4% (mean -59.9%); grep-first recovery 21.6% to 23.7% (mean 22.4%). The old figure was mostly which files a few misses landed on.

**Honest reading.** With a miss priced as falling back to the baseline, read_symbol still saves 22-30% at a pessimistic 20% miss rate. Outline + read_lines is slightly negative on dev (-7.1%) and +7.2% on held-out. Misses still cost Plovane 9-12 points against no misses. The new miss model was chosen on dev; held-out was run once. Files: results/real_v4/.

## v8: current standing (2026-12-22)

Every mode, priced on the committed outline (56a91f6), 3 turns per task in both arms. Real code is shown as dev / held-out; the synthetic set is 18 realistic generated projects (no split). Pooled saving: **negative = Plovane cost more**. Miss columns use the v7d model (grep-first recovery, per-task draws); the old model (whole-file recovery) is in brackets. Full grid and commands: results/v8_grid/REPORT.md (driver: grid.py).

| Plovane mode | vs whole-file reader, no misses | vs grep-first, no misses | vs grep-first, 5% misses | vs grep-first, 20% misses |
|---|---|---|---|---|
| outline + read_lines, real | 80.6 / 80.7 | -0.3 / 10.6 | -2.2 / 8.6 (-19.6 / -10.1) | -11.9 / -0.9 (-83.9 / -68.3) |
| read_symbol, real | 86.2 / 85.7 | 28.6 / 33.7 | 26.7 / 31.7 (9.3 / 13.0) | 17.0 / 22.2 (-55.1 / -45.2) |
| read_symbol + find_callers, real | 87.1 / 87.4 | 33.2 / 41.5 | 31.3 / 39.4 (13.9 / 20.7) | 21.6 / 30.0 (-50.4 / -37.4) |
| outline + read_lines, synthetic | 38.8 | 0.1 | -0.2 (-2.8) | -1.6 (-9.2) |
| read_symbol, synthetic | 42.7 | 6.5 | 6.2 (3.5) | 4.8 (-2.8) |

Honest reading:
- Against a careful grep-first agent, Plovane saves only when it knows the function's name and uses read_symbol: 29-42% on real code (find_callers adds 5-8 points) and 6.5% on synthetic projects, where writing new files dominates. Outline + read_lines is roughly break-even.
- Misses carry most of the uncertainty. If a miss falls back to what the grep agent does, read_symbol still saves 17-30% at 20% misses; if a miss rereads the whole file (old model), every grep-first cell at 20% misses loses (-38% to -84% on real code). Which model is right is assumed, not measured.
- The 38-87% savings against a whole-file reader depend on that weak baseline (here charged 3 turns, hence ~80% vs v7's 70%). The library (helpers, configs) still saves nothing in this bench; find_callers is only in the real-repo bench.

### v8.1 re-run (2026-12-22)

The v8 grid was re-run on the current code, with the same settings and nothing tuned: results/v8_1_grid_2026-12-22 (REPORT.md, summary.json, compare_v8.json). Every real-repo number is identical to v8, including read_symbol + find_callers against grep-first: 33.2 / 41.5 with no misses, 21.6 / 30.0 at 20% misses (v7d model), and -50.4 / -37.4 under the old model. Synthetic headline cells moved by at most 0.1 (for example read_symbol against grep-first is 6.5 with no misses, and 6.1 instead of 6.2 at 5% misses). That drift comes from the measurement, not from code or randomness: read_lines and read_symbol replies include the absolute file path, so the synthetic cost depends on how long the --work folder path is. The uncommitted change to ml/serving/outline.py made no measurable difference.
