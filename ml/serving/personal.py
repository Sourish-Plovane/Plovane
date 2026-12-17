"""A person's own library: reusable code from their projects, saved privately, published only when they choose.

* :func:`suggest_reusable` looks at a file and names the chunks that look worth keeping: functions of at least
  MIN_LINES lines that stand alone (they use nothing else from the file), are not already in the library, and
  are not saved yet. Python, JavaScript and TypeScript are checked by the extractor; other languages by the
  outline's parser.
* :func:`save` keeps one of them in the personal library (PLOVANE_PERSONAL_LIBRARY, or personal_library.jsonl
  in the person's Plovane folder), private to them: their own searches find it from then on, nobody else's do.
  The reply carries ``ask``: the question to put to the person, whether to publish it.
* :func:`publish` queues a saved entry for the Plovane library, with the licence they choose. It joins the
  public library once verified (tests pass, not a duplicate, licence clear), like any other source.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

MIN_LINES = 6
"""Shorter functions are quicker to write again than to look up."""
MAX_LINES = 160
PERSONAL_LICENSE = "LicenseRef-Personal"
"""The licence of saved code until it is published: the owner's own, usable by them alone."""
PUBLISH_LICENSES = ("MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "ISC", "MPL-2.0", "Unlicense")


# Input: none
# Output: Path
# Processing: The personal library file.
# Changed by: Claude Code
# Date: 2026-12-16
def library_path() -> Path:
    from ml.serving.engine import personal_library

    return personal_library()


# Input: none
# Output: list[dict[str, Any]]
# Processing: Every record in the personal library.
# Changed by: Claude Code
# Date: 2026-12-16
def records() -> list[dict[str, Any]]:
    from ml.ingest.library import read_records

    return read_records(library_path())


# Input: source (str), path (str)
# Output: list[dict[str, Any]]
# Processing: The functions of a file with their code and lines, and whether each stands alone (extractor languages), else from the outline.
# Changed by: Claude Code
# Date: 2026-12-16
def functions_of(source: str, path: str) -> list[dict[str, Any]]:
    from ml.serving import outline

    language = outline.language_for_path(path)
    if language in ("python", "javascript", "typescript"):
        from ml.ingest.find_helpers import find_helpers

        found = find_helpers(source, Path(path).name)  # the folder's name must not make it look like a test file
        rows = [{**h, "standalone": True} for h in found["helpers"]]
        rows += [{**h, "standalone": False} for h in found["near_helpers"]]
        for row in rows:
            row["lines"] = [row["start_line"], row["end_line"]]
        return rows
    if language is None:
        return []
    lines = source.splitlines()
    rows = []
    for item in outline.outline_braced(source, language):
        head = item["sig"].split()[0]
        if head in ("class", "struct", "enum", "trait", "interface", "protocol", "object", "impl", "mod",
                    "module", "extension", "actor", "type"):
            continue
        start, end = item["lines"]
        rows.append({"name": outline.symbol_name(item["sig"]), "signature": item["sig"], "docstring": item.get("doc", ""),
                     "lines": [start, end], "code": "\n".join(lines[start - 1:end]), "standalone": True,
                     "imports": []})
    return rows


# Input: engine, language (str)
# Output: set[str]
# Processing: Fingerprints of the library's code in one language, to tell a copy of a library entry from new code.
# Changed by: Claude Code
# Date: 2026-12-16
def library_keys(engine, language: str) -> set[str]:
    from ml.ingest.library import code_key

    cache = getattr(engine, "_code_keys", None)
    if cache is None:
        cache = {}
        try:
            engine._code_keys = cache
        except AttributeError:
            pass
    if language not in cache:
        cache[language] = {code_key(e.code) for e in engine.entries if e.language == language}
    return cache[language]


# Input: source (str), path (str), engine (Any | None)
# Output: list[dict[str, Any]]
# Processing: The chunks of a file worth saving: standalone functions of MIN_LINES to MAX_LINES lines, not in the library (same code, or for extractor languages a near-identical entry) and not saved already.
# Changed by: Claude Code
# Date: 2026-12-16
def suggest_reusable(source: str, path: str, engine: Any | None = None) -> list[dict[str, Any]]:
    from ml.ingest.library import code_key
    from ml.serving import outline

    language = outline.language_for_path(path) or ""
    saved = {r.get("code_key") for r in records()}
    known = library_keys(engine, language) if engine is not None else set()
    in_library: set[str] = set()
    if engine is not None and language in ("python", "javascript", "typescript"):
        checked = engine.check_file(source, path)
        in_library = {f["name"] for f in checked.get("functions", []) if f["verdict"] != "new"}
    picks = []
    for fn in functions_of(source, path):
        start, end = fn["lines"]
        size = end - start + 1
        key = code_key(fn["code"])
        if not fn["standalone"] or not MIN_LINES <= size <= MAX_LINES or fn["name"].startswith("_"):
            continue
        if key in saved or key in known or fn["name"] in in_library:
            continue
        picks.append({"name": fn["name"], "lines": [start, end], "signature": fn.get("signature") or "",
                      "why": f"{size} lines, stands alone, not in the library yet"})
    return picks


# Input: path (str), name (str), user (str | None), description (str | None), source (str | None)
# Output: dict[str, Any]
# Processing: Save one function of a file to the person's private library (searchable by them at once) and return the question to ask: publish it?
# Changed by: Claude Code
# Date: 2026-12-16
def save(path: str, name: str, user: str | None = None, *, description: str | None = None,
         source: str | None = None) -> dict[str, Any]:
    from ml.ingest.categorize import categorize
    from ml.ingest.library import code_key
    from ml.serving import outline
    from ml.serving.adoption import current_user
    from ml.serving.engine import add_to_engine

    user = user or current_user()
    file = Path(path).expanduser()
    text = source if source is not None else file.read_text(errors="replace")
    match = next((f for f in functions_of(text, str(file)) if f["name"] == name), None)
    if match is None:
        return {"saved": False, "error": f"no function {name!r} in {file.name}"}
    key = code_key(match["code"])
    for row in records():
        if row.get("code_key") == key:
            return {"saved": False, "already": row["id"], "error": "already in your library"}
    language = outline.language_for_path(str(file)) or "unknown"
    about = (description or match.get("docstring") or "").strip().split("\n")[0][:200] or f"{name} from {file.name}"
    record = {
        "id": f"mine:{name}@{key[:8]}", "name": name, "type": "helper", "language": language,
        "category": categorize(name, language, str(file), about), "signature": match.get("signature") or "",
        "description": about, "docstring": match.get("docstring") or "", "code": match["code"],
        "tags": ["personal"], "license_spdx": PERSONAL_LICENSE, "license_text": "", "source": "personal",
        "source_path": str(file), "author": user, "owner_id": user, "visibility": "private",
        "required_imports": match.get("imports") or [], "dependencies": [], "code_key": key,
        "saved_at": time.time(),
    }
    target = library_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    add_to_engine([record])
    return {"saved": True, "id": record["id"], "visibility": "private",
            "ask": f"Saved {name} to your library (only you can see it). Would you like to publish it to the "
                   f"Plovane library so others can reuse it? It is checked first, and you choose the licence.",
            "publish_with": {"tool": "publish_to_library", "entry": record["id"], "licenses": list(PUBLISH_LICENSES)}}


# Input: entry_id (str), license (str), user (str | None)
# Output: dict[str, Any]
# Processing: Queue a saved entry for the public library under the chosen licence (shared service when set, else a local queue); it joins once verified.
# Changed by: Claude Code
# Date: 2026-12-16
def publish(entry_id: str, license: str = "MIT", user: str | None = None) -> dict[str, Any]:
    from ml.serving.adoption import _service, current_user, user_dir

    if license not in PUBLISH_LICENSES:
        return {"queued": False, "error": f"choose one of {', '.join(PUBLISH_LICENSES)}"}
    user = user or current_user()
    row = next((r for r in records() if r["id"] == entry_id), None)
    if row is None or row.get("owner_id") != user:
        return {"queued": False, "error": f"{entry_id} is not in your library"}
    submission = {**row, "license_spdx": license, "visibility": "public", "status": "pending_verification",
                  "submitted_at": time.time(), "copyright_holder": user}
    reply = _service("/v1/publish", {"submission": submission})
    where = "shared library service"
    if not reply or not reply.get("queued"):
        queue = Path(os.environ.get("PLOVANE_PUBLISH_QUEUE") or user_dir() / "publish_queue.jsonl")
        queue.parent.mkdir(parents=True, exist_ok=True)
        with queue.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(submission) + "\n")
        where = str(queue)
    return {"queued": True, "entry": entry_id, "license": license, "status": "pending_verification",
            "queued_on": where, "next": "it joins the public library once its tests pass and it is not a duplicate"}
