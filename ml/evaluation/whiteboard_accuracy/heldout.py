"""A held-out set of hand-labelled files for the free one-line file summaries.

The 32 labels in summaries.py were used while improving readable.py, so they
are the dev set and no longer a fair test. These 40 files are new: none is in
summaries.LABELS. They mix this repository (backend, ml, cli, frontend,
examples), installed Python packages (requests, click, flask, jinja2, urllib3,
packaging, rich, idna, tqdm, yaml, charset_normalizer) and npm packages
(react-dom, scheduler, once, wrappy, pump, env-paths, escape-string-regexp,
boolean, sumchecker, json-stringify-safe), and modules, tests, configs in
code, index files, type declarations and command lines.

Labels were written on 2026-12-21 by reading each file, before running the
scorer on any of them, and are not to be tuned after seeing scores. Each label
is judged by summaries.judge with the same three criteria as the dev set.
"""

from __future__ import annotations

SYS_SITE = "/opt/miniconda3/lib/python3.11/site-packages"
DESKTOP = "frontend/desktop/node_modules"

HELDOUT: list[dict[str, str]] = [
    # this repository: Python
    {"path": "cli/__main__.py", "must": r"\bcli\b|command|plovane|entry|python -m",
     "gold": "Lets `python -m cli` run the plovane command line."},
    {"path": "cli/config.py", "must": r"config|setting",
     "gold": "Loads and saves the CLI's user config in ~/.plovane/config.json."},
    {"path": "cli/services/local.py", "must": r"http|client|backend|api|endpoint",
     "gold": "HTTP client for the local backend's register, login and recommendation routes."},
    {"path": "backend/project_ingestion/language.py", "must": r"language",
     "gold": "Guesses a file's language name from its extension."},
    {"path": "backend/whiteboard/sandbox.py", "must": r"\btest|sandbox|pytest",
     "gold": "Runs affected tests on a temporary copy of the project with proposed changes."},
    {"path": "backend/library_db/load_seed.py", "must": r"seed|load|librar|entr",
     "gold": "Loads ml/data/entries.jsonl into the library database as blocks."},
    {"path": "backend/whiteboard/ai_queue.py", "must": r"queue|line|turn|one .*at a time|job",
     "gold": "First-come first-served queue so whiteboard AI jobs run one at a time."},
    {"path": "backend/whiteboard/tests/test_trace.py", "must": r"\btest|trace|coverage",
     "gold": "Tests /trace: running a pytest file under coverage and recording lines run."},
    {"path": "ml/ranking/__init__.py", "must": r"rank",
     "gold": "Ranking package: three-stage ranking, calibration and diversification exports."},
    {"path": "ml/retrieval/keyword.py", "must": r"keyword|bm25|search|token",
     "gold": "Keyword search: code-aware tokenizing and an in-memory BM25 index."},
    {"path": "ml/training/fetch_weights.py", "must": r"weight|download|fetch",
     "gold": "Downloads encoder weights from a URL, checks the SHA-256 and unpacks them."},
    {"path": "ml/evaluation/gates.py", "must": r"gate|release|regress",
     "gold": "Release gates: block a release when ranking metrics regress past a tolerance."},
    # this repository: JS/TS
    {"path": "frontend/whiteboard/lod.js", "must": r"text|zoom|readab|hide|hidden|level of detail|small",
     "gold": "Hides whiteboard text too small to read at the current zoom."},
    {"path": "frontend/whiteboard/naming.js", "must": r"name|naming",
     "gold": "Names each whiteboard group by its most distinctive path words."},
    {"path": "frontend/whiteboard/tests/lod.test.js", "must": r"\btest|check|lod",
     "gold": "Tests text hiding thresholds, card detail levels and arrow label placement."},
    {"path": "frontend/whiteboard/tasks.js", "must": r"task",
     "gold": "Shows long-running tasks and their time left on the whiteboard."},
    {"path": "examples/courier/gateway/src/server.ts", "must": r"gateway|server|route|express|proxy|forward",
     "gold": "Express API gateway: authenticates, rate-limits and forwards requests to services."},
    {"path": "examples/courier/gateway/src/auth.ts", "must": r"token|sign|auth|verif",
     "gold": "Signs and verifies HMAC user tokens with an expiry."},
    # installed Python packages
    {"path": f"{SYS_SITE}/requests/api.py", "must": r"request|http|get|post",
     "gold": "The requests API: request, get, post and other HTTP method helpers."},
    {"path": f"{SYS_SITE}/click/termui.py", "must": r"terminal|prompt|confirm|progress|style|termin",
     "gold": "Terminal helpers: prompts, confirmation, progress bars, colours and pager."},
    {"path": f"{SYS_SITE}/flask/cli.py", "must": r"\bcli\b|command|flask",
     "gold": "Flask's command line: find the app, run the dev server, shell and routes."},
    {"path": f"{SYS_SITE}/flask/__init__.py", "must": r"flask|export|package|api",
     "gold": "Flask package: re-exports Flask, Blueprint, request, session and helpers."},
    {"path": f"{SYS_SITE}/jinja2/lexer.py", "must": r"lex|token",
     "gold": "Jinja's lexer: turns template source into a stream of tokens."},
    {"path": f"{SYS_SITE}/urllib3/util/retry.py", "must": r"retr",
     "gold": "Retry configuration: counts, backoff and status codes for HTTP requests."},
    {"path": f"{SYS_SITE}/packaging/version.py", "must": r"version",
     "gold": "Parses and compares PEP 440 version strings."},
    {"path": f"{SYS_SITE}/rich/markdown.py", "must": r"markdown",
     "gold": "Renders Markdown to the terminal with rich."},
    {"path": f"{SYS_SITE}/idna/core.py", "must": r"idna|domain|internationali[sz]ed|punycode",
     "gold": "Encodes and decodes internationalized domain names (IDNA 2008)."},
    {"path": f"{SYS_SITE}/tqdm/cli.py", "must": r"\bcli\b|command|pipe|progress",
     "gold": "Command line tqdm: shows progress for data piped through it."},
    {"path": f"{SYS_SITE}/yaml/__init__.py", "must": r"yaml",
     "gold": "PyYAML's API: load, dump and safe_load YAML documents."},
    {"path": f"{SYS_SITE}/charset_normalizer/cli/__main__.py", "must": r"charset|encoding|detect|\bcli\b|command",
     "gold": "Command line: detects the character encoding of the given files."},
    # npm packages
    {"path": "node_modules/react-dom/index.js", "must": r"production|development|load|export|entry",
     "gold": "Loads ReactDOM's production or development build depending on NODE_ENV."},
    {"path": "node_modules/scheduler/index.js", "must": r"production|development|load|export|entry",
     "gold": "Loads the scheduler's production or development build depending on NODE_ENV."},
    {"path": f"{DESKTOP}/once/once.js", "must": r"once|single|first call",
     "gold": "Wraps a function so it runs only once, optionally throwing on repeats."},
    {"path": f"{DESKTOP}/wrappy/wrappy.js", "must": r"wrap",
     "gold": "Wraps a function while keeping its own properties on the result."},
    {"path": f"{DESKTOP}/pump/index.js", "must": r"stream|pipe",
     "gold": "Pipes streams together and destroys them all when one fails or closes."},
    {"path": f"{DESKTOP}/env-paths/index.d.ts", "must": r"path|director|folder",
     "gold": "Types for env-paths: per-platform data, config, cache, log and temp directories."},
    {"path": f"{DESKTOP}/escape-string-regexp/index.js", "must": r"escape|regex|regular expression",
     "gold": "Escapes special regular expression characters in a string."},
    {"path": f"{DESKTOP}/boolean/lib/isBooleanable.ts", "must": r"boolean|true|false",
     "gold": "Checks whether a value can be read as a boolean."},
    {"path": f"{DESKTOP}/sumchecker/index.test-d.ts", "must": r"\btest|type|checksum|sumchecker",
     "gold": "Type tests for sumchecker's checksum validation API."},
    {"path": f"{DESKTOP}/json-stringify-safe/stringify.js", "must": r"json|stringify|serial|circular",
     "gold": "JSON.stringify that replaces circular references instead of throwing."},
]
"""Held-out hand labels: gold one-liner and the words a good summary must use."""
