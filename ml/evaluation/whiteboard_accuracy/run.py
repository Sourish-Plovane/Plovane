"""Print the whiteboard accuracy scores: outline line ranges and free file summaries.

    python -m ml.evaluation.whiteboard_accuracy.run            # scores and the worst cases
    python -m ml.evaluation.whiteboard_accuracy.run --all      # every wrong range and every summary
    python -m ml.evaluation.whiteboard_accuracy.run --json     # machine-readable
    python -m ml.evaluation.whiteboard_accuracy.run --set heldout   # summaries on the 40 held-out files
    python -m ml.evaluation.whiteboard_accuracy.run --set all       # dev and held-out summary scores

Offline and free: no AI provider is called.
"""

from __future__ import annotations

import argparse
import json
import os

from ml.evaluation.whiteboard_accuracy import heldout, outline_ranges, summaries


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


# Input: scores (dict), every (bool), name (str)
# Output: None
# Processing: Print the summary pass rate, why summaries failed, and each failing (or every) summary.
# Changed by: Claude
# Date: 2026-12-21
def print_summaries(scores: dict, every: bool, name: str = "dev") -> None:
    print(f"\nFree summaries ({name} set): {scores['passed']}/{scores['files']} pass ({scores['pass_rate']:.1%}); "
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
    parser.add_argument("--set", choices=("dev", "heldout", "all"), default="dev",
                        help="summary labels to score: dev (the 32 tuned on), heldout (40 new) or all (both)")
    args = parser.parse_args(argv)
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY"):
        os.environ.pop(key, None)  # never pay: the evaluation only uses the free parsers
    ranges = outline_ranges.evaluate()
    sets = {}
    if args.set in ("dev", "all"):
        sets["dev"] = summaries.evaluate()
    if args.set in ("heldout", "all"):
        sets["heldout"] = summaries.evaluate(heldout.HELDOUT)
    if args.json:
        out = {"outline_ranges": ranges}
        out.update({"summaries" if name == "dev" else "summaries_heldout": s for name, s in sets.items()})
        print(json.dumps(out, indent=1, default=str))
        return 0
    print_ranges(ranges, len(ranges["worst"]) if args.all else 8)
    for name, scores in sets.items():
        print_summaries(scores, args.all, name)
    if len(sets) > 1:
        print("\nSummary pass rates: " + "; ".join(
            f"{name} {s['passed']}/{s['files']} ({s['pass_rate']:.1%})" for name, s in sets.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
