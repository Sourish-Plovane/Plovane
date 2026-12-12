"""The File explorer whiteboard (kept in step with disk) and one-click AI connection."""

from __future__ import annotations

import json
import subprocess

import pytest

from backend.whiteboard import explorer
from whiteboard_helpers import project


# Input: tmp_path
# Output: None
# Processing: Check the main whiteboard stays empty while the File explorer whiteboard gets the project's files.
# Changed by: Claude Code
# Date: 2026-12-10
def test_explorer_board_holds_the_files_and_main_stays_empty(tmp_path):
    pytest.importorskip("flask")
    from backend.whiteboard.server import create_app

    ws = project(tmp_path, {"src/app.py": "print('hi')\n", "src/util.py": "x = 1\n"})
    app = create_app(ws)
    app.config["plovane_watch"] = False
    client = app.test_client()
    data = client.post("/api/v1/whiteboard/explorer").get_json()["data"]
    assert data["board"] == explorer.FILE_EXPLORER and data["created"] and data["files_found"] == 2
    assert (tmp_path / explorer.FILE_EXPLORER).is_file()
    files_board = client.get("/api/v1/whiteboard/board", headers={"X-Plovane-Board": explorer.FILE_EXPLORER})
    paths = {b.get("path") for b in files_board.get_json()["data"]["board"]["blocks"].values()}
    assert {"src/app.py", "src/util.py"} <= paths
    assert not any(b.kind == "file" for b in ws.board.blocks.values())  # the main whiteboard starts empty
    again = client.post("/api/v1/whiteboard/explorer").get_json()["data"]
    assert not again["created"] and again["blocks_added"] == 0


# Input: tmp_path
# Output: None
# Processing: Check the watcher syncs only when a file is added or removed.
# Changed by: Claude Code
# Date: 2026-12-10
def test_watcher_syncs_when_files_are_added(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "node_modules").mkdir()
    calls = []
    watcher = explorer.Watcher(tmp_path, lambda: calls.append(1))
    assert not watcher.check()
    (tmp_path / "node_modules" / "dep.js").write_text("x")
    assert not watcher.check()  # skipped folders are never watched
    (tmp_path / "src" / "new.py").write_text("x = 1\n")
    assert watcher.check() and calls == [1]
    assert not watcher.check()


# Input: tmp_path
# Output: None
# Processing: Check one-click connect runs claude mcp add for this project, and explains when it can't.
# Changed by: Claude Code
# Date: 2026-12-10
def test_connect_claude_code(tmp_path):
    ran = []

    def runner(args, **kw):
        ran.append((args, kw["cwd"]))
        return subprocess.CompletedProcess(args, 0, "", "")

    done = explorer.connect_claude_code(tmp_path, runner=runner)
    assert done["connected"]
    add = ran[-1][0]
    assert add[:5] == ["claude", "mcp", "add", "-s", "local"] and add[5] == "plovane"
    assert add[add.index("--dir") + 1] == str(tmp_path) and ran[-1][1] == str(tmp_path)
    assert add[add.index("--access") + 1] == "read-write"

    failed = explorer.connect_claude_code(
        tmp_path, runner=lambda args, **kw: subprocess.CompletedProcess(args, 1, "", "boom"))
    assert not failed["connected"] and failed["message"] == "boom" and failed["manual"].startswith("claude mcp add")


# Input: tmp_path
# Output: None
# Processing: Check the connect info names connected agents from the token table and gives copyable configs.
# Changed by: Claude Code
# Date: 2026-12-10
def test_connect_info(tmp_path):
    tokens = tmp_path / "tokens.json"
    tokens.write_text(json.dumps({"abc": "claude", "def": "cursor"}))
    info = explorer.connect_info(tmp_path, tokens)
    assert info["connected_agents"] == ["claude", "cursor"]
    server = info["desktop_config"]["mcpServers"]["plovane"]
    assert str(tmp_path) in server["args"] and info["claude_code"].startswith("claude mcp add plovane -- ")
