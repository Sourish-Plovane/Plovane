"""Library: the verified helper library, through the B06 models.

``/rank`` searches it, ``/insert`` copies an entry's exact tested code into
the project (with its licence and source), ``/suggest`` runs the reusability
model over a file, and ``/save`` queues a block for the library. Admission
itself happens in the verification pipeline (B12 to B14), not here.
"""

from __future__ import annotations

import json
import re
import time
import os
from collections import Counter
from typing import Any

from ml.ingest.extract import extract
from ml.ingest.find_helpers import find_helpers
from backend.whiteboard import codegen, sandbox
from backend.whiteboard.refactor import symbols
from backend.whiteboard.engine import Context
from backend.whiteboard.model import Block
from backend.whiteboard.ops.project import ensure_folder_block
from backend.whiteboard.registry import OpError, integer, operation
from backend.whiteboard.store import now

EXTENSION = {"python": "py", "javascript": "js", "typescript": "ts", "cpp": "cpp"}


# Input: ctx (Context), target (str)
# Output: tuple[str, str, Block | None]
# Processing: The code a block or path stands for, its file, and the block.
# Changed by: Sourish
# Date: 2026-10-22
def code_of(ctx: Context, target: str) -> tuple[str, str, Block | None]:
    try:
        block = ctx.board.block(target)
    except OpError:
        block = None
    if block is None:
        path = target.strip("/")
        return ctx.fs.read(path), path, ctx.board.block_for_path(path)
    ctx.require(block, "read")
    if block.kind == "file" and block.path:
        return ctx.fs.read(block.path), block.path, block
    if block.kind == "function":
        from backend.whiteboard.ops.blocks import function_unit

        unit, _, file = function_unit(ctx, block)
        return unit.code, file, block
    raise OpError("INVALID_ARGS", f"{block.id} is a {block.kind}; give a file or function block")


# Input: ctx (Context), query (str), k (Any), language (str | None), category (str | None)
# Output: dict[str, Any]
# Processing: Search the verified library and return ranked slim cards.
# Changed by: Sourish
# Date: 2026-10-22
@operation("library.rank", command="/rank", mutates=False)
def rank(ctx: Context, query: str, k: Any = 5, language: str | None = None,
         category: str | None = None) -> dict[str, Any]:
    """Searches the verified library for a task and returns ranked slim cards."""
    engine = ctx.library()
    count = integer(k, "k")
    wanted = count * 3 if category else count
    found = engine.search(query, language=language, k=wanted)["data"]
    cards = found["recommendations"]
    if category:
        cards = [c for c in cards if engine.by_id.get(c["block_id"]) and
                 engine.by_id[c["block_id"]].category == category][:count]
    return {"query": query, "query_id": found["query_id"], "recommendations": cards,
            "scores_calibrated": found.get("cutoff_enforced", False)}


# Input: ctx (Context), entry (str), into (str)
# Output: dict[str, Any]
# Processing: Copy a library entry's exact code into the project as a block.
# Changed by: Sourish
# Date: 2026-10-22
@operation("library.insert", command="/insert")
def insert(ctx: Context, entry: str, into: str) -> dict[str, Any]:
    """Inserts a library entry as a block, copying the exact tested code."""
    found = ctx.library().get(entry)
    if "error" in found:
        raise OpError("NOT_FOUND", f"{found['error']}; similar: {found.get('did_you_mean', [])}")
    try:
        container = ctx.board.block(into)
        destination = container.path or ""
    except OpError:
        container, destination = None, into.strip("/")
    language = found["language"]
    c = codegen.comment(language)
    source = found.get("source_permalink") or found.get("source_url") or ""
    credit = f"{c} From the Plovane library: {found['block_id']}\n{c} Licence: {found['license']}. Source: {source}\n"
    if destination and ctx.fs.exists(destination) and not ctx.fs.is_dir(destination):
        # Into an existing file: append the function.
        ctx.require(destination)
        if codegen.language_of(destination) != language:
            raise OpError("CONFLICT", f"{entry} is {language}; {destination} is not")
        text = ctx.fs.read(destination)
        if any(u.name == found["name"] for u in symbols(text, destination)):
            raise OpError("CONFLICT", f"{destination} already defines {found['name']}")
        ctx.fs.write(destination, codegen.append_block(text, credit + found["code"]))
        owner = ctx.board.block_for_path(destination)
        block = ctx.new_block("function", found["name"], parent=owner.id if owner else None, symbol=found["name"],
                              meta={"file": destination, "library": found["block_id"], "license": found["license"]})
        return {"block": block.id, "file": destination, "entry": found["block_id"]}
    path = f"{destination}/{found['name']}.{EXTENSION.get(language, 'txt')}".lstrip("/")
    ctx.require(path)
    if ctx.fs.exists(path):
        raise OpError("CONFLICT", f"{path} already exists")
    ctx.fs.write(path, credit + "\n" + found["code"].rstrip() + "\n")
    parent = ensure_folder_block(ctx, os.path.dirname(path))
    block = ctx.new_block("file", os.path.basename(path), parent=parent, path=path,
                          meta={"language": language, "library": found["block_id"], "license": found["license"]})
    return {"block": block.id, "file": path, "entry": found["block_id"], "license": found["license"]}


# Input: ctx (Context), category (str | None), language (str | None), limit (Any)
# Output: dict[str, Any]
# Processing: The verified entries in a category, as a palette.
# Changed by: Sourish
# Date: 2026-10-22
@operation("library.palette", command="/palette", mutates=False)
def palette(ctx: Context, category: str | None = None, language: str | None = None, limit: Any = 50) -> dict[str, Any]:
    """Opens a palette of verified blocks for a category."""
    engine = ctx.library()
    entries = [e for e in engine.entries
               if (category is None or e.category == category) and (language is None or e.language == language.lower())]
    if not entries and category:
        raise OpError("NOT_FOUND", f"no entries in {category!r}; categories: {sorted(engine.categories()['categories'])}")
    return {"category": category, "total": len(entries), "entries": [
        {"block_id": e.id, "name": e.name, "language": e.language, "signature": e.signature,
         "description": e.description, "license": e.license} for e in entries[: integer(limit, "limit")]]}


# Input: entry (Any)
# Output: dict[str, Any]
# Processing: One library entry as a row of the library browser (no code).
# Changed by: Claude Code
# Date: 2026-11-15
def browse_row(entry: Any) -> dict[str, Any]:
    source = entry.source_permalink or entry.source_url or ""
    repo = "/".join(source.split("github.com/", 1)[1].split("/")[:2]) if "github.com/" in source else ""
    return {"block_id": entry.id, "name": entry.name, "language": entry.language, "category": entry.category,
            "signature": entry.signature, "description": entry.description or "", "license": entry.license,
            "repo": repo, "needs": local_imports(entry)}


# Input: entry (Any)
# Output: list[str]
# Processing: The imports an entry takes from files of its own source project, which a copy alone does not bring.
# Changed by: Claude Code
# Date: 2026-11-15
def local_imports(entry: Any) -> list[str]:
    code = getattr(entry, "code", "") or ""
    lines = [line.strip() for line in code.splitlines()[:40]]
    return [line for line in lines
            if line.startswith(("from .", "import ."))
            or any(mark in line for mark in ("require('./", 'require("./', "require('../", 'require("../',
                                             "from './", 'from "./', "from '../", 'from "../'))]


# Input: ctx (Context), query (str | None), language (str | None), category (str | None)
# Output: dict[str, Any]
# Processing: Every verified function (optionally filtered by words, language and category), for the library browser.
# Changed by: Claude Code
# Date: 2026-11-15
@operation("library.browse", command="/library",
           mutates=False)
def browse(ctx: Context, query: str | None = None, language: str | None = None,
           category: str | None = None) -> dict[str, Any]:
    """Lists every verified function in the library, filtered by words in its name or description, language and category."""
    entries = ctx.ws.library_entries()
    words = (query or "").lower().split()
    rows = [browse_row(e) for e in entries
            if (language is None or e.language == language.lower())
            and (category is None or e.category == category)]
    if words:
        rows = [r for r in rows
                if all(w in f"{r['name']} {r['description']} {r['repo']} {r['category']}".lower() for w in words)]
    rows.sort(key=lambda r: (r["name"].lstrip("_").lower(), r["block_id"]))
    count = lambda key: dict(Counter(getattr(e, key) for e in entries).most_common())  # noqa: E731
    return {"total": len(entries), "matched": len(rows), "entries": rows,
            "languages": count("language"), "categories": count("category")}


# Input: ctx (Context), entry (str)
# Output: dict[str, Any]
# Processing: One verified function in full: its code, licence and where it came from.
# Changed by: Claude Code
# Date: 2026-11-15
@operation("library.show", command="/library show",
           mutates=False)
def show(ctx: Context, entry: str) -> dict[str, Any]:
    """Shows one verified function's code, licence and source."""
    from ml.serving.engine import entry_record

    entries = ctx.ws.library_entries()
    found = next((e for e in entries if e.id == entry), None)
    if found is None:
        close = [e.id for e in entries if entry.lower() in e.id.lower()][:10]
        raise OpError("NOT_FOUND", f"no library entry {entry!r}; similar: {close}")
    return entry_record(found, full=True) | {"repo": browse_row(found)["repo"]}


# Input: ctx (Context), target (str)
# Output: dict[str, Any]
# Processing: Run the reusability model over a block or file's functions.
# Changed by: Sourish
# Date: 2026-10-22
@operation("library.suggest", command="/suggest", mutates=False)
def suggest(ctx: Context, target: str) -> dict[str, Any]:
    """Runs the reusability model on a block or file."""
    from ml.reuse.suggest import ReusabilitySuggester
    from ml.serving.engine import unit_as_entry

    code, file, _ = code_of(ctx, target)
    engine = ctx.library()
    suggester = ReusabilitySuggester(library=engine.library_index)
    units = [u for u in extract(code, file, library_rules=False) if not u.is_template]
    if not units:
        return {"target": target, "functions": []}
    vectors = engine.embedding_model.encode_entries([unit_as_entry(u) for u in units])
    standalone = {h["name"] for h in find_helpers(code, file)["helpers"]}
    return {"target": target, "functions": [
        {"name": u.name, "standalone": u.name in standalone} | suggester.judge(u, v).as_dict()
        for u, v in zip(units, vectors)
    ]}


# Input: ctx (Context), block (str), private (Any), public (Any)
# Output: dict[str, Any]
# Processing: Check a block (standalone, not a duplicate, tests pass) and queue it for the library.
# Changed by: Sourish
# Date: 2026-10-22
@operation("library.save", command="/save")
def save(ctx: Context, block: str, private: Any = False, public: Any = False) -> dict[str, Any]:
    """Saves a block to the library after naming, tests, and verification."""
    from backend.whiteboard.registry import flag

    if flag(private) and flag(public):
        raise OpError("INVALID_ARGS", "choose --private or --public")
    code, file, owner = code_of(ctx, block)
    language = codegen.language_of(file)
    checks: dict[str, Any] = {}
    helpers = find_helpers(code, file)
    checks["standalone"] = bool(helpers["helpers"]) and not helpers["near_helpers"]
    if helpers["near_helpers"]:
        checks["needs"] = {h["name"]: h["needs"] for h in helpers["near_helpers"]}
    checked = ctx.library().check_file(code, file)
    duplicates = [f for f in checked.get("functions", []) if f["verdict"] == "in_library"]
    checks["not_duplicate"] = not duplicates
    if duplicates:
        checks["duplicates"] = {f["name"]: f["best_match"]["block_id"] for f in duplicates}
    tests = sandbox.run_affected(ctx.root, {file: ctx.fs.read(file)})
    checks["tests"] = tests["passed"]
    if tests["passed"] is None:
        checks["tests_note"] = "no tests cover this code; the library only admits tested code"
    elif tests["passed"] is False:
        checks["tests_output"] = tests["output"][-1500:]
    ok = checks["standalone"] and checks["not_duplicate"] and tests["passed"] is True
    if not ok:
        return {"saved": False, "checks": checks}
    submission = {"submitted_at": now(), "visibility": "public" if flag(public) else "private",
                  "language": language, "file": file, "block": owner.id if owner else None,
                  "functions": [h["name"] for h in helpers["helpers"]], "code": code,
                  "status": "pending_verification"}
    ctx.ws.store.ensure()
    with ctx.ws.store.submissions.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(submission) + "\n")
    ctx.notes.append("queued for verification (B12-B14); it joins the library once verified")
    return {"saved": True, "status": "pending_verification", "checks": checks,
            "visibility": submission["visibility"]}


# Input: ctx (Context), block (str)
# Output: dict[str, Any]
# Processing: The library entries a block uses: inserted ones and matching code.
# Changed by: Sourish
# Date: 2026-10-22
@operation("library.cite", command="/cite", mutates=False)
def cite(ctx: Context, block: str) -> dict[str, Any]:
    """Shows which library entries a block uses."""
    target = ctx.board.block(block)
    ctx.require(target, "read")
    inserted = [{"block": b.id, "entry": b.meta["library"], "license": b.meta.get("license")}
                for b in [target, *ctx.board.descendants(target.id)] if b.meta.get("library")]
    matching = []
    file = target.path if target.kind == "file" else target.meta.get("file")
    if file and ctx.fs.exists(file) and codegen.language_of(file):
        checked = ctx.library().check_file(ctx.fs.read(file), file)
        matching = [{"function": f["name"], "entry": f["best_match"]["block_id"],
                     "similarity": f["best_match"]["similarity"], "license": f["best_match"]["license"]}
                    for f in checked.get("functions", []) if f["verdict"] == "in_library"]
    return {"block": target.id, "inserted": inserted, "matching_library_code": matching}


ONLINE_HOSTS = ("github", "huggingface")
"""Where /discover looks when the library has nothing that fits, in order."""
SOURCES_PER_DISCOVER = 2
"""Sources /discover adds at most per search, so one search does not flood the library."""
FOUND_ONLINE_SECONDS = 600
"""How long an online search's result is kept, so the same /discover inside the board lock reuses it."""
_found_online: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}


# Input: query (str), language (str | None), where (str | None)
# Output: tuple[str, str, str]
# Processing: The cache key of one online search.
# Changed by: Claude Code
# Date: 2026-12-12
def online_key(query: str, language: str | None, where: str | None) -> tuple[str, str, str]:
    return (" ".join(query.lower().split()), (language or "").lower(), (where or "").lower())


# Input: query (str)
# Output: list[str]
# Processing: The query as typed, then shorter forms (its longest words), because repository search matches names and descriptions, not sentences.
# Changed by: Claude Code
# Date: 2026-12-12
def query_forms(query: str) -> list[str]:
    words = [w for w in re.findall(r"[A-Za-z0-9+#.-]+", query) if len(w) > 2]
    forms = [query.strip()]
    for count in (3, 2):
        short = " ".join(sorted(words, key=len, reverse=True)[:count])
        if short and short not in forms:
            forms.append(short)
    return forms


# Input: query (str), language (str | None), where (str | None)
# Output: dict[str, Any]
# Processing: Search GitHub, then Hugging Face, for permissively licensed sources not yet in the library, and add the best ones with their citations (cached for ten minutes).
# Changed by: Claude Code
# Date: 2026-12-12
def search_online(query: str, language: str | None = None, where: str | None = None) -> dict[str, Any]:
    from ml.ingest import connectors, library as grow

    key = online_key(query, language, where)
    hit = _found_online.get(key)
    if hit and time.time() - hit[0] < FOUND_ONLINE_SECONDS:
        return hit[1]
    known = {grow.record_key(record) for record in grow.read_sources(grow.SOURCES)["sources"]}
    report: dict[str, Any] = {"searched": [], "candidates": [], "added": [], "refused": []}
    for host in ([where.lower()] if where else ONLINE_HOSTS):
        for form in query_forms(query):
            try:
                found = connectors.discover(host, form, language=language, limit=10)
            except connectors.ConnectorError as exc:
                report["refused"].append({"host": host, "reason": str(exc)})
                break
            report["searched"].append(f"{host}: {form}")
            fresh = [f for f in found if f.eligible and f.source.key not in known]
            report["candidates"] += [f.as_dict() for f in fresh[:5]]
            if not fresh:
                continue
            added = grow.add([f.source.via or f.source.spec for f in fresh[:SOURCES_PER_DISCOVER]])
            for row in added["sources"]:
                (report["added"] if row.get("status") == "added" else report["refused"]).append(
                    {k: row.get(k) for k in ("spec", "url", "license", "entries", "status", "reason") if row.get(k)})
            if report["added"]:
                break
        if report["added"]:
            break
    _found_online[key] = (time.time(), report)
    return report


# Input: ctx (Context), query (str), language (str | None), where (str | None), k (Any)
# Output: dict[str, Any]
# Processing: When the library has nothing that fits, search GitHub and Hugging Face, add the best permissively licensed source to the library with its citation, and rank the query again with the new entries first.
# Changed by: Claude Code
# Date: 2026-12-12
@operation("library.discover", command="/discover", mutates=False)
def discover(ctx: Context, query: str, language: str | None = None, where: str | None = None,
             k: Any = 5) -> dict[str, Any]:
    """Searches GitHub and Hugging Face for reusable code the library lacks, adds it with its licence and source, and ranks it."""
    if where and where.lower() not in (*ONLINE_HOSTS, "hf", "gitlab", "npm"):
        raise OpError("INVALID_ARGS", f"--where is one of {', '.join((*ONLINE_HOSTS, 'gitlab', 'npm'))}")
    try:
        report = search_online(query, language, where)
    except Exception as exc:  # noqa: BLE001  (git missing, network down, rate limits)
        raise OpError("UNAVAILABLE", f"the online search failed: {exc}") from None
    if report["added"]:
        from ml.serving.engine import reload_engine

        reload_engine()  # the next search embeds only the new entries
    count = integer(k, "k")
    cards = ctx.library().search(query, language=language, k=count * 4)["data"]["recommendations"]
    urls = [a["url"] for a in report["added"] if a.get("url")]
    fresh = lambda card: any((card.get("source_url") or "").startswith(u) for u in urls)  # noqa: E731
    cards = sorted(cards, key=lambda card: not fresh(card))[:count]
    for card in cards:
        card["new"] = fresh(card)
    if not report["added"]:
        ctx.notes.append("nothing new was added: write the code yourself, or try other words or --where")
    return {"query": query, "searched": report["searched"], "added": report["added"],
            "refused": report["refused"][:5], "candidates": report["candidates"][:5], "recommendations": cards}
