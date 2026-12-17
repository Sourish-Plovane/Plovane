"""Superseded by :mod:`ml.serving.federated`, which searches live sources next to the library on every search.

Kept because the December 2026 study (ml/evaluation/study_2026_12/run_fallback.py) measured this version.

Search the library, and when nothing in it fits, find the function on GitHub.

The library cannot hold everything, and an agent cannot tell an empty result from a bad search. So when the
library's best answer is ``weak`` (or there is none), this module asks GitHub's code search for the function
(:func:`ml.ingest.code_search.find_code`), keeps only files whose repository has a permissive licence, adds the
best file's functions to the library with their citations (:func:`ml.ingest.library.add` with ``only_paths``),
reloads the engine and returns the found function first, marked ``from: github``. The next search for it is a
plain library hit. A package that publishes the code is offered too: installing beats copying.

Needs a GitHub token (``GITHUB_TOKEN``, e.g. ``$(gh auth token)``): GitHub allows no code search without one.
``PLOVANE_GITHUB_FALLBACK=0`` turns the fallback off.
"""

from __future__ import annotations

import os
import time
from typing import Any

from ml.serving.engine import brief_envelope, get_engine, reload_engine

LANGUAGES = frozenset({"python", "javascript", "typescript"})
"""Languages GitHub code search and the extractor both handle well enough to copy a function from."""
MIN_STARS = 10
"""Repositories with at least this many stars are copied from first: some use means someone else has run the code."""
SOURCES_PER_SEARCH = 2
"""Files added to the library per fallback: the best two licence-cleared ones."""
CACHE_SECONDS = 3600
_looked: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}


# Input: none
# Output: bool
# Processing: Whether the GitHub fallback may run: not switched off, and a GitHub token is set.
# Changed by: Claude Code
# Date: 2026-12-16
def enabled() -> bool:
    from ml.ingest import connectors

    return os.environ.get("PLOVANE_GITHUB_FALLBACK", "1") != "0" and "Authorization" in connectors.github_headers()


# Input: envelope (dict[str, Any]), query (str)
# Output: bool
# Processing: Whether a library search found nothing usable: no result, a weak best fit, or a best result that shares no specific word with the query.
# Changed by: Claude Code
# Date: 2026-12-16
def nothing_fits(envelope: dict[str, Any], query: str = "") -> bool:
    from ml.ranking.name_match import shares_words

    recs = (envelope.get("data") or {}).get("recommendations") or []
    if not recs or recs[0].get("fit") == "weak":
        return True
    top = recs[0]
    return bool(query) and not shares_words(query, top.get("name") or "", top.get("comments") or top.get("description") or "")


# Input: query (str), language (str)
# Output: dict[str, Any]
# Processing: Search GitHub's code for the need and add the best licence-cleared files to the library (cached an hour per query).
# Changed by: Claude Code
# Date: 2026-12-16
def look_on_github(query: str, language: str) -> dict[str, Any]:
    from ml.ingest import code_search, connectors, library as grow

    key = (query.strip().lower(), language)
    cached = _looked.get(key)
    if cached and time.time() - cached[0] < CACHE_SECONDS:
        return cached[1]
    report: dict[str, Any] = {"added": [], "functions": [], "packages": [], "refused": []}
    try:
        found = code_search.find_code(query, language, limit=5)
    except connectors.ConnectorError as exc:
        report["refused"].append({"host": "github code search", "reason": str(exc)})
        return report
    report["packages"] = [p.get("install") or p.get("name") for p in found.get("packages", [])[:2] if p]
    report["refused"] = [{"repo": r["repo"], "reason": r["reason"]} for r in found.get("refused", [])[:3]]
    candidates = [f for f in found.get("found", []) if not f.get("package")]
    candidates.sort(key=lambda f: (f.get("stars") or 0) < MIN_STARS)  # stable: score order kept within each group
    for function in candidates[:SOURCES_PER_SEARCH]:
        added = grow.add([f"github:{function['repo']}"], only_paths=[function["path"]])
        for row in added.get("sources", []):
            if row.get("status") == "added":
                report["added"].append({"repo": function["repo"], "url": row.get("url"), "license": row.get("license")})
                report["functions"].append(function)
    _looked[key] = (time.time(), report)
    return report


# Input: engine, report (dict[str, Any]), k (int)
# Output: list[dict[str, Any]]
# Processing: The functions code search found, as search results from the reloaded library (id, name, signature, licence).
# Changed by: Claude Code
# Date: 2026-12-16
def found_rows(engine, report: dict[str, Any], k: int) -> list[dict[str, Any]]:
    rows = []
    for function in report["functions"][:k]:
        prefix = function["repo"].replace("/", "_")  # library ids are owner_repo:name (local_source.id_prefix)
        entry = engine.by_id.get(f"{prefix}:{function['function']['name']}")
        if entry is None:
            continue
        rows.append({"block_id": entry.id, "name": entry.name, "signature": entry.signature,
                     "comments": entry.description, "license": entry.license, "source_url": entry.source_url,
                     "code": entry.code, "fit": "possible", "from": "github", "stars": function.get("stars")})
    return rows


# Input: query (str), language (str | None), k (int), dependencies (list[str] | None), drop_in_only (bool), brief (bool), online (bool), own_lines (int | None)
# Output: dict[str, Any]
# Processing: The library search; when nothing fits and online is on, GitHub's code is searched, the find added and returned first; data.advice says use, check or write it yourself (decision.decide).
# Changed by: Claude Code
# Date: 2026-12-16
def search(query: str, *, language: str | None = None, k: int = 3, dependencies: list[str] | None = None,
           drop_in_only: bool = False, brief: bool = True, online: bool = True,
           own_lines: int | None = None) -> dict[str, Any]:
    engine = get_engine()
    envelope = engine.search(query, language=language, k=k, dependencies=dependencies, drop_in_only=drop_in_only)
    github = None
    if online and (language or "").lower() in LANGUAGES and nothing_fits(envelope, query) and enabled():
        github = look_on_github(query, language.lower())
        if github["added"]:
            reload_engine()  # the next load embeds only the new entries
            engine = get_engine()
            envelope = engine.search(query, language=language, k=k, dependencies=dependencies,
                                     drop_in_only=drop_in_only)
        fresh = found_rows(engine, github, k)
        if fresh:
            seen = {row["block_id"] for row in fresh}
            data = envelope.setdefault("data", {})
            data["recommendations"] = (fresh + [r for r in data.get("recommendations", [])
                                                if r["block_id"] not in seen])[:k]
    from ml.serving.decision import decide

    cards = (envelope.get("data") or {}).get("recommendations") or []
    from_github = {r["block_id"] for r in found_rows(engine, github, k)} if github else set()
    for card in cards:
        if card.get("block_id") in from_github:
            card["from"] = "github"  # unchecked by anyone: decide() treats it as a possible fit at most
    advice = decide(query, cards, own_lines, getattr(getattr(engine, "pipeline", None), "name_counts", None))
    out = brief_envelope(envelope, dependencies) if brief else envelope
    out.setdefault("data", {})["advice"] = advice
    if github is not None:
        marks = {r["block_id"]: r for r in found_rows(engine, github, k)}
        for row in out["data"]["recommendations"]:
            mark = marks.get(row.get("id") or row.get("block_id"))
            if mark:
                row["from"], row["stars"] = "github", mark["stars"]
        out["data"]["github"] = {
            "searched": True,
            "added": [f"{a['repo']} ({a['license']})" for a in github["added"]],
            **({"install_instead": github["packages"]} if github["packages"] else {}),
            **({"note": github["refused"][0]["reason"]} if not github["added"] and github["refused"] else {}),
        }
    return out
