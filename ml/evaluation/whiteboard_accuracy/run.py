"""Print the whiteboard accuracy scores: outline line ranges and free file summaries.

    python -m ml.evaluation.whiteboard_accuracy.run            # scores and the worst cases
    python -m ml.evaluation.whiteboard_accuracy.run --all      # every wrong range and every summary
    python -m ml.evaluation.whiteboard_accuracy.run --json     # machine-readable

Offline and free: no AI provider is called.
"""

from __future__ import annotations

import argparse
import json
import os

from ml.evaluation.whiteboard_accuracy import outline_ranges, summaries


# Input: ranges (dict), show (int)
# Output: None
# Processing: Print the outline range error rate by language and kind, then the worst wrong items.
# Changed by: Claude
# Date: 2026-12-21
def print_ranges(ranges: dict, show: int) -> None:
    print(f"Outline ranges: {ranges['wrong']}/{ranges['items']} items wrong "
          f"({ranges['error_rate']:.1%}) in {ranges['files']} files; kinds {ranges['kinds']}")
    for language, s in ranges["by_language"].items():
        rate = s["wrong"] / s["items"] if s["items"] else 0.0
        print(f"  {language:<11} {s['wrong']:>3}/{s['items']:<4} ({rate:.1%}) in {s['files']} files")
    print(f"  python defs whose range starts below their decorators: {ranges['misses_decorators']} (not counted)")
    for r in ranges["worst"][:show]:
        want = r["want"][1] if r["want"] else "?"
        print(f"  {r['kind']:<6} {r['file']}:{r['line']}  got {r['got'][0]}-{r['got'][1]}, want end {want}  {r['sig']}")
    if ranges["skipped"]:
        print(f"  skipped (missing here): {', '.join(ranges['skipped'])}")


# Input: scores (dict), every (bool)
# Output: None
# Processing: Print the summary pass rate, why summaries failed, and each failing (or every) summary.
# Changed by: Claude
# Date: 2026-12-21
def print_summaries(scores: dict, every: bool) -> None:
    print(f"\nFree summaries: {scores['passed']}/{scores['files']} pass ({scores['pass_rate']:.1%}); "
          f"gold word overlap {scores['mean_overlap']:.2f}; fail reasons {scores['fail_reasons']}")
    print(f"  header_purpose: {scores['header_passed']}/{scores['header_files']} of files with a header pass")
    for r in scores["rows"]:
        if every or not r["pass"]:
            mark = "PASS" if r["pass"] else "FAIL " + ",".join(r["fails"])
            print(f"  [{mark}] {r['path']}\n      got:  {r['summary']}\n      gold: {r['gold']}")
    if scores["skipped"]:
        print(f"  skipped (missing here): {', '.join(scores['skipped'])}")


# Input: argv (list[str] | None)
# Output: int
# Processing: Run both evaluations offline and print the scores (or JSON).
# Changed by: Claude
# Date: 2026-12-21
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--all", action="store_true", help="list every wrong range and every summary")
    parser.add_argument("--json", action="store_true", help="print the full results as JSON")
    args = parser.parse_args(argv)
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY"):
        os.environ.pop(key, None)  # never pay: the evaluation only uses the free parsers
    ranges = outline_ranges.evaluate()
    scores = summaries.evaluate()
    if args.json:
        print(json.dumps({"outline_ranges": ranges, "summaries": scores}, indent=1, default=str))
        return 0
    print_ranges(ranges, len(ranges["worst"]) if args.all else 8)
    print_summaries(scores, args.all)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
