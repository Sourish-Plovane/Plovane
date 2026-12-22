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


# Input: tmp_path
# Output: None
# Processing: Check undo and redo keep working on the main whiteboard after the File explorer is made and synced, and that a redraw from the code never takes away what the person can redo.
# Changed by: Claude Code
# Date: 2026-12-16
def test_undo_and_redo_survive_the_file_explorer(tmp_path):
    pytest.importorskip("flask")
    from backend.whiteboard.server import create_app

    ws = project(tmp_path, {"src/app.py": "print('hi')\n"})
    app = create_app(ws)
    app.config["plovane_watch"] = False
    client = app.test_client()
    assert ws.execute("block.add", {"kind": "service", "name": "one", "layer": 1})["ok"]
    client.post("/api/v1/whiteboard/explorer")  # makes whiteboards/files.plo, then keeps changing it
    assert client.post("/api/v1/whiteboard/undo", json={}).get_json()["ok"]
    assert "one" not in ws.board.blocks
    (tmp_path / "src/app.py").write_text("print('changed')\n")
    client.post("/api/v1/whiteboard/explorer")  # an empty board would redraw here, wiping the redo
    assert client.post("/api/v1/whiteboard/redo", json={}).get_json()["ok"]
    assert "one" in ws.board.blocks


# Input: tmp_path
# Output: None
# Processing: Check build output (dist/, build/) that the board skips is counted per folder, and nothing else is.
# Changed by: Claude Code
# Date: 2026-12-22
def test_hidden_build_output_counts_skipped_dist_folders(tmp_path):
    for rel in ("pkg/dist/cjs/a.js", "pkg/dist/esm/a.js", "pkg/dist/esm/a.d.ts", "pkg/dist/README.md",
                "app/build/main.py", "src/ok.py", "node_modules/x/dist/y.js"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x\n")
    found = explorer.hidden_build_output(tmp_path, now=0.0)
    assert found == [{"folder": "pkg/dist", "files": 3}, {"folder": "app/build", "files": 1}]
    (tmp_path / "pkg/dist/esm/b.js").write_text("x\n")
    assert explorer.hidden_build_output(tmp_path, now=1.0) == found  # reused inside the TTL
    assert explorer.hidden_build_output(tmp_path, now=1.0 + explorer.HIDDEN_TTL)[0]["files"] == 4


# Input: tmp_path
# Output: None
# Processing: Check a build/ folder that is a Python package (pip's operations/build) is shown, while a TypeScript plugin's compiled build/, setuptools' build/lib and a gitignored dist/ stay hidden and are the only ones the hidden-output note counts.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_build_folder_hidden_only_when_generated(tmp_path):
    from backend.whiteboard.store import FileJournal, is_build_output

    files = {
        "pip/operations/__init__.py": "", "pip/operations/check.py": "from pip.operations.build import wheel\n",
        "pip/operations/build/__init__.py": "", "pip/operations/build/wheel.py": "def build(): pass\n",
        "pip/utils/__init__.py": "", "pip/utils/build/helpers.py": "x = 1\n",  # no __init__ but inside a package
        "plugin/package.json": "{}", "plugin/src/a.ts": "export const a = 1\n",
        "plugin/build/a.js": "x\n", "plugin/build/a.d.ts": "x\n",
        "setup.py": "", "build/lib/pkg/__init__.py": "", "build/lib/pkg/m.py": "x\n",
        "web/dist/app.js": "x\n", ".gitignore": "# out\n/web/dist\n",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    shown = FileJournal(tmp_path).files_under()
    assert "pip/operations/build/wheel.py" in shown and "pip/utils/build/helpers.py" in shown
    assert not any(p.startswith(("plugin/build/", "build/", "web/dist/")) for p in shown)
    assert not is_build_output(tmp_path / "pip/operations", "build", tmp_path)
    assert is_build_output(tmp_path / "plugin", "build", tmp_path)
    assert is_build_output(tmp_path / "web", "dist", tmp_path)  # only the .gitignore says so
    hidden = {r["folder"] for r in explorer.hidden_build_output(tmp_path, now=0.0)}
    assert hidden == {"plugin/build", "build", "web/dist"}


# Input: tmp_path
# Output: None
# Processing: Check Java, Kotlin, Swift and Objective-C files get cards with their language and import arrows (JVM imports by package path, quoted #import by header), while the library's own language list is unchanged.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_native_module_files_get_cards_and_imports(tmp_path):
    from backend.whiteboard import codegen
    from ml.ingest.extract import EXTENSION_LANGUAGE, language_for_path
    from whiteboard_helpers import ok

    base = "android/src/main/java/expo/modules/notifications"
    ws = project(tmp_path, {
        f"{base}/NotificationsModule.kt": "package expo.modules.notifications\n\n"
                                          "import expo.modules.notifications.service.NotificationsService\n"
                                          "import android.content.Context\n\nclass NotificationsModule {}\n",
        f"{base}/service/NotificationsService.java": "package expo.modules.notifications.service;\n\n"
                                                    "public class NotificationsService {}\n",
        "ios/EXNotifications/EXScheduler.m": '#import "EXScheduler.h"\n#import <Foundation/Foundation.h>\n',
        "ios/EXNotifications/EXScheduler.h": "@interface EXScheduler\n@end\n",
        "ios/EXNotifications/EXBadge.m": "#import <EXNotifications/EXScheduler.h>\n#import <UIKit/UIKit.h>\n",
        "ios/EXNotifications/Handler.swift": "import Foundation\nclass Handler {}\n",
    })
    ok(ws, "/project import")
    langs = {b.path: b.meta.get("language") for b in ws.board.blocks.values() if b.kind == "file"}
    assert langs[f"{base}/NotificationsModule.kt"] == "kotlin"
    assert langs[f"{base}/service/NotificationsService.java"] == "java"
    assert langs["ios/EXNotifications/EXScheduler.m"] == "objc"
    assert langs["ios/EXNotifications/Handler.swift"] == "swift"
    pairs = {(ws.board.blocks[a.source].path, ws.board.blocks[a.target].path) for a in ws.board.arrows.values()}
    assert (f"{base}/NotificationsModule.kt", f"{base}/service/NotificationsService.java") in pairs
    assert ("ios/EXNotifications/EXScheduler.m", "ios/EXNotifications/EXScheduler.h") in pairs
    assert ("ios/EXNotifications/EXBadge.m", "ios/EXNotifications/EXScheduler.h") in pairs
    assert codegen.comment("kotlin") == "//"
    assert not {".java", ".kt", ".swift", ".m"} & set(EXTENSION_LANGUAGE)  # library harvesting and search untouched
    assert language_for_path("src/Foo.java") is None
