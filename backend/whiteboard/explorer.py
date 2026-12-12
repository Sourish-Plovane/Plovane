"""The File explorer whiteboard, and connecting an AI agent in one click.

The main whiteboard (``whiteboard.plo``) starts empty: it is what you and your
AI agent build, drawn as the agent works. The project's folders and files live
on their own whiteboard, **File explorer** (``whiteboards/files.plo``), which
is filled from disk and kept in step with it: a background watcher notices
files being added, removed or edited (by you, your editor, or an agent writing
code outside Plovane) and imports them. A main whiteboard that was drawn from
the code (``/diagram``) is then redrawn, at most every ``REDRAW_GAP`` seconds.

Connecting an agent: ``connect_info`` says which AI tools are set up and how
to connect each, and ``connect_claude_code`` runs ``claude mcp add`` for the
project so Claude Code can use Plovane's tools straight away.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from backend.whiteboard.engine import USER
from backend.whiteboard.store import SKIP_DIRS, STATE_DIR

FILE_EXPLORER = "whiteboards/files.plo"
"""The File explorer whiteboard, relative to the project."""

POLL_SECONDS = 2.0
"""How often the watcher looks for added or removed files."""

MCP_NAME = "plovane"

CODE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rb", ".java", ".php")
"""Files whose edits the watcher notices (folders catch every file being added or removed)."""

REDRAW_GAP = 30.0
"""Seconds between redraws of a whiteboard drawn from the code, so a burst of edits costs one AI call."""


# Input: root (Path)
# Output: tuple
# Processing: A cheap fingerprint of the project: each folder's modification time (it changes when a file is added, removed or renamed) and each code file's, so edits to code count too. Nothing is read.
# Changed by: Claude Code
# Date: 2026-12-11
def folder_stamp(root: Path) -> tuple:
    stamps = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.endswith(".egg-info"))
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
# Processing: Create the File explorer whiteboard file if the project has none yet; True when it was made.
# Changed by: Claude Code
# Date: 2026-12-10
def ensure_board(workspace: Any) -> bool:
    if (workspace.root / FILE_EXPLORER).is_file():
        return False
    reply = workspace.execute("board.new", {"path": FILE_EXPLORER}, actor=USER)
    if not reply["ok"] and reply["error"]["code"] != "CONFLICT":
        raise RuntimeError(reply["error"]["message"])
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


# Input: none
# Output: list[str]
# Processing: The command that starts Plovane's MCP server: the installed plovane command, or this Python running the CLI.
# Changed by: Claude Code
# Date: 2026-12-10
def plovane_command() -> list[str]:
    found = shutil.which("plovane")
    return [found] if found else [sys.executable, "-m", "cli"]


# Input: root (Path), agent (str), access (str)
# Output: list[str]
# Processing: The arguments after the command that serve Plovane's tools to one agent for one project.
# Changed by: Claude Code
# Date: 2026-12-10
def mcp_args(root: Path, agent: str = "claude", access: str = "read-write") -> list[str]:
    return ["mcp", "--dir", str(root), "--agent", agent, "--access", access]


# Input: root (Path), tokens_file (Path | None)
# Output: dict[str, Any]
# Processing: How to connect each AI tool to this project, whether Claude Code is installed, and which agents already have a token (so the page can say "connected").
# Changed by: Claude Code
# Date: 2026-12-10
def connect_info(root: Path, tokens_file: Path | None = None) -> dict[str, Any]:
    command = plovane_command()
    args = mcp_args(root)
    shell = " ".join(_quote(p) for p in [*command, *args])
    connected: list[str] = []
    path = tokens_file or (root / STATE_DIR / "agent_tokens.json")
    try:
        table = json.loads(path.read_text(encoding="utf-8"))  # {token hash: agent name}
        connected = sorted({n for n in table.values() if isinstance(n, str)})
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    config = {"mcpServers": {MCP_NAME: {"command": command[0], "args": [*command[1:], *args]}}}
    return {
        "claude_code_installed": shutil.which("claude") is not None,
        "connected_agents": connected,
        "claude_code": f"claude mcp add {MCP_NAME} -- {shell}",
        "desktop_config": config,
        "cursor_config": config,
        "first_prompt": ("Use the plovane tools. Before writing code, sketch the plan on the Plovane whiteboard "
                         "with plovane_sketch, then keep it up to date as you build."),
    }


# Input: part (str)
# Output: str
# Processing: Quote one shell word when it needs it.
# Changed by: Claude Code
# Date: 2026-12-10
def _quote(part: str) -> str:
    import shlex

    return shlex.quote(part)


# Input: root (Path), runner (Callable | None)
# Output: dict[str, Any]
# Processing: Add Plovane to Claude Code for this project (claude mcp add, local scope, run in the project folder), replacing an older Plovane entry there. Returns what happened, or the command to run by hand.
# Changed by: Claude Code
# Date: 2026-12-10
def connect_claude_code(root: Path, runner: Callable[..., Any] | None = None) -> dict[str, Any]:
    run = runner or subprocess.run
    claude = shutil.which("claude") if runner is None else "claude"
    command = [*plovane_command(), *mcp_args(root)]
    manual = f"claude mcp add {MCP_NAME} -- " + " ".join(_quote(p) for p in command)
    if not claude:
        return {"connected": False, "manual": manual,
                "message": "Claude Code isn't installed here; install it, or run this command where it is"}
    base = {"cwd": str(root), "capture_output": True, "text": True, "timeout": 60}
    try:
        run([claude, "mcp", "remove", MCP_NAME, "-s", "local"], **base)  # an older entry for this project
        done = run([claude, "mcp", "add", "-s", "local", MCP_NAME, "--", *command], **base)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"connected": False, "manual": manual, "message": f"couldn't run claude: {exc}"}
    if done.returncode != 0:
        return {"connected": False, "manual": manual,
                "message": (done.stderr or done.stdout or "claude mcp add failed").strip()[:400]}
    return {"connected": True, "manual": manual,
            "message": "Claude Code can now use Plovane in this project. Start (or restart) claude in "
                       f"{root} and ask it to build something: it will draw on this whiteboard as it works."}

