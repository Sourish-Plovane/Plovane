"""Live sources of reusable code, searched next to the library for every need, in any language.

The library cannot hold everything, so each search also looks where code lives today, as one more ranked source
(not a fallback that runs only when the library comes up empty):

* **GitHub code**: the files that contain the need's words, from repositories with a licence that passes the gate
  (:func:`ml.ingest.connectors.verdict_of`), not archived, not forks. Popular repositories come first. The
  function that fits is cut out with the library's extractor (Python, JavaScript, TypeScript), the outline's
  parser (16 more languages), or, for any other language (COBOL, Fortran, R, ...), the lines around the best match.
* **Package registries**: crates.io, RubyGems, Packagist, NuGet, Maven Central, pub.dev and npm, by downloads.
  Installing a maintained package beats copying code, so these come back as ``install_instead``.
* **Hugging Face**: for a need that is an AI task (summarise, translate, classify...), the most downloaded
  permissively licensed model, with the line that runs it.

Every provider runs at once under one time budget (``LIVE_BUDGET`` seconds). A provider still running when the
budget ends keeps going and caches what it finds, so asking again moments later gets it. Code found live carries
an id ``live:github:owner/repo:name@sha7``; :func:`adopt` turns it into a library entry (cited, licence text
included, tagged ``adopted``) the first time someone uses it.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable

LIVE_BUDGET = float(os.environ.get("PLOVANE_LIVE_BUDGET", "12"))
"""Seconds a search waits for live sources; slower ones finish in the background and are cached."""
CACHE_SECONDS = 3600
MIN_STARS = 10
"""Repositories with fewer stars are kept only when nothing more popular fits: some use means someone ran the code."""
FILES_PER_SEARCH = 8
"""Files read per GitHub code search: one per repository, best matches first."""
WINDOW = 30
"""Lines kept on each side of the best match when no parser knows the language."""
MAX_CODE_LINES = 160
"""Longer functions are not offered whole: they are rarely a reusable helper."""

EXTENSIONS: dict[str, tuple[str, ...]] = {
    "python": ("py",), "javascript": ("js", "mjs", "cjs", "jsx"), "typescript": ("ts", "tsx"),
    "cpp": ("cpp", "cc", "cxx", "hpp", "h"), "cuda": ("cu", "cuh"), "c": ("c", "h"), "java": ("java",),
    "csharp": ("cs",), "dart": ("dart",), "go": ("go",), "rust": ("rs",), "kotlin": ("kt", "kts"),
    "swift": ("swift",), "scala": ("scala",), "php": ("php",), "ruby": ("rb",), "lua": ("lua",),
    "cobol": ("cbl", "cob", "cpy"), "fortran": ("f90", "f95", "f03", "f", "for"), "r": ("r",), "julia": ("jl",),
    "haskell": ("hs",), "elixir": ("ex", "exs"), "erlang": ("erl",), "perl": ("pl", "pm"), "shell": ("sh", "bash"),
    "sql": ("sql",), "matlab": ("m",), "zig": ("zig",), "nim": ("nim",), "ocaml": ("ml",), "clojure": ("clj",),
    "fsharp": ("fs",), "vb": ("vb",), "pascal": ("pas",), "ada": ("adb", "ads"), "solidity": ("sol",),
}
"""File extensions per language, for languages the outline does not know too."""
GITHUB_NAMES = {"cpp": "c++", "csharp": "c#", "fsharp": "f#", "shell": "shell", "vb": "visual basic .net"}
"""GitHub's name for a language, where it differs from ours."""
REGISTRIES = {"rust": "crates", "ruby": "rubygems", "php": "packagist", "csharp": "nuget", "fsharp": "nuget",
              "java": "maven", "kotlin": "maven", "scala": "maven", "dart": "pubdev", "javascript": "npm",
              "typescript": "npm", "python": "pypi"}
"""The package registry each language installs from."""
COMMENT = {"python": "#", "ruby": "#", "r": "#", "shell": "#", "perl": "#", "julia": "#", "elixir": "#",
           "lua": "--", "sql": "--", "haskell": "--", "ada": "--", "cobol": "      *", "fortran": "!",
           "matlab": "%", "erlang": "%"}
"""The line comment of a language, for the attribution header (// for the rest)."""

TEST_MARKS = ("#[test]", "#[cfg(test)]", "@Test", "TEST(", "TEST_F(", "func Test", "assert_eq!(",
              "XCTAssert", "@pytest")
"""Signs that a function is a test, which is never the reusable helper a need asks for."""
TEST_PATHS = ("/test/", "/tests/", "/spec/", "/__tests__/", "_test.", "test_", ".spec.", ".test.", "/examples/",
              "/vendor/", "/third_party/", "/node_modules/", "/benchmark")

_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_found: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="plovane-live")


# -- Cutting a function out of a file ----------------------------------------------------------------------------

# Input: text (str), words (list[str])
# Output: float
# Processing: How many of the need's words a piece of text holds, as a share.
# Changed by: Claude Code
# Date: 2026-12-16
def share(text: str, words: list[str]) -> float:
    low = text.lower()
    return sum(w in low for w in words) / len(words) if words else 0.0


# Input: text (str), path (str), language (str), words (list[str])
# Output: dict[str, Any] | None
# Processing: The function of a file that best fits the need (name, signature, code, line range); for a language no parser knows, the lines around the best match.
# Changed by: Claude Code
# Date: 2026-12-16
def cut_function(text: str, path: str, language: str, words: list[str]) -> dict[str, Any] | None:
    from ml.ingest import code_search
    from ml.serving import outline

    lines = text.splitlines()
    if language in ("python", "javascript", "typescript"):
        best = code_search.best_function(text, path, words)
        if best:
            start, end = best["lines"]
            return {"name": best["name"], "signature": best["signature"] or "", "doc": best["doc"],
                    "lines": [start, end], "code": "\n".join(lines[start - 1:end])}
    known = outline.language_for_path(path)
    if known and known != "python":
        scored = []
        for item in outline.outline_braced(text, known):
            start, end = item["lines"]
            body = "\n".join(lines[start - 1:end])
            name = outline.symbol_name(item["sig"])
            fit = 2 * share(name, words) + share(item.get("doc", ""), words) + 0.5 * share(body, words)
            before = "\n".join(lines[max(0, start - 3):start])
            test = name.lower().startswith("test") or any(m in before or m in body for m in TEST_MARKS)
            if fit > 0 and not test and end - start < MAX_CODE_LINES and \
                    item["sig"].split()[0] not in ("class", "struct", "mod", "impl", "trait", "module", "type", "enum",
                                                "interface", "object", "protocol", "extension"):
                scored.append((fit, -len(body), name, item, body))
        if scored:
            fit, _, name, item, body = max(scored, key=lambda s: s[:2])
            sig = item["sig"]
            return {"name": name, "signature": sig[len(name):] if sig.startswith(name) else sig,
                    "doc": item.get("doc", ""), "lines": item["lines"], "code": body}
    hits = [(share(line, words), i) for i, line in enumerate(lines)]
    score, at = max(hits, default=(0.0, 0))
    if score == 0:
        return None
    start, end = max(0, at - WINDOW), min(len(lines), at + WINDOW + 1)
    name = re.sub(r"\W+", "_", " ".join(words[:3])).strip("_") or "snippet"
    return {"name": name, "signature": lines[at].strip()[:160], "doc": "", "lines": [start + 1, end],
            "code": "\n".join(lines[start:end]), "window": True}


# -- Providers ---------------------------------------------------------------------------------------------------

# Input: query (str), language (str), fetch_json (Callable), fetch_bytes (Callable)
# Output: list[dict[str, Any]]
# Processing: GitHub code search for the need in one language: licence-cleared files, popular repositories first, each with the function that fits cut out.
# Changed by: Claude Code
# Date: 2026-12-16
def github_code(query: str, language: str, *, fetch_json: Callable | None = None,
                fetch_bytes: Callable | None = None) -> list[dict[str, Any]]:
    from ml.ingest import code_search, connectors

    fetch_json = fetch_json or connectors.http_json
    fetch_bytes = fetch_bytes or connectors.http_bytes
    words = code_search.keywords(query)
    if not words:
        return []
    exts = EXTENSIONS.get(language, ())
    name = GITHUB_NAMES.get(language, language)
    form = " ".join(words[:3]) + (f' language:"{name}"' if language else "")
    hits = [h for h in code_search.github_code(form, fetch_json=fetch_json) if h["commit"] and not h["fork"]]
    if len(hits) < 3 and len(words) > 2:
        form = " ".join(words[:2]) + (f' language:"{name}"' if language else "")
        hits += [h for h in code_search.github_code(form, fetch_json=fetch_json) if h["commit"] and not h["fork"]]
    first: dict[str, dict[str, Any]] = {}
    for hit in hits:
        path = "/" + hit["path"].lower()
        if (not exts or path.rsplit(".", 1)[-1] in exts) and not any(m in path for m in TEST_PATHS):
            first.setdefault(hit["repo"], hit)

    # Input: hit (dict[str, Any])
    # Output: dict[str, Any] | None
    # Processing: One file: its repository's licence and state, then the function that fits, as a live result.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def check(hit: dict[str, Any]) -> dict[str, Any] | None:
        info = code_search.repo_info(hit["repo"], fetch_json)
        if not info or info["archived"] or info["fork"] or not connectors.verdict_of(info["license"])[0]:
            return None
        text = code_search.raw_file(hit["repo"], hit["commit"], hit["path"], fetch_bytes)
        cut = cut_function(text, hit["path"], language, words) if text else None
        if not cut:
            return None
        start, end = cut["lines"]
        return {**cut, "id": f"live:github:{hit['repo']}:{cut['name']}@{hit['commit'][:7]}", "from": "github",
                "repo": hit["repo"], "path": hit["path"], "commit": hit["commit"], "language": language,
                "license": info["license"], "stars": info["stars"], "about": info["description"],
                "url": f"https://github.com/{hit['repo']}/blob/{hit['commit']}/{hit['path']}#L{start}-L{end}",
                "popularity": round(math.log10(1 + info["stars"]), 2)}

    with ThreadPoolExecutor(max_workers=6) as pool:
        found = [f for f in pool.map(lambda h: code_search.safely(check, h), list(first.values())[:FILES_PER_SEARCH])
                 if f]
    found.sort(key=lambda f: (f["stars"] < MIN_STARS, -f["popularity"]))
    return found


SERVICE_WORDS = {"api", "sdk", "client", "apiverve"}
"""Package-name words of clients for web services (an email-checking API, a feature-flag SDK): a helper need is not
one of them. In Experiment 6 every such package offered was wrong (verifalia/sdk, launchdarkly_api, apiverve_*)."""


# Input: row (dict[str, Any])
# Output: bool
# Processing: Whether a registry package is a client for some web service, by the words of its name.
# Changed by: Claude Code
# Date: 2026-12-16
def service_client(row: dict[str, Any]) -> bool:
    words = set(re.split(r"[^a-z0-9]+", str(row.get("package") or "").lower()))
    return bool(words & SERVICE_WORDS) or str(row.get("package") or "").lower().startswith("apiverve")


# Input: query (str), language (str), fetch_json (Callable)
# Output: list[dict[str, Any]]
# Processing: The language's package registry searched for the need: the most downloaded packages, each with its install line.
# Changed by: Claude Code
# Date: 2026-12-16
def registry_packages(query: str, language: str, *, fetch_json: Callable | None = None) -> list[dict[str, Any]]:
    from ml.ingest import code_search, connectors

    fetch_json = fetch_json or connectors.http_json
    registry = REGISTRIES.get(language)
    words = code_search.subject_of(code_search.keywords(query)) or code_search.keywords(query)
    if not registry or not words:
        return []
    q = urllib.parse.quote(" ".join(words[:3]))
    rows: list[dict[str, Any]] = []
    if registry == "crates":
        for c in (fetch_json(f"https://crates.io/api/v1/crates?q={q}&per_page=5") or {}).get("crates", []):
            rows.append({"package": c["name"], "about": c.get("description") or "", "downloads": c.get("downloads", 0),
                         "install": f"cargo add {c['name']}", "url": f"https://crates.io/crates/{c['name']}"})
    elif registry == "rubygems":
        for g in fetch_json(f"https://rubygems.org/api/v1/search.json?query={q}") or []:
            rows.append({"package": g["name"], "about": g.get("info") or "", "downloads": g.get("downloads", 0),
                         "license": ", ".join(g.get("licenses") or []) or None, "install": f"gem install {g['name']}",
                         "url": g.get("project_uri") or f"https://rubygems.org/gems/{g['name']}"})
    elif registry == "packagist":
        for p in (fetch_json(f"https://packagist.org/search.json?q={q}&per_page=5") or {}).get("results", []):
            rows.append({"package": p["name"], "about": p.get("description") or "", "downloads": p.get("downloads", 0),
                         "install": f"composer require {p['name']}", "url": p.get("url")})
    elif registry == "nuget":
        for p in (fetch_json(f"https://azuresearch-usnc.nuget.org/query?q={q}&take=5") or {}).get("data", []):
            rows.append({"package": p["id"], "about": p.get("description") or "", "downloads": p.get("totalDownloads", 0),
                         "install": f"dotnet add package {p['id']}", "url": f"https://www.nuget.org/packages/{p['id']}"})
    elif registry == "maven":
        docs = ((fetch_json(f"https://search.maven.org/solrsearch/select?q={q}&rows=5&wt=json") or {})
                .get("response") or {}).get("docs", [])
        for d in docs:
            coord = f"{d['g']}:{d['a']}:{d.get('latestVersion', '')}"
            rows.append({"package": coord, "about": "", "downloads": d.get("versionCount", 0),
                         "install": f"implementation(\"{coord}\")", "url": f"https://central.sonatype.com/artifact/{d['g']}/{d['a']}"})
    elif registry == "pubdev":
        for p in ((fetch_json(f"https://pub.dev/api/search?q={q}") or {}).get("packages") or [])[:5]:
            rows.append({"package": p["package"], "about": "", "downloads": 0,
                         "install": f"dart pub add {p['package']}", "url": f"https://pub.dev/packages/{p['package']}"})
    elif registry == "npm":
        for o in (fetch_json(f"https://registry.npmjs.org/-/v1/search?text={q}&size=5") or {}).get("objects", []):
            p = o["package"]
            rows.append({"package": p["name"], "about": p.get("description") or "",
                         "downloads": round((o.get("score") or {}).get("detail", {}).get("popularity", 0) * 1e6),
                         "license": p.get("license"), "install": f"npm install {p['name']}",
                         "url": f"https://www.npmjs.com/package/{p['name']}"})
    stems = [w[:5] for w in words]
    about = [r for r in rows if any(s in f"{r['package']} {r['about']}".lower() for s in stems) and not service_client(r)]
    for row in about:
        row["registry"] = registry
        row["popularity"] = round(math.log10(1 + (row.get("downloads") or 0)), 2)
    return sorted(about, key=lambda r: -r["popularity"])[:3]


# Input: query (str), language (str), fetch_json (Callable)
# Output: list[dict[str, Any]]
# Processing: For a need that is an AI task, the most downloaded permissively licensed Hugging Face models; otherwise none.
# Changed by: Claude Code
# Date: 2026-12-16
def huggingface_models(query: str, language: str, *, fetch_json: Callable | None = None) -> list[dict[str, Any]]:
    from ml.ingest import code_search, connectors

    if not code_search.task_of(query):
        return []
    return code_search.find_models(query, fetch_json=fetch_json or connectors.http_json, limit=2)


PROVIDERS: dict[str, Callable[..., list[dict[str, Any]]]] = {
    "github": github_code, "registry": registry_packages, "huggingface": huggingface_models,
}


# Input: query (str), language (str | None), budget (float | None), providers (dict | None)
# Output: dict[str, Any]
# Processing: Ask every live source at once and return what came back within the budget: code (with ids to adopt), packages and models; slower sources keep running and fill the cache.
# Changed by: Claude Code
# Date: 2026-12-16
def find_live(query: str, language: str | None, *, budget: float | None = None,
              providers: dict[str, Callable[..., list[dict[str, Any]]]] | None = None) -> dict[str, Any]:
    language = (language or "").lower()
    key = (query.strip().lower(), language)
    with _lock:
        cached = _cache.get(key)
    if cached and time.time() - cached[0] < CACHE_SECONDS and not cached[1].get("pending") \
            and not cached[1].get("errors"):  # a source that failed (rate limit, network) is asked again
        return cached[1]
    providers = providers if providers is not None else dict(PROVIDERS)
    if providers.get("github") is github_code and not github_ready():
        providers = {k: v for k, v in providers.items() if k != "github"}
    report: dict[str, Any] = {"code": [], "packages": [], "models": [], "asked": sorted(providers), "errors": []}
    futures = {_pool.submit(run, name, fn, query, language, report): name for name, fn in providers.items()}
    _, late = wait(futures, timeout=LIVE_BUDGET if budget is None else budget)
    report["pending"] = sorted(futures[f] for f in late)
    with _lock:
        _cache[key] = (time.time(), report)
    if late:
        # Input: _future (Any)
        # Output: None
        # Processing: When the last slow source finishes, mark the cached report complete.
        # Changed by: Claude Code
        # Date: 2026-12-16
        def done(_future: Any) -> None:
            if all(f.done() for f in late):
                report["pending"] = []
        for f in late:
            f.add_done_callback(done)
    return {**report, "code": list(report["code"]), "packages": list(report["packages"]),
            "models": list(report["models"])}


# Input: name (str), fn (Callable), query (str), language (str), report (dict[str, Any])
# Output: None
# Processing: Run one provider and put what it finds in the report (and the found-code store, so it can be adopted).
# Changed by: Claude Code
# Date: 2026-12-16
def run(name: str, fn: Callable[..., list[dict[str, Any]]], query: str, language: str, report: dict[str, Any]) -> None:
    try:
        rows = fn(query, language)
    except Exception as exc:  # one source down never stops a search
        with _lock:
            report["errors"].append({"source": name, "reason": str(exc)[:200]})
        return
    with _lock:
        for row in rows:
            if row.get("id", "").startswith("live:"):
                _found[row["id"]] = row
                report["code"].append(row)
            elif "model" in row:
                report["models"].append(row)
            else:
                report["packages"].append(row)
    remember(rows)


# Input: none
# Output: bool
# Processing: Whether GitHub code search can run: it needs a token, and PLOVANE_LIVE_GITHUB=0 turns it off.
# Changed by: Claude Code
# Date: 2026-12-16
def github_ready() -> bool:
    from ml.ingest import connectors

    off = os.environ.get("PLOVANE_LIVE_GITHUB", os.environ.get("PLOVANE_GITHUB_FALLBACK", "1")) == "0"
    return not off and "Authorization" in connectors.github_headers()


# -- Adopting live code into the library -------------------------------------------------------------------------

# Input: none
# Output: Path
# Processing: Where found live code is kept between processes, so a find can be adopted by another tool later.
# Changed by: Claude Code
# Date: 2026-12-16
def found_file() -> Path:
    from ml.serving.adoption import user_dir

    return user_dir() / "live_found.jsonl"


# Input: rows (list[dict[str, Any]])
# Output: None
# Processing: Keep found live code on disk (the last 500), so use_helper in another process can adopt it.
# Changed by: Claude Code
# Date: 2026-12-16
def remember(rows: list[dict[str, Any]]) -> None:
    live = [r for r in rows if r.get("id", "").startswith("live:")]
    if not live:
        return
    path = found_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text().splitlines()[-500:] if path.exists() else []
        path.write_text("\n".join(old + [json.dumps(r) for r in live]) + "\n")
    except OSError:
        pass


# Input: live_id (str)
# Output: dict[str, Any] | None
# Processing: A live find by its id, from memory or from the file of recent finds.
# Changed by: Claude Code
# Date: 2026-12-16
def found(live_id: str) -> dict[str, Any] | None:
    if live_id in _found:
        return _found[live_id]
    try:
        for line in reversed(found_file().read_text().splitlines()):
            row = json.loads(line)
            if row.get("id") == live_id:
                _found[live_id] = row
                return row
    except (OSError, ValueError):
        pass
    return None


# Input: row (dict[str, Any])
# Output: str
# Processing: The library id an adopted find gets: owner_repo:name, as harvested entries have.
# Changed by: Claude Code
# Date: 2026-12-16
def library_id(row: dict[str, Any]) -> str:
    return f"{row['repo'].replace('/', '_')}:{row['name']}"


# Input: row (dict[str, Any]), license_text (str | None)
# Output: dict[str, Any]
# Processing: A library record for a live find, in the format of ml/data/entries.jsonl: code, citation at the pinned commit, licence, attribution header, tagged adopted.
# Changed by: Claude Code
# Date: 2026-12-16
def record_for(row: dict[str, Any], license_text: str | None) -> dict[str, Any]:
    from ml.ingest.categorize import categorize
    from ml.serving.adoption import ADOPTED_TAG

    owner = row["repo"].split("/")[0]
    mark = COMMENT.get(row["language"], "//")
    permalink = row["url"]
    header = "\n".join(f"{mark} {line}" for line in (
        f"Vendored from {row['repo']} at {row['commit'][:12]}", f"Source: {permalink}", f"Copyright (c) {owner}",
        f"Licence: {row['license']} -- full text in THIRD_PARTY_LICENSES"))
    description = row.get("doc") or f"{row['name']} from {row['repo']}" + (f": {row['about'][:120]}" if row.get("about") else "")
    return {
        "id": library_id(row), "name": row["name"], "type": "helper", "language": row["language"],
        "category": categorize(row["name"], row["language"], row["path"], description),
        "signature": row.get("signature", ""), "description": description, "code": row["code"],
        "docstring": row.get("doc", ""), "tags": [ADOPTED_TAG, row["from"]] + (["window"] if row.get("window") else []),
        "license_spdx": row["license"], "license_text": license_text or "", "source": row["from"],
        "source_repo": row["repo"], "source_url": f"https://github.com/{row['repo']}", "source_path": row["path"],
        "source_commit_sha": row["commit"], "source_permalink": permalink, "author": owner,
        "copyright_holder": owner, "credit": f"{row['path']} from {row['repo']} (c) {owner}, {row['license']}",
        "attribution_header": header, "required_imports": [], "dependencies": [], "stars": row.get("stars", 0),
    }


# Input: live_id (str), user (str | None), library (Path | None), fetch_json (Callable | None)
# Output: dict[str, Any]
# Processing: Add a live find to the library the first time someone uses it (already there: reused), record the use for the promotion count, and return the library id.
# Changed by: Claude Code
# Date: 2026-12-16
def adopt(live_id: str, user: str | None = None, *, library: Path | None = None,
          fetch_json: Callable | None = None) -> dict[str, Any]:
    from ml.ingest import connectors
    from ml.ingest.library import read_records
    from ml.serving.adoption import record_use
    from ml.serving.engine import LIBRARY

    row = found(live_id)
    if row is None:
        return {"ok": False, "error": f"{live_id} is no longer in the recent finds; search again"}
    path = Path(library or LIBRARY)
    entry_id = library_id(row)
    with _lock:
        known = {r["id"] for r in read_records(path)}
        added = entry_id not in known
        if added:
            try:
                text = connectors.canonical_license_text(row["license"], fetch_json or connectors.http_json)
            except connectors.ConnectorError:
                text = None
            record = record_for(row, text)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
    if added:
        from ml.serving.engine import add_to_engine

        add_to_engine([record])  # searchable now, without reloading the models
    use = record_use(entry_id, user)
    return {"ok": True, "entry": entry_id, "added": added, **{k: use[k] for k in ("adopters", "promoted")}}
