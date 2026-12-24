"""Bases, setups, focus, linked .plo files and the questions Atlas asks to assemble a setup."""

from __future__ import annotations

import json

from backend.whiteboard import plo
from backend.whiteboard.bases import next_step
from backend.whiteboard.engine import BOARD_AI
from whiteboard_helpers import fails, ok, project

FILES = {"src/app.py": "def charge(amount):\n    return amount\n",
         "src/routes.py": "from flask import Flask\napp = Flask(__name__)\n\n@app.route('/charge')\ndef charge():\n    return 'ok'\n"}


# Input: tmp_path (Path)
# Output: Workspace
# Processing: A small project with Atlas and an agent, ready for setups.
# Changed by: Claude Code
# Date: 2026-12-15
def board(tmp_path):
    from backend.whiteboard.board_ai import ensure_board_ai

    ws = project(tmp_path, FILES)
    ensure_board_ai(ws)
    ok(ws, "/agent add builder")
    return ws


# Input: tmp_path (Path)
# Output: None
# Processing: A setup puts its base, exactly its overlays (adding built-in checks), its focus and level into your view.
# Changed by: Claude Code
# Date: 2026-12-15
def test_setup_assembles_a_view(tmp_path) -> None:
    ws = board(tmp_path)
    assert ws.board.overlays == {}
    used = ok(ws, "/setup use security")
    assert used["base"] == "code" and used["level"] == 1
    assert {"code_vulnerabilities", "leaked_secrets", "unauthenticated_endpoints"} <= set(used["focus"])
    assert set(used["active"]) == {"code_vulnerabilities", "leaked_secrets", "unauthenticated_endpoints",
                                   "api_endpoints"}
    assert "cyber_security" in ws.board.overlays  # the setup's built-in checks joined the board
    developer = ok(ws, "/setup use developer")
    assert "leaked_secrets" not in developer["active"] and developer["focus"] == []
    assert ok(ws, "/base use files")["base"] == "files"
    listed = ok(ws, "/base list")
    assert listed["current"] == "files" and {b["base"] for b in listed["bases"]} >= {"code", "overview", "files"}
    assert ok(ws, "/setup list")["current"] == "developer"
    assert fails(ws, "/base use nowhere") == "NOT_FOUND"
    assert fails(ws, "/setup use builder", actor="builder") == "NOT_FOUND"


# Input: tmp_path (Path)
# Output: None
# Processing: Focusing an overlay needs it on; --off stops focusing.
# Changed by: Claude Code
# Date: 2026-12-15
def test_focus_an_overlay(tmp_path) -> None:
    ws = board(tmp_path)
    assert fails(ws, "/overlay focus test_health") == "NOT_FOUND"
    ok(ws, "/overlay on test_health")
    assert ok(ws, "/overlay focus test_health")["focus"] == ["test_health"]
    assert ok(ws, "/overlay focus test_health --off")["focus"] == []
    ok(ws, "/overlay focus test_health")
    ok(ws, "/overlay remove test_health", confirm=True)
    assert ok(ws, "/overlay focus test_health --off")["focus"] == []  # clears a focus left on a removed overlay


# Input: none
# Output: None
# Processing: Atlas asks the role, then a follow-up for that role, then how much detail; typed answers match the closest option.
# Changed by: Claude Code
# Date: 2026-12-15
def test_questions_assemble_a_setup() -> None:
    first = next_step({})
    assert not first["done"] and first["question"]["id"] == "role" and first["question"]["other"]
    assert "Developer" in [o["label"] for o in first["question"]["options"]]
    follow = next_step({"role": "developer"})["question"]
    assert follow["question"] == "What are you working on?"
    assert next_step({"role": "developer", "focus": "api"})["question"]["id"] == "detail"
    done = next_step({"role": "developer", "focus": "api", "detail": "main"})
    assert done["done"] and done["setup"]["overlays"] == ["api_endpoints", "api_requests"]
    assert done["setup"]["level"] == 1 and done["setup"]["base"] == "code"
    typed = next_step({"role": "I do pentest audits", "focus": "passwords and secret keys", "detail": "files"})
    assert typed["done"] and typed["setup"]["focus"] == ["leaked_secrets"] and typed["setup"]["level"] == 3
    assert any("pentest" in note for note in typed["notes"])
    lost = next_step({"role": "astronaut"})
    assert not lost["done"] and lost["question"]["id"] == "role" and "couldn't match" in lost["notes"][0]
    newcomer = next_step({"role": "newcomer", "start": "files", "detail": "main"})
    assert newcomer["setup"]["base"] == "files"


# Input: tmp_path (Path)
# Output: None
# Processing: /setup ask applies the finished setup to the person's view; agents other than Atlas may not ask.
# Changed by: Claude Code
# Date: 2026-12-15
def test_setup_ask_applies_to_the_person(tmp_path) -> None:
    ws = board(tmp_path)
    answers = json.dumps({"role": "security", "focus": "logins", "detail": "main"})
    done = ok(ws, f"/setup ask --answers '{answers}'")
    assert done["done"] and done["applied"]["focus"] == ["unauthenticated_endpoints"]
    view = ws.board.views["user"]
    assert view["answers"]["role"] == "security" and view["base"] == "code"
    assert fails(ws, "/setup ask", actor="builder") == "FORBIDDEN"


# Input: tmp_path (Path)
# Output: None
# Processing: Atlas writes bases and setups in .plo; they are written back the same way; other agents may not.
# Changed by: Claude Code
# Date: 2026-12-15
def test_bases_and_setups_in_plo(tmp_path) -> None:
    ws = board(tmp_path)
    ok(ws, '/plo run base pay "Payments" top flow bottom none about "Just payments" hide kind is "folder"\n'
           'setup pay_check "Payments check" base pay overlays test_health focus test_health level 2',
       actor=BOARD_AI)
    assert ws.board.bases["pay"] == {"top": "flow", "bottom": "none", "label": "Payments",
                                     "description": "Just payments", "hide": {"kind": "folder"}}
    assert ok(ws, "/setup use pay_check")["base"] == "pay"
    text = ok(ws, "/plo show")["text"]
    assert 'base pay "Payments" top flow bottom none about "Just payments" hide kind is "folder"' in text
    assert 'setup pay_check "Payments check" base pay overlays test_health focus test_health level 2' in text
    assert fails(ws, '/plo run base x "X"', actor="builder") == "FORBIDDEN"
    assert fails(ws, '/plo run setup bad "Bad" base nowhere') == "INVALID_ARGS"
    assert fails(ws, '/plo run setup bad "Bad" overlays test_health focus api_endpoints') == "INVALID_ARGS"


# Input: tmp_path (Path)
# Output: None
# Processing: /plo link pulls in another file's overlays and setups, saves as a link line, survives a reload, and unlinks cleanly.
# Changed by: Claude Code
# Date: 2026-12-15
def test_linking_plo_files(tmp_path) -> None:
    ws = board(tmp_path)
    (tmp_path / "security.plo").write_text('plo 2\ncheck leaked_secrets\n'
                                          'overlay red_files "Red files" { on block if kind is "file" { color red } }\n'
                                          'setup audit "Audit" base code overlays leaked_secrets, red_files\n')
    linked = ok(ws, "/plo link security")
    assert linked["linked"] == "security.plo" and linked["added"]["setups"] == ["audit"]
    assert ws.board.overlays["red_files"]["from"] == "security.plo"
    text = ok(ws, "/plo show")["text"]
    assert 'link "security.plo"' in text and "red_files" not in text and "audit" not in text
    ok(ws, "/board save")
    ok(ws, "/board load", confirm=True)
    assert "red_files" in ws.board.overlays and "audit" in ws.board.setups and ws.board.links == ["security.plo"]
    assert ok(ws, "/plo links")["links"][0]["overlays"] == ["cyber_security", "leaked_secrets", "red_files"]
    removed = ok(ws, "/plo unlink security.plo")["removed"]
    assert removed["setups"] == ["audit"] and "red_files" not in ws.board.overlays and ws.board.links == []
    (tmp_path / "blocks.plo").write_text('plo 2\nblock a note "a"\n')
    assert fails(ws, "/plo link blocks.plo") == "FORBIDDEN"
    assert fails(ws, "/plo link missing.plo") == "NOT_FOUND"
    assert fails(ws, "/plo link whiteboard.plo") == "INVALID_ARGS"


# Input: none
# Output: None
# Processing: The language has no / commands or --flags; command words read NAME VALUE instead.
# Changed by: Claude Code
# Date: 2026-12-15
def test_plo_reads_like_english() -> None:
    for text, words in (('plo 2\n/theme dark\n', "no / commands"), ('plo 2\nstyle db --fill red\n', "no --flags")):
        try:
            plo.parse(text)
        except plo.PloError as exc:
            assert words in str(exc)
        else:
            raise AssertionError(text)
    statement = plo.parse('plo 2\nstyle db fill "#E6F4EA"\ngrid 10 snap off\nabout "A shop"\nremove layer 3\n')
    assert [(s.op, s.args) for s in statement] == [
        ("style", {"block": "db", "fill": "#E6F4EA"}), ("grid", {"size": "10", "snap": "off"}),
        ("project.describe", {"text": "A shop"}), ("layer.remove", {"number": "3"})]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that /overlay focus --off shows everything again, whichever overlays were focused, and that one can still be let go by name.
# Changed by: Claude Code
# Date: 2026-12-24
def test_focus_off_without_a_name_shows_everything(tmp_path):
    ws = project(tmp_path, FILES)
    for name in ("leaked_secrets", "api_endpoints"):
        ok(ws, f"/overlay on {name}")
        ok(ws, f"/overlay focus {name}")
    assert ok(ws, "/overlay focus --off leaked_secrets")["focus"] == ["api_endpoints"]
    ok(ws, "/overlay focus leaked_secrets")
    assert ok(ws, "/overlay focus --off")["focus"] == [] and ws.board.views["user"]["focus"] == []
    assert ok(ws, "/overlay focus --off")["focus"] == []
    reply = ws.command("/overlay focus")
    assert reply["error"]["code"] == "INVALID_ARGS" and "cyber_security" in reply["error"]["message"]
