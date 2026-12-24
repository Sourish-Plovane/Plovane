"""Shared whiteboards (collab.py): roles, invites, merging, routes, and the SQL's safety rules."""

from __future__ import annotations

import re
import threading
from pathlib import Path

import pytest

from backend.whiteboard import collab as C
from backend.whiteboard.collab import CollabError, FakeStore, apply_ops, diff, extract, fold
from whiteboard_helpers import ok, project

ALICE = {"id": "usr_alice", "email": "alice@example.com"}
BOB = {"id": "usr_bob", "email": "bob@example.com"}
EVE = {"id": "usr_eve", "email": "eve@example.com"}
PERSON = "person-token-for-test"
SQL = Path(__file__).resolve().parents[3] / "supabase" / "collab.sql"


# Input: none
# Output: tuple[FakeStore, list[float], str]
# Processing: A fake store on a movable clock with one board Alice owns.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def shared_board() -> tuple[FakeStore, list[float], str]:
    clock = [1000.0]
    store = FakeStore(clock=lambda: clock[0])
    board = store.create_board(ALICE, "demo", "Demo", {"blocks": {}, "arrows": {}})
    return store, clock, board["id"]


# Input: store (FakeStore), board_id (str), user (dict), role (str)
# Output: None
# Processing: Owner invites a person with a role and they accept.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def add(store: FakeStore, board_id: str, user: dict, role: str) -> None:
    token = store.create_invite(ALICE, board_id, role, 1)["token"]
    assert store.accept_invite(user, token) == {"board_id": board_id, "role": role}


# ---------------------------------------------------------------- permissions

# Input: none
# Output: None
# Processing: A viewer reads but cannot push or compact; an editor can push.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_viewer_cannot_write_editor_can() -> None:
    store, _, bid = shared_board()
    add(store, bid, BOB, "viewer")
    add(store, bid, EVE, "editor")
    op = [{"t": "blocks", "id": "a", "f": "x", "v": 1, "base": 0}]
    with pytest.raises(CollabError) as err:
        store.push(BOB, bid, op)
    assert err.value.code == "FORBIDDEN"
    with pytest.raises(CollabError):
        store.compact(BOB, bid, {}, 1)
    assert store.push(EVE, bid, op) == 1
    assert [e["seq"] for e in store.pull(BOB, bid, 0)] == [1]


# Input: none
# Output: None
# Processing: Someone who is not a member cannot read the board, its events, members or presence.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_non_member_cannot_read() -> None:
    store, _, bid = shared_board()
    for call in (lambda: store.get_board(EVE, bid), lambda: store.pull(EVE, bid, 0),
                 lambda: store.members(EVE, bid), lambda: store.heartbeat(EVE, bid, {})):
        with pytest.raises(CollabError) as err:
            call()
        assert err.value.code == "NOT_FOUND"
    with pytest.raises(CollabError) as err:
        store.get_board(None, bid)
    assert err.value.code == "UNAUTHENTICATED"


# Input: none
# Output: None
# Processing: Expired, used, unknown and malformed invites are refused; only the hash of a token is stored.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_expired_and_used_invites_rejected() -> None:
    store, clock, bid = shared_board()
    late = store.create_invite(ALICE, bid, "editor", 1)["token"]
    once = store.create_invite(ALICE, bid, "viewer", 1)["token"]
    assert late not in str(store.data["invites"]) and C.token_hash(late) in store.data["invites"]
    store.accept_invite(BOB, once)
    with pytest.raises(CollabError, match="already used"):
        store.accept_invite(EVE, once)
    clock[0] += 86400 + 1
    with pytest.raises(CollabError, match="expired"):
        store.accept_invite(EVE, late)
    with pytest.raises(CollabError, match="not valid"):
        store.accept_invite(EVE, "x" * 43)
    with pytest.raises(CollabError):
        C.token_from("not a link")
    assert C.token_from("http://127.0.0.1:8700/whiteboard#join=" + "a" * 43) == "a" * 43
    for bad_role, days in (("owner", 1), ("editor", 0), ("viewer", 31)):
        with pytest.raises(CollabError):
            store.create_invite(ALICE, bid, bad_role, days)


# Input: none
# Output: None
# Processing: Only the owner invites, changes roles and removes; members may leave; the owner cannot be removed.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_owner_only_member_changes() -> None:
    store, _, bid = shared_board()
    add(store, bid, BOB, "editor")
    add(store, bid, EVE, "viewer")
    for call in (lambda: store.create_invite(BOB, bid, "viewer", 1), lambda: store.set_role(BOB, bid, EVE["id"], "editor"),
                 lambda: store.remove_member(BOB, bid, EVE["id"]), lambda: store.remove_member(BOB, bid, ALICE["id"])):
        with pytest.raises(CollabError) as err:
            call()
        assert err.value.code == "FORBIDDEN"
    with pytest.raises(CollabError):
        store.set_role(ALICE, bid, ALICE["id"], "viewer")  # the owner stays owner
    assert store.set_role(ALICE, bid, EVE["id"], "editor")["role"] == "editor"
    store.remove_member(BOB, bid, BOB["id"])  # leaving
    store.remove_member(ALICE, bid, EVE["id"])
    assert [m["user_id"] for m in store.members(ALICE, bid)] == [ALICE["id"]]
    with pytest.raises(CollabError) as err:
        store.pull(EVE, bid, 0)
    assert err.value.code == "NOT_FOUND"


# Input: none
# Output: None
# Processing: Presence lists people seen in the last PRESENCE_SECONDS with their own colour.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_presence_expires() -> None:
    store, clock, bid = shared_board()
    add(store, bid, BOB, "viewer")
    store.heartbeat(ALICE, bid, {"cursor": {"x": 1, "y": 2}, "selected": "auth"})
    here = store.heartbeat(BOB, bid, {})
    assert {p["user_id"] for p in here} == {ALICE["id"], BOB["id"]}
    assert next(p for p in here if p["user_id"] == ALICE["id"])["selected"] == "auth"
    clock[0] += C.PRESENCE_SECONDS + 1
    assert [p["user_id"] for p in store.heartbeat(BOB, bid, {})] == [BOB["id"]]


# Input: tmp_path (Path)
# Output: None
# Processing: The file store gives two processes (here two instances) the same boards.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_file_store_shared_between_instances(tmp_path: Path) -> None:
    one, two = C.FileStore(tmp_path / "s.json"), C.FileStore(tmp_path / "s.json")
    bid = one.create_board(ALICE, "p", "t", {})["id"]
    token = one.create_invite(ALICE, bid, "editor", 1)["token"]
    assert two.accept_invite(BOB, token)["role"] == "editor"
    assert two.push(BOB, bid, [{"t": "blocks", "id": "a", "f": WHOLE_FIELD, "v": {"id": "a"}, "base": 0}]) == 1
    assert one.pull(ALICE, bid, 0)[0]["user_id"] == BOB["id"]


WHOLE_FIELD = C.WHOLE


# ---------------------------------------------------------------- merging

BASE = {"blocks": {"a": {"id": "a", "x": 0, "y": 0, "name": "A"}, "b": {"id": "b", "x": 5, "y": 5, "name": "B"}},
        "arrows": {}, "_v": {}}


# Input: none
# Output: None
# Processing: Two people edit different blocks (and different fields of one block) at once: nothing is lost.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_concurrent_edits_to_different_blocks_both_kept() -> None:
    mine, theirs = extract(BASE), extract(BASE)
    mine["blocks"]["a"]["x"] = 100
    mine["blocks"]["b"]["name"] = "Bee"
    theirs["blocks"]["b"]["y"] = 50
    theirs["blocks"]["c"] = {"id": "c", "x": 9, "y": 9, "name": "C"}
    events = [{"seq": 1, "user_id": "me", "ops": diff(BASE, mine)},
              {"seq": 2, "user_id": "them", "ops": diff(BASE, theirs)}]
    merged, lost = fold(BASE, events)
    assert merged["blocks"]["a"]["x"] == 100 and merged["blocks"]["b"] == {"id": "b", "x": 5, "y": 50, "name": "Bee"}
    assert "c" in merged["blocks"] and lost == []
    # Folding in either seq order from either side gives the same board.
    again, _ = fold(BASE, list(reversed(events)))
    assert extract(again) == extract(merged)


# Input: none
# Output: None
# Processing: Both change one field from the same version: the later seq wins and the overwrite is reported.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_same_field_last_writer_wins_with_versions() -> None:
    mine, theirs = extract(BASE), extract(BASE)
    mine["blocks"]["a"]["name"] = "Mine"
    theirs["blocks"]["a"]["name"] = "Theirs"
    merged, lost = fold(BASE, [{"seq": 1, "user_id": "me", "ops": diff(BASE, mine)},
                               {"seq": 2, "user_id": "them", "ops": diff(BASE, theirs)}])
    assert merged["blocks"]["a"]["name"] == "Theirs"
    assert merged["_v"]["blocks/a/name"] == 2 and len(lost) == 1
    # An edit made after seeing the newer version is not an overwrite.
    later = extract(merged)
    later["blocks"]["a"]["name"] = "Final"
    _, lost2 = fold(merged, [{"seq": 3, "user_id": "me", "ops": diff(merged, later)}])
    assert lost2 == []


# Input: none
# Output: None
# Processing: A delete wins over a later field edit of the same block; re-adding brings it back whole.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_delete_and_edit() -> None:
    gone, moved = extract(BASE), extract(BASE)
    del gone["blocks"]["a"]
    moved["blocks"]["a"]["x"] = 7
    merged, _ = fold(BASE, [{"seq": 1, "user_id": "x", "ops": diff(BASE, gone)},
                            {"seq": 2, "user_id": "y", "ops": diff(BASE, moved)}])
    assert "a" not in merged["blocks"]
    state = {"blocks": {}, "arrows": {}, "_v": {}}
    apply_ops(state, [{"t": "blocks", "id": "z", "f": "*", "v": {"id": "z"}}, {"t": "bogus", "id": 1}])
    assert state["blocks"] == {"z": {"id": "z"}}
    assert C.describe_ops(diff(BASE, moved)) == "moved a"


# ---------------------------------------------------------------- routes

# Input: tmp_path (Path), store (FakeStore), user (dict), name (str)
# Output: tuple
# Processing: One person's own Plovane: a project, its server and a client, using the shared store.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def person_app(tmp_path: Path, store: FakeStore, user: dict, name: str):
    from backend.whiteboard.server import create_app

    root = tmp_path / name
    root.mkdir()
    ws = project(root, {"src/app.py": "def run():\n    return 1\n"})
    app = create_app(ws, person_token=PERSON, lock=threading.RLock())
    collab = app.config["plovane_collab"]
    collab.store, collab.why, collab.user_fn = store, "", lambda: dict(user, jwt=None)
    return ws, app.test_client(), {"Authorization": f"Bearer {PERSON}"}


# Input: client (Any), headers (dict), method (str), path (str), board (str | None), json (dict | None)
# Output: tuple[int, dict]
# Processing: Call a collab route and return the status and envelope.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def call(client, headers, method, path, board=None, json=None):
    h = dict(headers, **({"X-Plovane-Board": board} if board else {}))
    reply = client.open(f"/api/v1/whiteboard/collab/{path}", method=method, headers=h, json=json or {})
    return reply.status_code, reply.get_json()


# Input: tmp_path (Path)
# Output: None
# Processing: Share, invite, join, edit on both sides, presence, roles, viewer refused, remove and leave, through HTTP.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_routes_share_invite_join_sync(tmp_path: Path) -> None:
    pytest.importorskip("flask")
    store = FakeStore()
    a_ws, a, ah = person_app(tmp_path, store, ALICE, "alice")
    b_ws, b, bh = person_app(tmp_path, store, BOB, "bob")
    ok(a_ws, "/block add service auth")

    status, env = call(a, ah, "GET", "status")
    assert status == 200 and env["data"]["enabled"] and env["data"]["shared"] is None
    assert call(a, ah, "POST", "invite", json={"role": "editor"})[0] == 404  # not shared yet
    status, env = call(a, ah, "POST", "share")
    assert status == 200 and env["data"]["role"] == "owner"
    assert call(a, ah, "POST", "share")[0] == 409

    status, env = call(a, ah, "POST", "invite", json={"role": "editor", "days": 1})
    assert status == 200 and "#join=" in env["data"]["link"]
    status, joined = call(b, bh, "POST", "join", json={"link": env["data"]["link"]})
    assert status == 200 and joined["data"]["role"] == "editor"
    file = joined["data"]["file"]
    assert file.startswith("shared/") and (b_ws.root / file).is_file()
    b_board = b.get("/api/v1/whiteboard/board", headers=dict(bh, **{"X-Plovane-Board": file})).get_json()["data"]
    assert "auth" in b_board["board"]["blocks"]

    # Bob edits on his copy; Alice edits another block at the same time; both arrive on both sides.
    reply = b.post("/api/v1/whiteboard/command", json={"command": "/block add service payments"},
                   headers=dict(bh, **{"X-Plovane-Board": file}))
    assert reply.status_code == 200, reply.get_json()
    ok(a_ws, "/block add service billing")
    status, sb = call(b, bh, "POST", "sync", board=file, json={"cursor": {"x": 10, "y": 20}, "selected": "auth"})
    assert status == 200
    status, sa = call(a, ah, "POST", "sync", json={"cursor": {"x": 1, "y": 1}})
    assert status == 200 and any("payments" in n["summary"] for n in sa["data"]["changes"])
    status, sb = call(b, bh, "POST", "sync", board=file, json={})
    assert any("billing" in n["summary"] for n in sb["data"]["changes"])
    a_blocks = set(a.get("/api/v1/whiteboard/board", headers=ah).get_json()["data"]["board"]["blocks"])
    b_blocks = set(b.get("/api/v1/whiteboard/board", headers=dict(bh, **{"X-Plovane-Board": file}))
                   .get_json()["data"]["board"]["blocks"])
    assert {"auth", "payments", "billing"} <= a_blocks and a_blocks == b_blocks
    who = {p["email"]: p for p in sa["data"]["presence"]}
    assert set(who) == {"alice@example.com", "bob@example.com"} and who["bob@example.com"]["selected"] == "auth"

    # Members and roles: only the owner changes them; a viewer's server refuses edits.
    status, env = call(a, ah, "GET", "members")
    assert [m["role"] for m in env["data"]["members"]] == ["owner", "editor"]
    assert call(b, bh, "POST", f"members/{ALICE['id']}/role", board=file, json={"role": "viewer"})[0] == 403
    assert call(a, ah, "POST", f"members/{BOB['id']}/role", json={"role": "viewer"})[0] == 200
    assert call(b, bh, "POST", "sync", board=file)[1]["data"]["role"] == "viewer"  # Bob's next sync follows it
    status, env = call(b, bh, "GET", "members", board=file)
    assert env["data"]["role"] == "viewer"
    refused = b.post("/api/v1/whiteboard/command", json={"command": "/block add service sneaky"},
                     headers=dict(bh, **{"X-Plovane-Board": file}))
    assert refused.status_code == 403 and "view" in refused.get_json()["error"]["message"]
    assert b.post("/api/v1/whiteboard/command", json={"command": "/boards"},  # reading is still fine
                  headers=dict(bh, **{"X-Plovane-Board": file})).status_code == 200
    assert b.post("/api/v1/whiteboard/undo", headers=dict(bh, **{"X-Plovane-Board": file})).status_code == 403
    # Bob's own main whiteboard is not affected by the viewer role.
    assert b.post("/api/v1/whiteboard/command", json={"command": "/block add service mine"}, headers=bh).status_code == 200

    # Agents cannot use the collab routes; owner cannot leave; Bob leaves and his copy stays.
    token = a.post("/api/v1/whiteboard/agents/helper/token", json={"access": "read", "path": "."},
                   headers=ah).get_json()["data"]["token"]
    assert call(a, {"Authorization": f"Bearer {token}"}, "GET", "members")[0] == 403
    assert call(a, ah, "POST", "leave")[0] == 403
    assert call(b, bh, "POST", "leave", board=file)[0] == 200
    assert (b_ws.root / file).is_file()
    assert call(b, bh, "GET", "status", board=file)[1]["data"]["shared"] is None


# Input: tmp_path (Path)
# Output: None
# Processing: When the owner removes a member, that member's next sync says so and unlinks the copy.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_removed_member_is_unlinked(tmp_path: Path) -> None:
    pytest.importorskip("flask")
    store = FakeStore()
    _, a, ah = person_app(tmp_path, store, ALICE, "alice")
    _, b, bh = person_app(tmp_path, store, BOB, "bob")
    call(a, ah, "POST", "share")
    link = call(a, ah, "POST", "invite", json={"role": "viewer"})[1]["data"]["link"]
    file = call(b, bh, "POST", "join", json={"link": link})[1]["data"]["file"]
    assert call(a, ah, "DELETE", f"members/{BOB['id']}")[0] == 200
    status, env = call(b, bh, "POST", "sync", board=file)
    assert status == 200 and env["data"]["removed"] is True


# Input: tmp_path (Path)
# Output: None
# Processing: Without a store or a signed-in person the routes say what to do, never crash.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_routes_when_not_set_up(tmp_path: Path) -> None:
    pytest.importorskip("flask")
    _, a, ah = person_app(tmp_path, FakeStore(), ALICE, "alice")
    a.application.config["plovane_collab"].user_fn = lambda: None
    status, env = call(a, ah, "POST", "share")
    assert status == 401 and "sign in" in env["error"]["message"].lower()
    a.application.config["plovane_collab"].store = None
    a.application.config["plovane_collab"].why = "Sharing is not set up"
    status, env = call(a, ah, "GET", "status")
    assert status == 200 and env["data"]["enabled"] is False and env["data"]["why"]


# ---------------------------------------------------------------- Supabase adapter

# Input: none
# Output: None
# Processing: The REST adapter sends the anon key and the person's JWT (never a service key) and maps refusals.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_supabase_store_requests() -> None:
    sent = []

    # Input: method (str), url (str), headers (dict), body (Any)
    # Output: tuple[int, Any]
    # Processing: Record the call and answer like PostgREST would.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def transport(method, url, headers, body):
        sent.append((method, url, headers, body))
        if url.endswith("rpc/collab_push"):
            return 403, {"code": "42501", "message": "only editors can change this board"}
        if url.endswith("rpc/collab_accept_invite"):
            return 400, {"code": "22023", "message": "this invite link has expired"}
        return 200, [{"id": "b1", "title": "t", "role": "editor"}]

    store = C.SupabaseStore("https://example.supabase.co", "anon-public", transport=transport)
    user = {"id": "usr_bob", "email": "b@x", "jwt": "jwt-of-bob"}
    store.create_board(user, "p", "t", {})
    with pytest.raises(CollabError) as err:
        store.push(user, "b1", [{"t": "blocks"}])
    assert err.value.code == "FORBIDDEN"
    with pytest.raises(CollabError, match="expired"):
        store.accept_invite(user, "tok")
    invite = store.create_invite(user, "b1", "viewer", 1)
    assert all(h["apikey"] == "anon-public" and h["Authorization"] == "Bearer jwt-of-bob" for _, _, h, _ in sent)
    posted = [b for m, u, _, b in sent if u.endswith("/invites")][0]
    assert posted["token_hash"] == C.token_hash(invite["token"]) and invite["token"] not in str(posted)
    with pytest.raises(CollabError) as err:
        store.members({"id": "x"}, "b1")  # no JWT: never calls out
    assert err.value.code == "UNAUTHENTICATED"
    with pytest.raises(CollabError):
        C.SupabaseStore("http://example.com", "k")


# ---------------------------------------------------------------- SQL lint

# Input: none
# Output: str
# Processing: collab.sql without -- comments, lower-cased.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def sql_text() -> str:
    return re.sub(r"--[^\n]*", "", SQL.read_text()).lower()


# Input: none
# Output: None
# Processing: Every table has RLS enabled, at least one policy, and no policy or grant for anon.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_sql_rls_on_every_table_and_no_anon() -> None:
    sql = sql_text()
    tables = re.findall(r"create table if not exists public\.(\w+)", sql)
    assert set(tables) == {"boards", "board_members", "invites", "board_events", "board_presence"}
    for table in tables:
        assert re.search(rf"alter table public\.{table}\s+enable row level security", sql), table
        assert re.search(rf"create policy \"[^\"]+\" on public\.{table}\b", sql), table
        assert re.search(rf"revoke all on [^;]*public\.{table}\b[^;]*from anon", sql), table
    assert not re.search(r"grant[^;]*\bto\s+(anon|public)\b", sql)
    assert not re.search(r"\bto\s+anon\b", sql)
    for policy in re.findall(r"create policy[^;]*;", sql):
        assert "to authenticated" in policy, policy
        assert not re.search(r"using\s*\(\s*true\s*\)|with check\s*\(\s*true\s*\)", policy), policy


# Input: none
# Output: None
# Processing: Every function is revoked from PUBLIC/anon, SECURITY DEFINER ones pin search_path, events stay append-only.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_sql_functions_locked_down_and_events_append_only() -> None:
    sql = sql_text()
    functions = re.findall(r"create or replace function public\.(\w+)\(([^)]*)\)", sql)
    assert len(functions) >= 5
    for name, _ in functions:
        assert re.search(rf"revoke all on function public\.{name}\([^)]*\) from public, anon", sql), name
    for body in re.findall(r"create or replace function[^$]*?\$\$", sql):
        if "security definer" in body:
            assert "set search_path = ''" in body, body
    assert not re.search(r"grant[^;]*(insert|update|delete)[^;]*on public\.board_events", sql)
    assert not re.search(r"create policy[^;]*on public\.board_events\s+for\s+(insert|update|delete|all)", sql)
    invites = re.search(r"create table if not exists public\.invites \((.*?)\n\);", sql, re.S).group(1)
    assert "token_hash" in invites and not re.search(r"^\s*token\s", invites, re.M)  # tokens are never stored raw


# Input: none
# Output: None
# Processing: If pglast is installed, collab.sql parses as PostgreSQL.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_sql_parses() -> None:
    pglast = pytest.importorskip("pglast")
    assert pglast.parse_sql(SQL.read_text())


# ---------------------------------------------------------------- presence: cursors and leaving

# Input: none
# Output: None
# Processing: A cursor is kept only as level, card and spot (clamped); the old raw board x/y and broken values are dropped.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_clean_cursor() -> None:
    assert C.clean_cursor({"level": "svc/payments", "block": "redis", "fx": 0.25, "fy": 1.5, "x": 9}) == {
        "level": "svc/payments", "block": "redis", "fx": 0.25, "fy": 1.5}
    assert C.clean_cursor({"block": "a", "fx": 1e9, "fy": -1e9}) == {
        "level": "", "block": "a", "fx": C.CURSOR_SPAN, "fy": -C.CURSOR_SPAN}
    for bad in (None, {"x": 1, "y": 2}, {"block": "", "fx": 0, "fy": 0}, {"block": "a", "fx": float("nan"), "fy": 0},
                {"block": "a", "fx": True, "fy": 0}, {"block": "a", "fx": "1", "fy": 0}, {"block": 3, "fx": 0, "fy": 0}):
        assert C.clean_cursor(bad) is None
    assert len(C.clean_cursor({"block": "b" * 999, "fx": 0, "fy": 0, "level": "l" * 999})["block"]) == 200


# Input: none
# Output: None
# Processing: Presence goes within seconds, and at once after a bye; a bye from a stranger changes nothing.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_presence_bye_and_quick_expiry() -> None:
    assert C.PRESENCE_SECONDS <= 5
    store, clock, bid = shared_board()
    add(store, bid, BOB, "editor")
    store.heartbeat(BOB, bid, {})
    assert {p["user_id"] for p in store.heartbeat(ALICE, bid, {})} == {ALICE["id"], BOB["id"]}
    store.bye(BOB, bid)
    assert [p["user_id"] for p in store.heartbeat(ALICE, bid, {})] == [ALICE["id"]]
    with pytest.raises(CollabError):
        store.bye(EVE, bid)  # not a member
    store.heartbeat(BOB, bid, {})
    clock[0] += 4.0
    assert len(store.heartbeat(ALICE, bid, {})) == 2
    clock[0] += 2.0
    assert [p["user_id"] for p in store.heartbeat(ALICE, bid, {})] == [ALICE["id"]]


# Input: none
# Output: None
# Processing: The Supabase adapter's bye deletes only the caller's own presence row on that board.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_supabase_bye_deletes_own_row() -> None:
    sent = []

    # Input: method (str), url (str), headers (dict), body (Any)
    # Output: tuple[int, Any]
    # Processing: Record the call; PostgREST answers 204 with no body.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def transport(method, url, headers, body):
        sent.append((method, url, body))
        return 204, None

    store = C.SupabaseStore("https://example.supabase.co", "anon-public", transport=transport)
    store.bye({"id": "usr_bob", "email": "b@x", "jwt": "jwt-of-bob"}, "b1")
    method, url, body = sent[0]
    assert method == "DELETE" and "board_presence?" in url and "board_id=eq.b1" in url and "user_id=eq.usr_bob" in url


# Input: tmp_path (Path)
# Output: None
# Processing: Through HTTP: cursors arrive as level, card and spot; a bye removes Bob from Alice's presence at once.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_routes_cursor_anchor_and_bye(tmp_path: Path) -> None:
    pytest.importorskip("flask")
    store = FakeStore()
    a_ws, a, ah = person_app(tmp_path, store, ALICE, "alice")
    b_ws, b, bh = person_app(tmp_path, store, BOB, "bob")
    ok(a_ws, "/block add service auth")
    call(a, ah, "POST", "share")
    link = call(a, ah, "POST", "invite", json={"role": "editor"})[1]["data"]["link"]
    file = call(b, bh, "POST", "join", json={"link": link})[1]["data"]["file"]
    cursor = {"level": "", "block": "auth", "fx": 0.5, "fy": 0.25}
    assert call(b, bh, "POST", "sync", board=file, json={"cursor": cursor, "selected": "auth"})[0] == 200
    seen = {p["email"]: p for p in call(a, ah, "POST", "sync", json={})[1]["data"]["presence"]}
    assert seen["bob@example.com"]["cursor"] == cursor
    status, env = call(b, bh, "POST", "bye", board=file)
    assert status == 200 and env["data"]["gone"]
    emails = [p["email"] for p in call(a, ah, "POST", "sync", json={})[1]["data"]["presence"]]
    assert emails == ["alice@example.com"]
    assert call(b, bh, "POST", "bye")[0] == 404  # Bob's own main whiteboard is not shared


# Input: tmp_path (Path)
# Output: None
# Processing: A synced change keeps the blocks already there as they were (positions included) and adds only the new one.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_sync_keeps_existing_blocks_in_place(tmp_path: Path) -> None:
    pytest.importorskip("flask")
    store = FakeStore()
    a_ws, a, ah = person_app(tmp_path, store, ALICE, "alice")
    b_ws, b, bh = person_app(tmp_path, store, BOB, "bob")
    for name in ("auth", "payments", "billing"):
        ok(a_ws, f"/block add service {name}")
    ok(a_ws, "/connect auth -> payments --type api")
    call(a, ah, "POST", "share")
    link = call(a, ah, "POST", "invite", json={"role": "editor"})[1]["data"]["link"]
    file = call(b, bh, "POST", "join", json={"link": link})[1]["data"]["file"]
    before = {k: dict(v) for k, v in a.get("/api/v1/whiteboard/board", headers=ah).get_json()["data"]["board"]["blocks"].items()}
    arrows_before = a.get("/api/v1/whiteboard/board", headers=ah).get_json()["data"]["board"]["arrows"]
    assert b.post("/api/v1/whiteboard/command", json={"command": "/block add service bobsvc"},
                  headers=dict(bh, **{"X-Plovane-Board": file})).status_code == 200
    call(b, bh, "POST", "sync", board=file, json={})
    call(a, ah, "POST", "sync", json={})
    after = a.get("/api/v1/whiteboard/board", headers=ah).get_json()["data"]["board"]
    assert set(after["blocks"]) == set(before) | {"bobsvc"}
    for item, record in before.items():
        assert {k: after["blocks"][item][k] for k in ("x", "y", "w", "h", "name", "parent")} == \
               {k: record[k] for k in ("x", "y", "w", "h", "name", "parent")}
    assert after["arrows"] == arrows_before
