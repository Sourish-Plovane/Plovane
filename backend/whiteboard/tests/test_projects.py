"""The projects library: each person's projects on this computer, and the shared boards they belong to."""

from __future__ import annotations

import os
import stat
import threading
from pathlib import Path

import pytest

from backend.whiteboard.collab import CollabError, FakeStore, SupabaseStore
from backend.whiteboard.projects import LOCAL, MAX_PROJECTS, ProjectBook
from whiteboard_helpers import project

ALICE = {"id": "usr_alice", "email": "alice@example.com"}
BOB = {"id": "usr_bob", "email": "bob@example.com"}
EVE = {"id": "usr_eve", "email": "eve@example.com"}
PERSON = "person-token-for-test"
AUTH = {"Authorization": f"Bearer {PERSON}"}


# Input: tmp_path (Path), name (str), store (FakeStore | None), who (list[dict | None])
# Output: tuple
# Processing: One project with its server; who[0] is the signed-in person (None: nobody), changeable by the test.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def server(tmp_path: Path, name: str, store: FakeStore | None, who: list):
    from backend.whiteboard.server import create_app

    root = tmp_path / name
    root.mkdir()
    ws = project(root, {"src/app.py": "def run():\n    return 1\n"})
    app = create_app(ws, person_token=PERSON, lock=threading.RLock())
    collab = app.config["plovane_collab"]
    collab.store, collab.why = store, ("" if store else "Sharing is not set up")
    collab.user_fn = lambda: dict(who[0], jwt=None) if who[0] else None
    app.config["plovane_projects"].path = tmp_path / "home" / "projects.json"
    return ws, app.test_client()


# Input: client (Any), path (str), json (dict | None), headers (dict | None)
# Output: dict
# Processing: GET (no json) or POST a route and return the envelope.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def call(client, path: str, json: dict | None = None, headers: dict | None = None) -> dict:
    h = headers if headers is not None else AUTH
    reply = client.get(path, headers=h) if json is None else client.post(path, headers=h, json=json)
    return reply.get_json()


# ---------------------------------------------------------------- the book itself

# Input: tmp_path (Path)
# Output: None
# Processing: Lists are per person, newest first, re-opening moves a project up, forget drops only that one.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_book_keeps_each_person_apart(tmp_path: Path) -> None:
    clock = [100.0]
    book = ProjectBook(tmp_path / "projects.json", clock=lambda: clock[0])
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    book.record("user:a", one)
    clock[0] += 1
    book.record("user:a", two)
    clock[0] += 1
    book.record("user:b", two)
    assert [r["name"] for r in book.list("user:a")] == ["two", "one"]
    assert [r["name"] for r in book.list("user:b")] == ["two"]
    assert book.list(LOCAL) == []
    clock[0] += 1
    book.record("user:a", one)
    assert [r["name"] for r in book.list("user:a")] == ["one", "two"]
    assert book.forget("user:a", str(two.resolve())) is True
    assert book.forget("user:a", str(two.resolve())) is False
    assert [r["name"] for r in book.list("user:a")] == ["one"]
    assert [r["name"] for r in book.list("user:b")] == ["two"]
    assert stat.S_IMODE(os.stat(tmp_path / "projects.json").st_mode) == 0o600


# Input: tmp_path (Path)
# Output: None
# Processing: A deleted folder stays listed but says it is gone; the list is capped, oldest dropped.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_book_marks_missing_folders_and_caps(tmp_path: Path) -> None:
    clock = [0.0]
    book = ProjectBook(tmp_path / "projects.json", clock=lambda: clock[0])
    for i in range(MAX_PROJECTS + 3):
        clock[0] += 1
        book.record("user:a", tmp_path / f"p{i}")
    rows = book.list("user:a")
    assert len(rows) == MAX_PROJECTS
    assert rows[0]["name"] == f"p{MAX_PROJECTS + 2}" and rows[-1]["name"] == "p3"
    assert rows[0]["exists"] is False


# Input: tmp_path (Path)
# Output: None
# Processing: A broken file reads as empty instead of failing.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_book_survives_a_broken_file(tmp_path: Path) -> None:
    path = tmp_path / "projects.json"
    path.write_text("{not json")
    book = ProjectBook(path)
    assert book.list("user:a") == []
    book.record("user:a", tmp_path)
    assert len(book.list("user:a")) == 1


# ---------------------------------------------------------------- routes

# Input: tmp_path (Path)
# Output: None
# Processing: Opening a project records it for whoever is signed in; another person never sees it.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_projects_route_is_per_person(tmp_path: Path) -> None:
    who: list = [ALICE]
    _, alpha = server(tmp_path, "alpha", None, who)
    _, beta = server(tmp_path, "beta", None, who)
    assert call(beta, "/api/v1/whiteboard/projects")["ok"]
    data = call(alpha, "/api/v1/whiteboard/projects")["data"]
    assert [p["name"] for p in data["projects"]] == ["alpha", "beta"]
    assert [p["current"] for p in data["projects"]] == [True, False]
    assert data["user"]["email"] == "alice@example.com"
    assert data["projects"][0]["whiteboards"] == 1 and data["projects"][0]["exists"] is True

    who[0] = BOB
    data = call(beta, "/api/v1/whiteboard/projects")["data"]
    assert [p["name"] for p in data["projects"]] == ["beta"]

    who[0] = None  # nobody signed in: the local list, separate from both
    data = call(alpha, "/api/v1/whiteboard/projects")["data"]
    assert [p["name"] for p in data["projects"]] == ["alpha"] and data["user"] is None


# Input: tmp_path (Path)
# Output: None
# Processing: Forget takes a project off the list only; the folder stays.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_forget_route(tmp_path: Path) -> None:
    who: list = [ALICE]
    _, alpha = server(tmp_path, "alpha", None, who)
    ws_b, beta = server(tmp_path, "beta", None, who)
    call(beta, "/api/v1/whiteboard/projects")
    reply = call(alpha, "/api/v1/whiteboard/projects/forget", {"path": str(ws_b.root.resolve())})
    assert reply["data"] == {"forgot": True}
    assert [p["name"] for p in call(alpha, "/api/v1/whiteboard/projects")["data"]["projects"]] == ["alpha"]
    assert ws_b.root.is_dir()
    assert call(alpha, "/api/v1/whiteboard/projects/forget", {})["error"]["code"] == "INVALID_ARGS"


# Input: tmp_path (Path)
# Output: None
# Processing: An agent (not the person) cannot read or change the list.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_agents_cannot_read_the_library(tmp_path: Path) -> None:
    _, alpha = server(tmp_path, "alpha", None, [ALICE])
    token = call(alpha, "/api/v1/whiteboard/agents/claude/token", {"access": "read-write"})["data"]["token"]
    agent = {"Authorization": f"Bearer {token}"}
    assert alpha.get("/api/v1/whiteboard/projects", headers=agent).status_code == 403
    assert alpha.post("/api/v1/whiteboard/projects/forget", json={"path": "/x"}, headers=agent).status_code == 403
    assert not (tmp_path / "home" / "projects.json").exists()


# ---------------------------------------------------------------- shared boards

# Input: none
# Output: None
# Processing: my_boards lists only the caller's boards, with their role, head count, newest change first.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_fake_store_lists_my_boards() -> None:
    clock = [1000.0]
    store = FakeStore(clock=lambda: clock[0])
    first = store.create_board(ALICE, "demo", "First", {"blocks": {}, "arrows": {}})["id"]
    clock[0] += 10
    second = store.create_board(ALICE, "demo", "Second", {"blocks": {}, "arrows": {}})["id"]
    store.accept_invite(BOB, store.create_invite(ALICE, first, "viewer", 1)["token"])
    clock[0] += 10
    store.push(ALICE, first, [{"kind": "block", "id": "a", "field": "name", "value": "x", "v": 1}])
    mine = store.my_boards(ALICE)
    assert [b["board_id"] for b in mine] == [first, second]
    assert mine[0]["people"] == 2 and mine[0]["role"] == "owner" and mine[0]["updated_at"].startswith("1970-01-01T00:")
    assert [(b["title"], b["role"]) for b in store.my_boards(BOB)] == [("First", "viewer")]
    assert store.my_boards(EVE) == []
    with pytest.raises(CollabError):
        store.my_boards({})


# Input: none
# Output: None
# Processing: SupabaseStore asks for the caller's memberships with their boards, then the head counts, as the caller.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_supabase_store_lists_my_boards() -> None:
    seen: list[tuple[str, str, dict]] = []

    # Input: method (str), url (str), headers (dict), body (Any)
    # Output: tuple[int, Any]
    # Processing: Answer like PostgREST: memberships with boards, then member rows.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def transport(method, url, headers, body):
        seen.append((method, url, headers))
        if "select=role,boards" in url:
            return 200, [{"role": "editor", "boards": {"id": "b1", "title": "One", "project_name": "p",
                                                         "updated_at": "2026-12-01T00:00:00+00:00"}},
                         {"role": "owner", "boards": {"id": "b2", "title": "Two", "project_name": "p",
                                                        "updated_at": "2026-12-20T00:00:00+00:00"}},
                         {"role": "viewer", "boards": None}]
        return 200, [{"board_id": "b1"}, {"board_id": "b1"}, {"board_id": "b2"}]

    store = SupabaseStore("https://example.supabase.co", "anon", transport=transport)
    rows = store.my_boards({"id": "u1", "email": "u@example.com", "jwt": "user-jwt"})
    assert [(r["board_id"], r["role"], r["people"]) for r in rows] == [("b2", "owner", 1), ("b1", "editor", 2)]
    assert "user_id=eq.u1" in seen[0][1] and "board_id=in.(b1,b2)" in seen[1][1]
    assert all(h["Authorization"] == "Bearer user-jwt" and h["apikey"] == "anon" for _, _, h in seen)


# Input: tmp_path (Path)
# Output: None
# Processing: The library lists a member's boards; Open brings one into this project without an invite, once.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_open_a_shared_board_from_the_library(tmp_path: Path) -> None:
    store = FakeStore()
    board = store.create_board(ALICE, "demo", "Team plan", {"blocks": {"a": {"id": "a", "name": "Auth"}}, "arrows": {}})
    store.accept_invite(BOB, store.create_invite(ALICE, board["id"], "editor", 1)["token"])
    ws, bob = server(tmp_path, "bob", store, [BOB])

    listed = call(bob, "/api/v1/whiteboard/collab/boards")["data"]
    assert [(b["title"], b["role"], b["file"]) for b in listed["boards"]] == [("Team plan", "editor", None)]

    opened = call(bob, "/api/v1/whiteboard/collab/open", {"board_id": board["id"]})["data"]
    assert opened["role"] == "editor" and opened["file"].startswith("shared/team-plan-")
    assert (ws.root / opened["file"]).is_file()
    again = call(bob, "/api/v1/whiteboard/collab/open", {"board_id": board["id"]})["data"]
    assert again["file"] == opened["file"]
    listed = call(bob, "/api/v1/whiteboard/collab/boards")["data"]
    assert listed["boards"][0]["file"] == opened["file"]

    projects = call(bob, "/api/v1/whiteboard/projects")["data"]["projects"]
    assert projects[0]["shared_board_ids"] == [board["id"]] and projects[0]["whiteboards"] == 2


# Input: tmp_path (Path)
# Output: None
# Processing: Someone who is not a member cannot open the board by its id; bad ids and signed-out callers are refused.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_outsider_cannot_open_a_board(tmp_path: Path) -> None:
    store = FakeStore()
    board = store.create_board(ALICE, "demo", "Private", {"blocks": {}, "arrows": {}})
    who: list = [EVE]
    ws, eve = server(tmp_path, "eve", store, who)
    assert call(eve, "/api/v1/whiteboard/collab/boards")["data"]["boards"] == []
    assert call(eve, "/api/v1/whiteboard/collab/open", {"board_id": board["id"]})["error"]["code"] == "NOT_FOUND"
    assert not (ws.root / "shared").exists()
    assert call(eve, "/api/v1/whiteboard/collab/open", {"board_id": "../x"})["error"]["code"] == "INVALID_ARGS"
    who[0] = None
    assert call(eve, "/api/v1/whiteboard/collab/boards")["error"]["code"] == "UNAUTHENTICATED"
