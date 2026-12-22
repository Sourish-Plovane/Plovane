"""Nested AI drawing wired to the whiteboard: the nested_ai_drawing setting, /nested, and its HTTP routes.

Every model here is a fake: a ScriptedLLM injected into the workspace. No test reaches a real provider.
"""

from __future__ import annotations

import pytest

from whiteboard_helpers import ScriptedLLM, ok, project

from backend.whiteboard.model import Board
from backend.whiteboard.ops import nested_draw

FILES = {
    "app/api/routes.py": "from app.api.auth import login\nfrom app.store.db import save\n\n\ndef create():\n    return save(login())\n",
    "app/api/auth.py": "from app.store.models import User\n\n\ndef login():\n    return User()\n",
    "app/api/users.py": "from app.store.db import save\n\n\ndef add():\n    return save(1)\n",
    "app/store/db.py": "def save(x):\n    return x\n",
    "app/store/models.py": "class User:\n    pass\n",
    "app/web/client.py": "from app.api.routes import create\n\n\ndef go():\n    return create()\n",
    "app/util.py": "def tidy(x):\n    return x\n",
}
TOP = ('group api "HTTP API" @app/api +\n'
       'group store "Storage" @app/store\n'
       'group web "Web client" @app/web @app/util.py\n')
INSIDE_API = ('group routes "Routes" @app/api/routes.py\n'
              'group accounts "Accounts" @app/api/auth.py @app/api/users.py\n'
              '^store\n')


# Input: monkeypatch
# Output: None
# Processing: Keep every test away from real models: no provider keys, and a model call that fails loudly.
# Changed by: Claude
# Date: 2026-12-21
@pytest.fixture(autouse=True)
def no_real_models(monkeypatch):
    from backend.whiteboard import llm_agent

    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY", nested_draw.ENV):
        monkeypatch.delenv(key, raising=False)

    # Input: args (Any), kwargs (Any)
    # Output: None
    # Processing: Fail the test if anything tries a real model call.
    # Changed by: Claude
    # Date: 2026-12-21
    def refuse(*args, **kwargs):
        raise AssertionError("a real model was called")

    monkeypatch.setattr(llm_agent, "complete", refuse)
    nested_draw.CACHE.clear()


# Input: tmp_path
# Output: None
# Processing: Check the setting is off by default and then groups by folder without calling the model.
# Changed by: Claude
# Date: 2026-12-21
def test_setting_off_groups_by_folder_without_the_model(tmp_path):
    llm = ScriptedLLM(TOP)
    ws = project(tmp_path, FILES, llm=llm)
    assert not nested_draw.enabled()
    top = ok(ws, "/nested")
    assert top["mode"] == "folders" and top["source"] == "fallback" and top["tries"] == 0
    assert top["setting"] == {"name": "nested_ai_drawing", "env": "PLOVANE_NESTED_DRAW", "on": False}
    assert {g["id"] for g in top["groups"]} >= {"api", "store", "web"}
    assert llm.prompts == []


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check that with the setting on the top level comes from the fake model, with its own system prompt and counted imports.
# Changed by: Claude
# Date: 2026-12-21
def test_setting_on_draws_the_top_level_from_the_model(tmp_path, monkeypatch):
    from backend.whiteboard.board_ai import DRAW_SYSTEM

    monkeypatch.setenv(nested_draw.ENV, "1")
    llm = ScriptedLLM(TOP)
    ws = project(tmp_path, FILES, llm=llm)
    top = ok(ws, "/nested")
    assert top["mode"] == "ai" and top["source"] == "llm" and top["tries"] == 1
    assert [(g["id"], g["name"], g["more"]) for g in top["groups"]] == [
        ("api", "HTTP API", True), ("store", "Storage", False), ("web", "Web client", False)]
    edges = {(e["from"], e["to"]): e["count"] for e in top["edges"]}
    assert edges == {("api", "store"): 3, ("web", "api"): 1}
    assert '"HTTP API" -> "Storage" "3 imports"' in top["sketch"]
    assert llm.systems == [nested_draw.NESTED_SYSTEM] and nested_draw.NESTED_SYSTEM != DRAW_SYSTEM
    assert "app/api/routes.py" in llm.prompts[0]


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check a group is asked for only when opened, once, and then served from the cache with its sibling stub.
# Changed by: Claude
# Date: 2026-12-21
def test_zoom_asks_once_and_caches(tmp_path, monkeypatch):
    monkeypatch.setenv(nested_draw.ENV, "on")
    llm = ScriptedLLM(TOP, INSIDE_API)
    ws = project(tmp_path, FILES, llm=llm)
    ok(ws, "/nested")
    assert len(llm.prompts) == 1
    inside = ok(ws, "/nested api")
    assert len(llm.prompts) == 2 and 'Split the group "HTTP API"' in llm.prompts[1]
    assert inside["source"] == "llm" and [g["path"] for g in inside["groups"]] == ["api/routes", "api/accounts"]
    assert inside["stubs"] == [{"id": "store", "name": "Storage", "block": "Storage", "count": 3},
                               {"id": "web", "name": "Web client", "block": "Web client", "count": 1}]
    edges = {(e["from"], e["to"]): e["count"] for e in inside["edges"]}
    assert edges == {("routes", "accounts"): 1, ("routes", "store"): 1, ("accounts", "store"): 2,
                     ("web", "routes"): 1}
    assert ok(ws, "/nested api") == inside and ok(ws, "/nested") and len(llm.prompts) == 2
    reply = ws.command("/nested store")
    assert not reply["ok"] and reply["error"]["code"] == "INVALID_ARGS"  # nothing more inside
    assert ws.command("/nested nope")["error"]["code"] == "NOT_FOUND"
    assert len(llm.prompts) == 2


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check bad answers are retried with their errors and then fall back to folders.
# Changed by: Claude
# Date: 2026-12-21
def test_bad_answers_fall_back_to_folders(tmp_path, monkeypatch):
    monkeypatch.setenv(nested_draw.ENV, "1")
    llm = ScriptedLLM("Sure! Here is the diagram.", 'group api "HTTP API" @app/api', "group x")
    ws = project(tmp_path, FILES, llm=llm)
    top = ok(ws, "/nested")
    assert top["mode"] == "ai" and top["source"] == "fallback" and top["tries"] == 3 and top["errors"]
    assert "Your last answer had these problems" in llm.prompts[1]
    assert {g["id"] for g in top["groups"]} >= {"api", "store", "web"}


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check that with the setting on but no model configured, folders are used and no model is called.
# Changed by: Claude
# Date: 2026-12-21
def test_no_model_configured_uses_folders(tmp_path, monkeypatch):
    from backend.whiteboard import llm_agent

    monkeypatch.setenv(nested_draw.ENV, "1")
    monkeypatch.delenv("PLOVANE_BOARD_AI_PROVIDER", raising=False)
    monkeypatch.setattr(llm_agent, "api_key", lambda provider: None)
    ws = project(tmp_path, FILES)
    ws._llm = None
    assert nested_draw.model_for(ws) is None
    top = ok(ws, "/nested")
    assert top["mode"] == "folders" and top["source"] == "fallback"


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check applied levels make valid service blocks and labelled arrows that survive a save round trip and undo in one step.
# Changed by: Claude
# Date: 2026-12-21
def test_applied_levels_are_valid_board_blocks(tmp_path, monkeypatch):
    monkeypatch.setenv(nested_draw.ENV, "1")
    ws = project(tmp_path, FILES, llm=ScriptedLLM(TOP, INSIDE_API))
    top = ok(ws, "/nested --apply")
    assert top["changes"]
    blocks = {b.name: b for b in ws.board.blocks.values()}
    assert {"HTTP API", "Storage", "Web client"} <= set(blocks)
    api = blocks["HTTP API"]
    assert api.kind == "service" and api.layer == 1 and api.meta["sketch"]
    assert api.meta["nested"] == {"path": "api", "more": True, "files": 3, "by": "ai"}
    labels = {(ws.board.blocks[a.source].name, ws.board.blocks[a.target].name): a.style.get("label")
              for a in ws.board.arrows.values()}
    assert labels[("HTTP API", "Storage")] == "3 imports" and labels[("Web client", "HTTP API")] == "1 import"
    again = Board.from_dict(ws.board.to_dict())
    assert again.to_dict() == ws.board.to_dict()
    inside = ok(ws, "/nested api --apply")
    names = [b.name for b in ws.board.blocks.values()]
    assert {"Routes", "Accounts"} <= set(names) and names.count("Storage") == 1  # the stub reuses Storage
    assert inside["changes"]
    assert ws.command("/undo")["ok"]
    assert "Routes" not in {b.name for b in ws.board.blocks.values()}


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check the HTTP routes: top, zoom (where required, cached) and apply.
# Changed by: Claude
# Date: 2026-12-21
def test_http_routes(tmp_path, monkeypatch):
    from backend.whiteboard.server import create_app

    monkeypatch.setenv(nested_draw.ENV, "1")
    llm = ScriptedLLM(TOP, INSIDE_API)
    client = create_app(project(tmp_path, FILES, llm=llm)).test_client()
    top = client.get("/api/v1/whiteboard/diagram/nested").get_json()
    assert top["ok"] and top["data"]["result"]["source"] == "llm"
    assert client.get("/api/v1/whiteboard/diagram/nested/zoom").status_code == 400
    zoom = client.get("/api/v1/whiteboard/diagram/nested/zoom?where=api").get_json()
    assert zoom["ok"] and zoom["data"]["result"]["where"] == "api"
    client.get("/api/v1/whiteboard/diagram/nested/zoom?where=api")
    assert len(llm.prompts) == 2
    applied = client.post("/api/v1/whiteboard/diagram/nested/apply", json={"where": ""}).get_json()
    assert applied["ok"] and applied["data"]["result"]["changes"]
    board = client.get("/api/v1/whiteboard/board").get_json()["data"]
    assert "HTTP API" in {b["name"] for b in board["board"]["blocks"].values()}
    assert client.get("/api/v1/whiteboard/diagram/nested/zoom?where=nope").status_code == 404
