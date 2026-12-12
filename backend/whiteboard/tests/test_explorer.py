"""The File explorer whiteboard, kept in step with disk."""

from __future__ import annotations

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
