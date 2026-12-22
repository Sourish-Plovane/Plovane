"""The File explorer whiteboard, kept in step with the files on disk.

The main whiteboard (``whiteboard.plo``) starts empty: it is what you build,
drawn by Plovane's own AI from the code as it is written. The project's folders and files live
on their own whiteboard, **File explorer** (``whiteboards/files.plo``), which
is filled from disk and kept in step with it: a background watcher notices
files being added, removed or edited (by you, your editor, or an agent writing
code outside Plovane) and imports them. A main whiteboard that was drawn from
the code (``/diagram``) is then redrawn, at most every ``REDRAW_GAP`` seconds.

Outside AI tools (Claude Code, Cursor) never edit the whiteboard: they write
code, and Plovane redraws the whiteboard from it.
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from backend.whiteboard.engine import USER
from backend.whiteboard.store import BUILD_DIRS, SKIP_DIRS, code_dirs, is_build_output

FILE_EXPLORER = "whiteboards/files.plo"
"""The File explorer whiteboard, relative to the project."""

POLL_SECONDS = 2.0
"""How often the watcher looks for added or removed files."""

CODE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rb", ".java", ".php", ".kt",
                 ".kts", ".swift", ".m", ".mm", ".h")
"""Files whose edits the watcher notices (folders catch every file being added or removed)."""

REDRAW_GAP = 30.0
"""Seconds between redraws of a whiteboard drawn from the code, so a burst of edits costs one AI call."""


# Input: root (Path)
# Output: tuple
# Processing: A cheap fingerprint of the project: each folder's modification time (it changes when a file is added, removed or renamed) and each code file's, so edits to code count too (generated build output left out, source build/ packages kept). Nothing is read.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def folder_stamp(root: Path) -> tuple:
    stamps = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = code_dirs(folder, dirs, root)
        try:
            stamps.append((folder, os.stat(folder).st_mtime_ns))
        except OSError:
            continue
        for name in files:
            if name.endswith(CODE_SUFFIXES):
                try:
                    stamps.append((os.path.join(folder, name), os.stat(os.path.join(folder, name)).st_mtime_ns))
                except OSError:
                    continue
    return tuple(stamps)


# Input: workspace (Workspace)
# Output: bool
# Processing: Create the File explorer whiteboard file if the project has none yet, keeping it out of the person's undo history (the File explorer keeps changing that file, which would block every undo after it); True when it was made.
# Changed by: Claude Code
# Date: 2026-12-16
def ensure_board(workspace: Any) -> bool:
    if (workspace.root / FILE_EXPLORER).is_file():
        return False
    reply = workspace.execute("board.new", {"path": FILE_EXPLORER}, actor=USER)
    if not reply["ok"] and reply["error"]["code"] != "CONFLICT":
        raise RuntimeError(reply["error"]["message"])
    with workspace.store.locked():
        history = workspace.store.load_history()
        if history["undo"] and history["undo"][-1]["op"] == "board.new" and \
                history["undo"][-1]["args"].get("path") == FILE_EXPLORER:
            history["undo"].pop()
            workspace.store.save_history(history)
    return True


class Watcher:
    """Keeps the File explorer whiteboard in step with the files on disk."""

    # Input: root (Path), sync (Callable[[], None]), interval (float)
    # Output: None
    # Processing: Remember what to watch and what to run when a file is added or removed.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def __init__(self, root: Path, sync: Callable[[], None], interval: float = POLL_SECONDS) -> None:
        self.root, self.sync, self.interval = root, sync, interval
        self.stamp = folder_stamp(root)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # Input: none
    # Output: None
    # Processing: Start watching in a background thread (once).
    # Changed by: Claude Code
    # Date: 2026-12-10
    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="plovane-explorer-watch", daemon=True)
            self._thread.start()

    # Input: none
    # Output: None
    # Processing: Stop watching.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def stop(self) -> None:
        self._stop.set()

    # Input: none
    # Output: bool
    # Processing: Look once: sync when the folders changed since last time. True when it synced.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def check(self) -> bool:
        now = folder_stamp(self.root)
        if now == self.stamp:
            return False
        self.stamp = now
        try:
            self.sync()
        except Exception as exc:  # noqa: BLE001  (a failed import must not stop the watcher)
            print(f"plovane: file explorer could not update: {exc}", file=sys.stderr)
        return True

    # Input: none
    # Output: None
    # Processing: Check every interval until stopped.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.check()


BUILD_OUTPUT = BUILD_DIRS
"""Skipped folders that hold a package's built code: the board leaves them out but says how many files it left out."""
_HIDDEN_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
HIDDEN_TTL = 30.0
"""Seconds a project's count of hidden build output is reused, so each board refresh does not walk the disk."""


# Input: root (Path), now (float | None)
# Output: list[dict[str, Any]]
# Processing: List each dist/ or build/ folder skipped as generated output (store.is_build_output) holding code files, with its file count, biggest first, recounted at most every HIDDEN_TTL seconds.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def hidden_build_output(root: Path, now: float | None = None) -> list[dict[str, Any]]:
    import time

    from backend.whiteboard import codegen

    stamp = time.monotonic() if now is None else now
    key = str(root)
    cached = _HIDDEN_CACHE.get(key)
    if cached and stamp - cached[0] < HIDDEN_TTL:
        return cached[1]
    found: list[dict[str, Any]] = []
    for folder, dirs, _files in os.walk(root):
        for name in sorted(d for d in dirs if d in BUILD_OUTPUT and is_build_output(folder, d, root)):
            count = 0
            for _inner, inner_dirs, inner_files in os.walk(os.path.join(folder, name)):
                inner_dirs[:] = [d for d in inner_dirs if d not in SKIP_DIRS - BUILD_OUTPUT]
                count += sum(1 for f in inner_files if codegen.language_of(f))
            if count:
                found.append({"folder": Path(folder, name).relative_to(root).as_posix(), "files": count})
        dirs[:] = code_dirs(folder, dirs, root)
    found.sort(key=lambda r: (-r["files"], r["folder"]))
    _HIDDEN_CACHE[key] = (stamp, found)
    return found
