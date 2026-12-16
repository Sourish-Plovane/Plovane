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


# Input: monkeypatch
# Output: dict
# Processing: Stand-ins for the web: GitHub code search finds a function in one file and a package for retries, Hugging Face a model, and adding a file to the library is recorded.
# Changed by: Claude Code
# Date: 2026-12-14
def fake_web(monkeypatch, sources_path):
    from ml.ingest import code_search

    calls = {"added": [], "searched": []}

    # Input: query (str), language (str | None), **_ (Any)
    # Output: dict
    # Processing: Pretend code search: a slug function, or the tenacity package for retries.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def find_code(query, language=None, **_):
        calls["searched"].append(query)
        if "retry" in query:
            return {"searched": [f"github code: {query}"], "found": [], "refused": [],
                    "packages": [{"package": "pypi:tenacity", "install": "pip install tenacity", "license": "Apache-2.0",
                                  "about": "Retry code until it succeeds", "url": "https://pypi.org/project/tenacity/"}]}
        if "slug" in query:
            return {"searched": [f"github code: {query}"], "refused": [], "packages": [], "found": [{
                "repo": "me/slugs", "path": "slugs/make.py", "commit": "b" * 40, "license": "MIT", "stars": 80,
                "function": {"name": "make_slug", "fit": 0.9, "lines": [1, 4], "signature": "(text)", "doc": ""},
                "url": "https://github.com/me/slugs/blob/" + "b" * 40 + "/slugs/make.py#L1-L4", "score": 1.0}]}
        return {"searched": [f"github code: {query}"], "found": [], "refused": [], "packages": []}

    # Input: specs (list[str]), only_paths (list[str] | None), **_ (Any)
    # Output: dict
    # Processing: Pretend to add one file of a repository to the library.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def add(specs, only_paths=None, **_):
        calls["added"].append((specs, only_paths))
        return {"added": 1, "sources": [{"spec": s, "status": "added", "url": "https://github.com/me/slugs",
                                         "license": "MIT", "entries": 1} for s in specs]}

    monkeypatch.setattr(code_search, "find_code", find_code)
    monkeypatch.setattr(code_search, "find_models", lambda query, **_: [
        {"model": "facebook/bart-large-cnn", "task": "summarization", "license": "mit", "downloads": 1,
         "url": "https://huggingface.co/facebook/bart-large-cnn", "use": 'pipeline("summarization", ...)'}])
    monkeypatch.setattr(grow, "add", add)
    monkeypatch.setattr(grow, "SOURCES", sources_path)
    monkeypatch.setattr(library_ops, "_found_online", {})
    monkeypatch.setattr(connectors, "discover", lambda *a, **k: [])
    return calls


# Input: tmp_path, monkeypatch
# Output: None
# Processing: /discover offers the package people use, and adds only the file a code search found (not its whole repository) so /insert can use it.
# Changed by: Claude Code
# Date: 2026-12-14
def test_discover_offers_packages_and_adds_only_the_found_file(tmp_path, monkeypatch):
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps({"sources": []}))
    calls = fake_web(monkeypatch, sources)
    (tmp_path / "p").mkdir()
    ws = project(tmp_path / "p")
    retry = ok(ws, '/discover "retry a failing call" --language python')
    assert retry["packages"][0]["install"] == "pip install tenacity" and calls["added"] == []
    slug = ok(ws, '/discover "make a slug" --language python')
    assert calls["added"] == [(["github:me/slugs"], ["slugs/make.py"])]
    assert slug["functions"][0]["function"] == "make_slug" and slug["added"][0]["entries"] == 1


# Input: tmp_path, monkeypatch
# Output: None
# Processing: /compose plans every piece from reusable parts: a package to install, a model for an AI task, a function found online, and "write" when nothing fits; it counts as a library search.
# Changed by: Claude Code
# Date: 2026-12-14
def test_compose_plans_a_project_from_reusable_parts(tmp_path, monkeypatch):
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps({"sources": []}))
    calls = fake_web(monkeypatch, sources)
    (tmp_path / "p").mkdir()
    ws = project(tmp_path / "p", {"src/a.py": "A = 1\n"})
    ok(ws, "/agent add builder")
    ok(ws, "/agent grant builder src --mode read-write", confirm=True)
    result = ok(ws, '/compose "retry failed calls; summarize book reviews; draw a zebra pattern" --language python',
                actor="builder")
    plan = {row["piece"]: row["use"] for row in result["plan"]}
    assert plan["retry failed calls"]["install"] == "pip install tenacity"
    assert plan["summarize book reviews"]["model"] == "facebook/bart-large-cnn"
    assert plan["draw a zebra pattern"]["how"] == "write"
    assert result["steps"][0] == "pip install tenacity" and result["summary"]["write"] == 1
    assert calls["searched"] == ["retry failed calls", "summarize book reviews", "draw a zebra pattern"]
    ok(ws, "/file create src/app.py", actor="builder")  # /compose counts as searching
    assert ws.command('/compose ""')["error"]["code"] == "INVALID_ARGS"
