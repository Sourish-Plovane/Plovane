"""Where the whiteboard keeps its state, and how file changes are recorded.

In the project root, committed with the code:

    whiteboard.plo    the main whiteboard: JSON whose "commands" rebuild it, agents and access included.
    *.plo             more whiteboards, each its own drawing, opened in its own tab (#72).

Inside the project, under ``.plovane/``:

    board.json        a local cache of whiteboard.plo, with what a .plo does not carry (alerts,
                      previews, line provenance). Local, gitignored.
    boards/           the same cache and undo history for every other .plo. Local.
    snapshots/        named copies of the board (/snapshot). Committed.
    history.json      undo and redo stacks of the main whiteboard. Local, gitignored.
    log.jsonl         every operation run, by whom. Local, gitignored.
    compile/          code previews waiting for /compile apply. Local.
    monitor/          output of processes started by /monitor. Local.
    submissions.jsonl blocks queued for the library by /save. Local.
    server.json       the running server's port, pid and person token. Local, mode 600.
    agent_tokens.json hashes of the agents' API tokens. Local, mode 600.
    account_sessions.json signed-in account sessions (auth_bridge). Local, mode 600.
    lock              held while an operation runs, so two processes never interleave.

The code itself stays where it is: Git is the source of truth, and the board
only maps onto it.
"""

from __future__ import annotations

import base64
import contextlib
import copy
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.whiteboard.model import Board, default_board
from backend.whiteboard.registry import OpError

STATE_DIR = ".plovane"
SKIP_DIRS = frozenset({".git", STATE_DIR, ".claude", "node_modules", "__pycache__", ".venv", "venv", "env",
                       ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".idea", ".vscode", ".next",
                       "dist", "build", ".cache"})
"""Folders that hold tools' copies, caches or build output, never project code. ``.claude`` holds
agent worktrees, which are whole extra copies of the repository. ``dist`` and ``build`` are only
skipped when they look generated: see ``is_build_output``."""
BUILD_DIRS = frozenset({"dist", "build"})
"""Folder names that are usually build output but sometimes real source (pip's operations/build package)."""
MANIFESTS = frozenset({"package.json", "setup.py", "setup.cfg", "pyproject.toml", "tsconfig.json", "build.gradle",
                       "build.gradle.kts", "Cargo.toml", "CMakeLists.txt", "Makefile", "pom.xml", "go.mod",
                       "expo-module.config.json", "Package.swift", "meson.build"})
"""Files that sit next to a project's or package's own build output folder."""
GENERATED_SUFFIXES = (".d.ts", ".min.js", ".min.css", ".map", ".whl", ".o", ".obj", ".so", ".dylib", ".dll", ".a",
                      ".pyc", ".class", ".jar", ".aar", ".dex", ".apk", ".tsbuildinfo", ".bundle.js", ".chunk.js")
"""Files only a compiler or bundler writes."""
GENERATED_DIRS = frozenset({"lib", "intermediates", "generated", "outputs", "tmp",
                  "static", "release", "debug", "cjs", "esm", "umd", "types", "kotlin", "classes"})
GENERATED_PREFIXES = ("lib.", "bdist.", "temp.", "scripts-")
"""Sub-folder names (and, above, prefixes) a build tool makes: setuptools' build/lib and bdist.*, Gradle's intermediates."""
_GITIGNORE: dict[str, tuple[float, list[str]]] = {}


# Input: root (Path)
# Output: list[str]
# Processing: The project's root .gitignore patterns (comments and negations dropped), re-read when the file changes.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def gitignore_patterns(root: Path) -> list[str]:
    file = Path(root) / ".gitignore"
    try:
        mtime = file.stat().st_mtime
    except OSError:
        return []
    cached = _GITIGNORE.get(str(file))
    if cached and cached[0] == mtime:
        return cached[1]
    lines = [ln.strip() for ln in file.read_text(errors="replace").splitlines()]
    patterns = [ln for ln in lines if ln and not ln.startswith(("#", "!"))]
    _GITIGNORE[str(file)] = (mtime, patterns)
    return patterns


# Input: root (Path), rel (str: the folder, project-relative)
# Output: bool
# Processing: Whether the root .gitignore ignores this build folder by name ("build/") or by its exact path ("/plugin/build").
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def gitignored_dir(root: Path, rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    for pattern in gitignore_patterns(root):
        bare = pattern.rstrip("/")
        if "*" in bare or "?" in bare or "[" in bare:
            continue
        if ("/" not in bare and bare == name) or bare.lstrip("/") == rel:
            return True
    return False


# Input: parent (Path: the folder holding it), name (str), root (Path | None: the project, for its .gitignore)
# Output: bool
# Processing: Whether a dist/ or build/ folder is generated output: a direct __init__.py makes it source; generated files or folders inside, a manifest beside it, or a .gitignore entry make it output; inside a Python package it is source; otherwise output.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def is_build_output(parent: Path | str, name: str, root: Path | None = None) -> bool:
    folder = Path(parent) / name
    try:
        entries = list(os.scandir(folder))[:400]
    except OSError:
        return True
    names = {e.name for e in entries}
    if "__init__.py" in names:
        return False  # a Python package named build (pip._internal.operations.build) is imported, not built
    for entry in entries:
        lowered = entry.name.lower()
        if entry.is_dir() and (lowered in GENERATED_DIRS or lowered.startswith(GENERATED_PREFIXES)):
            return True
        if not entry.is_dir() and lowered.endswith(GENERATED_SUFFIXES):
            return True
    if any((Path(parent) / m).is_file() for m in MANIFESTS):
        return True
    if root is not None:
        try:
            rel = folder.relative_to(root).as_posix()
        except ValueError:
            rel = name
        if gitignored_dir(Path(root), rel):
            return True
    return not (Path(parent) / "__init__.py").is_file()


# Input: folder (Path | str: the folder os.walk is in), dirs (list[str]: its sub-folders), root (Path | None)
# Output: list[str]
# Processing: The sub-folders a walk of project code should enter, sorted: tool, cache and dependency folders and generated build output left out.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def code_dirs(folder: Path | str, dirs: list[str], root: Path | None = None) -> list[str]:
    return sorted(d for d in dirs if not d.endswith(".egg-info") and (
        d not in SKIP_DIRS or (d in BUILD_DIRS and not is_build_output(folder, d, root))))
HISTORY_LIMIT = 50
IGNORED = ("history.json", "log.jsonl", "compile/", "monitor/", "submissions.jsonl",
           "server.json", "agent_tokens.json", "account_sessions.json", "lock", "*.tmp", "board.json", "boards/",
           "translations.json", "security.log", "frontend.json", "frontend.log", "tasks.json", "explorer.json")
MAIN_BOARD = "whiteboard.plo"
"""The main whiteboard file. It holds the project's agents and their access; other .plo files share them."""
BOARD_EXTENSION = ".plo"
PROTECTED = (".git", STATE_DIR)
"""Paths no operation may write to through the file journal."""


# Input: none
# Output: str
# Processing: The current UTC time as ISO 8601.
# Changed by: Sourish
# Date: 2026-10-22
def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """Reads and writes ``.plovane/`` for one project."""

    # Input: root (Path), board (str)
    # Output: None
    # Processing: Locate the state folder, and one whiteboard's .plo file, cache and undo history.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def __init__(self, root: Path, board: str = MAIN_BOARD) -> None:
        self.root = root
        self.dir = root / STATE_DIR
        self.board_file = board
        self.plo_path = root / board
        if board == MAIN_BOARD:
            self.board_path = self.dir / "board.json"
            self.history_path = self.dir / "history.json"
        else:
            key = board[: -len(BOARD_EXTENSION)].replace("/", "--")
            self.board_path = self.dir / "boards" / f"{key}.json"
            self.history_path = self.dir / "boards" / f"{key}.history.json"
        self.log_path = self.dir / "log.jsonl"
        self.last_stamp: tuple[int, int] | None = None
        self.last_plo_stamp: tuple[int, int] | None = None
        self.snapshots = self.dir / "snapshots"
        self.monitor_dir = self.dir / "monitor"
        self.submissions = self.dir / "submissions.jsonl"

    # Input: none
    # Output: None
    # Processing: Create .plovane/ with its gitignore, adding any ignore entry an older one lacks.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def ensure(self) -> None:
        self.dir.mkdir(exist_ok=True)
        ignore = self.dir / ".gitignore"
        if not ignore.exists():
            ignore.write_text("# Local whiteboard state; snapshots/ is shared, and the boards live in *.plo files.\n"
                              + "\n".join(IGNORED) + "\n")
            return
        present = set(ignore.read_text(encoding="utf-8").splitlines())
        missing = [entry for entry in IGNORED if entry not in present]
        if missing:
            with ignore.open("a", encoding="utf-8") as handle:
                handle.write("\n".join(missing) + "\n")

    # Input: none
    # Output: tuple[int, int] | None
    # Processing: board.json's modification time and size, or None when it does not exist.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def board_stamp(self) -> tuple[int, int] | None:
        return stamp_of(self.board_path)

    # Input: none
    # Output: tuple[int, int] | None
    # Processing: The .plo file's modification time and size, or None when it does not exist.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def plo_stamp(self) -> tuple[int, int] | None:
        return stamp_of(self.plo_path)

    # Input: none
    # Output: str | None
    # Processing: The .plo file's text, remembering its stamp; None when there is no file.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def read_plo(self) -> str | None:
        self.last_plo_stamp = self.plo_stamp()
        try:
            return self.plo_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    # Input: text (str)
    # Output: None
    # Processing: Write the .plo file atomically, only when its text changes, and remember its stamp.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def write_plo(self, text: str) -> None:
        try:
            if self.plo_path.read_text(encoding="utf-8") == text:
                self.last_plo_stamp = self.plo_stamp()
                return
        except FileNotFoundError:
            pass
        self.plo_path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.plo_path.with_name(self.plo_path.name + ".tmp")
        temp.write_text(text, encoding="utf-8")
        temp.replace(self.plo_path)
        self.last_plo_stamp = self.plo_stamp()

    # Input: none
    # Output: Iterator[None]
    # Processing: Hold an exclusive lock on .plovane/lock so two processes never run an operation at once.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @contextlib.contextmanager
    def locked(self):
        self.ensure()
        try:
            import fcntl
        except ImportError:  # Windows: no flock; the server's own lock still serialises it
            yield
            return
        with (self.dir / "lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    # Input: none
    # Output: Board
    # Processing: The saved board, or a default one for a new project; remembers its stamp.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def load_board(self) -> Board:
        self.last_stamp = self.board_stamp()
        if self.board_path.exists():
            return Board.from_dict(json.loads(self.board_path.read_text(encoding="utf-8")))
        return default_board()

    # Input: board (Board), plo (str | None)
    # Output: None
    # Processing: Write the cache atomically and, when given, the .plo text; remember both stamps.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def save_board(self, board: Board, plo: str | None = None) -> None:
        self.ensure()
        if plo is not None:
            self.write_plo(plo)
        self.board_path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.board_path.with_suffix(".tmp")
        temp.write_text(json.dumps(board.to_dict(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
        temp.replace(self.board_path)
        self.last_stamp = self.board_stamp()

    # Input: none
    # Output: bool
    # Processing: Whether another process (or Git, or a person) changed the cache or the .plo since this one last did.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def board_changed(self) -> bool:
        return self.board_stamp() != self.last_stamp or self.plo_stamp() != self.last_plo_stamp

    # Input: none
    # Output: dict[str, list]
    # Processing: The undo and redo stacks.
    # Changed by: Sourish
    # Date: 2026-10-22
    def load_history(self) -> dict[str, list]:
        if self.history_path.exists():
            return json.loads(self.history_path.read_text(encoding="utf-8"))
        return {"undo": [], "redo": []}

    # Input: history (dict[str, list])
    # Output: None
    # Processing: Save the stacks, keeping the newest HISTORY_LIMIT entries; an entry from an earlier version, with two full boards, is saved as what changed between them.
    # Changed by: Claude Code
    # Date: 2026-12-23
    def save_history(self, history: dict[str, list]) -> None:
        self.ensure()
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        trimmed = {k: [slim_entry(entry) for entry in v[-HISTORY_LIMIT:]] for k, v in history.items()}
        self.history_path.write_text(json.dumps(trimmed), encoding="utf-8")

    # Input: entry (dict[str, Any])
    # Output: None
    # Processing: Append one operation to the log.
    # Changed by: Sourish
    # Date: 2026-10-22
    def append_log(self, entry: dict[str, Any]) -> None:
        self.ensure()
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, default=str) + "\n")

    # Input: actor (str | None), last (int | None)
    # Output: list[dict[str, Any]]
    # Processing: Logged operations, optionally by one actor, newest last.
    # Changed by: Sourish
    # Date: 2026-10-22
    def read_log(self, actor: str | None = None, last: int | None = None) -> list[dict[str, Any]]:
        if not self.log_path.exists():
            return []
        rows = [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines() if line]
        if actor is not None:
            rows = [r for r in rows if r.get("actor") == actor]
        return rows[-last:] if last else rows


# Input: path (Path)
# Output: tuple[int, int] | None
# Processing: A file's modification time and size, or None when it does not exist.
# Changed by: Claude Code
# Date: 2026-11-15
def stamp_of(path: Path) -> tuple[int, int] | None:
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return (info.st_mtime_ns, info.st_size)


# Input: data (bytes | None)
# Output: str | None
# Processing: File bytes as base64 text for JSON.
# Changed by: Sourish
# Date: 2026-10-22
def _encode(data: bytes | None) -> str | None:
    return None if data is None else base64.b64encode(data).decode()


# Input: data (str | None)
# Output: bytes | None
# Processing: Base64 text back to file bytes.
# Changed by: Sourish
# Date: 2026-10-22
def _decode(data: str | None) -> bytes | None:
    return None if data is None else base64.b64decode(data)


class FileJournal:
    """Project file access that remembers every change, so it can be undone.

    Records each file's content before its first change. ``changes()`` pairs
    that with the content now, which is everything undo and redo need.
    """

    # Input: root (Path)
    # Output: None
    # Processing: Start an empty journal over a project root.
    # Changed by: Sourish
    # Date: 2026-10-22
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self._before: dict[str, bytes | None] = {}
        self._dirs_created: list[str] = []
        self._dirs_removed: list[str] = []
        self._listing: dict[str, list[str]] = {}
        """files_under answers for this operation; any change clears them."""
        self.allow_plo = False
        """Set by the /board commands only: other operations may not write whiteboard files."""

    # Input: rel (str), write (bool)
    # Output: Path
    # Processing: Resolve a project-relative path, refusing escapes, protected folders and (for writes) whiteboard files.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def path(self, rel: str, *, write: bool = False) -> Path:
        cleaned = str(rel).strip().replace("\\", "/").strip("/")
        target = (self.root / cleaned).resolve()
        if target != self.root and self.root not in target.parents:
            raise OpError("INVALID_PATH", f"{rel!r} is outside the project")
        first = cleaned.split("/", 1)[0]
        if write and first in PROTECTED:
            raise OpError("INVALID_PATH", f"{rel!r} is inside {first}/, which commands may not change")
        if write and cleaned.endswith(BOARD_EXTENSION) and not self.allow_plo:
            # Whiteboard files hold agents' access: only the /board commands may write them.
            raise OpError("INVALID_PATH", f"{rel!r} is a whiteboard file; change it with the /board commands")
        return target

    # Input: target (Path)
    # Output: str
    # Processing: The project-relative form of an absolute path.
    # Changed by: Sourish
    # Date: 2026-10-22
    def rel(self, target: Path) -> str:
        return target.resolve().relative_to(self.root).as_posix()

    # Input: rel (str)
    # Output: None
    # Processing: Remember a file's content before its first change.
    # Changed by: Sourish
    # Date: 2026-10-22
    def _remember(self, rel: str) -> None:
        key = self.rel(self.path(rel))
        if key not in self._before:
            target = self.root / key
            self._before[key] = target.read_bytes() if target.is_file() else None

    # Input: rel (str)
    # Output: bool
    # Processing: Whether a file or folder exists.
    # Changed by: Sourish
    # Date: 2026-10-22
    def exists(self, rel: str) -> bool:
        return self.path(rel).exists()

    # Input: rel (str)
    # Output: bool
    # Processing: Whether a folder exists.
    # Changed by: Sourish
    # Date: 2026-10-22
    def is_dir(self, rel: str) -> bool:
        return self.path(rel).is_dir()

    # Input: rel (str)
    # Output: str
    # Processing: A text file's content.
    # Changed by: Sourish
    # Date: 2026-10-22
    def read(self, rel: str) -> str:
        target = self.path(rel)
        if not target.is_file():
            raise OpError("NOT_FOUND", f"no file {rel!r}")
        return target.read_text(encoding="utf-8", errors="replace")

    # Input: rel (str), text (str)
    # Output: None
    # Processing: Write a text file, creating its folders, journalled. A file whose lines all end the Windows way (or the old Mac way) keeps those ends.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def write(self, rel: str, text: str) -> None:
        target = self.path(rel, write=True)
        if target.is_dir():
            raise OpError("INVALID_PATH", f"{rel!r} is a folder")
        if target.parent != self.root:
            self.mkdir(self.rel(target.parent))
        self._remember(rel)
        self._listing.clear()
        ends, was = None, target.read_bytes() if target.is_file() else b""
        if was.count(b"\r"):
            windows = was.count(b"\r\n")
            ends = "\r\n" if windows == was.count(b"\n") == was.count(b"\r") else "\r" if b"\n" not in was else None
        target.write_text(text.replace("\r\n", "\n") if ends else text, encoding="utf-8", newline=ends)

    # Input: rel (str)
    # Output: None
    # Processing: Create a folder and its parents, journalled.
    # Changed by: Sourish
    # Date: 2026-10-22
    def mkdir(self, rel: str) -> None:
        self._listing.clear()
        target = self.path(rel, write=True)
        missing = []
        probe = target
        while probe != self.root and not probe.exists():
            missing.append(probe)
            probe = probe.parent
        for folder in reversed(missing):
            folder.mkdir()
            self._dirs_created.append(self.rel(folder))

    # Input: rel (str)
    # Output: None
    # Processing: Delete a file, or a folder and everything in it, journalled.
    # Changed by: Sourish
    # Date: 2026-10-22
    def remove(self, rel: str) -> None:
        self._listing.clear()
        target = self.path(rel, write=True)
        if target == self.root:
            raise OpError("INVALID_PATH", "refusing to delete the project root")
        if target.is_file():
            self._remember(rel)
            target.unlink()
            return
        if not target.is_dir():
            raise OpError("NOT_FOUND", f"no file or folder {rel!r}")
        for file in sorted(p for p in target.rglob("*") if p.is_file()):
            self._remember(self.rel(file))
        folders = sorted((p for p in target.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts))
        self._dirs_removed.extend(self.rel(p) for p in [*folders, target])
        shutil.rmtree(target)

    # Input: source (str), destination (str)
    # Output: None
    # Processing: Move a file or folder, journalled as copy-then-delete, with every folder it creates so undo removes them.
    # Changed by: Claude Code
    # Date: 2026-12-23
    def move(self, source: str, destination: str) -> None:
        self._listing.clear()
        src, dst = self.path(source, write=True), self.path(destination, write=True)
        if not src.exists():
            raise OpError("NOT_FOUND", f"no file or folder {source!r}")
        if dst.exists():
            raise OpError("CONFLICT", f"{destination!r} already exists")
        if src.is_file():
            self.write(destination, src.read_text(encoding="utf-8", errors="replace"))
        else:
            self.mkdir(destination)
            for file in sorted(p for p in src.rglob("*") if p.is_file()):
                inner = file.relative_to(src).as_posix()
                self._remember(f"{destination}/{inner}")
                self.mkdir(self.rel((dst / inner).parent))
                (dst / inner).write_bytes(file.read_bytes())
        self.remove(source)

    # Input: rel (str)
    # Output: list[str]
    # Processing: Every file under a folder, project-relative, skipping tool folders and generated build output.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def files_under(self, rel: str = "") -> list[str]:
        if rel in self._listing:
            return list(self._listing[rel])
        base = self.path(rel)
        found = []
        if base.is_file():
            found.append(self.rel(base))
        for folder, dirs, files in os.walk(base):
            # Prune in place so os.walk never descends into skipped folders.
            dirs[:] = code_dirs(folder, dirs, self.root)
            here = Path(folder).relative_to(self.root).as_posix()
            found.extend(f if here == "." else f"{here}/{f}" for f in sorted(files))
        found.sort()
        self._listing[rel] = found
        return list(found)

    # Input: none
    # Output: dict[str, Any]
    # Processing: Every recorded change as before/after content.
    # Changed by: Sourish
    # Date: 2026-10-22
    def changes(self) -> dict[str, Any]:
        files = {}
        for rel, before in self._before.items():
            target = self.root / rel
            after = target.read_bytes() if target.is_file() else None
            if before != after:
                files[rel] = [_encode(before), _encode(after)]
        return {
            "files": files,
            "dirs_created": [d for d in self._dirs_created if d not in self._dirs_removed],
            "dirs_removed": [d for d in self._dirs_removed if d not in self._dirs_created],
        }

    # Input: none
    # Output: None
    # Processing: Put every recorded file and folder back as it was.
    # Changed by: Sourish
    # Date: 2026-10-22
    def rollback(self) -> None:
        apply_changes(self.root, {
            "files": {k: [_encode(v), None] for k, v in self._before.items()},
            "dirs_created": list(self._dirs_created),
            "dirs_removed": list(self._dirs_removed),
        }, direction="undo")


# Input: before (Any), after (Any)
# Output: dict[str, Any] | None
# Processing: What differs between two pieces of board data, key order included, small enough to keep for undo; None when they are the same.
# Changed by: Claude Code
# Date: 2026-12-23
def board_delta(before: Any, after: Any) -> dict[str, Any] | None:
    """{"old", "new"} is a replaced value; {"old", "at"} a removed key and {"new", "at"} an added one, with its place among
    the keys; {"keys"} the changes inside an object, with {"order"} when its other keys changed places."""
    if not (isinstance(before, dict) and isinstance(after, dict)):
        same = type(before) is type(after) and before == after
        if same and isinstance(before, (list, tuple)):  # 1 == 1.0 == True, and equal objects may differ in key order
            same = json.dumps(before, default=str) == json.dumps(after, default=str)
        return None if same else {"old": before, "new": after}
    keys: dict[str, Any] = {}
    for at, (key, value) in enumerate(before.items()):
        inner = {"old": value, "at": at} if key not in after else board_delta(value, after[key])
        if inner:
            keys[key] = inner
    keys |= {key: {"new": value, "at": at} for at, (key, value) in enumerate(after.items()) if key not in before}
    delta: dict[str, Any] = {"keys": keys} if keys else {}
    if [k for k in before if k in after] != [k for k in after if k in before]:
        delta["order"] = [list(before), list(after)]
    return delta or None


# Input: data (Any), delta (dict[str, Any] | None), direction (str)
# Output: Any
# Processing: Board data with a recorded delta taken back (undo) or made again (redo); anything the delta does not name stays as it is.
# Changed by: Claude Code
# Date: 2026-12-23
def apply_delta(data: Any, delta: dict[str, Any] | None, *, direction: str) -> Any:
    if not delta:
        return data
    wanted = "old" if direction == "undo" else "new"
    if "keys" not in delta and "order" not in delta:
        return copy.deepcopy(delta[wanted])
    out = dict(data) if isinstance(data, dict) else {}
    back = []
    for key, change in delta.get("keys", {}).items():
        if "at" in change:
            out.pop(key, None)
            if wanted in change:
                back.append((change["at"], key, copy.deepcopy(change[wanted])))
        elif "old" in change or key in out:  # a change inside something that is gone by now has nothing to change
            out[key] = apply_delta(out.get(key), change, direction=direction)
    if back:  # put returning keys at the places they had
        rest, placed = list(out.items()), []
        for at, key, value in sorted(back, key=lambda b: b[0]):
            take = max(0, at - len(placed))
            placed += [*rest[:take], (key, value)]
            rest = rest[take:]
        out = dict(placed + rest)
    if "order" in delta:
        order = [k for k in delta["order"][0 if direction == "undo" else 1] if k in out]
        out = {k: out[k] for k in [*order, *(k for k in out if k not in set(order))]}
    return out


# Input: entry (dict[str, Any])
# Output: dict[str, Any]
# Processing: A history entry that keeps only what changed on the board, made from the two full boards older versions kept.
# Changed by: Claude Code
# Date: 2026-12-23
def slim_entry(entry: dict[str, Any]) -> dict[str, Any]:
    if "board_before" not in entry:
        return entry
    slim = {k: v for k, v in entry.items() if k not in ("board_before", "board_after")}
    return slim | {"board": board_delta(entry["board_before"], entry["board_after"])}


# Input: root (Path), changes (dict[str, Any]), direction (str)
# Output: None
# Processing: Apply recorded changes backwards (undo) or forwards (redo).
# Changed by: Sourish
# Date: 2026-10-22
def apply_changes(root: Path, changes: dict[str, Any], *, direction: str) -> None:
    index = 0 if direction == "undo" else 1
    make = changes["dirs_removed"] if direction == "undo" else changes["dirs_created"]
    drop = changes["dirs_created"] if direction == "undo" else changes["dirs_removed"]
    for folder in sorted(make, key=len):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for rel, states in changes["files"].items():
        target, content = root / rel, _decode(states[index])
        if content is None:
            if target.is_file():
                target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    for folder in sorted(drop, key=len, reverse=True):
        path = root / folder
        if not path.is_dir():
            continue
        # Python's bytecode caches are regenerated on demand and must not keep
        # a folder alive that the undone change created.
        for cache in [p for p in path.iterdir() if p.name == "__pycache__" and p.is_dir()]:
            shutil.rmtree(cache)
        if not any(path.iterdir()):
            path.rmdir()
