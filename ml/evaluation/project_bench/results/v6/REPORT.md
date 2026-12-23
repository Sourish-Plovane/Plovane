# Project benchmark v6: compact outline_code reply (2026-12-22)

Same command as v5 grep rows: `python -m ml.evaluation.project_bench.bench --profile realistic --sizes small medium large --seeds 1 2 --small-file-lines 80 --scratch grep --turns 3` plus the flags shown. 18 projects (python/javascript/typescript x small/medium/large x 2 seeds), tokenizer Qwen2.5-Coder BPE. "v5" is the same run with ml/serving/outline.py at HEAD (aa41d1a) loaded in place of the new one, on a projects folder of the same path length, so both columns price the same projects; it reproduces the published v5 rows within 0.1-0.2 points. Saved = 1 - plovane/scratch; negative means Plovane cost more. The bench itself is unchanged.

| row | flags | v5 (HEAD outline) writing / maint / everything mean / pooled | v6 (compact outline) writing / maint / everything mean / pooled | misses |
|---|---|---|---|---|
| grep_context3 | `--scratch grep --turns 3` | -8.1% / -61.5% / **-19.3%** / -16.7% | +0.9% / -3.7% / **-0.1%** / +0.1% | 0 |
| grep_context3_symbol | `... --plovane-symbol` | -8.1% / +32.2% / **+0.6%** / -2.2% | +0.9% / +37.4% / **+8.7%** / +6.5% | 0 |
| grep_context3_miss20 | `... --miss-rate 0.2` | -8.1% / -122.8% / **-32.5%** / -26.0% | +0.9% / -64.9% / **-13.2%** / -9.2% | 147 |
| grep_context3_symbol_miss20 | `... --plovane-symbol --miss-rate 0.2` | -8.1% / -29.0% / **-12.6%** / -11.5% | +0.9% / -23.8% / **-4.5%** / -2.9% | 147 |
| grep_context3_symbol_miss5 | `... --plovane-symbol --miss-rate 0.05` | -8.1% / +14.2% / **-3.1%** / -5.1% | +0.9% / +19.4% / **+5.0%** / +3.6% | 40 |

## What changed
outline_text (what outline_code returns and what the bench charges) is now one line per definition, `start-end name(args)`: no file path for a single file, no `def`, `self`, types, defaults or return types, at most 3 parameter names then `...`, no spaces after commas, a one-line definition shown as its line alone, methods listed after their class without indentation (their ranges sit inside the class's), no doc lines unless `docs=True`. Full signatures stay in `as_json` and in `full=True` (the whiteboard's /outline uses it).

## Outline vs grep, 39 real files (21 py, 9 js, 9 ts: Plovane, requests, click, urllib3, jinja2, packaging, idna, rich, yaml, a TS CLI)
Tokens of the outline text vs grepping each file's definition lines (`N:line`, as the bench's grep agent):
- before: 34,948 vs 18,194 (1.92x; 36 of 39 files bigger than grep)
- after: 13,284 vs 18,194 (0.73x; 0.80x as JSON; 7 of 39 bigger, all third-party Python with black-style multi-line defs where grep shows only `def name(`: 1.07x-1.33x)

## Files
summary_<row>.json: v6 (compact outline). summary_v5outline_<row>.json: the same rows with the HEAD outline.
