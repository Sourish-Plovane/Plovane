"""Agents reuse code first: they search the library before writing, and /discover
finds open-source code on GitHub and Hugging Face when the library has nothing."""

from __future__ import annotations

import json

from ml.ingest import connectors
from ml.ingest import library as grow
from ml.ingest.connectors import Found, Source
from backend.whiteboard.ops import library as library_ops
from whiteboard_helpers import ok, project


# Input: tmp_path
# Output: None
# Processing: An agent cannot create a file until it has searched the library; after a /rank it can, and a person never has to.
# Changed by: Claude Code
# Date: 2026-12-12
def test_agents_search_the_library_before_creating_files(tmp_path):
    ws = project(tmp_path, {"src/a.py": "A = 1\n"})
    ok(ws, "/agent add builder")
    ok(ws, "/agent grant builder src --mode read-write", confirm=True)
    reply = ws.command("/file create src/streaks.py", actor="builder")
    assert reply["error"]["code"] == "LIBRARY_FIRST" and "/discover" in reply["error"]["message"]
    assert not (tmp_path / "src/streaks.py").exists()
    ok(ws, '/rank "count consecutive days" --k 3', actor="builder")
    ok(ws, "/file create src/streaks.py", actor="builder")
    ok(ws, "/file create src/person.py")  # a person writes without searching


# Input: tmp_path, monkeypatch
# Output: None
# Processing: /discover searches GitHub, adds the first eligible source not in the library, ranks with its entries first, and counts as a library search.
# Changed by: Claude Code
# Date: 2026-12-12
def test_discover_adds_open_source_code_and_ranks_it(tmp_path, monkeypatch):
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps({"sources": [{"repo": "old/known"}]}))
    monkeypatch.setattr(grow, "SOURCES", sources)
    monkeypatch.setattr(library_ops, "_found_online", {})
    searches, added = [], []

    # Input: where (str), query (str), language (str | None), limit (int), kind (str), fetch_json (Any)
    # Output: list[Found]
    # Processing: Pretend GitHub search: a known source, a GPL one and a new MIT one.
    # Changed by: Claude Code
    # Date: 2026-12-12
    def discover(where, query, *, language=None, limit=10, **_):
        searches.append((where, query, language))
        return [Found(Source("github", "old", "known"), eligible=True, license="MIT"),
                Found(Source("github", "gpl", "lib"), eligible=False, license="GPL-3.0"),
                Found(Source("github", "fresh", "streaks"), eligible=True, license="MIT")]

    # Input: specs (list[str]), kwargs (Any)
    # Output: dict
    # Processing: Pretend to add the sources, as ml.ingest.library.add reports it.
    # Changed by: Claude Code
    # Date: 2026-12-12
    def add(specs, **_):
        added.extend(specs)
        return {"added": 4, "sources": [{"spec": s, "status": "added", "url": "https://github.com/fresh/streaks",
                                         "license": "MIT", "entries": 4} for s in specs]}

    monkeypatch.setattr(connectors, "discover", discover)
    monkeypatch.setattr(grow, "add", add)
    (tmp_path / "p").mkdir()
    ws = project(tmp_path / "p", {"src/a.py": "A = 1\n"})
    ok(ws, "/agent add builder")
    ok(ws, "/agent grant builder src --mode read-write", confirm=True)
    result = ok(ws, '/discover "count consecutive days" --language python', actor="builder")
    assert searches[0] == ("github", "count consecutive days", "python")
    assert added == ["github:fresh/streaks"]  # not the known source, not the GPL one
    assert result["added"][0]["url"] == "https://github.com/fresh/streaks"
    assert "recommendations" in result
    ok(ws, "/file create src/streaks.py", actor="builder")  # /discover counts as searching
    ok(ws, '/discover "count consecutive days" --language python', actor="builder")
    assert len(added) == 1  # the same search within ten minutes is not repeated


# Input: tmp_path, monkeypatch
# Output: None
# Processing: When GitHub has nothing eligible, /discover tries shorter queries, then Hugging Face, and says nothing was added.
# Changed by: Claude Code
# Date: 2026-12-12
def test_discover_falls_back_to_hugging_face(tmp_path, monkeypatch):
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps({"sources": []}))
    monkeypatch.setattr(grow, "SOURCES", sources)
    monkeypatch.setattr(library_ops, "_found_online", {})
    hosts = []
    monkeypatch.setattr(connectors, "discover", lambda where, query, **_: hosts.append(where) or [])
    (tmp_path / "p").mkdir()
    ws = project(tmp_path / "p")
    reply = ws.command('/discover "parse receipts from photos"')
    assert reply["ok"] and reply["data"]["result"]["added"] == []
    assert hosts[0] == "github" and "huggingface" in hosts
    assert any("write the code yourself" in note for note in reply["data"].get("notes", []))
