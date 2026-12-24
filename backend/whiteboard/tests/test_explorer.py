"""The File explorer whiteboard, kept in step with disk."""

from __future__ import annotations

import pytest

from backend.whiteboard import explorer
from backend.whiteboard.engine import Workspace
from whiteboard_helpers import ok, project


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


# Input: tmp_path
# Output: None
# Processing: Check a page load whose files did not change skips the project import, also after a server restart and after non-code edits, while an added file, an edited code file or a change to the File explorer whiteboard each make it import again.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_explorer_import_skipped_when_nothing_changed(tmp_path, monkeypatch):
    pytest.importorskip("flask")
    from backend.whiteboard.server import create_app

    ws = project(tmp_path, {"src/app.py": "print('hi')\n", "README.md": "x\n"})
    imports = []
    save = explorer.save_sync
    monkeypatch.setattr(explorer, "save_sync", lambda *a: (imports.append(1), save(*a)))  # runs after each import

    # Input: none
    # Output: tuple
    # Processing: A fresh server for the project (as after a restart) and its test client, counting project.import runs.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def server():
        app = create_app(ws)
        app.config["plovane_watch"] = False
        return app.test_client()

    client = server()
    first = client.post("/api/v1/whiteboard/explorer").get_json()["data"]
    assert first["files_found"] == 1 and first["blocks_added"] == 1 and len(imports) == 1
    assert (ws.store.dir / explorer.SYNC_FILE).is_file()
    again = client.post("/api/v1/whiteboard/explorer").get_json()["data"]
    assert again["files_found"] == 1 and again["blocks_added"] == 0 and len(imports) == 1  # skipped
    client = server()  # a restart remembers the last import
    assert client.post("/api/v1/whiteboard/explorer").get_json()["data"]["files_found"] == 1 and len(imports) == 1
    (tmp_path / "README.md").write_text("longer text\n")  # not code: nothing the import reads
    client.post("/api/v1/whiteboard/explorer")
    assert len(imports) == 1
    (tmp_path / "src/new.py").write_text("import app\n")
    added = client.post("/api/v1/whiteboard/explorer").get_json()["data"]
    assert added["files_found"] == 2 and added["blocks_added"] == 1 and len(imports) == 2
    (tmp_path / "src/new.py").write_text("import app  # edited\n")
    client.post("/api/v1/whiteboard/explorer")
    assert len(imports) == 3
    files = client.get("/api/v1/whiteboard/board", headers={"X-Plovane-Board": explorer.FILE_EXPLORER}).get_json()
    card = next(b for b in files["data"]["board"]["blocks"].values() if b.get("path") == "src/new.py")
    assert client.post("/api/v1/whiteboard/op", json={"op": "block.pin", "args": {"block": card["id"]}},
                       headers={"X-Plovane-Board": explorer.FILE_EXPLORER}).get_json()["ok"]
    client.post("/api/v1/whiteboard/explorer")
    assert len(imports) == 4  # the File explorer whiteboard changed: the import runs to keep it in step
    client.post("/api/v1/whiteboard/explorer")
    assert len(imports) == 4


# Input: tmp_path
# Output: None
# Processing: Check GET /board does not wait behind a long operation holding the board lock: it answers at once with the board as last sent while that board has not changed, and waits for the lock once it has.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_board_not_held_behind_a_long_operation(tmp_path):
    pytest.importorskip("flask")
    import threading
    import time

    from backend.whiteboard.server import create_app

    ws = project(tmp_path, {"src/app.py": "print('hi')\n"})
    lock = threading.RLock()
    app = create_app(ws, lock=lock)
    app.config["plovane_watch"] = False
    client = app.test_client()
    fresh = client.get("/api/v1/whiteboard/board").get_json()["data"]
    assert "stale" not in fresh
    held, release = threading.Event(), threading.Event()

    # Input: none
    # Output: None
    # Processing: Hold the board lock, like a long project import, until told to let go.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def long_operation():
        with lock:
            held.set()
            release.wait(10)

    worker = threading.Thread(target=long_operation)
    worker.start()
    held.wait(5)
    started = time.perf_counter()
    kept = client.get("/api/v1/whiteboard/board").get_json()["data"]
    assert time.perf_counter() - started < 2 and kept["stale"] and kept["board"] == fresh["board"]
    ws.emit({"kind": "change", "op": "block.add", "actor": "user", "changes": {}})  # the board changed meanwhile
    answer: dict = {}
    waiting = threading.Thread(target=lambda: answer.update(client.get("/api/v1/whiteboard/board").get_json()))
    waiting.start()
    time.sleep(0.5)
    assert not answer  # an answer that may be out of date is not sent: it waits for the lock
    release.set()
    worker.join()
    waiting.join(5)
    assert answer["ok"] and "stale" not in answer["data"]


# Input: tmp_path
# Output: None
# Processing: Check that the File explorer's own imports are not undo steps: undo on a project just opened has nothing to undo, a file appearing on disk does not take away redo, and an import the person asks for can still be undone.
# Changed by: Claude Code
# Date: 2026-12-24
def test_syncing_the_files_is_not_an_undo_step(tmp_path):
    pytest.importorskip("flask")
    from backend.whiteboard.server import create_app

    app = create_app(project(tmp_path, {"src/app.py": "print('hi')\n"}))
    app.config["plovane_watch"] = False
    client = app.test_client()
    on_files = {"X-Plovane-Board": explorer.FILE_EXPLORER}
    run = lambda path, **body: client.post(f"/api/v1/whiteboard/{path}", json=body, headers=on_files).get_json()
    paths = lambda: {b.get("path") for b in client.get("/api/v1/whiteboard/board", headers=on_files).get_json()["data"]["board"]["blocks"].values()}
    client.post("/api/v1/whiteboard/explorer")
    assert "src/app.py" in paths()
    assert run("undo")["error"]["code"] == "NOTHING_TO_UNDO" and "src/app.py" in paths()
    assert run("command", command="/folder create extra")["ok"]
    assert run("undo")["ok"] and not (tmp_path / "extra").exists()
    (tmp_path / "src/new.py").write_text("x = 1\n")
    client.post("/api/v1/whiteboard/explorer")
    assert "src/new.py" in paths()
    assert run("redo")["ok"] and (tmp_path / "extra").is_dir()
    (tmp_path / "src/asked.py").write_text("x = 1\n")
    assert run("command", command="/project import")["ok"]
    assert "src/asked.py" in paths()
    assert run("undo")["data"]["result"]["op"] == "folder.create"  # the next sync would bring the files back anyway


# Input: tmp_path
# Output: None
# Processing: Check that an import asked for on the File explorer, which always shows the files as they are, is no undo step there: undo takes back the last edit, and redo is kept.
# Changed by: Claude Code
# Date: 2026-12-24
def test_an_import_on_the_file_explorer_is_not_an_undo_step(tmp_path):
    ws = project(tmp_path, {"src/app.py": "print('hi')\n"})
    explorer.ensure_board(ws)
    files = Workspace(tmp_path, board=explorer.FILE_EXPLORER)
    ok(files, "/project import")
    ok(files, "/file create src/one.py")
    (tmp_path / "src/outside.py").write_text("X = 1\n")
    ok(files, "/project import")
    assert files.board.block_for_path("src/outside.py")
    assert ok(files, "/undo")["op"] == "file.create" and not (tmp_path / "src/one.py").exists()
    ok(files, "/project import")
    assert ok(files, "/redo")["op"] == "file.create" and (tmp_path / "src/one.py").exists()
    ok(ws, "/project import")
    assert ok(ws, "/undo")["op"] == "project.import"  # on a drawn whiteboard it is


# Input: tmp_path
# Output: None
# Processing: Check that a file or folder made again, after its card was marked missing, gets that card back instead of a second one.
# Changed by: Claude Code
# Date: 2026-12-24
def test_a_file_made_again_gets_its_card_back(tmp_path):
    ws = project(tmp_path, {"src/app.py": "print('hi')\n"})
    explorer.ensure_board(ws)
    files = Workspace(tmp_path, board=explorer.FILE_EXPLORER)
    ok(ws, "/file create src/new/fresh.py")
    ok(files, "/project import")
    ok(ws, "/undo")
    ok(files, "/project import")
    ok(files, "/folder create src/new")
    ok(files, "/file create src/new/fresh.py")
    ok(files, "/project import")
    cards = [b for b in files.board.blocks.values() if (b.path or "").startswith("src/new")]
    assert sorted((b.kind, b.path) for b in cards) == [("file", "src/new/fresh.py"), ("folder", "src/new")]
    assert all(b.status != "missing" for b in cards) and files.board.block_for_path("src/new/fresh.py").parent == files.board.block_for_path("src/new").id
    ok(files, "/undo")
    assert not (tmp_path / "src/new/fresh.py").exists()
