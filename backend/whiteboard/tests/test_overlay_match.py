"""Custom overlays: the rule engine, AI-defined overlays, and the numbered API request arrows."""

from __future__ import annotations

import json

from backend.whiteboard import overlays
from whiteboard_helpers import ScriptedLLM, fails, ok, project

ADMIN_PY = '''from flask import Flask

app = Flask(__name__)


@app.get("/admin/users")
def admin_users():
    return db.execute("SELECT * FROM users")


@app.get("/health")
def health():
    return "ok"
'''
CLIENT_PY = "import requests\n\n\ndef users():\n    return requests.get('http://api/admin/users')\n"


# Input: tmp_path, llm (ScriptedLLM | None)
# Output: Workspace
# Processing: A small Flask app with an admin route that talks to the database, a client, and its endpoints.
# Changed by: Claude Code
# Date: 2026-12-10
def app_project(tmp_path, llm=None):
    ws = project(tmp_path, {"api/routes.py": ADMIN_PY, "web/client.py": CLIENT_PY}, llm=llm)
    ok(ws, "/project import")
    return ws


# Input: ws (Workspace), actor (str)
# Output: dict
# Processing: The overlay state the board reply would carry.
# Changed by: Claude Code
# Date: 2026-12-10
def state(ws, actor: str = "user") -> dict:
    return overlays.overlay_state(ws, ws.board, actor)


# Input: ws (Workspace), oid (str), data (dict), actor (str)
# Output: dict
# Processing: Define a custom overlay with /overlay define.
# Changed by: Claude Code
# Date: 2026-12-10
def define(ws, oid: str, data: dict, actor: str = "user") -> dict:
    return ok(ws, f"/overlay define {oid} --data '{json.dumps(data)}'", actor=actor)


# Input: tmp_path
# Output: None
# Processing: Check a regex tag marks the files and functions it is found in, rolled up to their folders, and the overlay switches on for the person straight away.
# Changed by: Claude Code
# Date: 2026-12-10
def test_regex_tag_marks_blocks_and_rolls_up(tmp_path):
    ws = app_project(tmp_path)
    define(ws, "raw_sql", {"label": "Raw SQL", "style": {"badge": "raw sql", "color": "orange"},
                           "define_tags": {"sql": {"engine": "regex", "language": "python", "pattern": r"SELECT \*"}},
                           "match": {"node_type": "finding", "has_tag": "sql"}})
    s = state(ws)
    assert "raw_sql" in s["active"] and "raw_sql" not in s["unavailable"]
    routes = ws.board.block_for_path("api/routes.py")
    found = s["results"]["raw_sql"]
    assert found[routes.id]["items"][0]["line"] == 8
    assert found[routes.parent]["count"] == 1  # the api folder counts it too
    assert ws.board.block_for_path("web/client.py").id not in found
    spec = ws.board.overlays["raw_sql"]
    assert spec["source"] == "custom" and spec["created_by"] == "user" and spec["author"] == "user"


# Input: tmp_path
# Output: None
# Processing: Check endpoint rules: a path glob, and not_reaches following the handler's calls.
# Changed by: Claude Code
# Date: 2026-12-10
def test_endpoint_match_with_path_and_reaches(tmp_path):
    ws = app_project(tmp_path)
    ok(ws, "/endpoint scan")
    assert {e.path for e in ws.board.endpoints.values()} >= {"/admin/users", "/health"}
    define(ws, "admin", {"label": "Admin routes", "match": {"node_type": "endpoint", "path": "/admin*"}})
    define(ws, "db_without_auth", {
        "label": "Database without login",
        "define_tags": {"db": {"engine": "regex", "language": "any", "pattern": r"db\.execute"},
                        "auth": {"engine": "regex", "language": "any", "pattern": "login_required"}},
        "match": {"node_type": "endpoint", "reaches": {"tag": "db", "via": "calls"},
                  "not_reaches": {"tag": "auth", "via": "calls"}}})
    s = state(ws)
    routes = ws.board.block_for_path("api/routes.py").id
    admin_items = s["results"]["admin"][routes]["items"]
    assert [i["endpoint"].split(":")[-1] for i in admin_items] == ["GET /admin/users"]
    assert routes in s["results"]["db_without_auth"]  # the handler file talks to the database, with no login check


# Input: tmp_path
# Output: None
# Processing: Check bad rules are refused with a reason an AI can act on, and nothing is saved.
# Changed by: Claude Code
# Date: 2026-12-10
def test_bad_rules_are_refused_with_a_reason(tmp_path):
    ws = app_project(tmp_path)
    for data, words in (
        ({"label": "x", "match": {}}, "at least one"),
        ({"label": "x", "match": {"has_tag": "nope"}}, "not defined"),
        ({"label": "x", "match": {"node_type": "planet"}}, "node_type"),
        ({"label": "x", "define_tags": {"t": {"engine": "regex", "language": "any", "pattern": "("}},
          "match": {"has_tag": "t"}}, "regular expression"),
        ({"label": "x", "match": {"node_type": "file"}, "to": {"node_type": "file"}}, "arrows channel"),
        ({"label": "x", "match": {"node_type": "file"}, "code": "alert(1)"}, "unknown keys"),
    ):
        reply = ws.command(f"/overlay define bad --data '{json.dumps(data)}'")
        assert not reply["ok"] and words in reply["error"]["message"], (data, reply["error"])
    assert "bad" not in ws.board.overlays
    assert fails(ws, "/overlay define test_health --data '{\"label\": \"x\", \"match\": {\"node_type\": \"file\"}}'") \
        == "CONFLICT"


# Input: tmp_path
# Output: None
# Processing: Overlays change what the person sees, so only the person and Plovane's whiteboard AI define or drop them; an agent is refused even with access.
# Changed by: Claude Code
# Date: 2026-12-12
def test_agents_cannot_define_overlays(tmp_path):
    ws = app_project(tmp_path)
    rule = {"label": "Clients", "match": {"node_type": "file", "path": "web/*"}}
    ok(ws, "/agent add claude")
    ok(ws, "/agent grant claude . --mode read-write", confirm=True)
    assert fails(ws, f"/overlay define clients --data '{json.dumps(rule)}'", actor="claude") == "FORBIDDEN"
    define(ws, "clients", rule)
    assert "clients" in ws.board.overlays
    assert fails(ws, "/overlay drop clients", actor="claude") == "FORBIDDEN"
    ok(ws, "/role use cyber", actor="claude")  # its own view is still its own to switch

# Input: tmp_path
# Output: None
# Processing: Check the API requests overlay draws one numbered arrow per route, with live request counts.
# Changed by: Claude Code
# Date: 2026-12-10
def test_api_requests_overlay_numbers_arrows_with_counts(tmp_path):
    ws = app_project(tmp_path)
    ok(ws, "/endpoint scan")
    ok(ws, "/block add service api")
    endpoints = sorted(ws.board.endpoints.values(), key=lambda e: e.id)
    for endpoint in endpoints:
        endpoint.service = ws.board.blocks["api"].id
    ok(ws, "/traffic GET /admin/users 200")
    ok(ws, "/traffic GET /admin/users 500")
    assert "api_requests" not in state(ws)["active"]  # boards start with no overlays
    ok(ws, "/overlay on api_requests")  # switching on a built-in check adds it to the board
    arrows = state(ws)["results"]["api_requests"]["arrows"]
    assert [a["number"] for a in arrows] == list(range(1, len(arrows) + 1))
    admin = next(a for a in arrows if a["label"] == "GET /admin/users")
    assert admin["count"] == 2 and admin["fails"] == 1 and admin["status"] == "fail"
    assert admin["target"] == ws.board.block_for_path("api/routes.py").id
    assert next(a for a in arrows if a["label"] == "GET /health")["status"] == "unknown"
    assert ok(ws, "/overlay arrows")["api_requests"] == arrows


# Input: tmp_path
# Output: None
# Processing: Check a custom arrows overlay picks board arrows by where they start and end.
# Changed by: Claude Code
# Date: 2026-12-10
def test_custom_arrows_overlay(tmp_path):
    ws = project(tmp_path, {"app/a.py": "from app import b\n", "app/b.py": "x = 1\n", "app/__init__.py": ""})
    ok(ws, "/project import")
    define(ws, "imports_of_a", {"label": "What a imports", "channel": "arrows", "via": "imports",
                                "match": {"node_type": "file", "path": "app/a.py"}})
    arrows = state(ws)["results"]["imports_of_a"]["arrows"]
    assert [a["number"] for a in arrows] == [1, 2]  # app/__init__.py and app/b.py
    assert {a["source"] for a in arrows} == {ws.board.block_for_path("app/a.py").id}
    define(ws, "a_to_b", {"label": "a to b", "channel": "arrows", "via": "imports",
                          "match": {"node_type": "file", "path": "app/a.py"}, "to": {"path": "app/b.py"}})
    arrows = state(ws)["results"]["a_to_b"]["arrows"]
    assert [a["target"] for a in arrows] == [ws.board.block_for_path("app/b.py").id]


# Input: tmp_path
# Output: None
# Processing: Check /overlay suggest asks Plovane's AI about this project and adds only the overlays that check out.
# Changed by: Claude Code
# Date: 2026-12-10
def test_suggest_adds_overlays_the_ai_designs(tmp_path):
    reply = json.dumps({"overlays": [
        {"id": "Admin Routes", "label": "Admin routes", "match": {"node_type": "endpoint", "path": "/admin*"}},
        {"id": "broken", "label": "Broken", "match": {"has_tag": "missing"}},
    ]})
    llm = ScriptedLLM(f"Here you go:\n```json\n{reply}\n```")
    ws = app_project(tmp_path, llm=llm)
    result = ok(ws, "/overlay suggest admin safety")
    assert [a["overlay"] for a in result["added"]] == ["admin_routes"]
    assert result["skipped"][0]["overlay"] == "broken" and "not defined" in result["skipped"][0]["why"]
    assert "api/routes.py" in llm.prompts[-1] and "admin safety" in llm.prompts[-1]
    assert ws.board.overlays["admin_routes"]["source"] == "custom"


# Input: tmp_path
# Output: None
# Processing: Check boards start with no overlays: an old board drops the built-in ones it was given unchanged but keeps changed ones, and a built-in check someone added stays through a save and reload.
# Changed by: Claude Code
# Date: 2026-12-14
def test_boards_start_with_no_overlays(tmp_path):
    from backend.whiteboard.model import Board, default_board

    assert default_board().overlays == {}
    saved = overlays.default_overlays()
    saved["test_health"] = {**saved["test_health"], "label": "Tests (mine)"}
    old = Board.from_dict({"blocks": {}, "overlays": saved})
    assert set(old.overlays) == {"test_health"}
    ws = project(tmp_path, {})
    ok(ws, "/overlay on cyber_security")
    again = Board.from_dict(ws.board.to_dict())
    assert {"cyber_security", "leaked_secrets"} <= set(again.overlays)


# Input: tmp_path
# Output: None
# Processing: Check an overlay an AI defines on the main whiteboard shows on the File explorer whiteboard, works on that board's own blocks, and can be switched off there without changing the main whiteboard.
# Changed by: Claude Code
# Date: 2026-12-10
def test_custom_overlays_are_shared_with_other_whiteboards(tmp_path):
    from backend.whiteboard.engine import Workspace

    ws = project(tmp_path, {"web/client.py": CLIENT_PY})
    ok(ws, "/board new whiteboards/files.plo")
    files = Workspace(tmp_path, library=ws._library, llm=ws._llm, board="whiteboards/files.plo", main=ws)
    ok(files, "/project import")
    define(ws, "clients", {"label": "Clients", "match": {"node_type": "file", "path": "web/*"}})
    s = overlays.overlay_state(files, files.board, "user")
    assert "clients" in s["active"] and s["shared"] == ["clients"]
    assert files.board.block_for_path("web/client.py").id in s["results"]["clients"]
    ok(files, "/overlay off clients")
    assert "clients" not in overlays.overlay_state(files, files.board, "user")["active"]
    assert "clients" in state(ws)["active"]
    assert "clients" not in files.board.overlays  # shared, not copied


# Input: tmp_path
# Output: None
# Processing: Check arrows an AI sketched with a request label show as API request arrows, counting matching traffic.
# Changed by: Claude Code
# Date: 2026-12-10
def test_sketched_request_arrows_count_traffic(tmp_path):
    ws = project(tmp_path, {})
    ok(ws, '/sketch service web, api; database postgres; web -> api "POST /orders"; api -> postgres "reads"')
    ok(ws, "/traffic POST /orders 201")
    ok(ws, "/traffic POST /orders?x=1 500")
    ok(ws, "/overlay on api_requests")
    arrows = state(ws)["results"]["api_requests"]["arrows"]
    assert [(a["label"], a["count"], a["fails"], a["status"]) for a in arrows] == [("POST /orders", 2, 1, "fail")]
