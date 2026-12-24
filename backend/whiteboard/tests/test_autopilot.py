"""Autopilot: Atlas plans a task, splits it across agents, shares one brief, retries, asks the person (no network)."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("flask")
pytest.importorskip("anthropic")

from backend.whiteboard.agent_chat import AgentChat
from backend.whiteboard.autopilot import Autopilot, checked_plan
from backend.whiteboard.server import create_app
from whiteboard_helpers import ok, project


class TeamClaude:
    """A stand-in for Claude that answers each worker from its own script (found by the name in its system prompt)."""

    # Input: scripts (dict[str, list[str]])
    # Output: None
    # Processing: Keep each agent's replies, in order, and record every request.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def __init__(self, scripts: dict[str, list[str]]) -> None:
        self.scripts = {name: list(replies) for name, replies in scripts.items()}
        self.requests: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    # Input: **request (Any)
    # Output: SimpleNamespace
    # Processing: Record the request and end the turn with the next reply of the agent it is for.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def create(self, **request) -> SimpleNamespace:
        system = request["system"]
        tail = system[-1]["text"] if isinstance(system, list) else system
        name = next(n for n in self.scripts if f"Your name is {n}." in tail)
        self.requests.append({"agent": name, **request, "messages": list(request["messages"])})
        reply = self.scripts[name].pop(0)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=reply)])


# Input: monkeypatch
# Output: None
# Processing: Pin the provider to Claude so a key in the developer's shell cannot change the path.
# Changed by: Claude Code
# Date: 2026-12-16
@pytest.fixture(autouse=True)
def claude_provider(monkeypatch):
    monkeypatch.setenv("PLOVANE_LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("PLOVANE_AGENT_MODEL", raising=False)
    monkeypatch.setattr("backend.whiteboard.autopilot.POLL_SECONDS", 0.01)


# Input: tmp_path, plan (dict | str), scripts (dict)
# Output: tuple
# Processing: A project with an API and a web folder, a scripted team, and an autopilot whose planner returns the plan.
# Changed by: Claude Code
# Date: 2026-12-16
def setup(tmp_path, plan, scripts):
    ws = project(tmp_path, {"src/api/app.py": "A = 1\n", "web/index.js": "export const a = 1\n"})
    claude = TeamClaude(scripts)
    chat = AgentChat(ws, lock=None, client_factory=lambda: claude)
    plans = [plan] if not isinstance(plan, list) else list(plan)
    pilot = Autopilot(ws, None, chat, planner=lambda prompt: json.dumps(plans.pop(0)) if plans else "")
    http = create_app(ws, chat, autopilot=pilot).test_client()
    pilot.lock = chat.lock
    return ws, claude, pilot, http


# Input: pilot (Autopilot), job_id (str), states (tuple)
# Output: dict
# Processing: Wait until a job reaches one of the states and return its view.
# Changed by: Claude Code
# Date: 2026-12-16
def until(pilot, job_id, states=("done", "failed", "needs_you", "stopped")):
    for _ in range(500):
        view = pilot.status(job_id)
        if view["state"] in states:
            return view
        time.sleep(0.01)
    raise AssertionError(f"job stuck in {pilot.status(job_id)['state']}")


TWO = {"question": None, "workers": [
    {"goal": "Add a /reset route to the API.", "paths": ["src/api"], "after": []},
    {"goal": "Add a reset button that calls /reset.", "paths": ["web"], "after": [0]}]}


# Input: none
# Output: None
# Processing: Check the plan is made safe: at most three workers, overlapping paths run one after another, bad waits dropped, a vague task becomes a question, nothing usable becomes one worker.
# Changed by: Claude Code
# Date: 2026-12-16
def test_checked_plan():
    many = {"workers": [{"goal": f"g{i}", "paths": [f"p{i}"], "after": [5, -1]} for i in range(5)]}
    assert len(checked_plan(many, "t")["workers"]) == 3
    assert all(w["after"] == [] for w in checked_plan(many, "t")["workers"])
    shared = {"workers": [{"goal": "a", "paths": ["src"]}, {"goal": "b", "paths": ["src/api"]}, {"goal": "c", "paths": ["web"]}]}
    assert [w["after"] for w in checked_plan(shared, "t")["workers"]] == [[], [0], []]
    assert checked_plan({"question": "Which page?", "workers": []}, "t") == {"question": "Which page?", "workers": []}
    assert checked_plan(None, "do it")["workers"] == [{"goal": "do it", "paths": [""], "after": [], "context": "main"}]


# Input: tmp_path
# Output: None
# Processing: Check a split job: workers get scoped access, the same cached brief, run in order, hand off, and Atlas reports.
# Changed by: Claude Code
# Date: 2026-12-16
def test_split_job_runs_in_order_with_one_shared_brief(tmp_path):
    ws, claude, pilot, http = setup(tmp_path, TWO, {
        "pilot-1": ["Added POST /reset in src/api/app.py; body {email}."],
        "pilot-2": ["Added the reset button in web/index.js."]})
    started = http.post("/api/v1/whiteboard/autopilot", json={"task": "add password reset"}).get_json()["data"]
    view = until(pilot, started["id"])
    assert view["state"] == "done" and [w["state"] for w in view["workers"]] == ["done", "done"]
    assert "Done in" in view["messages"][-1]["text"] and "pilot-2" in view["messages"][-1]["text"]
    grants = {g["path"]: g["mode"] for g in ws.board.agents["pilot-1"].grants}
    assert grants == {"": "read", "src/api": "read-write"}
    first, second = claude.requests
    assert [first["agent"], second["agent"]] == ["pilot-1", "pilot-2"]  # the web waits for the API
    assert first["system"][:2] == second["system"][:2] and first["system"][1]["cache_control"] == {"type": "ephemeral"}
    assert "pilot-2 (context main): Add a reset button" in first["system"][1]["text"]  # every worker sees the whole team
    assert "pilot-1 finished: Added POST /reset" in second["messages"][0]["content"]


# Input: tmp_path
# Output: None
# Processing: Check a stuck worker is retried once, then Atlas asks the person, and the answer reaches that worker.
# Changed by: Claude Code
# Date: 2026-12-16
def test_stuck_worker_retried_then_person_asked(tmp_path):
    one = {"question": None, "workers": [{"goal": "Connect to the database.", "paths": ["src/api"], "after": []}]}
    ws, claude, pilot, http = setup(tmp_path, one, {"pilot-1": [
        "BLOCKED: I need the database URL.", "BLOCKED: still no database URL.", "Connected using the URL you gave."]})
    job = pilot.start("connect the API to postgres")
    view = until(pilot, job["id"])
    assert view["state"] == "needs_you" and "database URL" in view["question"]["text"]
    assert view["workers"][0]["attempts"] == 1 and "try again" in view["messages"][-2]["text"]
    reply = http.post(f"/api/v1/whiteboard/autopilot/{job['id']}/answer", json={"text": "use DATABASE_URL"})
    assert reply.get_json()["ok"]
    assert until(pilot, job["id"])["state"] == "done"
    assert "The person answered: use DATABASE_URL" in claude.requests[-1]["messages"][-1]["content"]


# Input: tmp_path
# Output: None
# Processing: Check a vague task becomes one question, and the answer starts planning again with it.
# Changed by: Claude Code
# Date: 2026-12-16
def test_vague_task_asks_first(tmp_path):
    plan = [{"question": "Which page should change?", "workers": []},
            {"question": None, "workers": [{"goal": "Restyle the web page.", "paths": ["web"]}]}]
    ws, claude, pilot, http = setup(tmp_path, plan, {"pilot-1": ["Restyled web/index.js."]})
    job = pilot.start("make it nicer")
    assert until(pilot, job["id"])["question"] == {"text": "Which page should change?", "worker": None}
    pilot.answer(job["id"], "the home page")
    view = until(pilot, job["id"], ("done", "failed"))
    assert view["state"] == "done" and "the home page" in view["task"]


# Input: tmp_path
# Output: None
# Processing: Check a job can be stopped, one job runs at a time, and the routes need a task.
# Changed by: Claude Code
# Date: 2026-12-16
def test_stop_and_guards(tmp_path):
    ws, claude, pilot, http = setup(tmp_path, {"question": "Which?", "workers": []}, {})
    assert http.post("/api/v1/whiteboard/autopilot", json={"task": " "}).get_json()["error"]["code"] == "INVALID_ARGS"
    job = pilot.start("something")
    until(pilot, job["id"])
    stopped = http.post(f"/api/v1/whiteboard/autopilot/{job['id']}/stop").get_json()["data"]
    assert stopped["state"] == "stopped"
    assert http.get("/api/v1/whiteboard/autopilot").get_json()["data"]["id"] == job["id"]
    assert http.get("/api/v1/whiteboard/autopilot/nope").get_json()["error"]["code"] == "NOT_FOUND"


# Input: tmp_path
# Output: None
# Processing: Check handoff notes: an agent leaves one, others read it.
# Changed by: Claude Code
# Date: 2026-12-16
def test_handoff_notes(tmp_path):
    ws = project(tmp_path, {"a.py": "A = 1\n"})
    ok(ws, '/note "renamed charge() to capture()"')
    assert ok(ws, "/notes")["notes"] == [{"by": "user", "text": "renamed charge() to capture()"}]
