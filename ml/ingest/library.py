"""Grow Plovane's library from GitHub, GitLab, Hugging Face, PyPI and npm, citing every entry.

    python -m ml.ingest.library discover github "retry with backoff" --language python
    python -m ml.ingest.library discover huggingface "text classification" --kind spaces
    python -m ml.ingest.library discover npm "deep merge"
    python -m ml.ingest.library add pypi:tenacity npm:deepmerge github:toss/es-toolkit hf:spaces/owner/name
    python -m ml.ingest.library list
    python -m ml.ingest.library remove npm:deepmerge
    python -m ml.ingest.library rebuild          # ml/data/entries.jsonl from ml/data/sources.json
    python -m ml.ingest.library update           # refresh stale sources, add new ones from ml/data/watchlist.json
    python -m ml.ingest.library schedule         # run update every day in the background (macOS launchd)

Adding a source fetches it pinned to one commit (:mod:`ml.ingest.connectors`),
runs the licence gate, extracts its self-contained functions and templates,
and appends the best of them to ``ml/data/entries.jsonl``. Every entry carries
its citation: the SHA-pinned permalink to the exact lines, the copyright
holder, the licence id and full text, a one-line credit and the comment block
to paste above the code. The source is recorded in ``ml/data/sources.json``
with its commit, so ``rebuild`` reproduces the same library on a fresh clone.

An entry is skipped when its code is already in the library (forks, vendored
copies and re-exports are common across registries), when it has no
description to search by, or when its source fails the licence gate. The
running model servers pick the new entries up on their next load; only the
new entries are embedded (``ml/serving/engine.py``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

from ml.config import DATA_DIR
from ml.ingest import connectors
from ml.ingest.connectors import ConnectorError, Source
from ml.ingest.dataset import entry_from_record
from ml.ingest.licensing import extract_copyright_holder
from ml.ingest.local_source import harvest_clones

LIBRARY: Path = DATA_DIR / "entries.jsonl"
SOURCES: Path = DATA_DIR / "sources.json"
WATCHLIST: Path = DATA_DIR / "watchlist.json"
"""What ``update`` searches for new sources, and how strict it is about them."""
UPDATES: Path = DATA_DIR / "updates.jsonl"
"""One line per ``update`` run: what was refreshed, added and refused (gitignored)."""

PER_SOURCE = 150
"""Entries one source adds at most (its best by code quality), so one large
repository cannot crowd out the rest of the library."""


# Input: code (str)
# Output: str
# Processing: A fingerprint of code that ignores whitespace and comments, to spot the same function from two sources.
# Changed by: Claude Code
# Date: 2026-12-11
def code_key(code: str) -> str:
    stripped = re.sub(r"(?m)^\s*(#|//).*$", "", code or "")
    stripped = re.sub(r"/\*.*?\*/", "", stripped, flags=re.S)
    return hashlib.sha256(re.sub(r"\s+", "", stripped).encode()).hexdigest()[:20]


# Input: path (Path)
# Output: list[dict[str, Any]]
# Processing: Every record in a JSONL file, or none when it does not exist.
# Changed by: Claude Code
# Date: 2026-12-11
def read_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


# Input: path (Path), records (list[dict])
# Output: None
# Processing: Write records as JSONL through a temporary file, so a reader never sees half a library.
# Changed by: Claude Code
# Date: 2026-12-11
def write_records(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record) + "\n")
    temporary.replace(path)


# Input: path (Path)
# Output: dict[str, Any]
# Processing: The sources file, or an empty one.
# Changed by: Claude Code
# Date: 2026-12-11
def read_sources(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"entries": 0, "sources": []}
    return json.loads(path.read_text())


# Input: record (dict)
# Output: str
# Processing: The key of a sources.json record (github:owner/repo, with #folder when only a folder was taken).
# Changed by: Claude Code
# Date: 2026-12-11
def record_key(record: dict[str, Any]) -> str:
    return source_of(record).key


# Input: record (dict)
# Output: Source
# Processing: The Source a sources.json record describes, pinned to its commit (records from before hosts default to GitHub).
# Changed by: Claude Code
# Date: 2026-12-11
def source_of(record: dict[str, Any]) -> Source:
    owner, _, repo = record["repo"].rpartition("/")
    return Source(
        host=record.get("host", "github"), owner=owner, repo=repo, kind=record.get("kind", ""),
        commit=record.get("commit"), subdir=record.get("subdir", ""), via=record.get("via"),
    )


# Input: record (dict), source (Source)
# Output: bool
# Processing: Whether a library entry came from this source (same host and repository, and inside its folder).
# Changed by: Claude Code
# Date: 2026-12-11
def entry_from(record: dict[str, Any], source: Source) -> bool:
    if record.get("source", "github") != source.host or record.get("source_repo") != f"{source.owner}/{source.repo}":
        return False
    return not source.subdir or str(record.get("source_path", "")).startswith(source.subdir.rstrip("/") + "/")


# Input: sources (dict), library (list[dict])
# Output: dict[str, Any]
# Processing: The sources file with its total brought up to date.
# Changed by: Claude Code
# Date: 2026-12-11
def with_total(sources: dict[str, Any], library: list[dict[str, Any]]) -> dict[str, Any]:
    sources["entries"] = len(library)
    return sources


# Input: repo (LocalRepo), category (str), min_quality (float)
# Output: list[dict[str, Any]]
# Processing: Harvest one fetched source into records, through a temporary file.
# Changed by: Claude Code
# Date: 2026-12-11
def harvest_one(repo: Any, *, category: str = "auto", min_quality: float = 0.0) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "entries.jsonl"
        harvest_clones([repo], out, category=category, min_quality=min_quality)
        return read_records(out)


# Input: records (list[dict]), paths (list[str] | None)
# Output: list[dict]
# Processing: The records harvested from the given files only (all of them when no files are given): a source found by code search gives the functions of the file that matched, not its whole repository.
# Changed by: Claude Code
# Date: 2026-12-14
def in_paths(records: list[dict[str, Any]], paths: list[str] | None) -> list[dict[str, Any]]:
    if not paths:
        return records
    wanted = set(paths)
    return [r for r in records if r.get("source_path") in wanted]


# Input: harvested (list[dict]), taken_ids (set[str]), taken_code (set[str]), limit (int | None)
# Output: tuple[list[dict], Counter]
# Processing: The records to add: searchable, not already in the library, best code quality first, at most limit.
# Changed by: Claude Code
# Date: 2026-12-11
def select(
    harvested: list[dict[str, Any]], taken_ids: set[str], taken_code: set[str], limit: int | None,
) -> tuple[list[dict[str, Any]], Counter]:
    skipped: Counter = Counter()
    fresh: list[dict[str, Any]] = []
    for record in harvested:
        if entry_from_record(record) is None:
            skipped["no description"] += 1
        elif not worth_keeping(record):
            skipped["private or undescribed internals"] += 1
        elif record["id"] in taken_ids:
            skipped["name already in the library"] += 1
        elif code_key(record.get("code", "")) in taken_code:
            skipped["same code already in the library"] += 1
        else:
            fresh.append(record)
            taken_ids.add(record["id"])
            taken_code.add(code_key(record.get("code", "")))
    if limit is not None and len(fresh) > limit:
        ranked = sorted(fresh, key=lambda r: -float((r.get("code_metrics") or {}).get("quality", 0.0)))
        keep = {r["id"] for r in ranked[:limit]}
        skipped["over the per-source limit"] += len(fresh) - limit
        fresh = [r for r in fresh if r["id"] in keep]
    return fresh, skipped


# Input: record (dict)
# Output: bool
# Processing: Whether an entry is something a person would search for: not a private name, and described by more than punctuation.
# Changed by: Claude Code
# Date: 2026-12-12
def worth_keeping(record: dict[str, Any]) -> bool:
    name = str(record.get("name") or "")
    words = re.findall(r"[A-Za-z]{2,}", str(record.get("description") or ""))
    return not name.startswith("_") and len(words) >= 2


# Input: records (list[dict]), source (Source)
# Output: list[dict]
# Processing: Stamp the registry package a source was added through onto its entries, so search results can suggest installing it.
# Changed by: Claude Code
# Date: 2026-12-12
def with_package(records: list[dict[str, Any]], source: Source) -> list[dict[str, Any]]:
    if source.via:
        for record in records:
            record["package"] = source.via
    return records


# Input: record (dict)
# Output: bool
# Processing: Re-read an entry's copyright holder from its stored licence text and correct its credit and header to match; True when it changed.
# Changed by: Claude Code
# Date: 2026-12-12
def recite(record: dict[str, Any]) -> bool:
    if record.get("license_basis", "file") != "file" or not record.get("license_text"):
        return False
    old = record.get("copyright_holder") or ""
    parsed = extract_copyright_holder(record["license_text"])
    owner = str(record.get("source_repo", "")).split("/")[0]
    label = str(record.get("source_url", "")).removeprefix("https://github.com/").removeprefix("https://")
    new = parsed or f"{owner} (see {label})"
    if new == old:
        return False
    record["copyright_holder"] = new
    for key in ("credit", "attribution_header"):
        if record.get(key):
            record[key] = record[key].replace(f"(c) {old}", f"(c) {new}")
    missing = [m for m in record.get("missing", []) if m != "copyright_holder"]
    if parsed is None:
        missing.append("copyright_holder")
        record["needs_review"] = True
    record["missing"] = missing
    return True


# Input: library (Path | None), sources_file (Path | None)
# Output: dict[str, Any]
# Processing: Apply today's rules: drop internals and stamp packages on connector-added entries, and correct every entry's copyright holder.
# Changed by: Claude Code
# Date: 2026-12-12
def tidy(*, library: Path | None = None, sources_file: Path | None = None) -> dict[str, Any]:
    library = library or LIBRARY
    sources_file = sources_file or SOURCES
    records = read_records(library)
    sources = read_sources(sources_file)
    dropped = 0
    for listed in sources["sources"]:
        if "limit" not in listed:
            continue  # harvested before the connectors; the evaluation set refers to these entries
        source = source_of(listed)
        mine = [r for r in records if entry_from(r, source)]
        keep = [r for r in mine if worth_keeping(r)]
        with_package(keep, source)
        gone = {id(r) for r in mine} - {id(r) for r in keep}
        records = [r for r in records if id(r) not in gone]
        dropped += len(gone)
        listed["entries"] = len(keep)
        listed["languages"] = dict(sorted(Counter(r["language"] for r in keep).items()))
    # Citations are metadata, not what the models read, so every entry gets the corrected holder.
    recited = sum(recite(r) for r in records)
    write_records(library, records)
    sources_file.write_text(json.dumps(with_total(sources, records), indent=2) + "\n")
    return {"dropped": dropped, "recited": recited, "library_entries": len(records)}


# Input: source (Source), repo (LocalRepo), added (list[dict]), limit (int | None)
# Output: dict[str, Any]
# Processing: The sources.json record for a source just added: where, which commit, under which licence, and what it gave.
# Changed by: Claude Code
# Date: 2026-12-11
def source_record(source: Source, repo: Any, added: list[dict[str, Any]], limit: int | None) -> dict[str, Any]:
    record: dict[str, Any] = {
        "repo": f"{source.owner}/{source.repo}",
        "commit": repo.commit_sha,
        "entries": len(added),
        "languages": dict(sorted(Counter(r["language"] for r in added).items())),
    }
    if source.host != "github":
        record["host"] = source.host
    if source.kind:
        record["kind"] = source.kind
    if source.subdir:
        record["subdir"] = source.subdir
    if source.via:
        record["via"] = source.via
    record |= {
        "url": source.url,
        "license": repo.verdict.spdx_id,
        "license_basis": repo.license_basis,
        "limit": limit,
        "added_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    return record


# Input: specs (list[str]), library (Path | None), sources_file (Path | None), per_source (int | None), min_quality (float), category (str), refresh (bool), dry_run (bool), resolve_fn (Callable), fetch_fn (Callable), only_paths (list[str] | None)
# Output: dict[str, Any]
# Processing: Fetch each source, gate its licence, harvest it (only the files in only_paths, when given) and append its new entries with their citations; records the source, and those files, for rebuilds.
# Changed by: Claude Code
# Date: 2026-12-14
def add(
    specs: list[str], *, library: Path | None = None, sources_file: Path | None = None,
    per_source: int | None = PER_SOURCE, min_quality: float = 0.0, category: str = "auto",
    refresh: bool = False, dry_run: bool = False,
    resolve_fn: Callable[[str], Source] | None = None, fetch_fn: Callable[[Source], Any] | None = None,
    only_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Returns ``{added, sources: [{spec, status, ...}], library_entries}``.

    ``status`` is ``added``, ``already`` (the source is in the library; pass
    ``refresh`` to fetch it again), ``empty`` (nothing new to take), ``rejected``
    (licence) or ``failed``.
    """
    library = library or LIBRARY
    sources_file = sources_file or SOURCES
    resolve_fn = resolve_fn or connectors.resolve
    fetch_fn = fetch_fn or connectors.fetch

    records = read_records(library)
    sources = read_sources(sources_file)
    known = {record_key(r): i for i, r in enumerate(sources["sources"])}
    report: dict[str, Any] = {"added": 0, "sources": []}

    for spec in specs:
        row: dict[str, Any] = {"spec": spec}
        report["sources"].append(row)
        try:
            source = resolve_fn(spec)
        except ConnectorError as exc:
            row |= {"status": "failed", "reason": str(exc)}
            continue
        row |= {"source": source.key, "url": source.url}
        if source.key in known and not refresh:
            row |= {"status": "already", "reason": "already in the library; pass refresh to fetch it again"}
            continue
        try:
            repo = fetch_fn(source)
        except ConnectorError as exc:
            row |= {"status": "failed", "reason": str(exc)}
            continue
        row |= {"commit": repo.commit_sha, "license": repo.verdict.spdx_id}
        if not repo.verdict.usable:
            row |= {"status": "rejected", "reason": repo.verdict.reason}
            continue

        if source.key in known:  # refresh: this source's old entries make way for the new ones
            records = [r for r in records if not entry_from(r, source)]
        harvested = in_paths(harvest_one(repo, category=category, min_quality=min_quality), only_paths)
        fresh, skipped = select(
            harvested, {r["id"] for r in records}, {code_key(r.get("code", "")) for r in records},
            None if only_paths else per_source,
        )
        if not fresh and source.key not in known:
            # Nothing usable (the extractor found no standalone functions, or all were
            # copies): not recorded, so update does not keep fetching it.
            row |= {"status": "empty", "found": len(harvested), "skipped": dict(skipped),
                    "reason": f"no new entries ({len(harvested)} found, {dict(skipped) or 'none extractable'})"}
            continue
        records.extend(with_package(fresh, source))
        entry = source_record(source, repo, fresh, None if only_paths else per_source)
        if only_paths:
            entry["paths"] = sorted(set(only_paths))
        if source.key in known:
            sources["sources"][known[source.key]] = entry
        else:
            known[source.key] = len(sources["sources"])
            sources["sources"].append(entry)
        report["added"] += len(fresh)
        row |= {
            "status": "added", "entries": len(fresh), "found": len(harvested), "skipped": dict(skipped),
            "license_basis": repo.license_basis, "languages": entry["languages"],
            "examples": [{"id": r["id"], "credit": r.get("credit")} for r in fresh[:3]],
        }

    report["library_entries"] = len(records)
    if not dry_run and any(r.get("status") == "added" for r in report["sources"]):
        write_records(library, records)
        sources_file.write_text(json.dumps(with_total(sources, records), indent=2) + "\n")
    report["dry_run"] = dry_run
    return report


# Input: specs (list[str]), library (Path | None), sources_file (Path | None), resolve_fn (Callable | None)
# Output: dict[str, Any]
# Processing: Take sources out of the library, with every entry that came from them.
# Changed by: Claude Code
# Date: 2026-12-11
def remove(
    specs: list[str], *, library: Path | None = None, sources_file: Path | None = None,
    resolve_fn: Callable[[str], Source] | None = None,
) -> dict[str, Any]:
    library = library or LIBRARY
    sources_file = sources_file or SOURCES
    resolve_fn = resolve_fn or connectors.resolve
    records = read_records(library)
    sources = read_sources(sources_file)
    report: dict[str, Any] = {"removed": 0, "sources": []}
    for spec in specs:
        try:
            source = resolve_fn(spec)
        except ConnectorError as exc:
            report["sources"].append({"spec": spec, "status": "failed", "reason": str(exc)})
            continue
        listed = [s for s in sources["sources"] if record_key(s) == source.key]
        if not listed:
            report["sources"].append({"spec": spec, "status": "missing", "reason": "not in the library"})
            continue
        before = len(records)
        records = [r for r in records if not entry_from(r, source_of(listed[0]))]
        sources["sources"] = [s for s in sources["sources"] if record_key(s) != source.key]
        report["removed"] += before - len(records)
        report["sources"].append({"spec": spec, "status": "removed", "entries": before - len(records)})
    if any(r["status"] == "removed" for r in report["sources"]):
        write_records(library, records)
        sources_file.write_text(json.dumps(with_total(sources, records), indent=2) + "\n")
    report["library_entries"] = len(records)
    return report


# Input: sources_file (Path | None)
# Output: list[dict[str, Any]]
# Processing: The library's sources with their spec, link, licence and entry count.
# Changed by: Claude Code
# Date: 2026-12-11
def list_sources(sources_file: Path | None = None) -> list[dict[str, Any]]:
    rows = []
    for record in read_sources(sources_file or SOURCES)["sources"]:
        source = source_of(record)
        rows.append({
            "spec": source.via or source.spec, "source": source.key, "url": record.get("url", source.url),
            "commit": record.get("commit"), "license": record.get("license"),
            "license_basis": record.get("license_basis", "file"), "entries": record.get("entries"),
            "languages": record.get("languages", {}), "added_at": record.get("added_at"),
        })
    return rows


# Input: library (Path | None), sources_file (Path | None), fetch_fn (Callable | None), log (Callable)
# Output: dict[str, Any]
# Processing: Rebuild the library from sources.json: each source fetched at its pinned commit and selected as when it was added (only its recorded files, when it has some).
# Changed by: Claude Code
# Date: 2026-12-14
def rebuild(
    *, library: Path | None = None, sources_file: Path | None = None,
    fetch_fn: Callable[[Source], Any] | None = None, log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Sources from before ``limit`` was recorded are taken whole, as the
    original harvest took them, so an existing library rebuilds unchanged."""
    library = library or LIBRARY
    fetch_fn = fetch_fn or connectors.fetch
    sources = read_sources(sources_file or SOURCES)
    records: list[dict[str, Any]] = []
    ids: set[str] = set()
    codes: set[str] = set()
    failed: list[str] = []
    for record in sources["sources"]:
        source = source_of(record)
        try:
            repo = fetch_fn(source)
        except ConnectorError as exc:
            failed.append(f"{source.key}: {exc}")
            log(f"FAIL {source.key}: {exc}")
            continue
        if not repo.verdict.usable:
            failed.append(f"{source.key}: {repo.verdict.reason}")
            continue
        harvested = in_paths(harvest_one(repo), record.get("paths"))
        if "limit" in record:
            fresh, _ = select(harvested, ids, codes, record.get("limit"))
            with_package(fresh, source)
        else:
            fresh = [r for r in harvested if r["id"] not in ids]
            ids.update(r["id"] for r in fresh)
            codes.update(code_key(r.get("code", "")) for r in fresh)
        records.extend(fresh)
        log(f"OK   {source.key}: {len(fresh)} entries")
    write_records(library, records)
    return {"written": len(records), "failed": failed}


# Input: record (dict), now (datetime), days (int)
# Output: bool
# Processing: Whether a source was added or refreshed more than days ago (sources from before dates count as stale).
# Changed by: Claude Code
# Date: 2026-12-12
def stale(record: dict[str, Any], now: datetime, days: int) -> bool:
    stamp = record.get("refreshed_at") or record.get("added_at")
    if not stamp:
        return True
    return now - datetime.fromisoformat(stamp) > timedelta(days=days)


# Input: watchlist (Path | None), refresh_days (int), refresh_max (int), library (Path | None), sources_file (Path | None), discover_fn (Callable | None), add_fn (Callable | None), now (datetime | None)
# Output: dict[str, Any]
# Processing: One unattended update: refresh the stalest sources to their latest commit, then add new sources the watchlist's searches find.
# Changed by: Claude Code
# Date: 2026-12-12
def update(
    *, watchlist: Path | None = None, refresh_days: int = 30, refresh_max: int = 10,
    library: Path | None = None, sources_file: Path | None = None,
    discover_fn: Callable[..., list[Any]] | None = None, add_fn: Callable[..., dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Unattended, so stricter than a person adding by hand: only sources whose
    licence ships as a file (never a Hugging Face card alone) unless the
    watchlist allows it, only above the watchlist's star floor, and at most
    ``max_new`` new sources a run. A refresh re-fetches the default branch;
    when the commit is unchanged the source's entries stay as they are."""
    now = now or datetime.now(timezone.utc)
    library = library or LIBRARY
    sources_file = sources_file or SOURCES
    discover_fn = discover_fn or connectors.discover
    add_fn = add_fn or add
    plan = json.loads((watchlist or WATCHLIST).read_text()) if (watchlist or WATCHLIST).exists() else {}
    report: dict[str, Any] = {"at": now.replace(microsecond=0).isoformat(), "refreshed": [], "added": [], "refused": [], "errors": []}

    # 1. Refresh: the stalest sources first, re-fetched at their default branch.
    sources = read_sources(sources_file)
    # Only sources added through the connectors: the original harvest (no "limit") stays pinned,
    # because the evaluation queries name its entries and the models were measured on it.
    due = [r for r in sources["sources"] if "limit" in r and stale(r, now, refresh_days)]
    due.sort(key=lambda r: r.get("refreshed_at") or r.get("added_at") or "")
    for record in due[:refresh_max]:
        source = source_of(record)
        spec = (source.via or source.spec)
        if source.subdir and not source.via:
            continue  # a folder without its registry entry cannot be re-resolved
        result = add_fn([spec], library=library, sources_file=sources_file, refresh=True,
                        per_source=record.get("limit") or PER_SOURCE)
        row = result["sources"][0]
        if row["status"] == "added":
            report["refreshed"].append({"spec": spec, "commit": row.get("commit"), "entries": row.get("entries")})
        else:
            report["errors"].append({"spec": spec, "status": row["status"], "reason": row.get("reason")})
        _stamp(sources_file, source.key, now)

    # 2. Discover: new sources from the watchlist's searches.
    known = {record_key(r) for r in read_sources(sources_file)["sources"]}
    known |= {f"{s.get('via')}" for s in read_sources(sources_file)["sources"] if s.get("via")}
    budget = int(plan.get("max_new", 5))
    for search in plan.get("searches", []):
        if budget <= 0:
            break
        try:
            found = discover_fn(search["where"], search["query"], language=search.get("language"),
                                kind=search.get("kind", "spaces"), limit=int(search.get("limit", 10)))
        except ConnectorError as exc:
            report["errors"].append({"search": search["query"], "reason": str(exc)})
            continue
        for item in found:
            if budget <= 0:
                break
            spec = item.source.via or item.source.spec
            if item.source.key in known or spec in known:
                continue
            why = None
            if not item.eligible:
                why = item.reason
            elif (item.stars or 0) < int(search.get("min_stars", plan.get("min_stars", 100))) and item.source.host != "npm":
                why = f"{item.stars or 0} stars, under the floor"
            elif item.source.host == "huggingface" and not plan.get("allow_declared_licences", False):
                why = "licence only declared in a card; add it by hand after checking"
            if why:
                report["refused"].append({"spec": spec, "reason": why})
                known.add(spec)
                continue
            result = add_fn([spec], library=library, sources_file=sources_file,
                            per_source=int(plan.get("per_source", 100)))
            row = result["sources"][0]
            known.add(spec)
            known.add(item.source.key)
            if row["status"] == "added" and row.get("entries"):
                report["added"].append({"spec": spec, "entries": row["entries"], "license": row.get("license")})
                budget -= 1
            elif row["status"] != "added":
                report["refused"].append({"spec": spec, "reason": row.get("reason")})
    report["library_entries"] = len(read_records(library))
    return report


# Input: sources_file (Path), key (str), now (datetime)
# Output: None
# Processing: Record when a source was last checked, so update does not fetch it again until it is stale.
# Changed by: Claude Code
# Date: 2026-12-12
def _stamp(sources_file: Path, key: str, now: datetime) -> None:
    sources = read_sources(sources_file)
    for record in sources["sources"]:
        if record_key(record) == key:
            record["refreshed_at"] = now.replace(microsecond=0).isoformat()
    sources_file.write_text(json.dumps(sources, indent=2) + "\n")


LAUNCH_AGENT = Path.home() / "Library" / "LaunchAgents" / "com.plovane.library-update.plist"
LOG_FILE = Path.home() / "Library" / "Logs" / "plovane-library-update.log"


# Input: hour (int), remove (bool), run (Callable)
# Output: str
# Processing: Install (or remove) a macOS launchd job that runs update daily; a laptop asleep at that hour runs it on waking.
# Changed by: Claude Code
# Date: 2026-12-12
def schedule(hour: int = 3, *, remove: bool = False, run: Callable[..., Any] = subprocess.run) -> str:
    """The GitHub token is read from ``gh auth token`` when the job runs, so it
    is never written into the job file."""
    if LAUNCH_AGENT.exists():
        run(["launchctl", "unload", str(LAUNCH_AGENT)], capture_output=True)
    if remove:
        LAUNCH_AGENT.unlink(missing_ok=True)
        return "removed the daily library update"
    root = Path(__file__).resolve().parents[2]
    gh = shutil.which("gh") or "gh"
    command = (f'cd "{root}" && GITHUB_TOKEN="$("{gh}" auth token 2>/dev/null)" '
               f'"{sys.executable}" -m ml.ingest.library update --warm')
    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.plovane.library-update</string>
  <key>ProgramArguments</key>
  <array><string>/bin/zsh</string><string>-lc</string><string>{xml_escape(command)}</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>{hour}</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>{LOG_FILE}</string>
  <key>StandardErrorPath</key><string>{LOG_FILE}</string>
  <key>LowPriorityIO</key><true/>
  <key>Nice</key><integer>10</integer>
</dict>
</plist>
"""
    LAUNCH_AGENT.parent.mkdir(parents=True, exist_ok=True)
    LAUNCH_AGENT.write_text(plist)
    run(["launchctl", "load", str(LAUNCH_AGENT)], capture_output=True)
    return f"the library updates daily at {hour:02d}:00 (on waking if asleep then); log: {LOG_FILE}"


# Input: report (dict)
# Output: str
# Processing: A short human-readable account of an add.
# Changed by: Claude Code
# Date: 2026-12-11
def describe(report: dict[str, Any]) -> str:
    lines = []
    for row in report["sources"]:
        status = row["status"]
        if status == "added":
            skipped = ", ".join(f"{n} {why}" for why, n in row["skipped"].items()) or "none"
            basis = " (licence declared, not shipped: needs review)" if row.get("license_basis") == "declared" else ""
            lines.append(f"ADDED    {row['spec']}: {row['entries']} entries under {row['license']}{basis}; skipped {skipped}")
        else:
            lines.append(f"{status.upper():8} {row['spec']}: {row.get('reason', '')}")
    lines.append(f"Library: {report['library_entries']} entries" + (" (dry run, nothing written)" if report.get("dry_run") else ""))
    return "\n".join(lines)


# Input: argv (list[str] | None)
# Output: int
# Processing: CLI entry point: discover, add, list, remove or rebuild.
# Changed by: Claude Code
# Date: 2026-12-11
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ml.ingest.library", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("discover", help="search a place for sources")
    find.add_argument("where", choices=[*connectors.WHERE, "hf"])
    find.add_argument("query")
    find.add_argument("--language")
    find.add_argument("--kind", default="spaces", choices=connectors.HF_KINDS)
    find.add_argument("--limit", type=int, default=10)
    put = commands.add_parser("add", help="add sources to the library")
    put.add_argument("specs", nargs="+")
    put.add_argument("--per-source", type=int, default=PER_SOURCE)
    put.add_argument("--min-quality", type=float, default=0.0)
    put.add_argument("--refresh", action="store_true")
    put.add_argument("--dry-run", action="store_true")
    commands.add_parser("list", help="list the library's sources")
    drop = commands.add_parser("remove", help="remove sources and their entries")
    drop.add_argument("specs", nargs="+")
    commands.add_parser("rebuild", help="rebuild entries.jsonl from sources.json")
    commands.add_parser("tidy", help="apply the current entry rules to connector-added entries")
    keep = commands.add_parser("update", help="refresh stale sources and add new ones from the watchlist")
    keep.add_argument("--refresh-days", type=int, default=30)
    keep.add_argument("--refresh-max", type=int, default=10)
    keep.add_argument("--warm", action="store_true", help="embed the new entries now, not on the next search")
    timer = commands.add_parser("schedule", help="run update daily in the background (macOS)")
    timer.add_argument("--hour", type=int, default=3)
    timer.add_argument("--remove", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "update":
        report = update(refresh_days=args.refresh_days, refresh_max=args.refresh_max)
        with UPDATES.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(report) + "\n")
        print(f"{report['at']}: refreshed {len(report['refreshed'])}, added {len(report['added'])} "
              f"({sum(a['entries'] for a in report['added'])} entries), refused {len(report['refused'])}, "
              f"errors {len(report['errors'])}; library {report['library_entries']} entries")
        if args.warm and (report["added"] or report["refreshed"]):
            from ml.serving.engine import Engine

            print("embedding:", Engine.load().status()["notes"])
        return 0
    if args.command == "tidy":
        report = tidy()
        print(f"dropped {report['dropped']} internals, corrected {report['recited']} citations; "
              f"library {report['library_entries']} entries")
        return 0
    if args.command == "schedule":
        print(schedule(args.hour, remove=args.remove))
        return 0

    if args.command == "discover":
        for found in connectors.discover(args.where, args.query, language=args.language,
                                         limit=args.limit, kind=args.kind):
            row = found.as_dict()
            mark = "ok " if row["eligible"] else "no "
            print(f"{mark} {row['spec']:45} {str(row['license']):14} {str(row['stars'] or ''):>7}  {row['description'][:70]}")
        return 0
    if args.command == "add":
        report = add(args.specs, per_source=args.per_source, min_quality=args.min_quality,
                     refresh=args.refresh, dry_run=args.dry_run)
        print(describe(report))
        return 0 if report["added"] or all(r["status"] in ("already", "empty") for r in report["sources"]) else 1
    if args.command == "list":
        for row in list_sources():
            print(f"{row['spec']:45} {str(row['license']):14} {row['entries']:>5}  {row['url']}")
        return 0
    if args.command == "remove":
        report = remove(args.specs)
        for row in report["sources"]:
            print(f"{row['status'].upper():8} {row['spec']}: {row.get('entries', row.get('reason', ''))}")
        return 0
    report = rebuild()
    print(f"OK  library rebuilt: {report['written']} entries" + (f"; failed: {report['failed']}" if report["failed"] else ""))
    return 0 if not report["failed"] else 1


if __name__ == "__main__":
    sys.exit(main())
