"""Agent memory: the .plc file, its commands, and the shared prompts agents in one context get."""

from __future__ import annotations

import json

import pytest

from backend.whiteboard import plc
from whiteboard_helpers import project

SAMPLE = """plc 1
plane main "Main memory"
  people sourish
  context backend "Server and payments" at 40,60
    about "Owns the API"
    agents pilot-1, agent-2
    files services, bookswap
    memory "charge() is now capture()" by agent-2
  context web "The web page" at 200,90
    agents agent-1
    memory "the page needs /loans" from backend

plane research "Research drive"
  people sam
  context models at 0,0

shared backend and web "The API both build against"
  memory "dates are ISO 8601 strings" by agent-1

send backend -> web "API changes"
send web -> models

show memory, sends, 3d
"""


# Input: none
# Output: None
# Processing: Check a file reads into planes, contexts, overlaps and sends, and writes back unchanged.
# Changed by: Claude Code
# Date: 2026-12-16
def test_parse_and_round_trip():
    model = plc.parse(SAMPLE)
    assert model["contexts"]["backend"]["agents"] == ["pilot-1", "agent-2"]
    assert model["contexts"]["backend"]["at"] == [40.0, 60.0] and model["contexts"]["models"]["plane"] == "research"
    assert model["contexts"]["web"]["memory"] == [{"text": "the page needs /loans", "from": "backend"}]
    assert model["shared"]["backend+web"]["memory"][0]["text"] == "dates are ISO 8601 strings"
    assert model["sends"][0] == {"from": "backend", "to": "web", "label": "API changes"}
    assert model["planes"]["research"]["people"] == ["sam"] and model["show"] == ["memory", "sends", "3d"]
    text = plc.render(model)
    assert plc.parse(text) == model and plc.render(plc.parse(text)) == text


# Input: none
# Output: None
# Processing: Check broken files are refused with the reason: unknown contexts, an agent in two, overlaps across planes.
# Changed by: Claude Code
# Date: 2026-12-16
def test_bad_files_name_the_problem():
    with pytest.raises(plc.PlcError, match="line 2"):
        plc.parse("plc 1\nshared a and b\n")
    with pytest.raises(plc.PlcError, match="two contexts"):
        plc.parse("plane p\n  context a\n    agents bot\n  context b\n    agents bot\n")
    with pytest.raises(plc.PlcError, match="different planes"):
        plc.parse("plane p\n  context a\nplane q\n  context b\nshared a and b\n")
    with pytest.raises(plc.PlcError, match="does not exist"):
        plc.parse("plane p\n  context a\nsend a -> nowhere\n")
    with pytest.raises(plc.PlcError, match="at X,Y"):
        plc.parse("plane p\n  context a at 5\n")


# Input: none
# Output: None
# Processing: Check squares grow with memory, overlapping squares get a shared block, and pulling them apart drops an empty block but keeps one with memory for the person to settle.
# Changed by: Claude Code
# Date: 2026-12-16
def test_size_and_overlaps_follow_the_squares():
    model = plc.parse(SAMPLE)
    small = plc.rect_of(model, "models")[2]
    for i in range(30):
        plc.remember(model, "models", f"finding number {i} about the training data", "sam")
    assert plc.rect_of(model, "models")[2] > small * 1.5
    assert set(plc.overlaps(model)) == {"backend+web"}
    model["contexts"]["web"]["at"] = [900.0, 90.0]
    report = plc.sync_shared(model)
    assert report["apart"] == ["backend+web"]  # it still holds the ISO dates fact
    plc.resolve_apart(model, "backend+web", "both")
    assert "backend+web" not in model["shared"]
    assert any("ISO 8601" in m["text"] for m in model["contexts"]["backend"]["memory"])
    model["contexts"]["web"]["at"] = [60.0, 80.0]
    assert plc.sync_shared(model)["made"] == ["backend+web"]
    model["contexts"]["web"]["at"] = [900.0, 90.0]
    assert plc.sync_shared(model)["dropped"] == ["backend+web"]  # empty: it just goes


# Input: none
# Output: None
# Processing: Check agents in one context get the same shared parts (so the prompt cache holds them once), an overlap is read by both sides, and an agent in no context gets nothing.
# Changed by: Claude Code
# Date: 2026-12-16
def test_system_parts_are_shared_first():
    model = plc.parse(SAMPLE)
    one, two, web = (plc.system_parts(model, a) for a in ("pilot-1", "agent-2", "agent-1"))
    assert one == two
    assert one[0] == web[0] and "dates are ISO 8601" in one[0]  # saved once, read by both contexts
    assert "charge() is now capture()" in one[1] and "charge()" not in web[1]
    assert "--with CONTEXT" in one[1] and "/send CONTEXT" in one[1]
    assert plc.system_parts(model, "stranger") == ("", "")


# Input: none
# Output: None
# Processing: Check trimming cuts the oldest memory to the budget and keeps the budget; sending lands with its source.
# Changed by: Claude Code
# Date: 2026-12-16
def test_trim_and_send():
    model = plc.parse(SAMPLE)
    for i in range(20):
        plc.remember(model, "web", f"fact {i} " + "x" * 80, "agent-1")
    cut = plc.trim(model, "web", 200)
    assert cut and cut[0]["text"] == "the page needs /loans" and plc.context_tokens(model, "web") <= 200
    plc.remember(model, "web", "newest " + "y" * 80, "agent-1")
    assert plc.context_tokens(model, "web") <= 200 and model["contexts"]["web"]["memory"][-1]["text"].startswith("newest")
    plc.send(model, "web", "models", "the page tracks clicks", "agent-1")
    assert model["contexts"]["models"]["memory"][-1] == {"text": "the page tracks clicks", "by": "agent-1", "from": "web"}
    with pytest.raises(plc.PlcError):
        plc.send(model, "web", "web", "x", "agent-1")


# Input: tmp_path
# Output: None
# Processing: Check the commands end to end: a project starts in one context, people add planes and contexts and drag them, agents remember, recall and send, memory boxes move, and only people restructure.
# Changed by: Claude Code
# Date: 2026-12-16
def test_commands(tmp_path):
    ws = project(tmp_path, {})
    for name in ("builder", "painter"):
        assert ws.command(f"/agent add {name}")["ok"]
    shown = ws.command("/planes")["data"]["result"]
    assert not shown["exists"] and shown["graph"]["contexts"][0]["agents"] == ["builder", "painter"]
    assert ws.command('/remember "use UTC everywhere"', actor="builder")["ok"]
    assert (tmp_path / ".plovane" / "context.plc").is_file()
    added = ws.command('/context new web --label "The web page" --agents painter')
    assert added["ok"] and added["data"]["result"]["overlaps"]["made"] == []  # placed clear of the others
    moved = ws.execute("context.layout", {"at": {"web": [120, 90]}})["data"]["result"]
    assert moved["overlaps"]["made"] == ["project+web"]
    assert ws.command('/remember "routes return JSON" --with project', actor="painter")["ok"]
    sent = ws.command('/send project "the page needs /loans"', actor="painter")
    assert sent["ok"] and sent["data"]["result"]["from"] == "web"
    recall = ws.command("/recall", actor="builder")["data"]["result"]
    assert [m["text"] for m in recall["memory"]] == ["use UTC everywhere", "the page needs /loans"]
    assert recall["shared"]["project+web"][0]["text"] == "routes return JSON"
    assert ws.execute("context.move", {"source": "project+web", "index": 0, "target": "web"})["ok"]
    assert ws.execute("context.forget", {"source": "project", "index": 0})["ok"]
    archived = (tmp_path / ".plovane" / plc.ARCHIVE).read_text().splitlines()
    assert json.loads(archived[-1])["text"] == "use UTC everywhere"
    denied = ws.command("/plane add rogue", actor="builder")
    assert not denied["ok"] and denied["error"]["code"] == "FORBIDDEN"
    assert ws.command('/plane add research --label "Research drive"')["ok"]
    across = ws.execute("context.layout", {"planes": {"web": "research"}})["data"]["result"]
    assert [c["plane"] for c in across["graph"]["contexts"] if c["id"] == "web"] == ["research"]
    bad = ws.execute("context.save", {"text": "plane p\n  context a\n    agents x\n  context b\n    agents x\n"})
    assert not bad["ok"] and "two contexts" in bad["error"]["message"]


# Input: tmp_path
# Output: None
# Processing: Check agents in one context get its memory in a cached system block, shared between them.
# Changed by: Claude Code
# Date: 2026-12-16
def test_agent_prompt_uses_the_context(tmp_path):
    import threading

    from backend.whiteboard.agent_chat import AgentChat, Conversation

    ws = project(tmp_path, {})
    for name in ("builder", "painter"):
        assert ws.command(f"/agent add {name}")["ok"]
    assert ws.command('/remember "use UTC everywhere"', actor="builder")["ok"]
    chat = AgentChat(ws, threading.RLock())
    one, two = chat._system(Conversation("builder")), chat._system(Conversation("painter"))
    assert one[:2] == two[:2] and one[1]["cache_control"] == {"type": "ephemeral"}
    assert "use UTC everywhere" in one[1]["text"] and one[2]["text"].startswith("Your name is builder.")


# Input: tmp_path (Path)
# Output: None
# Processing: Squares that overlap in a hand-edited file show a shared block, and memory can be saved there.
# Changed by: Claude Code
# Date: 2026-12-16
def test_hand_edited_overlap_gets_a_shared_block(tmp_path):
    from backend.whiteboard.ops import contexts
    (tmp_path / ".plovane").mkdir()
    (tmp_path / ".plovane" / plc.FILE).write_text(
        "plane main\n  context a at 0,0\n    agents agent-1\n  context b at 100,100\n    agents agent-2\n")

    class Ctx:
        root = tmp_path
        actor = "agent-1"
    model, _ = contexts.model_of(Ctx())
    assert "a+b" in model["shared"]
    assert [s["key"] for s in plc.graph(model, [])["shared"]] == ["a+b"]
