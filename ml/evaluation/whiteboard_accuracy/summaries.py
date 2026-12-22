"""Are the free one-line file summaries (readable.free_summary, header_purpose) any good?

Each labelled file has a hand-written gold one-liner and the words a good
summary of it must use (``must``, a regex: any match counts). A summary passes
when it:

1. says what the file does: it matches ``must``;
2. is not boilerplate: no licence, copyright, warranty, shebang, lint or
   ``use strict`` text, not the bare file name, not the "N lines of X" fallback;
3. is at most 15 words (a cut-off summary ending in "…" counts every word kept).

Labels were written on 2026-12-21 by reading each file, before looking at
what free_summary returned for it. ``overlap`` (share of the gold one-liner's
content words the summary uses) is reported alongside as a softer signal.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from backend.whiteboard.ops.readable import free_summary, header_purpose

ROOT = Path(__file__).resolve().parents[3]
SITE = ".venv/lib/python3.11/site-packages"
DESKTOP = "frontend/desktop/node_modules"
MAX_WORDS = 15

LABELS: list[dict[str, str]] = [
    # this repository: Python with module docstrings
    {"path": "ml/serving/outline.py", "must": r"outline",
     "gold": "Outlines code: each definition's signature and line range, without bodies."},
    {"path": "backend/whiteboard/ops/readable.py", "must": r"summar|english|translat",
     "gold": "Free one-line file summaries and plain-English line-by-line translations."},
    {"path": "backend/whiteboard/engine.py", "must": r"operation|command",
     "gold": "Runs whiteboard operations in transactions with undo, preview and confirmation."},
    {"path": "ml/config.py", "must": r"constant|setting|config|tunable",
     "gold": "Tunable constants for retrieval, ranking and training."},
    {"path": "cli/app.py", "must": r"\bentry|repl|\bcli\b|command|menu",
     "gold": "Entry point and interactive menu for the plovane command line."},
    {"path": "conftest.py", "must": r"\btest",
     "gold": "Test settings: no live network, a temporary Plovane folder."},
    {"path": "ml/retrieval/__init__.py", "must": r"retriev|search",
     "gold": "Retrieval package: keyword and vector search, fusion and filters."},
    {"path": "backend/credits/__init__.py", "must": r"credit",
     "gold": "Contribution and credits backend package."},
    {"path": "ml/tests/test_project_bench.py", "must": r"\btest|bench",
     "gold": "Tests the project benchmark's catalogue, generator and pricing."},
    {"path": "ml/retrieval/fusion.py", "must": r"fusion|fuse|rank",
     "gold": "Reciprocal rank fusion of several ranked result lists."},
    # this repository: JS/TS with an Input/Output/Processing header or a leading comment
    {"path": "frontend/whiteboard/grouping.js", "must": r"group",
     "gold": "Gathers a crowded whiteboard level's cards into a few named groups."},
    {"path": "frontend/whiteboard/markdown.js", "must": r"markdown|\bhtml",
     "gold": "Turns Markdown in AI chat replies into safe HTML."},
    {"path": "frontend/whiteboard/arrows.js", "must": r"arrow",
     "gold": "Merges the project's arrows into one counted arrow per pair of visible cards."},
    {"path": "frontend/landing/supabase-config.js", "must": r"supabase",
     "gold": "Public Supabase project settings for the beta sign-up form."},
    {"path": "frontend/desktop/preload.js", "must": r"electron|bridge|expos|ipc",
     "gold": "Exposes safe desktop actions to the page through Electron's context bridge."},
    {"path": "frontend/desktop/main.js", "must": r"server|desktop|electron|window",
     "gold": "Electron main process: opens the window and runs the project's whiteboard server."},
    {"path": "examples/courier/gateway/src/rateLimit.ts", "must": r"limit",
     "gold": "A sliding-window rate limiter per key."},
    {"path": "examples/courier/notifications/src/templates.ts", "must": r"message|notification|template|text",
     "gold": "The message text a customer gets for each order event."},
    # third party: no header, licence headers, shebangs, bare names
    {"path": "frontend/whiteboard/vendor/three/OrbitControls.js", "must": r"orbit|camera",
     "gold": "Orbit camera controls for three.js: rotate, zoom and pan with mouse or touch."},
    {"path": "node_modules/react/cjs/react.development.js", "must": r"react.*(build|development|core|api)|development build",
     "gold": "React's core API, development build with extra warnings."},
    {"path": "node_modules/react/index.js", "must": r"production|development|load|export|entry",
     "gold": "Loads React's production or development build depending on NODE_ENV."},
    {"path": f"{DESKTOP}/semver/semver.js", "must": r"semver|semantic|version",
     "gold": "Parses, compares and matches semantic version strings and ranges."},
    {"path": f"{DESKTOP}/debug/src/common.js", "must": r"debug",
     "gold": "Shared logic of the debug logger for Node and browsers."},
    {"path": f"{DESKTOP}/boolean/lib/boolean.ts", "must": r"boolean|true|false",
     "gold": "Converts strings, numbers and booleans to a boolean."},
    {"path": f"{DESKTOP}/sumchecker/index.js", "must": r"checksum|\bsum|verif|hash",
     "gold": "Verifies downloaded files against a checksums file."},
    {"path": f"{DESKTOP}/extract-zip/cli.js", "must": r"zip|extract|unpack",
     "gold": "Command line: extract a zip file into a folder."},
    {"path": f"{DESKTOP}/semver/bin/semver.js", "must": r"semver|version",
     "gold": "Command line semver comparison: prints versions that pass the given ranges."},
    {"path": f"{DESKTOP}/ms/index.js", "must": r"\bms\b|millisecond|duration|time",
     "gold": "Converts time strings like '2h' to milliseconds and back."},
    {"path": f"{SITE}/jinja2/utils.py", "must": r"util|helper|jinja",
     "gold": "Assorted Jinja helpers: context decorators, URL quoting, LRU cache, HTML tools."},
    {"path": f"{SITE}/flask/app.py", "must": r"flask|application|\bapp\b",
     "gold": "The Flask application object: config, routing and request handling."},
    {"path": f"{SITE}/mdurl/_parse.py", "must": r"\burl|pars",
     "gold": "Parses URLs into their parts, ported from Node's url module."},
    {"path": f"{SITE}/torch/_appdirs.py", "must": r"director|appdirs|folder|path",
     "gold": "Finds per-platform user data, config and cache directories."},
]
"""Hand-labelled files: gold one-liner and the words a good summary must use."""

BOILERPLATE = re.compile(
    r"licen[cs]e|copyright|\(c\)|permission is hereby|warrant|all rights reserved|^#!|eslint|use strict|@ts-|"
    r"-\*-\s*coding|\bas is\b|flake8|noqa", re.I)
"""Text that is about the file's legal or tooling wrapper, not what it does."""

FALLBACK = re.compile(r"^\d+ lines of \w+$|^empty file$", re.I)
"""free_summary's last resort, which says nothing about the file."""

STOP = set("the a an of and or to in for with by on at from its it is are be as into each per what that this "
           "their his her them they your you our over than then".split())


# Input: summary (str), path (str), must (str)
# Output: dict[str, Any]
# Processing: Judge one summary on the three criteria and say which ones it failed.
# Changed by: Claude
# Date: 2026-12-21
def judge(summary: str, path: str, must: str) -> dict[str, Any]:
    words = summary.replace("…", " ").split()
    fails = []
    if not summary.strip():
        fails.append("empty")
    else:
        if BOILERPLATE.search(summary):
            fails.append("boilerplate")
        if FALLBACK.match(summary.strip()) or summary.strip(" .").lower() == Path(path).name.lower():
            fails.append("fallback")
        if len(words) > MAX_WORDS:
            fails.append("too_long")
        if not re.search(must, summary, re.I):
            fails.append("off_topic")
    return {"pass": not fails, "fails": fails, "words": len(words)}


# Input: summary (str), gold (str)
# Output: float
# Processing: The share of the gold one-liner's content words (or their first five letters) found in the summary.
# Changed by: Claude
# Date: 2026-12-21
def overlap(summary: str, gold: str) -> float:
    stems = lambda text: {w[:5] for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 2}
    want = stems(gold)
    return len(want & stems(summary)) / len(want) if want else 0.0


# Input: labels (list[dict[str, str]] | None)
# Output: dict[str, Any]
# Processing: Score free_summary on every labelled file, and header_purpose on the files that have a header.
# Changed by: Claude
# Date: 2026-12-21
def evaluate(labels: list[dict[str, str]] | None = None) -> dict[str, Any]:
    rows, skipped = [], []
    for label in labels or LABELS:
        path = ROOT / label["path"]
        if not path.exists():
            skipped.append(label["path"])
            continue
        text = path.read_text(errors="replace")
        summary = free_summary(label["path"], text)
        header = header_purpose(text)
        row = {"path": label["path"], "summary": summary, "gold": label["gold"],
               "overlap": overlap(summary, label["gold"]), **judge(summary, label["path"], label["must"])}
        if header:
            row["header"] = judge(header, label["path"], label["must"])
        rows.append(row)
    passed = sum(r["pass"] for r in rows)
    headed = [r for r in rows if "header" in r]
    reasons: dict[str, int] = {}
    for r in rows:
        for f in r["fails"]:
            reasons[f] = reasons.get(f, 0) + 1
    return {"files": len(rows), "passed": passed, "pass_rate": passed / len(rows) if rows else 0.0,
            "mean_overlap": sum(r["overlap"] for r in rows) / len(rows) if rows else 0.0,
            "fail_reasons": reasons, "header_files": len(headed),
            "header_passed": sum(r["header"]["pass"] for r in headed), "rows": rows, "skipped": skipped}
