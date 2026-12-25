"""The whiteboard engine: parsing, transactions, undo, confirmation, batch,
agent permissions and persistence."""

from __future__ import annotations

import json
import shutil

import pytest

from backend.whiteboard.commands import COMMANDS, parse
from backend.whiteboard.engine import Context, Workspace
from backend.whiteboard.registry import OPERATIONS, OpError
from backend.whiteboard.store import FileJournal
from whiteboard_helpers import fails, ok, project


# Input: none
# Output: None
# Processing: Check that every sheet command is parsed and registered.
# Changed by: Claude Code
# Date: 2026-12-12
def test_every_sheet_command_is_parsed_and_registered():
    import backend.whiteboard.ops  # noqa: F401

    assert len(COMMANDS) == 223
    assert {c.op for c in COMMANDS} == set(OPERATIONS)
    assert len(OPERATIONS) == 219
    # No operation is offered to outside AI tools over MCP: only Plovane changes the whiteboard.
    assert not any(hasattr(spec, "tool") or hasattr(spec, "group") for spec in OPERATIONS.values())


# Input: none
# Output: None
# Processing: Check that parse positionals flags and quotes.
# Changed by: Sourish
# Date: 2026-10-22
def test_parse_positionals_flags_and_quotes():
    assert parse('/block add service "auth" --layer 1') == ("block.add", {"kind": "service", "name": "auth", "layer": "1"})
    assert parse("/zoom layer 2") == ("view.zoom", {"layer": "2"})
    assert parse("/zoom 15") == ("view.zoom", {"level": "15"})
    assert parse("/align a,b,c --top") == ("align", {"blocks": "a,b,c", "edge": "top"})
    assert parse("/git sync --push") == ("git.sync", {"direction": "push"})
    assert parse('/block group auth,users --as "identity"') == ("block.group", {"blocks": "auth,users", "name": "identity"})
    assert parse("/health --run-tests") == ("health.check", {"run_tests": True})


# Input: none
# Output: None
# Processing: Check that parse arrows and endpoints.
# Changed by: Sourish
# Date: 2026-10-22
def test_parse_arrows_and_endpoints():
    assert parse("/connect checkout -> payments --type api --endpoint 'POST /charge'") == (
        "connect", {"source": "checkout", "target": "payments", "type": "api", "endpoint": "POST /charge"})
    assert parse("/arrow style checkout->payments --width 2")[1] == {"source": "checkout", "target": "payments",
                                                                      "width": "2"}
    assert parse("/endpoint link checkout -> payments:POST /charge")[1] == {"source": "checkout",
                                                                            "endpoint": "payments:POST /charge"}
    assert parse("/endpoint info payments:POST /charge")[1] == {"endpoint": "payments:POST /charge"}


# Input: none
# Output: None
# Processing: Check that parse extras rest and batch.
# Changed by: Sourish
# Date: 2026-10-22
def test_parse_extras_rest_and_batch():
    op, args = parse("/block replace step-3 --with retry_request --times 3")
    assert (op, args) == ("block.replace", {"block": "step-3", "entry": "retry_request", "params": {"times": "3"}})
    assert parse('/rank retry failed HTTP requests --k 10')[1] == {"query": "retry failed HTTP requests", "k": "10"}
    assert parse("/template create svc --from layer 1")[1] == {"name": "svc", "from_layer": "1"}
    assert parse("/batch\n/layer list\n/zoom out") == ("batch", {"commands": ["/layer list", "/zoom out"]})


# Input: none
# Output: None
# Processing: Check that parse rejects unknown and malformed.
# Changed by: Sourish
# Date: 2026-10-22
def test_parse_rejects_unknown_and_malformed():
    with pytest.raises(OpError) as unknown:
        parse("/blok add x y")
    assert unknown.value.code == "UNKNOWN_COMMAND"
    with pytest.raises(OpError):
        parse("/connect checkout payments")
    with pytest.raises(OpError):
        parse('/block add service "unterminated')


# Input: tmp_path
# Output: None
# Processing: Check that a failed operation leaves nothing behind.
# Changed by: Sourish
# Date: 2026-10-22
def test_a_failed_operation_leaves_nothing_behind(tmp_path):
    ws = project(tmp_path)
    ok(ws, "/folder create src")
    before = json.dumps(ws.board.to_dict(), sort_keys=True)
    # The second file write succeeds inside the batch, then the import fails.
    reply = ws.command("/batch\n/file create src/a.py\n/connect src/a.py -> nothing --type import")
    assert not reply["ok"] and "item 2" in reply["error"]["message"]
    assert not (tmp_path / "src/a.py").exists()
    assert json.dumps(ws.board.to_dict(), sort_keys=True) == before


# Input: tmp_path
# Output: None
# Processing: Check that undo and redo restore files and board.
# Changed by: Sourish
# Date: 2026-10-22
def test_undo_and_redo_restore_files_and_board(tmp_path):
    ws = project(tmp_path)
    ok(ws, "/file create app.py")
    assert (tmp_path / "app.py").exists()
    ok(ws, "/undo")
    assert not (tmp_path / "app.py").exists() and ws.board.block_for_path("app.py") is None
    ok(ws, "/redo")
    assert (tmp_path / "app.py").exists() and ws.board.block_for_path("app.py") is not None
    assert fails(ws, "/redo") == "NOTHING_TO_REDO"


# Input: tmp_path
# Output: None
# Processing: Check that undoing a folder rename leaves none of the folders it created behind, nested ones included, and that redo renames it again.
# Changed by: Claude Code
# Date: 2026-12-23
def test_undoing_a_folder_rename_removes_the_new_folders(tmp_path):
    ws = project(tmp_path, {"src/api/v1/routes.py": "X = 1\n", "src/core/util.py": "Y = 2\n"})
    ok(ws, "/project import")
    block = ws.board.block_for_path("src")
    ok(ws, f"/block rename {block.id} lib")
    assert (tmp_path / "lib/api/v1/routes.py").is_file() and not (tmp_path / "src").exists()
    ok(ws, "/undo")
    assert (tmp_path / "src/api/v1/routes.py").read_text() == "X = 1\n" and (tmp_path / "src/core/util.py").is_file()
    assert not (tmp_path / "lib").exists()
    ok(ws, "/redo")
    assert (tmp_path / "lib/core/util.py").is_file() and not (tmp_path / "src").exists()


# Input: tmp_path
# Output: None
# Processing: Check that undo refuses to discard later edits.
# Changed by: Sourish
# Date: 2026-10-22
def test_undo_refuses_to_discard_later_edits(tmp_path):
    ws = project(tmp_path)
    ok(ws, "/file create app.py")
    (tmp_path / "app.py").write_text("edited by hand\n")
    assert fails(ws, "/undo") == "CONFLICT"
    assert (tmp_path / "app.py").read_text() == "edited by hand\n"


# Input: tmp_path
# Output: None
# Processing: Check that destructive commands ask first and preview.
# Changed by: Sourish
# Date: 2026-10-22
def test_destructive_commands_ask_first_and_preview(tmp_path):
    ws = project(tmp_path, {"old/x.py": "X = 1\n"})
    ok(ws, "/project import")
    reply = ws.command("/folder delete old")
    assert reply["ok"] and reply["data"]["status"] == "needs_confirmation"
    assert reply["data"]["preview"]["result"]["files"] == ["old/x.py"]
    assert (tmp_path / "old/x.py").exists()
    ok(ws, "/folder delete old", confirm=True)
    assert not (tmp_path / "old").exists()


# Input: tmp_path
# Output: None
# Processing: Check that dry run changes nothing.
# Changed by: Sourish
# Date: 2026-10-22
def test_dry_run_changes_nothing(tmp_path):
    ws = project(tmp_path)
    reply = ws.command("/file create a.py", dry_run=True)
    assert reply["ok"] and reply["data"]["dry_run"] and reply["data"]["changes"]["files"] == ["a.py"]
    assert not (tmp_path / "a.py").exists() and ws.board.block_for_path("a.py") is None


# Input: tmp_path
# Output: None
# Processing: Check that the board persists across workspaces.
# Changed by: Sourish
# Date: 2026-10-22
def test_the_board_persists_across_workspaces(tmp_path):
    ws = project(tmp_path)
    ok(ws, '/block add service "billing"')
    reopened = Workspace(tmp_path)
    assert reopened.board.block("billing").kind == "service"
    assert (tmp_path / ".plovane/.gitignore").read_text().count("history.json") == 1


# Input: tmp_path
# Output: None
# Processing: Check that paths cannot escape or touch git.
# Changed by: Sourish
# Date: 2026-10-22
def test_paths_cannot_escape_or_touch_git(tmp_path):
    ws = project(tmp_path)
    assert fails(ws, "/file create ../outside.py") == "INVALID_PATH"
    assert fails(ws, "/file create .git/hooks/x.py") == "INVALID_PATH"


# Input: tmp_path
# Output: None
# Processing: Check that agents are held to their grants.
# Changed by: Sourish
# Date: 2026-10-22
def test_agents_are_held_to_their_grants(tmp_path):
    ws = project(tmp_path, {"src/a.py": "A = 1\n", "tests/test_a.py": "def test_a():\n    pass\n"})
    ok(ws, "/project import")
    ok(ws, "/agent add writer")
    ok(ws, "/agent grant writer tests --mode read-write", confirm=True)
    ok(ws, '/rank "a test file" --k 1', actor="writer")  # agents look for reusable code before writing
    assert ok(ws, "/file create tests/test_b.py", actor="writer")["path"] == "tests/test_b.py"
    assert fails(ws, "/file create src/b.py", actor="writer") == "FORBIDDEN"
    assert fails(ws, "/agent grant writer src --mode read-write", confirm=True, actor="writer") == "FORBIDDEN"
    assert fails(ws, "/layer list", actor="stranger") == "FORBIDDEN"
    ok(ws, "/agent revoke writer tests", confirm=True)
    assert fails(ws, "/file create tests/test_c.py", actor="writer") == "FORBIDDEN"


# Input: tmp_path
# Output: None
# Processing: Check that a narrower none grant carves out a folder.
# Changed by: Sourish
# Date: 2026-10-22
def test_a_narrower_none_grant_carves_out_a_folder(tmp_path):
    ws = project(tmp_path, {"src/a.py": "A = 1\n", "src/secret/k.py": "K = 1\n"})
    ok(ws, "/project import")
    ok(ws, "/agent add bot")
    ok(ws, "/agent grant bot . --mode read-write", confirm=True)
    ok(ws, "/agent revoke bot src/secret", confirm=True)
    shown = ok(ws, "/agent show bot")
    assert "src-secret" not in shown["can_change"] and "a-py" in shown["can_change"]


# Input: tmp_path
# Output: None
# Processing: Check that region grants cover blocks inside the rectangle.
# Changed by: Sourish
# Date: 2026-10-22
def test_region_grants_cover_blocks_inside_the_rectangle(tmp_path):
    ws = project(tmp_path)
    ok(ws, '/block add service "inside" --at 100,100')
    ok(ws, '/block add service "outside" --at 900,900')
    ok(ws, "/agent add designer")
    ok(ws, "/agent region designer --area 0,0,500,500 --mode read-write --layer 1", confirm=True)
    reach = ws.access_map()
    assert reach["inside"]["designer"] == "read-write" and "designer" not in reach.get("outside", {})
    assert fails(ws, "/place inside --at 120,140", actor="designer") == "FORBIDDEN"  # drawing is not an agent's job


# Input: tmp_path
# Output: None
# Processing: Check that unknown arguments are reported, in plain words, with the parameters.
# Changed by: Claude Code
# Date: 2026-12-16
def test_unknown_arguments_are_reported_with_the_parameters(tmp_path):
    ws = project(tmp_path)
    reply = ws.execute("layer.rename", {"number": 1, "label": "x"})
    message = reply["error"]["message"]
    assert reply["error"]["code"] == "INVALID_ARGS" and "no --label option" in message and "It takes --number" in message


# Input: tmp_path
# Output: None
# Processing: Check /outline lists a project file's functions and /symbol returns one, refusing paths outside the project.
# Changed by: Claude Code
# Date: 2026-12-15
def test_outline_and_symbol_commands(tmp_path):
    import json

    from backend.whiteboard.engine import Workspace

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "pay.py").write_text(
        "class Charger:\n    def refund(self, amount):\n        return -amount\n\n\ndef total(xs):\n    return sum(xs)\n")
    ws = Workspace(tmp_path)
    reply = ws.execute("code.outline", {"path": "src"})["data"]["result"]
    assert reply["root"] == "src" and "2-3 def refund(self, amount)" in reply["outline"]
    assert str(tmp_path) not in json.dumps(reply)
    part = ws.execute("code.symbol", {"path": "src/pay.py", "name": "Charger.refund"})["data"]["result"]
    assert part["start"] == 2 and part["file"] == "src/pay.py" and "return -amount" in part["code"]
    outside = ws.execute("code.symbol", {"path": "../etc/passwd", "name": "x"})
    assert not outside["ok"] and outside["error"]["code"] == "INVALID_ARGS"
    typo = ws.execute("code.symbol", {"path": "src/pay.py", "name": "totl"})
    assert not typo["ok"] and "did you mean total" in typo["error"]["message"]


# Input: ws (Workspace)
# Output: tuple[str, str | None]
# Processing: The board and its .plo file exactly as they are, key order included.
# Changed by: Claude Code
# Date: 2026-12-23
def exact(ws):
    return json.dumps(ws.board.to_dict()), ws.store.read_plo()


STEPS = ("/folder create src", "/file create src/a.py", "/file create src/b.py", '/block add service "auth" --at 400,100',
         "/connect src/a.py -> src/b.py --type import", "/connect auth -> src --label uses", '/block rename auth "Auth service"',
         "/endpoint add auth POST /login", "/block move auth --at 40,900", "/agent add ada", "/block add note remember",
         "/overlay from test_health", "/overlay off test_health", "/block rename src lib", "/disconnect auth -> src",
         "/block delete lib/a.py", "/layout left-to-right --layer 1", "/block add database store", "/block delete auth")


# Input: tmp_path (Path)
# Output: None
# Processing: Check that undoing a run of different commands one by one, and redoing them, gives back every earlier board, .plo file and key order exactly.
# Changed by: Claude Code
# Date: 2026-12-23
def test_undo_and_redo_give_back_every_board_exactly(tmp_path):
    ws = project(tmp_path)
    ok(ws, "/file create readme.md")
    states = [exact(ws)]
    for command in STEPS:
        ok(ws, command, confirm=True)
        states.append(exact(ws))
    assert len(ws.store.load_history()["undo"]) == len(STEPS) + 1
    for _ in range(2):
        for state in reversed(states[:-1]):
            ok(ws, "/undo")
            assert exact(ws) == state
        for state in states[1:]:
            ok(ws, "/redo")
            assert exact(ws) == state
    again = Workspace(tmp_path)  # another process reads the same history
    ok(again, "/undo")
    board, plo = exact(again)
    assert json.loads(board) == json.loads(states[-2][0]) and plo == states[-2][1]  # a reload sorts the keys


# Input: tmp_path (Path)
# Output: None
# Processing: Check that one undo step stores only what changed: a small edit on a big board takes a few KB, not two copies of the board.
# Changed by: Claude Code
# Date: 2026-12-23
def test_an_undo_step_stores_only_what_changed(tmp_path):
    ws = project(tmp_path, {f"src/part{n}/file{m}.py": f"X{m} = {n}\n" for n in range(20) for m in range(15)})
    ok(ws, "/project import")
    ok(ws, '/block add service "auth"')
    size = ws.store.history_path.stat().st_size
    for n in range(10):
        ok(ws, f"/block move auth --at {100 + 20 * n},100")
    board = len(json.dumps(ws.board.to_dict()))
    grew = (ws.store.history_path.stat().st_size - size) / 10
    assert board > 100_000 and grew < 4_000, (board, grew)


# Input: tmp_path (Path)
# Output: None
# Processing: Check that undo steps saved by earlier versions, with two full boards each, still undo and redo, and are stored small from the next save on.
# Changed by: Claude Code
# Date: 2026-12-23
def test_undo_steps_from_earlier_versions_still_work(tmp_path):
    ws = project(tmp_path)
    ok(ws, "/folder create src")
    states, boards = [exact(ws)], [ws.board.to_dict()]
    for command in ("/file create src/a.py", '/block add service "auth"', "/connect auth -> src"):
        ok(ws, command)
        states.append(exact(ws))
        boards.append(ws.board.to_dict())
    history = ws.store.load_history()
    for entry, before, after in zip(history["undo"][-3:], boards, boards[1:]):
        for key in [k for k in entry if k.startswith("board")]:
            del entry[key]
        entry |= {"board_before": before, "board_after": after}
    ws.store.history_path.write_text(json.dumps(history))
    ok(ws, '/block add service "billing"')
    assert '"board_before"' not in ws.store.history_path.read_text()
    ok(ws, "/undo")
    for state in reversed(states[:-1]):
        ok(ws, "/undo")
        assert exact(ws) == state
    for state in states[1:]:
        ok(ws, "/redo")
        assert exact(ws) == state


# Input: tmp_path (Path)
# Output: None
# Processing: Check that undo keeps what was not part of the undone step: a change to the board made outside the history stays.
# Changed by: Claude Code
# Date: 2026-12-23
def test_undo_keeps_changes_that_are_not_in_the_history(tmp_path):
    ws = project(tmp_path)
    ok(ws, '/block add service "auth"')
    ok(ws, '/block add service "billing"')
    ws.board.view["zoom_note"] = "kept"
    ws.save()
    ok(ws, "/undo")
    assert "billing" not in ws.board.blocks and "auth" in ws.board.blocks
    assert ws.board.view.get("zoom_note") == "kept"


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a change run without recording (the app's own imports) leaves undo and redo as they were, and that both still work around it.
# Changed by: Claude Code
# Date: 2026-12-24
def test_a_change_the_app_makes_by_itself_stays_out_of_undo_and_redo(tmp_path):
    ws = project(tmp_path, {"src/a.py": "A = 1\n"})
    ok(ws, '/block add service "auth"')
    ok(ws, '/block add service "pay"')
    ok(ws, "/undo")
    (tmp_path / "src/b.py").write_text("B = 1\n")
    history = ws.store.load_history()
    reply = ws.execute("project.import", {}, record=False)
    assert reply["ok"] and any(b.path == "src/b.py" for b in ws.board.blocks.values())
    assert ws.store.load_history() == history
    ok(ws, "/redo")
    assert "pay" in ws.board.blocks and any(b.path == "src/b.py" for b in ws.board.blocks.values())
    ok(ws, "/undo")
    ok(ws, "/undo")
    assert not {"pay", "auth"} & set(ws.board.blocks) and any(b.path == "src/b.py" for b in ws.board.blocks.values())
    assert not ws.command("/undo")["ok"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that making a whiteboard and then drawing on it does not block undo on the board it was made from: the whiteboard stays, the change before it is undone, and an untouched whiteboard is still taken away.
# Changed by: Claude Code
# Date: 2026-12-24
def test_a_new_whiteboard_drawn_on_does_not_block_undo(tmp_path):
    ws = project(tmp_path)
    ok(ws, '/block add service "auth"')
    ok(ws, "/board new designs/plan.plo")
    plan = Workspace(tmp_path, board="designs/plan.plo")
    ok(plan, '/block add service "idea"')
    drawn = (tmp_path / "designs/plan.plo").read_bytes()
    done = ok(ws, "/undo")
    assert done["op"] == "block.add" and done["kept"] == ["designs/plan.plo"] and "auth" not in ws.board.blocks
    assert (tmp_path / "designs/plan.plo").read_bytes() == drawn
    ok(ws, "/redo")
    assert "auth" in ws.board.blocks and (tmp_path / "designs/plan.plo").read_bytes() == drawn
    ok(ws, "/board new designs/other.plo")
    assert ok(ws, "/undo")["op"] == "board.new" and not (tmp_path / "designs/other.plo").exists()


# Input: tmp_path (Path)
# Output: None
# Processing: Check that undo still refuses when a code file changed since and there is no other step to undo.
# Changed by: Claude Code
# Date: 2026-12-24
def test_undo_still_refuses_to_discard_code_edits(tmp_path):
    ws = project(tmp_path)
    ok(ws, "/file create a.py")
    (tmp_path / "a.py").write_text("mine = 1\n")
    reply = ws.command("/undo")
    assert not reply["ok"] and reply["error"]["code"] == "CONFLICT" and (tmp_path / "a.py").read_text() == "mine = 1\n"


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a file edited outside after the step that made it does not block the steps before it: the file stays, the older step is undone and can be redone, and the step that was left can be undone once its file is as it was.
# Changed by: Claude Code
# Date: 2026-12-25
def test_a_file_edited_outside_does_not_block_older_undo_steps(tmp_path):
    ws = project(tmp_path)
    ok(ws, '/block add service "early"')
    ok(ws, "/file create src/made.py")
    first = (tmp_path / "src/made.py").read_bytes()
    (tmp_path / "src/made.py").write_text("mine = 1\n")
    done = ok(ws, "/undo")
    assert done["op"] == "block.add" and done["kept"] == ["src/made.py"] and "early" not in ws.board.blocks
    assert (tmp_path / "src/made.py").read_text() == "mine = 1\n"
    assert any(b.path == "src/made.py" for b in ws.board.blocks.values())
    ok(ws, "/redo")
    assert "early" in ws.board.blocks and (tmp_path / "src/made.py").read_text() == "mine = 1\n"
    ok(ws, "/undo")
    reply = ws.command("/undo")
    assert not reply["ok"] and reply["error"]["code"] == "CONFLICT" and "src/made.py" in reply["error"]["message"]
    (tmp_path / "src/made.py").write_bytes(first)
    assert ok(ws, "/undo")["op"] == "file.create" and not (tmp_path / "src/made.py").exists()


# Input: tmp_path (Path)
# Output: None
# Processing: Check that undo never reaches under a step it left alone for one that step builds on: the folder a file is in, the block an arrow starts at, an earlier edit of the same block.
# Changed by: Claude Code
# Date: 2026-12-25
def test_undo_leaves_the_steps_a_kept_file_builds_on(tmp_path):
    ws = project(tmp_path)
    ok(ws, '/block add service "early"')
    ok(ws, "/folder create src")
    ok(ws, "/file create src/a.py")
    ok(ws, "/block move a.py --at 400,400")
    ok(ws, "/block rename a.py b.py")
    (tmp_path / "src/b.py").write_text("mine = 1\n")
    before = {b.path for b in ws.board.blocks.values() if b.path}
    done = ok(ws, "/undo")
    assert done["op"] == "block.add" and "early" not in ws.board.blocks and done["kept"] == ["src/b.py"]
    assert {b.path for b in ws.board.blocks.values() if b.path} == before == {"src", "src/b.py"}
    assert (tmp_path / "src/b.py").read_text() == "mine = 1\n" and not (tmp_path / "src/a.py").exists()
    assert ws.command("/undo")["error"]["code"] == "CONFLICT"


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a block deleted from a folder does not come back at the folder's old path while a later rename of that folder has to stay.
# Changed by: Claude Code
# Date: 2026-12-25
def test_undo_brings_nothing_back_into_a_folder_renamed_since(tmp_path):
    ws = project(tmp_path, {"src/a.py": "A = 1\n", "src/b.py": "B = 1\n"})
    ok(ws, "/project import")
    ok(ws, '/block add service "early"')
    ok(ws, "/block delete a.py", confirm=True)
    ok(ws, "/block rename src lib")
    (tmp_path / "lib/b.py").write_text("mine = 1\n")
    assert ok(ws, "/undo")["op"] == "block.add" and "early" not in ws.board.blocks
    assert not any((b.path or "").startswith("src") for b in ws.board.blocks.values())
    assert (tmp_path / "lib/b.py").read_text() == "mine = 1\n"


# Input: tmp_path (Path)
# Output: None
# Processing: Check that an agent's undo still stops at a step of somebody else, also under a step of its own that it has to leave.
# Changed by: Claude Code
# Date: 2026-12-25
def test_an_agent_never_undoes_a_step_of_somebody_else_under_its_own(tmp_path):
    ws = project(tmp_path, {"a.py": "A = 1\n"})
    ok(ws, "/project import")
    ok(ws, "/agent add helper")
    ok(ws, "/agent grant helper --path . --mode read-write", confirm=True)
    ok(ws, '/block add service "mine"')
    ok(ws, '/file save a.py --content "A = 2"', actor="helper")
    (tmp_path / "a.py").write_text("mine = 1\n")
    reply = ws.command("/undo", actor="helper")
    assert not reply["ok"] and "mine" in ws.board.blocks and (tmp_path / "a.py").read_text() == "mine = 1\n"


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a Blocked folder with a one-letter name is blocked in every order the access was given in, and that the whole project stays the widest grant.
# Changed by: Claude Code
# Date: 2026-12-25
@pytest.mark.parametrize("whole", [".", "/"])
@pytest.mark.parametrize("first", ["whole", "folder"])
def test_a_blocked_folder_with_a_one_letter_name_is_blocked(tmp_path, first, whole):
    ws = project(tmp_path, {"a/x.py": "X = 1\n", "b/y.py": "Y = 1\n"})
    ok(ws, "/agent add helper")
    grants = [f"/agent grant helper --path {whole} --mode read-write", "/agent grant helper --path a --mode none"]
    for command in grants if first == "whole" else reversed(grants):
        ok(ws, command, confirm=True)
    ctx = Context(ws, FileJournal(ws.root), "helper", False, False)
    assert ctx.access("a") == ctx.access("a/x.py") == 0
    assert ctx.access("b/y.py") == ctx.access("ab/z.py") == ctx.access(None) == 2


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a whiteboard file from an earlier version, holding an arrow from a block to itself, still opens: without that arrow, with everything else, and with later changes saved.
# Changed by: Claude Code
# Date: 2026-12-24
def test_a_whiteboard_file_with_an_old_self_arrow_still_opens(tmp_path):
    ws = project(tmp_path, {"src/a.py": "A = 1\n"})
    ok(ws, "/project import")
    ok(ws, '/block add service "auth"')
    ok(ws, '/block add service "pay"')
    ok(ws, "/arrow put auth -> pay --id real --type calls")
    path = tmp_path / "whiteboard.plo"
    line = next(row for row in path.read_text().splitlines() if row.strip().startswith("arrow real "))
    path.write_text(path.read_text().replace(line, line + "\n" + line.replace("arrow real auth -> pay", "arrow loop auth -> auth")))
    assert "auth -> auth" in path.read_text()
    again = Workspace(tmp_path)  # the state folder still there: the file changed outside
    assert again.plo_error is None and set(again.board.arrows) == {"real"} and {"auth", "pay"} <= set(again.board.blocks)
    ok(again, '/block add service "third"')
    text = path.read_text()
    assert "third" in text and "auth -> auth" not in text


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a whiteboard deleted outside Plovane is not reported as one that was drawn on.
# Changed by: Claude Code
# Date: 2026-12-24
def test_undo_does_not_say_a_deleted_whiteboard_stays(tmp_path):
    ws = project(tmp_path, {"a.py": "A = 1\n"})
    ok(ws, "/block add service one")
    ok(ws, "/board new designs/one")
    ok(ws, "/board new designs/two")
    (tmp_path / "designs/one.plo").unlink()
    ok(Workspace(tmp_path, board="designs/two.plo"), "/block add service drawn")
    undone = ok(ws, "/undo")
    assert undone["op"] == "block.add" and undone["kept"] == ["designs/two.plo"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that every edit of the board's own settings (layers, styles, templates, bases, setups) is an undo step of its own, which leaves the edit before it alone.
# Changed by: Claude Code
# Date: 2026-12-24
def test_layers_styles_and_templates_are_undone_too(tmp_path):
    ws = project(tmp_path, {"a.py": "x = 1\n"})
    ok(ws, '/block add service "qb"')
    ok(ws, '/template create "mine" --blocks qb')
    ok(ws, '/block rename qb "renamed"')
    for command, confirm in (('/layer put 9 --name "Zed" --zoom 42-62 --show note', False), ('/layer rename 2 "Dirs"', False),
                             ("/layer edit 5 --zoom 95-100", False), ("/layer remove 5", True),
                             ("/preset define qa --fill #112233", False), ('/template create "other" --blocks qb', False),
                             ("/template edit mine --add-slot cache", False),
                             ("""/base put apis --data '{"label": "The API", "top": "flow", "bottom": "parts"}'""", False),
                             ("""/setup put ops --data '{"label": "Ops", "base": "overview", "overlays": []}'""", False)):
        before = ws.board.to_dict()
        ok(ws, command, confirm=confirm)
        after = ws.board.to_dict()
        assert after != before, command
        ok(ws, "/undo")
        assert ws.board.to_dict() == before, command
        ok(ws, "/redo")
        assert ws.board.to_dict() == after, command
        ok(ws, "/undo")
    assert ok(ws, "/undo")["op"] == "block.rename" and ws.board.blocks["qb"].name == "qb"


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a file from an earlier version whose arrow from a block to itself is animated still opens, without that arrow and its animation, and takes new blocks.
# Changed by: Claude Code
# Date: 2026-12-24
def test_an_animated_arrow_to_itself_does_not_stop_a_file_from_opening(tmp_path):
    ws = project(tmp_path, {"a.py": "x = 1\n"})
    for name in ("one", "two"):
        ok(ws, f'/block add service "{name}"')
    ok(ws, "/connect one -> two")
    ok(ws, '/plo run "animate one -> two flow"')
    path = tmp_path / "whiteboard.plo"
    text = path.read_text()
    line = next(row for row in text.splitlines() if row.strip().startswith("arrow ") and "one -> two" in row)
    moved = next(row for row in text.splitlines() if row.strip().startswith("animate"))
    name = line.split()[1]
    path.write_text(text.replace(line, line + "\n" + line.replace(f"arrow {name} one -> two", "arrow loop one -> one")).replace(
        moved, moved + "\n" + moved.replace("two", "one")))
    assert path.read_text().count("one -> one") == 2
    shutil.rmtree(tmp_path / ".plovane")
    again = Workspace(tmp_path)
    assert again.plo_error is None and set(again.board.blocks) == {"one", "two"} and set(again.board.arrows) == {name}
    assert [w["arrow"] for w in again.board.widgets.values()] == ["one -> two"]
    ok(again, '/block add service "three"')
    assert "three" in path.read_text() and "one -> one" not in path.read_text()
