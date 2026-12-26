"""Rebuild the whiteboard examples from the committed manifest, many repositories at a time.

``harvest.py --from-manifest`` fetches each repository's README and file tree one after another: about 1,350
GitHub requests for the 676 repositories, which took a rented GPU box in Korea over 75 minutes (billed) before
training could start. This does the same work with a thread pool, prints progress every 50 repositories so a
stall shows in the box's log, and writes the same examples file in manifest order.

    python -m ml.whiteboard_data.fetch_manifest [--workers 16]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ml.whiteboard_data.harvest import EXAMPLES, MANIFEST, examples_for


# Input: entries (list[dict[str, Any]]), workers (int), every (int)
# Output: list[list[dict[str, Any]]]
# Processing: The examples of each manifest entry, fetched in parallel, in manifest order, with a progress line every `every` repositories.
# Changed by: Claude Code
# Date: 2026-12-26
def fetch_all(entries: list[dict[str, Any]], workers: int = 16, every: int = 50) -> list[list[dict[str, Any]]]:
    start, results = time.time(), []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for done, found in enumerate(pool.map(examples_for, entries), start=1):
            results.append(found or [])
            if done % every == 0 or done == len(entries):
                print(f"fetched {done}/{len(entries)} repositories in {round(time.time() - start)} s",
                      file=sys.stderr, flush=True)
    return results


# Input: argv (list[str] | None)
# Output: int
# Processing: Command line: fetch every manifest repository's examples in parallel and write the examples file.
# Changed by: Claude Code
# Date: 2026-12-26
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args(argv)
    entries = json.loads(MANIFEST.read_text())["repositories"]
    examples = [e for found in fetch_all(entries, args.workers) for e in found]
    EXAMPLES.parent.mkdir(parents=True, exist_ok=True)
    with EXAMPLES.open("w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(example) + "\n" for example in examples)
    splits = {s: sum(e["split"] == s for e in examples) for s in ("train", "eval")}
    print(json.dumps({"repositories": len({e["repo"] for e in examples}), "examples": len(examples), **splits}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
