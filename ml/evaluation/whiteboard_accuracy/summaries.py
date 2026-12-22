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

SYS_SITE = "/opt/miniconda3/lib/python3.11/site-packages"

NEW_LABELS: list[dict[str, str]] = [
    # project_bench DEV repos only (click, jinja2, requests; debug, fs-extra, semver), files drawn with
    # random.Random("summary-dev2-2026-12-22") after leaving out every file already in LABELS or heldout.HELDOUT
    {"path": f"{SYS_SITE}/click/utils.py", "must": r"echo|util|helper|stream|file",
     "gold": "Click utilities: echo, lazy files, stream helpers, app config dir, filename formatting."},
    {"path": f"{SYS_SITE}/click/exceptions.py", "must": r"exception|error",
     "gold": "Click's exceptions: usage errors, bad parameters, abort and exit."},
    {"path": f"{SYS_SITE}/click/core.py", "must": r"command|context|option|param|core|click",
     "gold": "Click's core: Context, Command, Group, Option and Argument classes."},
    {"path": f"{SYS_SITE}/click/_winconsole.py", "must": r"windows|console",
     "gold": "Unicode console input and output streams for the Windows console."},
    {"path": f"{SYS_SITE}/jinja2/compiler.py", "must": r"compil|python code|code gen",
     "gold": "Compiles Jinja's parsed template nodes into Python code."},
    {"path": f"{SYS_SITE}/jinja2/loaders.py", "must": r"load",
     "gold": "Template loaders: from the file system, packages, dicts, functions and prefixes."},
    {"path": f"{SYS_SITE}/jinja2/environment.py", "must": r"environment|template",
     "gold": "Jinja's Environment and Template classes: configuration, compiling and rendering templates."},
    {"path": f"{SYS_SITE}/jinja2/_identifier.py", "must": r"identifier|regex|pattern|unicode|name",
     "gold": "A generated regex matching the Unicode characters allowed in identifiers."},
    {"path": f"{SYS_SITE}/requests/sessions.py", "must": r"session",
     "gold": "Session object that keeps cookies, auth and proxies across requests."},
    {"path": f"{SYS_SITE}/requests/exceptions.py", "must": r"exception|error",
     "gold": "The exceptions Requests raises: connection, timeout, HTTP and URL errors."},
    {"path": f"{SYS_SITE}/requests/adapters.py", "must": r"adapter|transport|connection",
     "gold": "Transport adapters: HTTPAdapter sends requests over urllib3 connection pools."},
    {"path": f"{SYS_SITE}/requests/status_codes.py", "must": r"status|code",
     "gold": "Maps HTTP status names like 'ok' or 'teapot' to their numeric codes."},
    {"path": f"{DESKTOP}/debug/src/index.js", "must": r"browser|node|load|electron",
     "gold": "Loads debug's browser build in Electron renderers and browsers, else the Node build."},
    {"path": f"{DESKTOP}/debug/package.json", "must": r"debug",
     "gold": "npm package manifest for debug, a lightweight debugging utility for Node.js and browsers."},
    {"path": f"{DESKTOP}/fs-extra/lib/copy/index.js", "must": r"copy",
     "gold": "Exports fs-extra's copy, accepting callbacks or promises."},
    {"path": f"{DESKTOP}/fs-extra/lib/empty/index.js", "must": r"empt|director",
     "gold": "Empties a directory, creating it if missing (async and sync)."},
    {"path": f"{DESKTOP}/fs-extra/lib/remove/rimraf.js", "must": r"remov|delet|rimraf|rm -rf",
     "gold": "Recursively deletes files and folders (rm -rf), retrying busy files on Windows."},
    {"path": f"{DESKTOP}/fs-extra/lib/mkdirs/mkdirs.js", "must": r"mkdir|director|folder",
     "gold": "Creates a directory and its missing parents (mkdir -p)."},
    {"path": f"{DESKTOP}/semver/package.json", "must": r"semver|semantic|version",
     "gold": "npm package manifest for semver, the semantic version parser used by npm."},
    # proj_big (a copy of this repository; the same files are labelled here), drawn with the same seed
    {"path": "backend/cloud_server/auth.py", "must": r"auth|token|bearer",
     "gold": "Bearer-token auth middleware for the cloud server; public routes skip it."},
    {"path": "backend/whiteboard/tests/test_whiteboard_refactor.py", "must": r"\btest|refactor|rename",
     "gold": "Tests whiteboard refactors: renames, moves fixing imports, classes as blocks."},
    {"path": "backend/whiteboard/tests/test_agent_profile.py", "must": r"\btest|agent|profile",
     "gold": "Tests configuring, undoing and cloning an agent's profile."},
    {"path": "ml/ranking/stage3_training.py", "must": r"stage 3|stage3|calibrat|train",
     "gold": "Trains the Stage 3 ranker and fits and measures its calibrator."},
    {"path": "backend/whiteboard/tests/test_autopilot.py", "must": r"\btest|autopilot",
     "gold": "Tests Autopilot: planning a task, splitting it across agents, retries and asking."},
    {"path": "backend/__init__.py", "must": r"backend",
     "gold": "Plovane's backend package: the whiteboard and backend blocks."},
    {"path": "frontend/whiteboard/agent-studio.js", "must": r"agent",
     "gold": "Agent studio: place AI agents on the board, set them up and grant file access."},
    {"path": "backend/whiteboard/overlay_templates.py", "must": r"overlay|template",
     "gold": "Premade overlay templates with blanks the AI fills in per project."},
    {"path": "backend/cloud_server/app.py", "must": r"server|flask|route|cloud",
     "gold": "Cloud Flask server: auth, rate limits and routes forwarding to backend services."},
    {"path": "backend/whiteboard/ops/history.py", "must": r"undo|history|snapshot|git",
     "gold": "Whiteboard history operations: undo, redo, snapshots, change history and Git sync."},
    {"path": "backend/whiteboard/plo.py", "must": r"\bplo\b|language|pars",
     "gold": "Parses and writes Plo, the whiteboard's .plo text language."},
    {"path": "backend/whiteboard/tests/test_own_model.py", "must": r"\btest|own model|model",
     "gold": "Tests that the project's own model draws the whiteboard without outside AI."},
    {"path": "backend/whiteboard/ops/library.py", "must": r"librar|helper",
     "gold": "Whiteboard library operations: rank, insert, suggest, save and publish helpers."},
    {"path": "backend/whiteboard/plc.py", "must": r"\bplc\b|context|memory",
     "gold": "Parses and writes .plc context files: the project's agent memory on planes."},
    {"path": "frontend/landing/unsubscribe.js", "must": r"unsubscri",
     "gold": "Unsubscribe form: saves the email to Supabase or falls back to a mailto link."},
    {"path": "backend/whiteboard/tests/whiteboard_helpers.py", "must": r"\btest|helper|set-?up|fixture",
     "gold": "Shared test setup: temporary project, small library and scripted LLM."},
    {"path": "frontend/whiteboard/whiteboard.js", "must": r"whiteboard|board|canvas",
     "gold": "Main whiteboard page: loads and draws the board and sends user actions to the server."},
    {"path": "frontend/whiteboard/view-setup.js", "must": r"setup|view|overlay|base",
     "gold": "View setup: Atlas's setup questions and the panel of bases, overlays and linked .plo files."},
    # React components and TypeScript services (examples/courier; none was labelled before)
    {"path": "examples/courier/web/src/screens/Checkout.tsx", "must": r"checkout|order|basket|pay",
     "gold": "Checkout screen: basket, promo code and a button that places and pays for the order."},
    {"path": "examples/courier/web/src/screens/Tracking.tsx", "must": r"track|courier|order",
     "gold": "Order tracking screen: polls where the courier is every 5 seconds."},
    {"path": "examples/courier/web/src/api.ts", "must": r"api|gateway|call|client|order",
     "gold": "The web app's API client: place, track and pay for orders through the gateway."},
    {"path": "examples/courier/notifications/src/worker.ts", "must": r"order event|notif|kafka|customer|event",
     "gold": "Kafka worker: tells customers about order events by push, SMS and email."},
    {"path": "examples/courier/gateway/src/proxy.ts", "must": r"forward|proxy|service",
     "gold": "Forwards gateway requests to backend services with a 5 second timeout."},
]
"""42 dev labels added 2026-12-22 because LABELS was saturated (32/32): each written by reading the file before
free_summary was run on it. Mix: Python/JS/TS, entry points, utilities, tests, package.json configs, React screens."""

LABELS = LABELS + NEW_LABELS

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
