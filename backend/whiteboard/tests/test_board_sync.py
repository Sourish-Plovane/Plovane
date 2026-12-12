"""Two processes on one project: the whiteboard server and the MCP server each
hold a Workspace, and each must see what the other saved to board.json."""

from __future__ import annotations

import pytest

from backend.whiteboard.engine import Workspace
from whiteboard_helpers import ok, project


# Input: tmp_path
# Output: None
# Processing: A change saved by one workspace shows up in the other before its next operation.
# Changed by: Claude
# Date: 2026-11-10
def test_a_second_workspace_sees_saved_changes(tmp_path):
    server = project(tmp_path)
    mcp = Workspace(tmp_path)  # a second process opening the same project
    ok(mcp, '/block add service "payments"')
    assert "payments" not in server.board.blocks  # not re-read yet
    ok(server, '/block add database "postgres"')  # its next operation reloads first...
    assert {"payments", "postgres"} <= set(server.board.blocks)  # ...so neither change is lost
    assert mcp.sync() and {"payments", "postgres"} <= set(mcp.board.blocks)
    assert not mcp.sync()  # nothing new since


# Input: tmp_path
# Output: None
# Processing: The HTTP board read reloads, so the page shows MCP changes without a restart.
# Changed by: Claude
# Date: 2026-11-10
def test_the_board_endpoint_shows_changes_from_another_process(tmp_path):
    pytest.importorskip("flask")
    from backend.whiteboard.server import create_app

    http = create_app(project(tmp_path)).test_client()
    ok(Workspace(tmp_path), '/block add service "from-mcp"')
    blocks = http.get("/api/v1/whiteboard/board").get_json()["data"]["board"]["blocks"]
    assert "from-mcp" in blocks


# Input: none
# Output: None
# Processing: The planner accepts a JSON reply wrapped in a Markdown fence.
# Changed by: Claude
# Date: 2026-11-10
def test_strip_fence():
    pytest.importorskip("flask")
    from backend.whiteboard.server import strip_fence

    assert strip_fence('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert strip_fence('{"a": 1}') == '{"a": 1}'
    assert strip_fence('  ```\n{"a": 1}```  ') == '{"a": 1}'


# Input: tmp_path
# Output: None
# Processing: A prompt runs straight away: the AI sees the code and the real command list, gets one retry after inventing a command, and its change applies with no review step.
# Changed by: Claude Code
# Date: 2026-12-11
def test_prompt_runs_straight_away_with_the_code_as_context(tmp_path):
    pytest.importorskip("flask")
    import json

    from backend.whiteboard.server import create_app
    from whiteboard_helpers import ScriptedLLM

    llm = ScriptedLLM(json.dumps({"summary": "x", "commands": ["/tree"]}),
                      json.dumps({"summary": "Add payments", "commands": ['/block add service "payments"']}))
    ws = project(tmp_path, {"shop/orders.py": "def place(order):\n    return order\n"}, llm=llm)
    reply = create_app(ws).test_client().post("/api/v1/whiteboard/prompt/run", json={"prompt": "add payments"})
    data = reply.get_json()
    assert reply.status_code == 200, data
    assert data["data"]["commands"] == ['/block add service "payments"'] and data["data"]["summary"] == "Add payments"
    first, second = (json.loads(p) for p in llm.prompts)
    assert any(c["command"] == "/block add" for c in first["command_reference"])
    assert [f["path"] for f in first["code"]["files"]] == ["shop/orders.py"]  # the code is the background context
    assert "/tree" in second["previous_reply_was_rejected"]
    assert "payments" in ws.board.blocks  # applied straight away, no review step


# Input: none
# Output: None
# Processing: check_plan names every invalid command instead of stopping at the first.
# Changed by: Claude
# Date: 2026-11-10
def test_check_plan_reports_all_bad_commands():
    pytest.importorskip("flask")
    from backend.whiteboard.server import check_plan

    summary, commands, problem = check_plan('{"summary": "s", "commands": ["/tree", "/frobnicate x"]}')
    assert commands == [] and "/tree" in problem and "/frobnicate" in problem
    assert check_plan("not json")[2] == "the reply was not JSON"
    assert check_plan('{"summary": "s", "commands": ["/undo"]}')[1:] == (["/undo"], "")
    assert check_plan('{"summary": "Not in the code yet", "commands": []}') == ("Not in the code yet", [], "")


# Input: tmp_path
# Output: None
# Processing: The whiteboard AI only changes the drawing: a plan that would write a file is refused after one retry, nothing changes, and it gets no library code.
# Changed by: Claude Code
# Date: 2026-12-12
def test_whiteboard_ai_never_writes_files(tmp_path):
    pytest.importorskip("flask")
    import json

    from backend.whiteboard.server import create_app
    from whiteboard_helpers import ScriptedLLM

    writes = json.dumps({"summary": "x", "commands": ["/file create shop/payments.py"]})
    llm = ScriptedLLM(writes, writes)
    ws = project(tmp_path, {"shop/orders.py": "def place(order):\n    return order\n"}, llm=llm)
    reply = create_app(ws).test_client().post("/api/v1/whiteboard/prompt/run", json={"prompt": "add payments"})
    data = reply.get_json()
    assert reply.status_code == 422 and "only changes the drawing" in data["error"]["message"]
    assert not (tmp_path / "shop" / "payments.py").exists()
    first, second = (json.loads(p) for p in llm.prompts)
    assert "library_candidates" not in first and "shop/payments.py" in second["previous_reply_was_rejected"]
    assert "only the drawing" in llm.systems[0] and "never write" in llm.systems[0]


# Input: tmp_path
# Output: None
# Processing: When the code does not have what was asked, the AI draws nothing and its summary says why.
# Changed by: Claude Code
# Date: 2026-12-12
def test_whiteboard_ai_can_answer_without_drawing(tmp_path):
    pytest.importorskip("flask")
    import json

    from backend.whiteboard.server import create_app
    from whiteboard_helpers import ScriptedLLM

    llm = ScriptedLLM(json.dumps({"summary": "There is no payments code yet; ask an agent to build it.",
                                  "commands": []}))
    ws = project(tmp_path, {"shop/orders.py": "def place(order):\n    return order\n"}, llm=llm)
    before = set(ws.board.blocks)
    reply = create_app(ws).test_client().post("/api/v1/whiteboard/prompt/run", json={"prompt": "draw payments"})
    data = reply.get_json()["data"]
    assert data["status"] == "unchanged" and data["commands"] == [] and "no payments code" in data["summary"]
    assert set(ws.board.blocks) == before
