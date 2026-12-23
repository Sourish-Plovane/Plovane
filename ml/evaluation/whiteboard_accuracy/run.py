"""Print the whiteboard accuracy scores: outline line ranges (and hand-labelled outline dev files) and free file summaries.

    python -m ml.evaluation.whiteboard_accuracy.run            # scores and the worst cases
    python -m ml.evaluation.whiteboard_accuracy.run --all      # every wrong range and every summary
    python -m ml.evaluation.whiteboard_accuracy.run --json     # machine-readable
    python -m ml.evaluation.whiteboard_accuracy.run --set heldout   # summaries on the 40 held-out files
    python -m ml.evaluation.whiteboard_accuracy.run --set all       # dev and held-out summary scores
    python -m ml.evaluation.whiteboard_accuracy.run --groups [--set dev|heldout|all]   # group names only

Offline and free: no AI provider is called.
"""

from __future__ import annotations

import argparse
import json
import os

from ml.evaluation.whiteboard_accuracy import group_names, heldout, outline_ranges, summaries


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


# Input: labelled (dict), every (bool)
# Output: None
# Processing: Print the outline's score on the hand-labelled dev files (missing, wrong end, extra) by language, then each miss (all of them with every).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def print_labelled(labelled: dict, every: bool) -> None:
    print(f"Outline vs hand labels (dev, {labelled['defs']} definitions): missing {labelled['missing']}, "
          f"wrong end {labelled['wrong']}, extra {labelled['extra']}")
    for language, s in labelled["by_language"].items():
        print(f"  {language:<11} {s['defs']:>3} defs: missing {s['missing']}, wrong {s['wrong']}, extra {s['extra']}")
    for r in labelled["rows"][:None if every else 8]:
        print(f"  {r['kind']:<7} {r['file']}  {r['name']}  want {r['want']}  got {r['got']}")
    if labelled["skipped"]:
        print(f"  skipped (missing here): {', '.join(labelled['skipped'])}")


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


# Input: which (str), every (bool), as_json (bool), match (str)
# Output: int
# Processing: Score the group names of the dev, held-out or both sets (labels found by match) and print them.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def run_groups(which: str, every: bool, as_json: bool, match: str = "key") -> int:
    sets = [which] if which != "all" else ["dev", "heldout"]
    results = [group_names.evaluate(name, match) for name in sets]
    if as_json:
        print(json.dumps(results, indent=1, default=str))
        return 0
    for scores in results:
        group_names.report(scores, every)
    if len(results) > 1:
        print("\nGroup names acceptable: " + "; ".join(
            f"{s['set']} {s['accepted']}/{s['labelled']} ({s['accept_rate']:.1%})" for s in results))
    return 0


# Input: argv (list[str] | None)
# Output: int
# Processing: Run the evaluations offline (outline ranges, outline vs hand labels, summaries) and print the scores (or JSON).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--all", action="store_true", help="list every wrong range and every summary")
    parser.add_argument("--json", action="store_true", help="print the full results as JSON")
    parser.add_argument("--set", choices=("dev", "heldout", "all"), default="dev",
                        help="summary labels to score: dev (the 32 tuned on), heldout (40 new) or all (both)")
    parser.add_argument("--groups", action="store_true", help="score the whiteboard's group names instead")
    parser.add_argument("--match", choices=("key", "files"), default="key",
                        help="group labels found by grouping key then Jaccard >= 0.6 (key) or by files, Jaccard >= 0.8")
    args = parser.parse_args(argv)
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY"):
        os.environ.pop(key, None)  # never pay: the evaluation only uses the free parsers
    if args.groups:
        return run_groups(args.set, args.all, args.json, args.match)
    ranges = outline_ranges.evaluate()
    labelled = outline_ranges.evaluate_labels()
    sets = {}
    if args.set in ("dev", "all"):
        sets["dev"] = summaries.evaluate()
    if args.set in ("heldout", "all"):
        sets["heldout"] = summaries.evaluate(heldout.HELDOUT)
    if args.json:
        out = {"outline_ranges": ranges, "outline_labels": labelled}
        out.update({"summaries" if name == "dev" else "summaries_heldout": s for name, s in sets.items()})
        print(json.dumps(out, indent=1, default=str))
        return 0
    print_ranges(ranges, len(ranges["worst"]) if args.all else 8)
    print_labelled(labelled, args.all)
    for name, scores in sets.items():
        print_summaries(scores, args.all, name)
    if len(sets) > 1:
        print("\nSummary pass rates: " + "; ".join(
            f"{name} {s['passed']}/{s['files']} ({s['pass_rate']:.1%})" for name, s in sets.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
