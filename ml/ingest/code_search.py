"""Find reusable code for one need, out on the open web: GitHub's code search, package registries and Hugging Face.

Repository search (``connectors.discover``) matches names and descriptions, so "validate an ISBN" finds popular
repos that mention ISBNs, not the function that checks one. This module searches the code itself:

* **GitHub code search** finds the files that contain the words of the need, in any public repository. Each file
  is read at its pinned commit, its functions are extracted with the library's own extractor
  (:mod:`ml.ingest.extract`) and the one that best fits the need is named, with its licence (the licence gate,
  :func:`connectors.verdict_of`) and the repository's stars.
* **Packages first**: when the file belongs to a published package (its ``pyproject.toml``, ``setup.py`` or
  ``package.json`` names one that PyPI or npm serves from this repository), installing it beats copying code.
* **Hugging Face models**: a need that is an AI task (summarise, translate, classify, transcribe...) gets the most
  downloaded permissively licensed model for that task, with the line that runs it.

Nothing is added to the library here; ``ml.ingest.library.add(..., only_paths=[path])`` takes a chosen file's
functions in with their citations. GitHub allows 10 code searches a minute with a token (``GITHUB_TOKEN``) and none
without one; :class:`Pace` waits for the window instead of failing.
"""

from __future__ import annotations

import json
import math
import re
import sys
import threading
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from ml.ingest import connectors
from ml.ingest.connectors import ConnectorError, http_bytes, http_json

FetchJson = Callable[..., Any]
FetchBytes = Callable[..., bytes | None]

CODE_SEARCHES_PER_MINUTE = 9
"""GitHub allows 10 code searches a minute; one is kept spare for a person's own searches."""
MAX_WAIT_SECONDS = 65
MAX_REPO_KB = 150_000
"""Repositories bigger than this (in GitHub's KB) are never cloned for one function (RosettaCodeData is GBs)."""
MAX_FILE_BYTES = 300_000
STOP = frozenset("""a an and the of to for in on with from by into as at or is are be it its this that using use
make makes get gets do does how via over under when then than each every one two some any all my your our their new
function code helper library simple small way python javascript typescript js ts""".split())
VERBS = frozenset("""validate check create parse send convert format calculate compute add find read write fetch load
save build generate update delete remove list show return handle run process store set number""".split())
"""Words every need uses: they come after the words that say what the need is about (isbn before validate)."""
GENERIC = frozenset("""http https request requests api apis data file files web url urls json python app apps failed
error errors book books title titles user users item items text page pages value values string strings list""".split())
"""Words too common to say which package a need wants ("retry failed HTTP requests" is about retry, not requests)."""
PACKAGE_MIN_STARS = 50
"""A repository needs this many stars before its package is offered as the way to reuse it."""
WORKERS = 6
NODE_BUILTINS = frozenset("""assert buffer child_process cluster crypto dgram dns events fs http http2 https net os path
perf_hooks process querystring readline stream string_decoder timers tls tty url util v8 vm worker_threads zlib""".split())
PYTHON_ALIASES = {"yaml": "pyyaml", "dateutil": "python-dateutil", "bs4": "beautifulsoup4", "PIL": "pillow",
                  "sklearn": "scikit-learn", "cv2": "opencv-python", "dotenv": "python-dotenv", "jwt": "pyjwt",
                  "slugify": "python-slugify", "magic": "python-magic", "docx": "python-docx", "attr": "attrs",
                  "Crypto": "pycryptodome", "OpenSSL": "pyopenssl", "telegram": "python-telegram-bot"}
"""Python modules whose PyPI package has another name."""
LICENSE_NAMES = {"mit": "MIT", "mit license": "MIT", "apache 2.0": "Apache-2.0", "apache software license": "Apache-2.0",
                 "apache license 2.0": "Apache-2.0", "apache license version 2.0": "Apache-2.0", "apache2": "Apache-2.0",
                 "bsd": "BSD-3-Clause", "bsd license": "BSD-3-Clause", "isc": "ISC", "isc license iscl": "ISC",
                 "the unlicense unlicense": "Unlicense", "python software foundation license": "PSF-2.0",
                 "mozilla public license 2.0 mpl 2.0": "MPL-2.0"}
"""How PyPI packages write their licence, as SPDX ids for the licence gate."""
EXTENSIONS = {"python": ("py",), "javascript": ("js", "mjs", "cjs", "jsx"), "typescript": ("ts", "tsx")}
TASKS = (
    (r"summar", "summarization"), (r"translat", "translation"), (r"transcri|speech to text|speech-to-text", "automatic-speech-recognition"),
    (r"text to speech|text-to-speech|\btts\b", "text-to-speech"), (r"sentiment|classif\w* (?:text|review|comment|email)", "text-classification"),
    (r"classif\w* (?:image|photo|picture)|image classif", "image-classification"), (r"detect\w* object|object detect", "object-detection"),
    (r"embedding|semantic search|similar (?:text|sentence)", "sentence-similarity"), (r"question answer|answer question", "question-answering"),
    (r"\bocr\b|read text (?:from|in) (?:image|photo)|caption", "image-to-text"), (r"named entit|\bner\b", "token-classification"),
    (r"generat\w* (?:text|story|reply|answer)|chatbot|\bllm\b", "text-generation"), (r"generat\w* (?:image|picture)|text to image", "text-to-image"),
)
"""Words of a need that make it an AI task, and the Hugging Face pipeline tag that serves it."""


class Pace:
    """A sliding one-minute window of GitHub code searches, shared by every caller in this process."""

    # Input: per_minute (int), clock (Callable[[], float]), sleep (Callable[[float], None])
    # Output: None
    # Processing: An empty window.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def __init__(self, per_minute: int = CODE_SEARCHES_PER_MINUTE, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.per_minute, self.clock, self.sleep = per_minute, clock, sleep
        self.times: list[float] = []
        self.lock = threading.Lock()

    # Input: None
    # Output: None
    # Processing: Wait until one more search fits in the window (at most MAX_WAIT_SECONDS), then count it.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def wait(self) -> None:
        with self.lock:
            now = self.clock()
            self.times = [t for t in self.times if now - t < 60]
            if len(self.times) >= self.per_minute:
                pause = min(60 - (now - self.times[0]) + 0.5, MAX_WAIT_SECONDS)
                if pause > 0:
                    self.sleep(pause)
                now = self.clock()
                self.times = [t for t in self.times if now - t < 60]
            self.times.append(now)


PACE = Pace()
_repos: dict[str, dict[str, Any] | None] = {}
_packages: dict[tuple[str, str], str | None] = {}


# Input: query (str)
# Output: list[str]
# Processing: The words of a need that code would contain, most telling first (generic verbs like validate last, then longest first): no filler, no duplicates, no version numbers (isbn-13 is isbn).
# Changed by: Claude Code
# Date: 2026-12-14
def keywords(query: str) -> list[str]:
    seen: dict[str, None] = {}
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_+#-]*", query.lower()):
        word = re.sub(r"-?\d+$", "", word.strip("-"))  # "isbn-13" is about isbn
        if len(word) > 2 and word not in STOP:
            seen.setdefault(word, None)
    return sorted(seen, key=lambda w: (w in VERBS, -len(w)))


# Input: words (list[str])
# Output: list[str]
# Processing: The words that say what a need is about, for finding its package: no generic verbs (validate, send) or everyday words (http, requests, title).
# Changed by: Claude Code
# Date: 2026-12-14
def subject_of(words: list[str]) -> list[str]:
    return [w for w in words if w not in VERBS and w not in GENERIC]


# Input: query (str), language (str | None)
# Output: list[str]
# Processing: GitHub code search queries for a need, most specific first: its three most telling words, then two.
# Changed by: Claude Code
# Date: 2026-12-14
def code_queries(query: str, language: str | None) -> list[str]:
    words = keywords(query)
    lang = f" language:{connectors.GITHUB_LANGUAGES.get((language or '').lower(), language)}" if language else ""
    forms: list[str] = []
    for count in (3, 2):
        if len(words) >= count or (count == 2 and words):
            form = " ".join(words[:count]) + lang
            if form not in forms:
                forms.append(form)
    return forms


# Input: query (str), fetch_json (FetchJson), pace (Pace), per_page (int)
# Output: list[dict[str, Any]]
# Processing: One GitHub code search: the files found, each as repository, path, pinned commit and link.
# Changed by: Claude Code
# Date: 2026-12-14
def github_code(query: str, *, fetch_json: FetchJson = http_json, pace: Pace = PACE, per_page: int = 20) -> list[dict[str, Any]]:
    headers = connectors.github_headers()
    if "Authorization" not in headers:
        raise ConnectorError("GitHub code search needs a token: start Plovane with GITHUB_TOKEN=$(gh auth token)")
    pace.wait()
    url = "https://api.github.com/search/code?" + urllib.parse.urlencode({"q": query, "per_page": per_page})
    data = fetch_json(url, headers=headers) or {}
    hits = []
    for item in data.get("items", []):
        commit = re.search(r"/blob/([0-9a-f]{40})/", item.get("html_url", ""))
        hits.append({"repo": item["repository"]["full_name"], "path": item["path"],
                     "commit": commit.group(1) if commit else None, "url": item.get("html_url", ""),
                     "fork": bool(item["repository"].get("fork"))})
    return hits


# Input: full_name (str), fetch_json (FetchJson)
# Output: dict[str, Any] | None
# Processing: A repository's licence, stars, size and state (cached): what decides whether its code may and should be used.
# Changed by: Claude Code
# Date: 2026-12-14
def repo_info(full_name: str, fetch_json: FetchJson = http_json) -> dict[str, Any] | None:
    if full_name not in _repos:
        data = fetch_json(f"https://api.github.com/repos/{full_name}", headers=connectors.github_headers())
        _repos[full_name] = None if not data else {
            "license": (data.get("license") or {}).get("spdx_id"), "stars": data.get("stargazers_count") or 0,
            "size_kb": data.get("size") or 0, "archived": bool(data.get("archived")), "fork": bool(data.get("fork")),
            "description": data.get("description") or "", "pushed_at": data.get("pushed_at"),
        }
    return _repos[full_name]


# Input: repo (str), commit (str), path (str), fetch_bytes (FetchBytes)
# Output: str | None
# Processing: One file of a repository at a pinned commit, as text, or None when it is missing or too big.
# Changed by: Claude Code
# Date: 2026-12-14
def raw_file(repo: str, commit: str, path: str, fetch_bytes: FetchBytes = http_bytes) -> str | None:
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{urllib.parse.quote(path)}"
    body = fetch_bytes(url, limit=MAX_FILE_BYTES)
    return body.decode("utf-8", errors="replace") if body else None


# Input: name (str), doc (str), code (str), words (list[str])
# Output: float
# Processing: How well a function fits a need: the share of the need's words found in its name (counted twice), docstring and code.
# Changed by: Claude Code
# Date: 2026-12-14
def fit(name: str, doc: str, code: str, words: list[str]) -> float:
    if not words:
        return 0.0
    name, doc, code = name.lower(), doc.lower(), code.lower()
    score = sum(2.0 * (w in name) + 1.0 * (w in doc) + 0.5 * (w in code) for w in words)
    return round(score / (3.5 * len(words)), 3)


# Input: text (str), path (str), words (list[str])
# Output: dict[str, Any] | None
# Processing: The function of a file that best fits the need and uses one of its subject words (isbn, not only validate), found with the library's own extractor so it is one the library could take; or None.
# Changed by: Claude Code
# Date: 2026-12-14
def best_function(text: str, path: str, words: list[str]) -> dict[str, Any] | None:
    from ml.ingest.extract import extract

    try:
        units = extract(text, path)
    except Exception:  # a file the parser cannot read is skipped, not fatal
        return None
    subject = subject_of(words) or words
    about = lambda u: any(w in f"{u.name} {u.docstring} {u.code}".lower() for w in subject)  # noqa: E731
    scored = [(fit(u.name, u.docstring, u.code, words), u) for u in units if not u.is_template and about(u)]
    scored = [(s, u) for s, u in scored if s > 0]
    if not scored:
        return None
    score, unit = max(scored, key=lambda pair: (pair[0], -len(pair[1].code)))
    return {"name": unit.name, "fit": score, "lines": [unit.start_line, unit.end_line],
            "signature": unit.signature, "doc": (unit.docstring or "").strip().split("\n")[0][:160]}


# Input: repo (str), commit (str), language (str | None), fetch_json (FetchJson), fetch_bytes (FetchBytes)
# Output: str | None
# Processing: The package a repository publishes ("pypi:isbnlib", "npm:slugify"), when its manifest names one that the registry serves from this repository; cached.
# Changed by: Claude Code
# Date: 2026-12-14
def package_of(repo: str, commit: str, language: str | None, *, fetch_json: FetchJson = http_json,
               fetch_bytes: FetchBytes = http_bytes) -> str | None:
    key = (repo, (language or "").lower())
    if key in _packages:
        return _packages[key]
    found = None
    try:
        if key[1] in ("", "python"):
            for manifest, pattern in (("pyproject.toml", r'^\s*name\s*=\s*["\']([A-Za-z0-9_.-]+)["\']'),
                                      ("setup.cfg", r"^\s*name\s*=\s*([A-Za-z0-9_.-]+)\s*$"),
                                      ("setup.py", r'name\s*=\s*["\']([A-Za-z0-9_.-]+)["\']')):
                text = raw_file(repo, commit, manifest, fetch_bytes) or ""
                name = re.search(pattern, text, re.MULTILINE)
                if name and served_from(fetch_json(f"https://pypi.org/pypi/{name.group(1)}/json"), repo):
                    found = f"pypi:{name.group(1)}"
                    break
        if not found and key[1] in ("", "javascript", "typescript"):
            text = raw_file(repo, commit, "package.json", fetch_bytes)
            name = (json.loads(text).get("name") if text else None) if text and text.strip().startswith("{") else None
            if name and served_from(fetch_json(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}"), repo):
                found = f"npm:{name}"
    except (ConnectorError, ValueError):
        found = None
    _packages[key] = found
    return found


# Input: data (Any), repo (str)
# Output: bool
# Processing: Whether a registry's record of a package points at this repository (so the name is not someone else's package).
# Changed by: Claude Code
# Date: 2026-12-14
def served_from(data: Any, repo: str) -> bool:
    return bool(data) and f"github.com/{repo.lower()}" in json.dumps(data).lower()


# Input: package (str)
# Output: str
# Processing: The line that installs a package.
# Changed by: Claude Code
# Date: 2026-12-14
def install_line(package: str) -> str:
    where, _, name = package.partition(":")
    return f"pip install {name}" if where == "pypi" else f"npm install {name}"


# Input: query (str), language (str | None), limit (int), fetch_json (FetchJson), fetch_bytes (FetchBytes), pace (Pace)
# Output: dict[str, Any]
# Processing: Search GitHub's code for a need (files checked in parallel) and return the best files to reuse, each with its best function, licence, stars and the package it ships in; refused files with why; and the packages other people's code for this need imports most (packages_for).
# Changed by: Claude Code
# Date: 2026-12-14
def find_code(query: str, language: str | None = None, *, limit: int = 5, fetch_json: FetchJson = http_json,
              fetch_bytes: FetchBytes = http_bytes, pace: Pace = PACE) -> dict[str, Any]:
    words = keywords(query)
    report: dict[str, Any] = {"searched": [], "found": [], "refused": []}
    hits: list[dict[str, Any]] = []
    for form in code_queries(query, language):
        report["searched"].append(f"github code: {form}")
        hits = [h for h in github_code(form, fetch_json=fetch_json, pace=pace) if h["commit"]]
        if len(hits) >= 3:
            break
    exts = EXTENSIONS.get((language or "").lower())
    first: dict[str, dict[str, Any]] = {}  # one file per repository: its best-matching one comes first
    for hit in hits:
        if not exts or hit["path"].lower().endswith(exts):
            first.setdefault(hit["repo"], hit)

    # Input: hit (dict[str, Any])
    # Output: tuple[str, dict[str, Any], set[str]] | None
    # Processing: Check one file: its repository's licence and state, its best function ("found" or "refused"), and the packages it imports (counted even when its own code may not be copied: installing a package copies nothing of theirs).
    # Changed by: Claude Code
    # Date: 2026-12-14
    def check(hit: dict[str, Any]) -> tuple[str, dict[str, Any], set[str]] | None:
        info = repo_info(hit["repo"], fetch_json)
        if info is None:
            return None
        text = raw_file(hit["repo"], hit["commit"], hit["path"], fetch_bytes) or ""
        used = imports_of(text, hit["path"], hit["repo"])
        ok, reason = connectors.verdict_of(info["license"])
        why = (reason if not ok else "archived" if info["archived"] else "a fork" if info["fork"] or hit["fork"]
               else "too big to fetch for one function" if info["size_kb"] > MAX_REPO_KB else "")
        if why:
            return "refused", {"repo": hit["repo"], "path": hit["path"], "reason": why}, used
        function = best_function(text, hit["path"], words) if text else None
        if function is None:
            return "skipped", {}, used
        start, end = function["lines"]
        return "found", {
            "repo": hit["repo"], "path": hit["path"], "commit": hit["commit"], "function": function,
            "url": f"https://github.com/{hit['repo']}/blob/{hit['commit']}/{hit['path']}#L{start}-L{end}",
            "license": info["license"], "stars": info["stars"],
            "score": round(function["fit"] + 0.08 * math.log10(1 + info["stars"]), 3),
        }, used

    votes: Counter = Counter()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for result in pool.map(lambda h: safely(check, h), list(first.values())[: limit * 4]):
            if result:
                kind, record, used = result
                votes.update(used)
                if kind != "skipped":
                    report[kind].append(record)
    report["found"].sort(key=lambda f: -f["score"])
    report["found"] = report["found"][:limit]
    for found in report["found"][:3]:  # a package is checked only for the best few: two registry calls each
        package = package_of(found["repo"], found["commit"], language, fetch_json=fetch_json, fetch_bytes=fetch_bytes)
        if package:
            found["package"], found["install"] = package, install_line(package)
    report["packages"] = packages_for(query, language, votes, fetch_json=fetch_json, fetch_bytes=fetch_bytes)
    return report


# Input: check (Callable), item (Any)
# Output: Any
# Processing: check(item), or None when the network or a parser fails, so one bad file never stops a search.
# Changed by: Claude Code
# Date: 2026-12-14
def safely(check: Callable[[Any], Any], item: Any) -> Any:
    try:
        return check(item)
    except (ConnectorError, OSError, ValueError, KeyError):
        return None


# Input: text (str), path (str), repo (str)
# Output: set[str]
# Processing: The outside packages a file imports (Python modules not in the standard library; npm packages, not Node's own modules), without the repository's own modules.
# Changed by: Claude Code
# Date: 2026-12-14
def imports_of(text: str, path: str, repo: str) -> set[str]:
    own = {part.lower() for part in re.split(r"[/.]", path)} | {repo.split("/")[-1].lower().replace("-", "_")}
    found: set[str] = set()
    if path.endswith(".py"):
        for match in re.finditer(r"^\s*(?:from\s+([A-Za-z_]\w*)[\w.]*\s+import|import\s+([A-Za-z_][\w.]*(?:\s*,\s*[A-Za-z_][\w.]*)*))",
                                 text, re.MULTILINE):
            names = [match.group(1)] if match.group(1) else [n.strip().split(".")[0] for n in match.group(2).split(",")]
            found.update(n for n in names if n and n not in sys.stdlib_module_names and n != "__future__")
    else:
        for match in re.finditer(r"""(?:require\(\s*|from\s+|import\s+)['"]([^'"./][^'"]*)['"]""", text):
            name = match.group(1)
            name = "/".join(name.split("/")[:2]) if name.startswith("@") else name.split("/")[0]
            if not name.startswith("node:") and name not in NODE_BUILTINS:
                found.add(name)
    return {n for n in found if n.lower() not in own}


# Input: data (dict[str, Any])
# Output: str | None
# Processing: A PyPI package's licence as an SPDX id: its licence expression, a short licence field, or its classifiers.
# Changed by: Claude Code
# Date: 2026-12-14
def pypi_license(info: dict[str, Any]) -> str | None:
    text = info.get("license_expression") or ""
    if not text and info.get("license") and len(info["license"]) <= 40 and "\n" not in info["license"]:
        text = info["license"]
    if not text:
        for classifier in info.get("classifiers") or []:
            if classifier.startswith("License :: "):
                text = classifier.rsplit("::", 1)[-1].strip()
                break
    simple = re.sub(r"[^a-z0-9.]+", " ", text.lower()).strip()
    return LICENSE_NAMES.get(simple, text or None)


# Input: name (str), language (str | None), fetch_json (FetchJson)
# Output: dict[str, Any] | None
# Processing: A package's registry record (name, summary, licence, link) on PyPI for Python and npm for JavaScript, or None.
# Changed by: Claude Code
# Date: 2026-12-14
def registry_record(name: str, language: str | None, fetch_json: FetchJson = http_json) -> dict[str, Any] | None:
    if (language or "python").lower() == "python":
        package = PYTHON_ALIASES.get(name, name)
        data = fetch_json(f"https://pypi.org/pypi/{urllib.parse.quote(package)}/json")
        if not data:
            return None
        info = data.get("info") or {}
        return {"package": f"pypi:{info.get('name') or package}", "about": info.get("summary") or "",
                "license": pypi_license(info), "url": f"https://pypi.org/project/{info.get('name') or package}/"}
    data = fetch_json(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}")
    if not data:
        return None
    license_value = data.get("license")
    return {"package": f"npm:{name}", "about": data.get("description") or "",
            "license": license_value if isinstance(license_value, str) else (license_value or {}).get("type"),
            "url": f"https://www.npmjs.com/package/{name}"}


# Input: query (str), language (str | None), votes (Counter), limit (int), fetch_json (FetchJson), fetch_bytes (FetchBytes)
# Output: list[dict[str, Any]]
# Processing: The packages to install for a need, best first: those that other projects' code for this need imports (from two or more repositories, about the need by their name or summary, licence passing the gate), then popular repositories named after the need that publish a package.
# Changed by: Claude Code
# Date: 2026-12-14
def packages_for(query: str, language: str | None, votes: Counter, *, limit: int = 3, fetch_json: FetchJson = http_json,
                 fetch_bytes: FetchBytes = http_bytes) -> list[dict[str, Any]]:
    words = keywords(query)
    stems = [w[:5] for w in subject_of(words)]

    # Input: name (str)
    # Output: dict[str, Any] | None
    # Processing: One imported package, kept when it is about the need and its licence passes.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def imported(name: str) -> dict[str, Any] | None:
        record = registry_record(name, language, fetch_json)
        if not record:
            return None
        text = f"{name} {record['package']} {record['about']}".lower()
        if not stems or not any(stem in text for stem in stems) or not connectors.verdict_of(record["license"])[0]:
            return None
        return {**record, "install": install_line(record["package"]), "used_by": votes[name]}

    common = [name for name, count in votes.most_common(12) if count >= 2]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        chosen = [p for p in pool.map(lambda n: safely(imported, n), common) if p]
    for extra in named_packages(words, language, fetch_json=fetch_json, fetch_bytes=fetch_bytes):
        if all(extra["package"] != p["package"] for p in chosen):
            chosen.append(extra)
    return chosen[:limit]


# Input: words (list[str]), language (str | None), fetch_json (FetchJson), fetch_bytes (FetchBytes)
# Output: list[dict[str, Any]]
# Processing: Popular permissively licensed repositories tagged with a main word of the need as a GitHub topic (tenacity: retry) or named after it (python-slugify: slug), whose name or description is about it, that publish a package; most stars first.
# Changed by: Claude Code
# Date: 2026-12-14
def named_packages(words: list[str], language: str | None, *, fetch_json: FetchJson = http_json,
                   fetch_bytes: FetchBytes = http_bytes) -> list[dict[str, Any]]:
    subject = subject_of(words)[:3]
    pool: dict[str, Any] = {}
    for word in subject:
        # Libraries tag themselves with what they do (tenacity: retry), or are named after it (python-slugify).
        for form, named_only in ((f"topic:{word}", False), (f"{word} in:name", True)):
            try:
                for found in connectors.discover("github", form, language=language, limit=6, fetch_json=fetch_json):
                    if not named_only or word.replace("-", "") in found.source.repo.lower().replace("-", ""):
                        pool.setdefault(found.source.key, found)
            except ConnectorError:
                continue
    stems = [w.replace("-", "")[:5] for w in subject]
    about = lambda f: any(st in f"{f.source.repo} {f.description or ''}".lower().replace("-", "") for st in stems)  # noqa: E731
    popular = sorted((f for f in pool.values() if f.eligible and (f.stars or 0) >= PACKAGE_MIN_STARS and about(f)),
                     key=lambda f: -(f.stars or 0))[:3]

    # Input: found (Any)
    # Output: dict[str, Any] | None
    # Processing: The package one popular repository publishes, with what a person needs to choose it.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def one(found: Any) -> dict[str, Any] | None:
        full = f"{found.source.owner}/{found.source.repo}"
        package = package_of(full, "HEAD", language, fetch_json=fetch_json, fetch_bytes=fetch_bytes)
        return package and {"package": package, "install": install_line(package), "about": (found.description or "")[:160],
                            "license": found.license, "url": f"https://github.com/{full}", "stars": found.stars}

    with ThreadPoolExecutor(max_workers=WORKERS) as pool_:
        return [p for p in pool_.map(lambda f: safely(one, f), popular) if p]


# Input: query (str)
# Output: str | None
# Processing: The Hugging Face pipeline tag of a need that is an AI task ("summarise reviews" is summarization), or None.
# Changed by: Claude Code
# Date: 2026-12-14
def task_of(query: str) -> str | None:
    text = query.lower()
    return next((tag for pattern, tag in TASKS if re.search(pattern, text)), None)


# Input: query (str), task (str | None), limit (int), fetch_json (FetchJson)
# Output: list[dict[str, Any]]
# Processing: The most downloaded Hugging Face models for an AI task whose licence passes the gate (for translation, those naming the need's other words, like a language, first), each with the line that runs it.
# Changed by: Claude Code
# Date: 2026-12-14
def find_models(query: str, task: str | None = None, *, limit: int = 3, fetch_json: FetchJson = http_json) -> list[dict[str, Any]]:
    task = task or task_of(query)
    params: dict[str, Any] = {"sort": "downloads", "direction": -1, "limit": 40}
    extra = [w for w in keywords(query) if w not in VERBS and not any(re.search(p, w) for p, _ in TASKS)]
    data: list[dict[str, Any]] = []
    if task:
        params["filter"] = task
        for word in (extra[:2] if task == "translation" else []):  # translate to Spanish: models naming Spanish first
            data = fetch_json("https://huggingface.co/api/models?" + urllib.parse.urlencode({**params, "search": word})) or []
            if data:
                break
    else:
        params["search"] = " ".join(extra[:2] or keywords(query)[:2])
    if not data:
        data = fetch_json("https://huggingface.co/api/models?" + urllib.parse.urlencode(params)) or []
    models = []
    for item in data:
        license_tag = next((t.split(":", 1)[1] for t in item.get("tags", []) if t.startswith("license:")), None)
        ok, _ = connectors.verdict_of(license_tag)
        if not ok:
            continue
        tag = item.get("pipeline_tag") or task
        models.append({"model": item["id"], "task": tag, "license": license_tag, "downloads": item.get("downloads", 0),
                       "url": f"https://huggingface.co/{item['id']}",
                       "use": f'from transformers import pipeline\nrun = pipeline("{tag}", model="{item["id"]}")'})
        if len(models) >= limit:
            break
    return models
