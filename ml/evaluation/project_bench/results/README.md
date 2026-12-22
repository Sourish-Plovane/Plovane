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
