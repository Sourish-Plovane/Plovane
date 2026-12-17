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
from ml.serving.reuse import PLACEHOLDER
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


# Input: ctx (Context), query (str), k (Any), language (str | None), category (str | None), own_lines (Any)
# Output: dict[str, Any]
# Processing: Search the library and the live sources (GitHub code, registries, Hugging Face) together and return ranked slim cards; advice says use, check or write it yourself.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("library.rank", command="/rank", mutates=False)
def rank(ctx: Context, query: str, k: Any = 5, language: str | None = None,
         category: str | None = None, own_lines: Any = None) -> dict[str, Any]:
    """Searches the library and live sources for a task and returns ranked slim cards."""
    from ml.serving import federated

    engine = ctx.library()
    count = integer(k, "k")
    wanted = count * 3 if category else count
    found = federated.search(query, language=language, k=wanted, brief=False, engine=engine,
                             own_lines=integer(own_lines, "own lines") if own_lines else None)["data"]
    cards = found["recommendations"]
    if category:
        cards = [c for c in cards if engine.by_id.get(c["block_id"]) and
                 engine.by_id[c["block_id"]].category == category][:count]
    reply = {"query": query, "query_id": found.get("query_id"), "recommendations": cards,
             "scores_calibrated": found.get("cutoff_enforced", False), "advice": found["advice"]}
    if found.get("live"):
        reply["live"] = found["live"]
    return reply


# Input: ctx (Context), entry (str), into (str)
# Output: dict[str, Any]
# Processing: Copy a library entry's exact code into the project as a block; live code is adopted into the library first.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("library.insert", command="/insert")
def insert(ctx: Context, entry: str, into: str) -> dict[str, Any]:
    """Inserts a library entry as a block, copying the exact tested code."""
    adopted = None
    if entry.startswith("live:"):
        # Code found live joins the library the first time it is used, with its citation, and the use is counted.
        from ml.serving import sources

        adopted = sources.adopt(entry)
        if not adopted.get("ok"):
            raise OpError("NOT_FOUND", adopted["error"])
        entry = adopted["entry"]
    else:
        from ml.serving.federated import adopted_ids

        if entry in adopted_ids(ctx.library()):
            from ml.serving.adoption import record_use

            adopted = record_use(entry)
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
        return with_adoption({"block": block.id, "file": destination, "entry": found["block_id"]}, adopted)
    if found.get("type") == "template":
        # A whole-file template: INTO names the file to write (.github/workflows/ci.yml), or the folder for it.
        filename = os.path.basename(found["name"])
        named = "." in os.path.basename(destination) or os.path.basename(destination).lower() == "dockerfile"
        path = destination if named else f"{destination}/{filename}".lstrip("/")
    else:
        path = f"{destination}/{found['name']}.{EXTENSION.get(language, 'txt')}".lstrip("/")
    ctx.require(path)
    if ctx.fs.exists(path):
        raise OpError("CONFLICT", f"{path} already exists")
    ctx.fs.write(path, credit + "\n" + found["code"].rstrip() + "\n")
    parent = ensure_folder_block(ctx, os.path.dirname(path))
    block = ctx.new_block("file", os.path.basename(path), parent=parent, path=path,
                          meta={"language": language, "library": found["block_id"], "license": found["license"]})
    reply = {"block": block.id, "file": path, "entry": found["block_id"], "license": found["license"]}
    placeholders = sorted(set(PLACEHOLDER.findall(found["code"])))
    if placeholders:
        reply["fill_in"] = placeholders  # a starter template's blanks, e.g. $default-branch -> main
    return with_adoption(reply, adopted)


# Input: reply (dict[str, Any]), adopted (dict[str, Any] | None)
# Output: dict[str, Any]
# Processing: Add to an insert's reply how many people have used the adopted entry and whether everyone is shown it yet.
# Changed by: Claude Code
# Date: 2026-12-16
def with_adoption(reply: dict[str, Any], adopted: dict[str, Any] | None) -> dict[str, Any]:
    if adopted:
        reply["adopted"] = {k: adopted[k] for k in ("adopters", "promoted") if k in adopted}
    return reply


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
# Processing: Save a block's standalone helpers to the person's own library (private); reply with the question to ask, whether to publish. --public also publishes, once its tests pass.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("library.save", command="/save")
def save(ctx: Context, block: str, private: Any = False, public: Any = False) -> dict[str, Any]:
    """Saves a block to your own library; asks whether to publish it to the Plovane library."""
    from backend.whiteboard.registry import flag
    from ml.serving import personal

    if flag(private) and flag(public):
        raise OpError("INVALID_ARGS", "choose --private or --public")
    code, file, owner = code_of(ctx, block)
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
    if not (checks["standalone"] and checks["not_duplicate"]):
        return {"saved": False, "checks": checks}
    saved = [personal.save(file, h["name"], source=code) for h in helpers["helpers"]]
    ids = [s["id"] for s in saved if s.get("saved")] + [s["already"] for s in saved if s.get("already")]
    reply: dict[str, Any] = {"saved": True, "visibility": "private", "entries": ids, "checks": checks}
    if not flag(public):
        names = ", ".join(h["name"] for h in helpers["helpers"])
        reply["ask"] = (f"Saved {names} to your library (only you can see it). Publish to the Plovane library "
                        f"so others can reuse it? It is checked first, and you choose the licence.")
        reply["publish"] = [f"/publish {i} --license MIT" for i in ids]
        return reply
    return {**reply, **publish_checked(ctx, ids, file, "MIT")}


# Input: ctx (Context), ids (list[str]), file (str), license (str)
# Output: dict[str, Any]
# Processing: Run the tests that cover a file and, when they pass, queue its saved entries for the public library.
# Changed by: Claude Code
# Date: 2026-12-16
def publish_checked(ctx: Context, ids: list[str], file: str, license: str) -> dict[str, Any]:
    from ml.serving import personal

    tests = sandbox.run_affected(ctx.root, {file: ctx.fs.read(file)}) if ctx.fs.exists(file) else {"passed": None}
    checks: dict[str, Any] = {"tests": tests["passed"]}
    if tests["passed"] is None:
        checks["tests_note"] = "no tests cover this code; the library only admits tested code"
    elif tests["passed"] is False:
        checks["tests_output"] = tests.get("output", "")[-1500:]
    if tests["passed"] is not True:
        return {"published": False, "publish_checks": checks}
    queued = [personal.publish(i, license) for i in ids]
    ctx.ws.store.ensure()
    with ctx.ws.store.submissions.open("a", encoding="utf-8") as handle:
        for i, q in zip(ids, queued):
            if q.get("queued"):
                handle.write(json.dumps({"submitted_at": now(), "entry": i, "file": file, "license": license,
                                         "visibility": "public", "status": "pending_verification"}) + "\n")
    ctx.notes.append("queued for verification (B12-B14); it joins the library once verified")
    return {"published": all(q.get("queued") for q in queued), "status": "pending_verification",
            "publish_checks": checks, "license": license}


# Input: ctx (Context), entry (str), license (str)
# Output: dict[str, Any]
# Processing: Publish an entry from the person's own library to the Plovane library, under the licence they chose.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("library.publish", command="/publish")
def publish(ctx: Context, entry: str, license: str = "MIT") -> dict[str, Any]:
    """Publishes one of your saved entries to the Plovane library, once its tests pass."""
    from ml.serving import personal

    row = next((r for r in personal.records() if r["id"] == entry), None)
    if row is None:
        raise OpError("NOT_FOUND", f"{entry} is not in your library; /save it first")
    path = row.get("source_path") or ""
    rel = os.path.relpath(path, ctx.root) if os.path.isabs(path) else path
    return publish_checked(ctx, [entry], rel, license)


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
# Processing: Look for a need out on the web and bring the best of it in (cached for ten minutes): GitHub code search for the exact functions (their files' functions are added to the library with citations), the packages people use for it, Hugging Face models when it is an AI task, and, when all that finds nothing, whole repositories as before.
# Changed by: Claude Code
# Date: 2026-12-14
def search_online(query: str, language: str | None = None, where: str | None = None) -> dict[str, Any]:
    from ml.ingest import code_search, connectors, library as grow

    key = online_key(query, language, where)
    hit = _found_online.get(key)
    if hit and time.time() - hit[0] < FOUND_ONLINE_SECONDS:
        return hit[1]
    report: dict[str, Any] = {"searched": [], "candidates": [], "added": [], "refused": [], "packages": [],
                              "functions": [], "models": []}
    place = (where or "").lower()
    if place in ("", "github"):
        try:
            found = code_search.find_code(query, language, limit=5)
        except connectors.ConnectorError as exc:
            found = None
            report["refused"].append({"host": "github code search", "reason": str(exc)})
        if found:
            report["searched"] += found["searched"]
            report["packages"] = found["packages"]
            report["functions"] = found["found"]
            report["refused"] += [{"spec": f"github:{r['repo']}", "reason": r["reason"]} for r in found["refused"][:5]]
            copy = [f for f in found["found"] if not f.get("package")][:SOURCES_PER_DISCOVER]
            for function in copy:  # its file's functions join the library, cited, so /insert can use them
                added = grow.add([f"github:{function['repo']}"], only_paths=[function["path"]])
                for row in added["sources"]:
                    (report["added"] if row.get("status") == "added" else report["refused"]).append(
                        {k: row.get(k) for k in ("spec", "url", "license", "entries", "status", "reason") if row.get(k)})
    if place in ("hf", "huggingface") or (not place and code_search.task_of(query)):
        try:
            report["models"] = code_search.find_models(query)
            report["searched"].append(f"huggingface models: {code_search.task_of(query) or query}")
        except connectors.ConnectorError as exc:
            report["refused"].append({"host": "huggingface", "reason": str(exc)})
    if not (report["added"] or report["packages"] or report["functions"] or report["models"]):
        whole_repositories(query, language, where, report)
    _found_online[key] = (time.time(), report)
    return report


# Input: query (str), language (str | None), where (str | None), report (dict[str, Any])
# Output: None
# Processing: The older, wider search: repositories on GitHub, then Hugging Face (or the one place named) whose names and descriptions match, the best two added whole to the library.
# Changed by: Claude Code
# Date: 2026-12-14
def whole_repositories(query: str, language: str | None, where: str | None, report: dict[str, Any]) -> None:
    from ml.ingest import connectors, library as grow

    known = {grow.record_key(record) for record in grow.read_sources(grow.SOURCES)["sources"]}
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
                return


# Input: ctx (Context), query (str), language (str | None), where (str | None), k (Any)
# Output: dict[str, Any]
# Processing: When the library has nothing that fits, look on the web (search_online): packages to install, functions found by GitHub code search (added to the library with their citations, so /insert works), Hugging Face models for AI tasks; then rank the query again with the new entries first.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("library.discover", command="/discover", mutates=False)
def discover(ctx: Context, query: str, language: str | None = None, where: str | None = None,
             k: Any = 5) -> dict[str, Any]:
    """Searches GitHub's code, package registries and Hugging Face for what the library lacks: packages to install, functions to insert (added with licence and source) and models."""
    if where and where.lower() not in (*ONLINE_HOSTS, "hf", "gitlab", "npm"):
        raise OpError("INVALID_ARGS", f"--where is one of {', '.join((*ONLINE_HOSTS, 'gitlab', 'npm'))}")
    report = online(query, language, where)
    cards = ranked_after(ctx, query, language, report, integer(k, "k"))
    if not (report["added"] or report["packages"] or report["models"]):
        ctx.notes.append("nothing new was found: write the code yourself, or try other words or --where")
    return {"query": query, "searched": report["searched"], "packages": report["packages"][:3],
            "models": report["models"][:3], "functions": [brief(f) for f in report["functions"][:5]],
            "added": report["added"], "refused": report["refused"][:5], "candidates": report["candidates"][:5],
            "recommendations": cards}


# Input: query (str), language (str | None), where (str | None)
# Output: dict[str, Any]
# Processing: search_online with its failures as the operation's error, and the running engine reloaded when entries were added.
# Changed by: Claude Code
# Date: 2026-12-14
def online(query: str, language: str | None, where: str | None) -> dict[str, Any]:
    try:
        report = search_online(query, language, where)
    except Exception as exc:  # noqa: BLE001  (git missing, network down, rate limits)
        raise OpError("UNAVAILABLE", f"the online search failed: {exc}") from None
    if report["added"]:
        from ml.serving.engine import reload_engine

        reload_engine()  # the next search embeds only the new entries
    return report


# Input: ctx (Context), query (str), language (str | None), report (dict[str, Any]), count (int)
# Output: list[dict[str, Any]]
# Processing: The library's best entries for a query, those just added by an online search first (marked new).
# Changed by: Claude Code
# Date: 2026-12-14
def ranked_after(ctx: Context, query: str, language: str | None, report: dict[str, Any], count: int) -> list[dict[str, Any]]:
    cards = ctx.library().search(query, language=language, k=count * 4)["data"]["recommendations"]
    urls = [a["url"] for a in report["added"] if a.get("url")]
    fresh = lambda card: any((card.get("source_url") or "").startswith(u) for u in urls)  # noqa: E731
    cards = sorted(cards, key=lambda card: not fresh(card))[:count]
    for card in cards:
        card["new"] = fresh(card)
    return cards


# Input: found (dict[str, Any])
# Output: dict[str, Any]
# Processing: A function found by code search, as a short row: where, which function, licence, stars, package.
# Changed by: Claude Code
# Date: 2026-12-14
def brief(found: dict[str, Any]) -> dict[str, Any]:
    row = {"function": found["function"]["name"], "repo": found["repo"], "path": found["path"], "url": found["url"],
           "license": found["license"], "stars": found["stars"]}
    if found.get("install"):
        row["install"] = found["install"]
    return row


MAX_PIECES = 8
"""Pieces one /compose plans at most (each is a few web searches; GitHub allows 10 code searches a minute)."""


# Input: pieces (Any)
# Output: list[str]
# Processing: A project's pieces from a list or from text split on ";" or new lines.
# Changed by: Claude Code
# Date: 2026-12-14
def pieces_of(pieces: Any) -> list[str]:
    items = pieces if isinstance(pieces, list) else re.split(r"[;\n]+", str(pieces or ""))
    return [str(p).strip(" -*\t\"'") for p in items if str(p).strip(" -*\t\"'")]


# Input: card (dict[str, Any]), piece (str)
# Output: bool
# Processing: Whether a library entry is about a piece: at least half the piece's subject words (isbn, not validate) are in its name or description (search scores alone cannot tell; they are not calibrated).
# Changed by: Claude Code
# Date: 2026-12-14
def fits(card: dict[str, Any], piece: str) -> bool:
    from ml.ingest.code_search import keywords, subject_of

    words = [w[:5] for w in subject_of(keywords(piece)) or keywords(piece)]
    text = f"{card.get('name', '')} {card.get('comments', '')}".lower().replace("_", " ")
    return bool(words) and sum(w in text for w in words) * 2 >= len(words)


# Input: ctx (Context), piece (str), language (str | None), report (dict[str, Any])
# Output: dict[str, Any]
# Processing: The plan for one piece, best way to reuse first: a Hugging Face model for an AI task, a package to install, a function just found online or a library entry that fits (inserted from the library), else write it; with the other options.
# Changed by: Claude Code
# Date: 2026-12-14
def plan_piece(ctx: Context, piece: str, language: str | None, report: dict[str, Any]) -> dict[str, Any]:
    from ml.ingest.code_search import task_of

    cards = ranked_after(ctx, piece, language, report, 3)
    options: list[dict[str, Any]] = []
    models = report["models"] if task_of(piece) else []
    if models:
        options.append(model_option(models[0]))
    for package in report["packages"][:2]:
        options.append({"how": "install", "package": package["package"], "install": package["install"],
                        "about": package["about"], "license": package["license"], "url": package["url"]})
    for card in cards:
        if card.get("new") or fits(card, piece):
            options.append({"how": "insert", "entry": card["block_id"], "name": card.get("name"),
                            "license": card.get("license"), "credit": card.get("credit"),
                            "from": card.get("source_permalink") or card.get("source_url"), "new": bool(card.get("new"))})
    options += [model_option(m) for m in models[1:2]]
    use = options[0] if options else {"how": "write", "why": "nothing reusable was found for this piece"}
    return {"piece": piece, "use": use, "also": options[1:4], "found_online": [brief(f) for f in report["functions"][:2]]}


# Input: model (dict[str, Any])
# Output: dict[str, Any]
# Processing: A Hugging Face model as a plan option.
# Changed by: Claude Code
# Date: 2026-12-14
def model_option(model: dict[str, Any]) -> dict[str, Any]:
    return {"how": "model", "model": model["model"], "license": model["license"], "use": model["use"], "url": model["url"]}


# Input: ctx (Context), pieces (Any), language (str | None)
# Output: dict[str, Any]
# Processing: Plan a project from reusable parts: for each piece (up to MAX_PIECES), look in the library and on the web (GitHub code and packages, Hugging Face) and say how to get it -- install, insert, use a model, or write it -- so a project is put together from existing code first.
# Changed by: Claude Code
# Date: 2026-12-14
@operation("library.compose", command="/compose", mutates=False)
def compose(ctx: Context, pieces: Any, language: str | None = None) -> dict[str, Any]:
    """Plans a project from reusable code: each piece gets a package to install, a function to insert, a model, or 'write it'."""
    items = pieces_of(pieces)
    if not items:
        raise OpError("INVALID_ARGS", 'name the pieces, separated by ";", e.g. /compose "validate an ISBN; send a reminder email"')
    if len(items) > MAX_PIECES:
        raise OpError("INVALID_ARGS", f"{len(items)} pieces is too many for one plan; give at most {MAX_PIECES}")
    plan = [plan_piece(ctx, piece, language, online(piece, language, None)) for piece in items]
    steps = []
    for row in plan:
        use = row["use"]
        steps.append(use.get("install") or (f"/insert {use['entry']} --into <file>" if use["how"] == "insert" else "")
                     or (f"use the model {use['model']}" if use["how"] == "model" else f"write: {row['piece']}"))
    return {"plan": plan, "summary": dict(Counter(row["use"]["how"] for row in plan)), "steps": steps}
