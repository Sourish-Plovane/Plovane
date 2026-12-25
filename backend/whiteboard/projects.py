"""The projects library: every project a person has opened on this computer, kept apart for each person.

The whiteboard server serves one project folder. Each time the page asks for the
library, this server records its own folder under the signed-in person (or under
"local" when nobody signs in), so the list fills itself as people open projects.
The list lives in $PLOVANE_HOME/projects.json (default ~/.plovane), readable
only by the computer's user: it names folders.

Routes (person only):

    GET  /api/v1/whiteboard/projects          my projects on this computer, newest first; this one marked current
    POST /api/v1/whiteboard/projects/forget   {"path"} take a project off my list (its files are not touched)

Shared boards the person belongs to come from /api/v1/whiteboard/collab/boards;
the page shows both lists together.
"""

from __future__ import annotations

import fcntl
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

BOOK_FILE = "projects.json"
MAX_PROJECTS = 200
"""Oldest entries past this many per person are dropped."""
LOCAL = "local"
"""The key for the person when nobody signs in (local mode)."""


# Input: none
# Output: Path
# Processing: The library file: $PLOVANE_HOME/projects.json, else ~/.plovane/projects.json.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def book_path() -> Path:
    return Path(os.environ.get("PLOVANE_HOME") or Path.home() / ".plovane") / BOOK_FILE


class ProjectBook:
    """Per-person lists of project folders, in one JSON file under an exclusive lock (several servers share it)."""

    # Input: path (Path | None), clock (Callable[[], float] | None)
    # Output: None
    # Processing: Remember the file (created on first write) and the clock tests can move.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def __init__(self, path: Path | None = None, clock: Callable[[], float] | None = None) -> None:
        self.path = Path(path) if path else book_path()
        self.clock = clock or time.time

    # Input: none
    # Output: Iterator[dict[str, Any]]
    # Processing: Lock, load, hand out the data, then save it (0600) atomically.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @contextmanager
    def _txn(self) -> Iterator[dict[str, Any]]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix(".lock"), "a") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX)
            try:
                try:
                    data = json.loads(self.path.read_text())
                    if not isinstance(data.get("people"), dict):
                        raise ValueError("no people")
                except (OSError, ValueError, AttributeError):
                    data = {"people": {}}
                yield data
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data))
                os.chmod(tmp, 0o600)
                os.replace(tmp, self.path)
            finally:
                fcntl.flock(gate, fcntl.LOCK_UN)

    # Input: person (str), root (Path), name (str)
    # Output: None
    # Processing: Put this project at the top of the person's list with the time it was opened.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def record(self, person: str, root: Path, name: str = "") -> None:
        key = str(Path(root).resolve())
        with self._txn() as data:
            mine = data["people"].setdefault(person, {})
            mine[key] = {"name": (name or Path(key).name)[:200], "opened_at": self.clock()}
            if len(mine) > MAX_PROJECTS:
                for old in sorted(mine, key=lambda k: mine[k]["opened_at"])[:len(mine) - MAX_PROJECTS]:
                    del mine[old]

    # Input: person (str), path (str)
    # Output: bool
    # Processing: Take one folder off the person's list; True if it was there.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def forget(self, person: str, path: str) -> bool:
        with self._txn() as data:
            mine = data["people"].get(person, {})
            return mine.pop(str(path), None) is not None

    # Input: person (str), path (str), updates (Any)
    # Output: dict[str, Any]
    # Processing: One project's settings for one person (autosave...), changed by the keyword arguments given.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def settings(self, person: str, path: str, **updates: Any) -> dict[str, Any]:
        with self._txn() as data:
            entry = data["people"].get(person, {}).get(str(path))
            if entry is None:
                return {}
            if updates:
                entry.setdefault("settings", {}).update(updates)
            return dict(entry.get("settings", {}))

    # Input: person (str), path (str)
    # Output: bool
    # Processing: Whether the folder is on the person's list.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def has(self, person: str, path: str) -> bool:
        with self._txn() as data:
            return str(path) in data["people"].get(person, {})

    # Input: person (str)
    # Output: list[dict[str, Any]]
    # Processing: The person's projects, newest first, each with whether its folder is still there.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def list(self, person: str) -> list[dict[str, Any]]:
        with self._txn() as data:
            mine = dict(data["people"].get(person, {}))
        rows = [{"path": path, "name": v.get("name") or Path(path).name, "opened_at": float(v.get("opened_at") or 0),
                 "exists": Path(path).is_dir(), "settings": dict(v.get("settings", {}))} for path, v in mine.items()]
        return sorted(rows, key=lambda r: -r["opened_at"])


# Input: root (Path)
# Output: dict[str, Any]
# Processing: What a project folder holds for the library: its whiteboard files and the shared boards linked in it.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def describe(root: Path) -> dict[str, Any]:
    state = Path(root) / ".plovane"
    try:
        links = json.loads((state / "collab.json").read_text()).get("links", {})
    except (OSError, ValueError, AttributeError):
        links = {}
    from backend.whiteboard.ops.boardfile import whiteboards

    try:
        boards = len(whiteboards(root))
    except OSError:
        boards = 1
    shared = sorted({str(v.get("board_id")) for v in links.values() if isinstance(v, dict) and v.get("board_id")})
    return {"whiteboards": boards, "shared_board_ids": shared}


# Input: app (Flask), workspace (Workspace), send, person_only (Callable), user_fn (Callable), book (ProjectBook | None)
# Output: ProjectBook
# Processing: Add the projects library routes; the current folder is recorded for the person on each read.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def register(app: Any, *, workspace: Any, send: Callable, person_only: Callable,
             user_fn: Callable[[], dict[str, Any] | None], book: ProjectBook | None = None) -> ProjectBook:
    from flask import request

    book = book or ProjectBook()
    app.config["plovane_projects"] = book
    base = "/api/v1/whiteboard/projects"

    # Input: none
    # Output: tuple[str, dict[str, Any] | None]
    # Processing: Whose list this is: the signed-in person's id, else "local".
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def person() -> tuple[str, dict[str, Any] | None]:
        try:
            user = user_fn()
        except Exception:  # noqa: BLE001 - a broken sign-in reads as local, never as a crash
            user = None
        return (f"user:{user['id']}" if user else LOCAL), user

    # Input: none
    # Output: tuple
    # Processing: Record this project for the person, then answer with their whole list.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.get(base)
    def projects_list():
        denied = person_only()
        if denied:
            return denied
        key, user = person()
        root = Path(workspace.root).resolve()
        try:
            book.record(key, root)
            rows = book.list(key)
        except OSError as exc:
            return send({"ok": False, "data": None, "error": {"code": "INTERNAL",
                                                              "message": f"cannot read the projects list: {exc}"}})
        for row in rows:
            row["current"] = row["path"] == str(root)
            row.update(describe(Path(row["path"])) if row["exists"] else {"whiteboards": 0, "shared_board_ids": []})
        return send({"ok": True, "error": None, "data": {
            "projects": rows, "current": str(root),
            "user": {"id": user["id"], "email": user.get("email", "")} if user else None}})

    # Input: none
    # Output: tuple
    # Processing: Take one project off the person's list; the folder itself is never touched.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.post(f"{base}/forget")
    def projects_forget():
        denied = person_only()
        if denied:
            return denied
        raw = request.get_json(silent=True)
        path = str((raw or {}).get("path") or "") if isinstance(raw, dict) else ""
        if not path:
            return send({"ok": False, "data": None, "error": {"code": "INVALID_ARGS", "message": "path is required"}})
        key, _ = person()
        return send({"ok": True, "error": None, "data": {"forgot": book.forget(key, path)}})

    # Input: raw (str)
    # Output: Path
    # Processing: A folder the person may work on: the project open now, or one on their own list that still exists.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def allowed_path(raw: str) -> Path:
        from backend.whiteboard.github import GitHubError

        here = Path(workspace.root).resolve()
        try:
            path = Path(raw).expanduser().resolve() if raw else here
        except (OSError, RuntimeError) as exc:
            raise GitHubError("INVALID_ARGS", "that is not a folder path") from exc
        if path != here and not book.has(person()[0], str(path)):
            raise GitHubError("FORBIDDEN", "that folder is not one of your projects")
        if not path.is_dir():
            raise GitHubError("NOT_FOUND", "that project folder is gone")
        return path

    # Input: path (str), updates (Any)
    # Output: dict[str, Any]
    # Processing: The person's settings for a project (recorded first if it is the one open now).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def settings(path: str, **updates: Any) -> dict[str, Any]:
        key = person()[0]
        if not book.has(key, path) and path == str(Path(workspace.root).resolve()):
            book.record(key, Path(path))
        return book.settings(key, path, **updates)

    from backend.whiteboard.github import register as register_github  # GitHub add-on: /api/v1/whiteboard/github/*

    register_github(app, workspace=workspace, send=send, person_only=person_only, allowed_path=allowed_path,
                    settings=settings)
    return book
