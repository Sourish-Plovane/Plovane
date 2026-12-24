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
# Processing: Check /diagram draws the AI's diagram with labelled arrows in one undo step, and the next call shows the AI what is already drawn.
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


# Input: tmp_path
# Output: None
# Processing: File boxes an agent's /file create leaves on the main whiteboard do not stop the redraw, and without a working AI the import arrows between the files are drawn instead.
# Changed by: Claude Code
# Date: 2026-12-12
def test_agent_written_files_still_get_arrows_without_an_ai(tmp_path):
    pytest.importorskip("flask")
    from backend.whiteboard.registry import OpError
    from backend.whiteboard.server import create_app
    from whiteboard_helpers import searched

    # Input: prompt (str), system (str | None)
    # Output: str
    # Processing: An AI that is not available, like a refused key.
    # Changed by: Claude Code
    # Date: 2026-12-12
    def unavailable(prompt, system=None):
        raise OpError("LLM_UNAVAILABLE", "the deepseek key was refused")

    ws = project(tmp_path, {}, llm=unavailable)
    ok(ws, "/agent add builder")
    ok(ws, "/agent grant builder . --mode read-write", confirm=True)
    searched(ws, "builder")
    for path, text in {"main.py": "import helpers\n\n\ndef run():\n    return helpers.go()\n",
                       "helpers.py": "def go():\n    return 1\n"}.items():
        ok(ws, f"/file create {path}", actor="builder")
        assert ws.execute("file.save", {"path": path, "content": text}, actor="builder")["ok"]
    assert not ws.board.arrows  # an agent's file boxes alone
    app = create_app(ws)
    app.config["plovane_watch"] = False
    app.test_client().post("/api/v1/whiteboard/explorer")
    for _ in range(50):
        if ws.board.arrows:
            break
        time.sleep(0.05)
    assert any(a.source == "main-py" and a.target == "helpers-py" for a in ws.board.arrows.values())


# Input: tmp_path
# Output: None
# Processing: Check the code fingerprint stays the same while nothing changes and moves when code is edited or added (non-code files and skipped folders do not count), so the main whiteboard is only redrawn, a paid AI call, when the code changed.
# Changed by: Claude Code
# Date: 2026-12-16
def test_code_signature_moves_only_with_the_code(tmp_path):
    import os

    from backend.whiteboard.ops.diagram import code_signature

    (tmp_path / "app.py").write_text("print('hi')\n")
    first = code_signature(tmp_path)
    assert code_signature(tmp_path) == first
    (tmp_path / "notes.txt").write_text("not code")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("skipped")
    assert code_signature(tmp_path) == first
    (tmp_path / "app.py").write_text("print('hello there')\n")
    edited = code_signature(tmp_path)
    assert edited != first
    (tmp_path / "db.py").write_text("x = 1\n")
    assert code_signature(tmp_path) != edited
    os.remove(tmp_path / "db.py")
    assert code_signature(tmp_path) == edited
