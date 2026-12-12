"""Drawing the whiteboard from the code: the background context, /diagram, and redrawing as the code changes."""

from __future__ import annotations

import json
import time

import pytest

from whiteboard_helpers import ScriptedLLM, fails, ok, project

FILES = {
    "api/routes.py": ("from flask import Flask\nimport psycopg2\n\napp = Flask(__name__)\n\n\n"
                      "@app.post('/orders')\ndef create_order():\n    return 'ok'\n"),
    "web/client.py": ("import requests\nfrom api import routes\n\n\ndef order():\n"
                      "    requests.post('http://localhost:5000/orders')\n"
                      "    return requests.get('https://api.stripe.com/v1/charges')\n"),
    "api/__init__.py": "",
}
DIAGRAM = json.dumps({"summary": "A shop with a web client and an API.", "sketch": [
    "service web, api", "database postgres", "external stripe",
    'web -> api "POST /orders"', 'api -> postgres "writes"', 'web -> stripe "charges"']})


# Input: tmp_path
# Output: None
# Processing: Check the background context says what each file serves, calls, reaches and uses, with no AI.
# Changed by: Claude Code
# Date: 2026-12-11
def test_code_context_describes_what_the_code_does(tmp_path):
    ws = project(tmp_path, FILES)
    context = ok(ws, "/context")
    files = {f["path"]: f for f in context["files"]}
    assert files["api/routes.py"]["serves"] == ["POST /orders"]
    assert "psycopg2" in files["api/routes.py"]["uses"] and "flask" in files["api/routes.py"]["uses"]
    client = files["web/client.py"]
    assert "POST http://localhost:5000/orders" in client["calls"] and client["reaches"] == ["api.stripe.com"]
    assert "api/routes.py" in client["imports"]
    assert context["on_the_whiteboard"] == {"parts": [], "arrows": []}


# Input: tmp_path
# Output: None
# Processing: Check /diagram draws the AI's diagram with labelled arrows in one undo step, and the next call shows
#             the AI what is already drawn.
# Changed by: Claude Code
# Date: 2026-12-11
def test_diagram_draws_from_the_code(tmp_path):
    llm = ScriptedLLM(f"```json\n{DIAGRAM}\n```", json.dumps({"summary": "same", "sketch": []}))
    ws = project(tmp_path, FILES, llm=llm)
    result = ok(ws, "/diagram")
    assert result["summary"].startswith("A shop")
    names = {b.name for b in ws.board.blocks.values()}
    assert {"web", "api", "postgres", "stripe"} <= names
    labels = {a.style.get("label") for a in ws.board.arrows.values()}
    assert {"POST /orders", "writes", "charges"} <= labels
    assert ws.board.view["diagram"]["files"] == 3
    again = ok(ws, "/diagram")
    assert again["note"] == "the diagram already matches the code"
    seen = json.loads(llm.prompts[-1])["on_the_whiteboard"]
    assert 'web -> api "POST /orders"' in seen["arrows"]
    ok(ws, "/undo")  # the whole drawing is one step
    assert "postgres" not in {b.name for b in ws.board.blocks.values()}


# Input: tmp_path
# Output: None
# Processing: Check a refused sketch line gets one retry with the reason, and an empty project is refused plainly.
# Changed by: Claude Code
# Date: 2026-12-11
def test_diagram_retries_and_needs_code(tmp_path):
    bad = json.dumps({"summary": "x", "sketch": ["planet mars"]})
    llm = ScriptedLLM(bad, DIAGRAM)
    ws = project(tmp_path, FILES, llm=llm)
    ok(ws, "/diagram")
    assert "planet mars" in json.loads(llm.prompts[1])["previous_reply_was_refused"]
    (tmp_path / "empty").mkdir()
    empty = project(tmp_path / "empty", {})
    assert fails(empty, "/diagram") == "NOT_FOUND"


# Input: tmp_path
# Output: None
# Processing: Check the server draws an empty main whiteboard from the code when the code changes, in the background.
# Changed by: Claude Code
# Date: 2026-12-11
def test_server_draws_the_main_whiteboard_as_code_changes(tmp_path):
    pytest.importorskip("flask")
    from backend.whiteboard.server import create_app

    ws = project(tmp_path, FILES, llm=ScriptedLLM(DIAGRAM))
    app = create_app(ws)
    app.config["plovane_watch"] = False
    app.test_client().post("/api/v1/whiteboard/explorer")  # syncs the File explorer, then redraws from the code
    for _ in range(50):
        if "diagram" in ws.board.view:
            break
        time.sleep(0.05)
    assert "stripe" in {b.name for b in ws.board.blocks.values()}
