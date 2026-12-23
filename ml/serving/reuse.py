"""Put a library helper into a file, so an agent never has to type it out.

An agent that copies a helper by hand pays for it twice: once reading the
code, once writing every token of it back as output. ``insert_helper`` does
the writing on the server: the agent names the helper and the file, and gets
back the name to call. The attribution header always goes in with the code.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ml.schemas import Entry

COMMENT_LANGS = {"python": "#", "javascript": "//", "typescript": "//", "cpp": "//", "cuda": "//",
                 "yaml": "#", "toml": "#", "dockerfile": "#"}
PLACEHOLDER = re.compile(r"\$(?:default-branch|protected-branches|cron-daily)\b")
"""Placeholders a starter template leaves for you to fill in."""
PY_IMPORT = re.compile(r"^(import |from \S+ import )")


# Input: code (str)
# Output: tuple[list[str], str]
# Processing: Split a Python helper into its leading import lines and the rest.
# Changed by: Claude Code
# Date: 2026-12-15
def split_imports(code: str) -> tuple[list[str], str]:
    lines = code.splitlines()
    imports: list[str] = []
    i = 0
    while i < len(lines) and (PY_IMPORT.match(lines[i]) or not lines[i].strip()):
        if lines[i].strip():
            imports.append(lines[i].rstrip())
        i += 1
    return imports, "\n".join(lines[i:]).strip("\n")


# Input: text (str), imports (list[str])
# Output: str
# Processing: Add the imports a Python file lacks, after its last top-level import.
# Changed by: Claude Code
# Date: 2026-12-15
def add_python_imports(text: str, imports: list[str]) -> str:
    lines = text.splitlines()
    have = {line.strip() for line in lines}
    missing = [imp for imp in imports if imp.strip() not in have]
    if not missing:
        return text
    last = -1
    for n, line in enumerate(lines):
        if PY_IMPORT.match(line):
            last = n
    if last < 0:
        # After a module docstring or a shebang/encoding line, if there is one.
        last = 0 if lines and (lines[0].startswith("#!") or lines[0].startswith("# -*-")) else -1
        if lines and lines[0].lstrip().startswith(('"""', "'''")):
            quote = lines[0].lstrip()[:3]
            end = 0 if lines[0].count(quote) >= 2 else next(
                (n for n in range(1, len(lines)) if quote in lines[n]), 0)
            last = end
    lines[last + 1:last + 1] = missing
    return "\n".join(lines) + ("\n" if text.endswith("\n") or not text else "")


# Input: text (str), name (str), language (str)
# Output: bool
# Processing: True when the file already defines a function or class with this name.
# Changed by: Claude Code
# Date: 2026-12-15
def already_defined(text: str, name: str, language: str) -> bool:
    n = re.escape(name)
    if language == "python":
        return re.search(rf"^\s*(async\s+)?(def|class)\s+{n}\b", text, re.M) is not None
    return re.search(rf"(function\s*\*?\s*{n}\b|\b(const|let|var|class)\s+{n}\b|\b{n}\s*\([^)]*\)\s*{{)", text) is not None


# Input: entry (Entry), path (str | Path), create (bool)
# Output: dict[str, Any]
# Processing: Write the entry's code, attribution first, into the file; report what to call.
# Changed by: Claude Code
# Date: 2026-12-15
def insert_helper(entry: Entry, path: str | Path, *, create: bool = True) -> dict[str, Any]:
    file = Path(path).expanduser()
    if not file.exists() and not create:
        return {"ok": False, "error": f"{file} does not exist (pass create=True to make it)"}
    text = file.read_text(errors="replace") if file.exists() else ""
    call = {"name": entry.name, "signature": entry.signature, "file": str(file)}
    if already_defined(text, entry.name, entry.language):
        return {"ok": True, "inserted": False, "reason": f"{entry.name} is already defined in {file.name}", **call}

    header = (entry.attribution_header or "").strip()
    if not header and entry.credit:
        mark = COMMENT_LANGS.get(entry.language, "#")
        header = f"{mark} {entry.credit}"
    code = entry.code.strip("\n")
    if entry.language == "python":
        imports, body = split_imports(code)
        text = add_python_imports(text, imports)
        block = f"{header}\n{body}" if header else body
    else:
        block = f"{header}\n{code}" if header else code

    sep = "" if not text.strip() else ("\n\n" if text.endswith("\n") else "\n\n\n")
    new_text = text + sep + block + "\n"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(new_text)
    reply = {
        "ok": True,
        "inserted": True,
        "lines_added": new_text.count("\n") - text.count("\n"),
        "license": entry.license,
        **call,
    }
    notices = record_license(entry, file)
    if notices is not None:
        reply["licenses_file"] = str(notices)
    placeholders = sorted(set(PLACEHOLDER.findall(code)))
    if placeholders:
        reply["fill_in"] = placeholders  # e.g. $default-branch -> main
    return reply


LICENSES_FILE = "THIRD_PARTY_LICENSES"
"""Where the full licence text of every used helper is kept, at the project's root (the attribution header names it)."""
ROOT_MARKERS = (".git", "pyproject.toml", "package.json", "Cargo.toml", "go.mod")
"""Files or folders that mark a project's root."""


# Input: file (Path)
# Output: Path
# Processing: The project root above a file: the nearest folder holding a root marker, else the file's own folder.
# Changed by: Claude Code
# Date: 2026-12-20
def project_root(file: Path) -> Path:
    for folder in [file.parent, *file.parent.parents]:
        if any((folder / marker).exists() for marker in ROOT_MARKERS):
            return folder
    return file.parent


# Input: entry (Entry), file (Path)
# Output: Path | None
# Processing: Append the entry's licence text to the project's THIRD_PARTY_LICENSES once per source; None when the entry carries no licence text.
# Changed by: Claude Code
# Date: 2026-12-20
def record_license(entry: Entry, file: Path) -> Path | None:
    text = (getattr(entry, "license_text", "") or "").strip()
    if not text:
        return None
    notices = project_root(file) / LICENSES_FILE
    source = getattr(entry, "source_url", None) or entry.credit or getattr(entry, "id", entry.name)
    title = f"== {source} ({entry.license}) =="
    existing = notices.read_text(errors="replace") if notices.exists() else ""
    if title not in existing:
        sep = "" if not existing else ("\n" if existing.endswith("\n") else "\n\n")
        notices.write_text(existing + sep + f"{title}\n\n{text}\n")
    return notices
