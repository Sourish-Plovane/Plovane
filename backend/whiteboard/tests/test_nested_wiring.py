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
# Processing: Keep every test away from real models (no provider keys, a model call that fails loudly); small groups open to model-drawn groups.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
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
    monkeypatch.setattr(nested_draw.nested_sketch, "FILE_LEVEL", 1)  # these small groups are drawn by the fake model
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
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_setting_on_draws_the_top_level_from_the_model(tmp_path, monkeypatch):
    from backend.whiteboard.board_ai import DRAW_SYSTEM

    monkeypatch.setenv(nested_draw.ENV, "1")
    llm = ScriptedLLM(TOP)
    ws = project(tmp_path, FILES, llm=llm)
    top = ok(ws, "/nested")
    assert top["mode"] == "ai" and top["source"] == "llm" and top["tries"] == 1
    assert [(g["id"], g["name"], g["more"]) for g in top["groups"]] == [
        ("api", "HTTP API", True), ("store", "Storage", True), ("web", "Web client", True)]  # 2+ files open
    edges = {(e["from"], e["to"]): e["count"] for e in top["edges"]}
    assert edges == {("api", "store"): 3, ("web", "api"): 1}
    assert '"HTTP API" -> "Storage" "3 imports"' in top["sketch"]
    assert llm.systems == [nested_draw.NESTED_SYSTEM] and nested_draw.NESTED_SYSTEM != DRAW_SYSTEM
    assert "app/api/routes.py" in llm.prompts[0]


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check a group is asked for only when opened, once, and then served from the cache with its sibling stub.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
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
    reply = ws.command("/nested api/routes")
    assert not reply["ok"] and reply["error"]["code"] == "INVALID_ARGS"  # one file with one function: nothing inside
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
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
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
    assert {"routes.py", "Accounts"} <= set(names) and names.count("Storage") == 1  # the stub reuses Storage
    assert inside["changes"]
    assert ws.command("/undo")["ok"]
    assert "routes.py" not in {b.name for b in ws.board.blocks.values()}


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


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check an opened group's inside is drawn as children of the group's block, inside it, and only once.
# Changed by: Claude
# Date: 2026-12-22
def test_apply_inside_a_group_nests_its_blocks(tmp_path, monkeypatch):
    monkeypatch.setenv(nested_draw.ENV, "1")
    inside = INSIDE_API.replace('"Routes"', '"Storage"')  # an inner name that clashes with a top-level block
    ws = project(tmp_path, FILES, llm=ScriptedLLM(TOP, inside))
    ok(ws, "/nested api --apply")  # the top level is drawn first, since api is not on the board yet
    blocks = list(ws.board.blocks.values())
    api = next(b for b in blocks if b.name == "HTTP API")
    store = next(b for b in blocks if b.name == "Storage")
    assert api.parent is None and store.parent is None
    children = [b for b in blocks if b.parent == api.id]
    assert sorted(b.meta["nested"]["path"] for b in children) == ["api/accounts", "api/routes"]
    assert all(b.kind == "service" and b.layer == api.layer for b in children)
    assert all(0 <= b.x and b.x + b.w <= api.w and 0 <= b.y and b.y + b.h <= api.h for b in children)
    routes = next(b for b in children if b.meta["nested"]["path"] == "api/routes")
    assert routes.name != "Storage"  # renamed so sketch names stay unique
    labels = {(ws.board.blocks[a.source].meta["nested"]["path"], ws.board.blocks[a.target].meta["nested"]["path"]):
              a.style.get("label") for a in ws.board.arrows.values()}
    assert labels[("api/routes", "api/accounts")] == "1 import" and labels[("api/accounts", "store")] == "2 imports"
    count = len(ws.board.blocks)
    ok(ws, "/nested api --apply")
    assert len(ws.board.blocks) == count  # applying again reuses the children
    assert [b for b in ws.board.blocks.values() if b.parent is None and b.meta.get("nested", {}).get("path", "")
            .startswith("api/")] == []
    again = Board.from_dict(ws.board.to_dict())
    assert again.to_dict() == ws.board.to_dict()



# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check an inner group sharing a sibling's id keeps its own arrows: the sibling stub is keyed "^id" and drawn to the right block.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_inner_id_equal_to_a_sibling_id_keeps_arrows_apart(tmp_path, monkeypatch):
    monkeypatch.setenv(nested_draw.ENV, "1")
    inside = INSIDE_API.replace("group routes", "group store")  # inner "store" and the top-level "store"
    ws = project(tmp_path, FILES, llm=ScriptedLLM(TOP, inside))
    reply = ok(ws, "/nested api")
    stub = next(s for s in reply["stubs"] if s["id"] == "store")
    assert stub["key"] == "^store" and stub["block"] != next(g["block"] for g in reply["groups"] if g["id"] == "store")
    edges = {(e["from"], e["to"]): e["count"] for e in reply["edges"]}
    assert edges == {("store", "accounts"): 1, ("store", "^store"): 1, ("accounts", "^store"): 2, ("web", "store"): 1}
    ok(ws, "/nested api --apply")
    labels = {(ws.board.blocks[a.source].meta["nested"]["path"], ws.board.blocks[a.target].meta["nested"]["path"]):
              a.style.get("label") for a in ws.board.arrows.values()}
    assert labels[("api/store", "store")] == "1 import" and labels[("api/accounts", "store")] == "2 imports"

# Input: tmp_path
# Output: None
# Processing: Check zooming reuses the project's inputs (no re-read, no summaries in folder mode) and an edit re-reads only that file.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_cached_zoom_does_not_recompute_inputs(tmp_path, monkeypatch):
    built = []
    real = nested_draw.nested_inputs

    # Input: ctx (Context)
    # Output: tuple
    # Processing: Count calls to the real nested_inputs.
    # Changed by: Claude
    # Date: 2026-12-22
    def counting(ctx):
        built.append(1)
        return real(ctx)

    monkeypatch.setattr(nested_draw, "nested_inputs", counting)
    nested_draw.STATS.clear()
    ws = project(tmp_path, FILES)
    ok(ws, "/nested")
    assert len(built) == 1 and nested_draw.STATS["reads"] == len(FILES)
    for _ in range(3):
        ok(ws, "/nested")
        assert ws.command("/nested api")["ok"]  # folders: api opens too
    assert len(built) == 1 and nested_draw.STATS["reads"] == len(FILES) and nested_draw.STATS["summaries"] == 0
    monkeypatch.setenv(nested_draw.ENV, "1")  # the AI mode reuses the same inputs
    ok(ws, "/nested")
    assert len(built) == 1
    (tmp_path / "app/util.py").write_text("from app.store.db import save\n\n\ndef tidy(x):\n    return save(x)\n")
    ok(ws, "/nested")
    assert len(built) == 2 and nested_draw.STATS["reads"] == len(FILES) + 1


# Input: tmp_path
# Output: None
# Processing: Check zoom timing on a generated 300-file project: cold well under a generous bound, cached far faster.
# Changed by: Claude
# Date: 2026-12-22
def test_zoom_timing_on_300_files(tmp_path):
    import time

    files = {}
    for i in range(300):
        pkg, sub = f"pkg{i % 6}", f"sub{i % 5}"
        k = (i * 11 + 1) % 300
        other = f"pkg{k % 6}.sub{k % 5}.mod{k}"
        body = "\n".join(f"def f{j}(x):\n    '''Do step {j}.'''\n    return [y * {j} for y in range(x)]\n" for j in range(15))
        files[f"{pkg}/{sub}/mod{i}.py"] = f"import os\nfrom {other} import f1\n\n{body}"
    for i in range(6):
        files[f"pkg{i}/__init__.py"] = ""
        for s in range(5):
            files[f"pkg{i}/sub{s}/__init__.py"] = ""
    ws = project(tmp_path, files)
    start = time.perf_counter()
    top = ok(ws, "/nested")
    cold = time.perf_counter() - start
    start = time.perf_counter()
    ok(ws, "/nested pkg0")
    ok(ws, "/nested pkg0")
    cached = (time.perf_counter() - start) / 2
    assert len(top["groups"]) == 6 and top["edges"]
    assert cold < 20 and cached < 2 and cached < cold


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check blocks an older apply drew loose at the top are moved inside their group, not drawn twice.
# Changed by: Claude
# Date: 2026-12-22
def test_apply_moves_loose_inner_blocks_inside(tmp_path, monkeypatch):
    monkeypatch.setenv(nested_draw.ENV, "1")
    ws = project(tmp_path, FILES, llm=ScriptedLLM(TOP, INSIDE_API))
    ok(ws, "/nested --apply")
    ok(ws, '/sketch service "Routes"')  # what the old apply did: a top-level block marked with its path
    loose = next(b for b in ws.board.blocks.values() if b.name == "Routes")
    loose.meta["nested"] = {"path": "api/routes", "more": False, "files": 1, "by": "ai"}
    ok(ws, "/nested api --apply")
    api = next(b for b in ws.board.blocks.values() if b.name == "HTTP API")
    routes = [b for b in ws.board.blocks.values() if (b.meta.get("nested") or {}).get("path") == "api/routes"]
    assert [b.id for b in routes] == [loose.id] and routes[0].parent == api.id


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check the whiteboard path nests groups -> files -> functions: a group opens to its files with no model call, a file to its functions with "uses" arrows, drawn inside the file's block.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_files_open_to_functions_on_the_board(tmp_path, monkeypatch):
    monkeypatch.setattr(nested_draw.nested_sketch, "FILE_LEVEL", 12)
    monkeypatch.setenv(nested_draw.ENV, "1")
    files = dict(FILES)
    files["app/store/db.py"] = ("def save(x):\n    return check(x)\n\n\ndef check(x):\n    return x\n\n\n"
                                "class Store:\n    def put(self, x):\n        return save(x)\n")
    llm = ScriptedLLM(TOP)
    ws = project(tmp_path, files, llm=llm)
    ok(ws, "/nested --apply")
    store = ok(ws, "/nested store --apply")
    assert len(llm.prompts) == 1 and (store["kind"], store["source"]) == ("files", "files")
    assert [(g["block"], g["kind"], g["more"]) for g in store["groups"]] == [("db.py", "file", True),
                                                                            ("models.py", "file", False)]
    db = store["groups"][0]["path"]
    funcs = ok(ws, f"/nested {db} --apply")
    assert funcs["kind"] == "functions" and [g["name"] for g in funcs["groups"]] == ["save", "check", "Store"]
    assert {(e["from"], e["to"]) for e in funcs["edges"]} == {("save", "check"), ("store", "save")}
    assert '"save" -> "check" "uses 1"' in funcs["sketch"] and funcs["stubs"] == []
    holder = next(b for b in ws.board.blocks.values() if (b.meta.get("nested") or {}).get("path") == db)
    inner = [b for b in ws.board.blocks.values() if b.parent == holder.id]
    assert len(inner) == 3 and all(b.meta["nested"]["kind"] == "function" for b in inner)
    assert holder.meta["nested"]["kind"] == "file"


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check a project with JavaScript files draws (imports_of adds a "#native" key to the file cache mid-walk; that raised before).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_project_with_javascript_draws(tmp_path, monkeypatch):
    monkeypatch.setattr(nested_draw.nested_sketch, "FILE_LEVEL", 12)
    files = {"web/app.js": "import { go } from './util.js';\nexport function run() { return go(); }\n",
             "web/util.js": "export function go() { return 1; }\n", "server/main.py": "def main():\n    pass\n"}
    ws = project(tmp_path, files)
    top = ok(ws, "/nested")
    assert sorted(g["name"] for g in top["groups"]) == ["main.py", "web"]
    web = ok(ws, "/nested web")
    assert {(e["from"], e["to"]) for e in web["edges"]} == {("app-js", "util-js")}


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check an inner level never shows more than 12 boxes: with 10 inner groups only the 2 busiest of 4 sibling stubs are kept, and their edges with them.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_inner_level_keeps_at_most_twelve_boxes(tmp_path, monkeypatch):
    monkeypatch.setenv(nested_draw.ENV, "1")
    files = {f"core/m{i}.py": "".join(f"from side{s}.x import f\n" for s in range(i % 4 + 1)) + "def g():\n    pass\n"
             for i in range(20)}
    files.update({f"side{s}/x.py": "def f():\n    pass\n" for s in range(4)})
    top = "group core \"Core\" @core\n" + "".join(f'group s{s} "Side {s}" @side{s}\n' for s in range(4))
    inner = "".join(f'group c{i} "Core {i}" @core/m{i}.py @core/m{i + 10}.py\n' for i in range(10))
    ws = project(tmp_path, files, llm=ScriptedLLM(top, inner))
    ok(ws, "/nested")
    core = ok(ws, "/nested core")
    assert core["source"] == "llm" and len(core["groups"]) == 10
    assert [s["id"] for s in core["stubs"]] == ["s0", "s1"]  # side0 is imported by all 20 files, side1 by 15
    assert {e["to"] for e in core["edges"]} <= {g["id"] for g in core["groups"]} | {"s0", "s1"}


# Input: tmp_path, monkeypatch
# Output: None
# Processing: Check a busy level (12 groups, each importing every other) draws at most 15 arrows, keeps every box linked, and carries the rest as hidden_edges and per-box hover counts on the drawn blocks.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_busy_level_draws_at_most_fifteen_arrows(tmp_path, monkeypatch):
    monkeypatch.setenv(nested_draw.ENV, "1")
    files = {f"p{i}/a.py": "".join(f"from p{j}.b import f\n" for j in range(12) if j != i) + "def g():\n    pass\n"
             for i in range(12)}
    files.update({f"p{i}/b.py": "def f():\n    pass\n" for i in range(12)})
    top = "".join(f'group p{i} "Part {i}" @p{i}/ +\n' for i in range(12))
    ws = project(tmp_path, files, llm=ScriptedLLM(top))
    reply = ok(ws, "/nested")
    assert len(reply["groups"]) == 12 and len(reply["edges"]) <= 15
    drawn = {(e["from"], e["to"]) for e in reply["edges"]}
    hidden = {(e["from"], e["to"]) for e in reply["hidden_edges"]}
    assert len(drawn) + len(hidden) == 12 * 11 and not drawn & hidden  # nothing lost: every link is drawn or counted
    assert {x for pair in drawn for x in pair} == {g["id"] for g in reply["groups"]}  # no linked box left without an arrow
    assert len([line for line in reply["sketch"] if "->" in line]) == len(drawn)
    for g in reply["groups"]:
        h = g["hidden"]
        assert h["out"] + h["in"] == sum(1 for pair in hidden if g["id"] in pair) and h["out_count"] == h["out"]
    ok(ws, "/nested --apply")
    metas = [b.meta["nested"] for b in ws.board.blocks.values() if b.meta.get("nested")]
    assert len(metas) == 12 and all(m["hidden"]["unit"] == "imports" for m in metas)
    assert len(ws.board.arrows) == len(drawn)
