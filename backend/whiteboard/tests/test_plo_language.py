"""The .plo whiteboard language: reading, writing, logic, widgets, reactions and asking agents."""

from __future__ import annotations

import json

import pytest

from backend.whiteboard import plo
from backend.whiteboard.engine import BOARD_AI
from backend.whiteboard.ops import plo as plo_ops
from backend.whiteboard.widgets import WidgetStore, view
from whiteboard_helpers import fails, ok, project


# Input: tmp_path (Path)
# Output: Workspace
# Processing: A project with Atlas, one agent and two service blocks.
# Changed by: Claude Code
# Date: 2026-12-14
def board(tmp_path):
    from backend.whiteboard.board_ai import ensure_board_ai

    ws = project(tmp_path, {"src/train.py": "def train():\n    return 1\n"})
    ensure_board_ai(ws)
    ok(ws, "/agent add trainer")
    ok(ws, "/plo run block api service \"Orders API\" at 0,0\nblock ml service Recommender at 300,0",
       actor=BOARD_AI)
    return ws


# Input: ws (Workspace), wid (str)
# Output: dict
# Processing: What one widget shows now.
# Changed by: Claude Code
# Date: 2026-12-14
def shown(ws, wid: str) -> dict:
    return next(w for w in view(ws, ws.board) if w["id"] == wid)


# Input: none
# Output: None
# Processing: Conditions read into the rule engine's JSON and write back the same way, brackets only where needed.
# Changed by: Claude Code
# Date: 2026-12-14
def test_conditions_read_and_write() -> None:
    cases = {
        'live.fails > 0': {"live.fails": {">": 0}},
        'type = "api" and live.ok = false': {"type": "api", "live.ok": False},
        'state in [working, waiting] or not agent.working': {"any": [{"state": {"in": ["working", "waiting"]}},
                                                                     {"not": {"agent.working": True}}]},
        '(a = 1 or b = 2) and c exists': {"all": [{"any": [{"a": 1}, {"b": 2}]}, {"c": {"exists": True}}]},
        'path matches "src/*" and code.text regex "TODO"': {"path": {"matches": "src/*"},
                                                           "code.text": {"regex": "TODO"}},
    }
    for text, expected in cases.items():
        read = plo.condition(plo.Lexer(text))
        assert read == expected, text
        assert plo.condition(plo.Lexer(plo.condition_text(read))) == expected, text
    english = {
        'live.fails is above 0': {"live.fails": {">": 0}},
        'percent is at least 90 and state is not "failed"': {"all": [{"percent": {">=": 90}},
                                                                      {"not": {"state": "failed"}}]},
        'state is one of [working, waiting]': {"state": {"in": ["working", "waiting"]}},
        'agent.doing is set': {"agent.doing": {"exists": True}},
        'always': {},
        'state is not one of [done, failed] and agent.file is not set': {"all": [
            {"not": {"state": {"in": ["done", "failed"]}}}, {"not": {"agent.file": {"exists": True}}}]},
    }
    for text, expected in english.items():
        read = plo.condition(plo.Lexer(text))
        assert read == expected, text
        assert plo.condition_text(read) == text, text  # written back word for word
    assert plo.condition_text({"not": {"test.status": "failing"}}) == 'test.status is not "failing"'


# Input: none
# Output: None
# Processing: Mistakes name their line and say what to write; files from before the language say how to convert.
# Changed by: Claude Code
# Date: 2026-12-14
def test_mistakes_name_the_line() -> None:
    for text, words in (
        ("widget gauge g", "not a widget kind"),
        ('overlay x "X" {\n  paint block { color red }\n}', "on block"),
        ("widget progress p {\n  colour red\n}", "not a widget setting"),
        ("when w if task.t.status = done {\n  ask a \"x\"\n", "never closed"),
        ('overlay x "X" { on arrow if Live.Fails > { color red } }', "expected a value"),
    ):
        with pytest.raises(plo.PloError) as error:
            plo.parse(text, header=False)
        assert words in str(error.value) and "line " in str(error.value), (text, str(error.value))
    with pytest.raises(plo.PloError, match="plo upgrade"):
        plo.parse('{"format": "plovane-whiteboard", "commands": []}')
    with pytest.raises(plo.PloError, match="starts with 'plo 2'"):
        plo.parse("block a note A")


# Input: tmp_path (Path)
# Output: None
# Processing: A progress bar follows a task; its rules turn it red when the task fails; Atlas reads the board as .plo.
# Changed by: Claude Code
# Date: 2026-12-14
def test_progress_bar_follows_a_task(tmp_path) -> None:
    ws = board(tmp_path)
    ok(ws, '''/plo run widget progress train "Training" on ml color blue {
  track task "GPU train"
  if task.status = "failed" { color red; text "Training failed" }
  otherwise if percent is at least 90 { color green }
}''', actor=BOARD_AI)
    assert shown(ws, "train")["text"] == "waiting for task GPU train"
    task = ok(ws, '/task start "GPU train" --estimate 1h')["task"]
    ok(ws, f"/task update {task['id']} --progress 40% --message \"epoch 4 of 10\"")
    bar = shown(ws, "train")
    assert bar["percent"] == 40 and bar["color"] == "blue" and bar["text"] == "epoch 4 of 10" and bar["on"] == "ml"
    ok(ws, f"/task update {task['id']} --progress 95%")
    assert shown(ws, "train")["color"] == "green"
    ok(ws, f"/task done {task['id']} --failed")
    assert shown(ws, "train")["color"] == "red" and shown(ws, "train")["text"] == "Training failed"
    text = ok(ws, "/plo show")["text"]
    assert 'widget progress train "Training" on ml color blue by plovane {' in text
    assert '  otherwise if percent is at least 90 { color green }' in text


# Input: tmp_path (Path)
# Output: None
# Processing: Agents report into widgets with /widget set and log; they may not put reactions or draw blocks.
# Changed by: Claude Code
# Date: 2026-12-14
def test_agents_report_progress_but_do_not_draw(tmp_path) -> None:
    ws = board(tmp_path)
    ok(ws, '/plo run widget checklist plan "Plan" items ["schema", "API", "tests"]\nwidget log build "Build"\n'
           'widget metric tokens "Tokens" unit "k"', actor=BOARD_AI)
    ok(ws, '/widget set plan --item API --item-state done', actor="trainer")
    ok(ws, '/widget log build "tests passed"', actor="trainer")
    for n in (3, 5, 8):
        ok(ws, f"/widget set tokens --value {n}", actor="trainer")
    plan = shown(ws, "plan")
    assert [i["state"] for i in plan["items"]] == ["todo", "done", "todo"]
    assert shown(ws, "build")["lines"][-1]["text"] == "tests passed"
    assert shown(ws, "tokens")["history"] == [3, 5, 8]
    assert fails(ws, '/plo run block x note X', actor="trainer") == "FORBIDDEN"
    assert fails(ws, '/when put w --data \'{"if": {}, "do": "set plan text hi"}\'', actor="trainer") == "FORBIDDEN"
    assert fails(ws, '/widget set plan --color pink') == "INVALID_ARGS"
    assert "plan" in (tmp_path / "whiteboard.plo").read_text() and "tests passed" not in (tmp_path / "whiteboard.plo").read_text()


# Input: tmp_path (Path)
# Output: None
# Processing: A reaction runs once when its condition becomes true, and may only show things and ask agents.
# Changed by: Claude Code
# Date: 2026-12-14
def test_reactions_fire_once_when_true(tmp_path) -> None:
    ws = board(tmp_path)
    asked = []
    plo_ops.DELIVERY[str(ws.root.resolve())] = lambda agent, text: asked.append((agent, text)) or {"delivered": True}
    try:
        ok(ws, '''/plo run widget progress build "Build"
when built if widget.build.percent >= 100 {
  set build color green text "done"
  ask trainer "The build finished: start training"
}''', actor=BOARD_AI)
        ok(ws, "/widget set build --value 50", actor="trainer")
        assert asked == []
        ok(ws, "/widget set build --value 100", actor="trainer")
        ok(ws, "/widget set build --value 100", actor="trainer")  # still true: no second run
        assert asked == [("trainer", "[Atlas asks] The build finished: start training")]
        assert shown(ws, "build")["color"] == "green"
        ok(ws, "/widget set build --value 10", actor="trainer")
        ok(ws, "/widget set build --value 100", actor="trainer")  # true again: runs again
        assert len(asked) == 2
    finally:
        plo_ops.DELIVERY.pop(str(ws.root.resolve()), None)
    bad = fails(ws, '/plo run when w if widget.build.percent > 1 {\n  block x note X\n}', actor=BOARD_AI)
    assert bad == "FORBIDDEN"


# Input: tmp_path (Path)
# Output: None
# Processing: Only people and Atlas ask agents; a prompt sent while the agent is busy waits for its turn to end.
# Changed by: Claude Code
# Date: 2026-12-14
def test_ask_reaches_the_agent_or_waits(tmp_path) -> None:
    import threading

    from backend.whiteboard.agent_chat import AgentChat, Conversation

    ws = board(tmp_path)
    assert fails(ws, '/agent ask trainer "hi"') == "UNAVAILABLE"  # no chat server running
    chat = AgentChat(ws, threading.RLock())
    sent = []
    chat._deliver = lambda agent, text: sent.append((agent, text))
    try:
        busy = chat.conversations.setdefault("trainer", Conversation("trainer"))
        busy.running = True
        reply = ok(ws, '/plo run ask trainer "Report progress with /widget set train --value N"', actor=BOARD_AI)
        assert reply["ran"] == 1 and busy.pending == ["[Atlas asks] Report progress with /widget set train --value N"]
        assert fails(ws, '/agent ask trainer "hi"', actor="trainer") == "FORBIDDEN"
        assert fails(ws, '/agent ask nobody "hi"') == "NOT_FOUND"
    finally:
        plo_ops.DELIVERY.pop(str(ws.root.resolve()), None)


# Input: tmp_path (Path)
# Output: None
# Processing: While an agent works its block shows a status light with what it is doing; a tracked agent drives a widget.
# Changed by: Claude Code
# Date: 2026-12-14
def test_agent_lights_show_what_agents_do(tmp_path) -> None:
    ws = board(tmp_path)
    store = WidgetStore(ws.root)
    store.agent("trainer", "working", "/file save src/train.py")
    light = shown(ws, "agent:trainer")
    assert light["state"] == "working" and light["on"] == ws.board.agents["trainer"].block and light["auto"]
    ok(ws, '/plo run widget status t "Trainer" on ml {\n  track agent trainer\n  if agent.working { pulse }\n}',
       actor=BOARD_AI)
    assert shown(ws, "t")["text"] == "/file save src/train.py" and shown(ws, "t")["pulse"] is True
    assert not any(w["id"] == "agent:trainer" for w in view(ws, ws.board))  # the widget tracks it instead
    store.agent("trainer", "idle")
    assert shown(ws, "t")["state"] == "idle" and "pulse" not in shown(ws, "t")


# Input: tmp_path (Path)
# Output: None
# Processing: A working state left behind by a crash or restart doesn't stick: it goes stale, and a restart settles it.
# Changed by: Claude Code
# Date: 2026-12-16
def test_stuck_working_state_clears(tmp_path) -> None:
    from backend.whiteboard import widgets

    ws = board(tmp_path)
    store = WidgetStore(ws.root)
    store.agent("trainer", "working", "/compose a model")
    data = store.load()
    data["agents"]["trainer"]["at"] -= widgets.STALE_WORK + 1
    store.save(data)
    assert widgets.agent_facts(ws)["trainer"]["state"] == "idle"
    store.agent("trainer", "working", "/compose a model")
    assert store.settle() == ["trainer"] and store.load()["agents"]["trainer"]["state"] == "idle"
    assert store.settle() == []


# Input: tmp_path (Path)
# Output: None
# Processing: A JSON .plo from before the language converts to plo text that opens, without the old built-in removals.
# Changed by: Claude Code
# Date: 2026-12-14
def test_old_files_convert(tmp_path) -> None:
    old = {"format": "plovane-whiteboard", "version": 1, "commands": [
        "/theme dark", '/block put api --kind service --name "API" --layer 1 --at 0,0 --size 200x100',
        "/overlay remove library_code"]}
    (tmp_path / ".plovane").mkdir()
    path = tmp_path / "old.plo"
    path.write_text(json.dumps(old))
    assert plo.main(["upgrade", str(path)]) == 0
    text = path.read_text()
    assert text.startswith("plo 2\n") and "library_code" not in text and "/" not in text and "--" not in text
    assert json.loads((tmp_path / ".plovane" / "plo-v1" / "old.plo").read_text()) == old
    (tmp_path / "p").mkdir()
    ws = project(tmp_path / "p", {})
    (tmp_path / "p" / "copy.plo").write_text(text)
    ok(ws, "/board load copy.plo", confirm=True)
    assert "api" in ws.board.blocks and ws.board.view["theme"] == "dark"


# Input: tmp_path (Path)
# Output: None
# Processing: /plo check finds a mistake without running anything; ids that read as commands are quoted when written.
# Changed by: Claude Code
# Date: 2026-12-14
def test_check_and_quoting(tmp_path) -> None:
    ws = board(tmp_path)
    assert ok(ws, "/plo check set x value")["ok"] is False
    assert ok(ws, '/plo check widget note n text "hi"')["statements"] == [{"line": 1, "op": "widget.put"}]
    assert "n" not in ws.board.widgets
    ok(ws, '/block put info --kind note --name Info --layer 1', actor=BOARD_AI)
    text = plo.render(ws.board)
    assert '\nblock "info" note "Info"' in text
    ok(ws, "/board save keep")
    ok(ws, "/board load keep.plo", confirm=True)
    assert "info" in ws.board.blocks


# Input: tmp_path (Path)
# Output: None
# Processing: Charts take points and labels, set ... point adds one, and they write back as they were read.
# Changed by: Claude Code
# Date: 2026-12-16
def test_chart_widgets(tmp_path) -> None:
    ws = board(tmp_path)
    ok(ws, '''/plo run widget chart loss "Training loss" style line points [2.3, 1.9, 1.4] color blue
widget chart langs "Code by language" style pie labels ["Python", "TypeScript"] points [70, 30]''', actor=BOARD_AI)
    ok(ws, "/plo run set loss point 1.1", actor="trainer")
    loss = shown(ws, "loss")
    assert loss["points"] == [2.3, 1.9, 1.4, 1.1] and loss["value"] == 1.1 and loss["style"] == "line"
    assert shown(ws, "langs")["labels"] == ["Python", "TypeScript"]
    text = ok(ws, "/plo show")["text"]
    assert 'widget chart langs "Code by language"' in text and "style pie" in text
    assert fails(ws, '/plo run widget chart c style bar labels ["a"] points [1, 2]', actor=BOARD_AI) == "INVALID_ARGS"
    assert fails(ws, "/plo run widget chart c style donut points [1]", actor=BOARD_AI) == "INVALID_ARGS"


# Input: tmp_path (Path)
# Output: None
# Processing: animate moves a block or an arrow, can run for some seconds, stops on request, and runs from reactions.
# Changed by: Claude Code
# Date: 2026-12-16
def test_animations(tmp_path) -> None:
    ws = board(tmp_path)
    ok(ws, '/plo run arrow api-ml api -> ml calls', actor=BOARD_AI)
    ok(ws, "/plo run animate api glow for 5 seconds\nanimate api -> ml flow color green", actor=BOARD_AI)
    glow, flow = shown(ws, "anim-api"), shown(ws, "anim-api--ml")
    assert glow["effect"] == "glow" and glow["on"] == "api" and glow["running"] and glow["ends_at"]
    assert flow["arrow"] == "api -> ml" and flow["color"] == "green" and flow["ends_at"] is None
    text = ok(ws, "/plo show")["text"]
    assert "animate api glow for 5 seconds" in text and "animate api -> ml flow color green" in text
    store = WidgetStore(ws.root)
    store.update("anim-api", {"started": 1.0}, "test")  # long ago: its 5 seconds are over
    assert shown(ws, "anim-api")["running"] is False
    ok(ws, "/plo run stop animating api -> ml", actor=BOARD_AI)
    assert "anim-api--ml" not in ws.board.widgets
    assert fails(ws, "/plo run animate api flow", actor=BOARD_AI) == "INVALID_ARGS"  # flow is for arrows
    assert fails(ws, "/plo run animate ml -> nowhere flow", actor=BOARD_AI) == "NOT_FOUND"
    ok(ws, '''/plo run widget progress train "Training"
when trained if widget.train.percent >= 100 {
  animate ml bounce for 3 seconds
}''', actor=BOARD_AI)
    ok(ws, "/widget set train --value 100", actor="trainer")
    assert shown(ws, "anim-ml")["effect"] == "bounce"


# Input: tmp_path (Path)
# Output: None
# Processing: A board that links a file whose widgets sit on its blocks can be written out and read back, and its reactions run before Atlas was ever added.
# Changed by: Claude Code
# Date: 2026-12-16
def test_linked_widgets_reload_and_react_without_atlas(tmp_path) -> None:
    from backend.whiteboard.engine import Workspace

    (tmp_path / "live.plo").write_text('plo 2\nwidget metric errors "Errors" on api\n'
                                       'when bad if widget.errors.value > 2 {\n  animate api glow color red\n}\n')
    (tmp_path / "whiteboard.plo").write_text('plo 2\nlink "live.plo"\nblock api service "API" at 0,0\n')
    ws = Workspace(tmp_path)
    assert "plovane" not in ws.board.agents
    reply = ws.execute("plo.run", {"file": "whiteboard.plo"})
    assert not reply["ok"]  # the link comes before the block the widget needs
    (tmp_path / "whiteboard.plo").write_text('plo 2\nblock api service "API" at 0,0\nlink "live.plo"\n')
    ok(ws, "/plo run --file whiteboard.plo")
    ok(ws, "/widget set errors --value 3")
    assert shown(ws, "anim-api")["effect"] == "glow"
    written = ok(ws, "/plo show")["text"]
    assert written.index("# Drawing") < written.index("# Linked files")
    fresh = tmp_path / "copy"
    fresh.mkdir()
    for name in ("live.plo",):
        (fresh / name).write_text((tmp_path / name).read_text())
    (fresh / "whiteboard.plo").write_text(written)
    again = Workspace(fresh)
    ok(again, "/plo run --file whiteboard.plo")
    assert "errors" in again.board.widgets
