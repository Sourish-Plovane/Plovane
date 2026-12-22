"""The MCP server's tools, on a small library with the hashing placeholder
encoder so no torch or weights are needed."""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("mcp")

from ml.serving import llm
from ml.serving.engine import Engine, set_engine
from ml.retrieval.embedding import HashingEmbeddingModel
from ml.schemas import Entry, EntryType

COMBINE = """export default function combineURLs(baseURL, relativeURL) {
  if (!relativeURL) {
    return baseURL;
  }
  return baseURL.replace(/\\/+$/, '') + '/' + relativeURL.replace(/^\\/+/, '');
}
"""

COUNT = """export function countWords(text) {
  const words = text.trim().split(/\\s+/);
  const total = words.filter(Boolean).length;
  return total;
}
"""


# Input: name (str), code (str), description (str)
# Output: Entry
# Processing: A JavaScript library entry for the test library.
# Changed by: Sourish
# Date: 2026-10-22
def entry(name: str, code: str, description: str) -> Entry:
    return Entry(
        id=f"demo:{name}", type=EntryType.HELPER, name=name, description=description,
        category="data-processing", language="javascript", signature="(a, b)", code=code,
    )


# Input: none
# Output: Engine (yielded)
# Processing: A placeholder-encoder engine installed as the shared engine for one test.
# Changed by: Sourish
# Date: 2026-10-22
@pytest.fixture
def engine():
    model = HashingEmbeddingModel()
    entries = [
        entry("combineURLs", COMBINE, "Creates a new URL by combining the specified URLs"),
        entry("countWords", COUNT, "Count the words in a piece of text"),
    ]
    for e, vector in zip(entries, model.encode_entries(entries)):
        e.embedding = vector
    built = Engine(entries=entries, embedding_model=model)
    set_engine(built)
    yield built
    set_engine(None)


# Input: engine
# Output: None
# Processing: Check that search returns the b06 envelope.
# Changed by: Sourish
# Date: 2026-10-22
def test_search_returns_the_b06_envelope(engine):
    result = engine.search("combine a base url with a relative url", language="javascript", k=1)
    assert result["ok"] is True
    assert [r["block_id"] for r in result["data"]["recommendations"]] == ["demo:combineURLs"]


# Input: engine
# Output: None
# Processing: Check that brief search drops code but keeps what is needed to choose.
# Changed by: Claude Code
# Date: 2026-12-15
def test_brief_search_leaves_out_code(engine):
    full = engine.search("combine a base url with a relative url", language="javascript", k=2)
    brief = engine.search("combine a base url with a relative url", language="javascript", k=2, brief=True)
    top = brief["data"]["recommendations"][0]
    assert top["id"] == "demo:combineURLs" and top["use"].startswith("combineURLs(a, b)")
    assert "code" not in top and "how" not in brief["data"]
    assert len(str(brief)) < len(str(full))


# Input: engine, tmp_path
# Output: None
# Processing: Check that use_helper writes a helper once, with its credit, and reports what to call.
# Changed by: Claude Code
# Date: 2026-12-15
def test_use_helper_writes_the_helper_once(engine, tmp_path):
    from backend.mcp_server.server import use_helper

    target = tmp_path / "src" / "urls.js"
    first = use_helper("demo:combineURLs", str(target))
    assert first["inserted"] is True and first["name"] == "combineURLs"
    assert "function combineURLs" in target.read_text()
    again = use_helper("demo:combineURLs", str(target))
    assert again["inserted"] is False
    assert target.read_text().count("function combineURLs") == 1
    assert use_helper("demo:nope", str(target))["ok"] is False


# Input: tmp_path
# Output: None
# Processing: Check that a Python helper's imports join the file's imports.
# Changed by: Claude Code
# Date: 2026-12-15
def test_use_helper_lifts_python_imports(tmp_path):
    from ml.serving.reuse import insert_helper

    helper = Entry(
        id="demo:once", type=EntryType.HELPER, name="once", description="Run a function once",
        category="data-processing", language="python", signature="(func)",
        code="import functools\nimport threading\n\ndef once(func):\n    return functools.wraps(func)(func)\n",
        attribution_header="# Vendored from demo/demo\n# Licence: MIT",
    )
    target = tmp_path / "app.py"
    target.write_text('"""App."""\nimport os\n\nprint(os.name)\n')
    insert_helper(helper, target)
    text = target.read_text()
    assert text.splitlines()[:4] == ['"""App."""', "import os", "import functools", "import threading"]
    assert "# Vendored from demo/demo\n# Licence: MIT\ndef once(func):" in text


# Input: tmp_path
# Output: None
# Processing: Check that outline_code lists definitions with line ranges (compact lines, docs only when asked) and read_lines returns just them.
# Changed by: Claude
# Date: 2026-12-22
def test_outline_then_read_lines(tmp_path):
    from backend.mcp_server.server import outline_code, read_lines

    (tmp_path / "app.py").write_text(
        '"""Billing."""\n\nclass Invoice:\n    """An invoice."""\n\n    def total(self, tax: float) -> float:\n'
        '        """Sum with tax."""\n        return 1 + tax\n\n\ndef send(invoice):\n    return invoice\n')
    (tmp_path / "ui.ts").write_text("// Format a price.\nexport function price(n: number) {\n  return `$${n}`;\n}\n"
                                    "export const add = (a, b) => a + b;\n")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("function hidden() {}\n")
    text = outline_code(str(tmp_path))["outline"]
    assert "\n 6-8 total(tax)\n" in text and "hidden" not in text and "Sum with tax" not in text
    assert " 3-8 class Invoice\n" in text and "app.py (13 lines)" in text
    assert " 6-8 total(tax)  # Sum with tax." in outline_code(str(tmp_path), docs=True)["outline"]
    tree = outline_code(str(tmp_path), as_json=True)
    files = {f["file"]: f for f in tree["files"]}
    assert set(files) == {"app.py", "ui.ts"}
    py = files["app.py"]
    assert py["about"] == "Billing."
    invoice = py["items"][0]
    assert invoice["sig"] == "class Invoice" and invoice["members"][0]["sig"] == "def total(self, tax: float) -> float"
    assert invoice["members"][0]["doc"] == "Sum with tax." and invoice["members"][0]["lines"] == [6, 8]
    ts = files["ui.ts"]["items"]
    assert ts[0]["sig"].startswith("price(") and ts[0]["doc"] == "Format a price." and ts[0]["lines"] == [2, 4]
    assert ts[1]["sig"].startswith("add = (a, b)")
    part = read_lines(str(tmp_path / "app.py"), 6, 8)
    assert part["code"].splitlines()[0].strip().startswith("def total")


# Input: tmp_path
# Output: None
# Processing: Check read_symbol by name and Class.method, compact signatures, typed props and did_you_mean.
# Changed by: Claude
# Date: 2026-12-22
def test_read_symbol_and_compact_outline(tmp_path):
    from backend.mcp_server.server import outline_code, read_symbol

    (tmp_path / "api.py").write_text(
        "from typing import Annotated\n\nclass App:\n    def route(self, path: Annotated[str, Doc('a very long "
        "explanation of the path parameter')] = '/a/very/long/default/path/here'):\n        return path\n")
    (tmp_path / "view.tsx").write_text(
        "function Card({ title }: { title: string }) {\n  return <p>Don't {title}</p>;\n}\n"
        "function Other() {\n  return 1;\n}\n")
    (tmp_path / "net.cpp").write_text("void Net::run(int x) {\n  if (x) { x++; }\n}\n")
    text = outline_code(str(tmp_path))["outline"]
    assert " 4-5 route(path)\n" in text and "Doc(" not in text
    assert "1-3 Card({ title })" in text and "4-6 Other()" in text and "1-3 Net::run(int x)" in text
    full = outline_code(str(tmp_path), as_json=True)["files"]
    assert full[0]["items"][0]["members"][0]["sig"] == "def route(self, path: str=...)"
    assert read_symbol(str(tmp_path / "api.py"), "App.route")["start"] == 4
    assert read_symbol(str(tmp_path / "net.cpp"), "Net::run")["end"] == 3
    missing = read_symbol(str(tmp_path / "api.py"), "App.rout")
    assert "error" in missing and missing["did_you_mean"][0] == "App.route"


# Input: engine
# Output: None
# Processing: Check that get unknown id suggests close ones.
# Changed by: Sourish
# Date: 2026-10-22
def test_get_unknown_id_suggests_close_ones(engine):
    assert engine.get("demo:combineURLs")["code"] == COMBINE
    assert engine.get("combine")["did_you_mean"] == ["demo:combineURLs"]


# Input: engine
# Output: None
# Processing: Check that categories count by language.
# Changed by: Sourish
# Date: 2026-10-22
def test_categories_count_by_language(engine):
    assert engine.categories("javascript")["total"] == 2
    assert engine.categories("python")["total"] == 0


# Input: engine
# Output: None
# Processing: Check that check file marks a verbatim copy in library.
# Changed by: Sourish
# Date: 2026-10-22
def test_check_file_marks_a_verbatim_copy_in_library(engine):
    report = engine.check_file(COMBINE, "urls.js")
    (function,) = report["functions"]
    assert function["verdict"] == "in_library"
    assert function["best_match"]["block_id"] == "demo:combineURLs"


# Input: engine
# Output: None
# Processing: Check that check file rejects unknown types.
# Changed by: Sourish
# Date: 2026-10-22
def test_check_file_rejects_unknown_types(engine):
    assert engine.check_file("x", "notes.txt")["error"] == "unsupported file type"


# Input: engine
# Output: None
# Processing: Check that recommend for file leaves out what the file has.
# Changed by: Sourish
# Date: 2026-10-22
def test_recommend_for_file_leaves_out_what_the_file_has(engine):
    result = engine.recommend_for_file(COMBINE, "urls.js", k=5)
    ids = [r["block_id"] for r in result["data"]["recommendations"]]
    assert "demo:combineURLs" not in ids
    assert result["data"]["already_in_file"] == ["demo:combineURLs"]


# Input: engine
# Output: None
# Processing: Check that rerank needs the cross encoder.
# Changed by: Sourish
# Date: 2026-10-22
def test_rerank_needs_the_cross_encoder(engine):
    assert "error" in engine.rerank("q", [{"name": "a", "code": "x"}])


# Input: engine
# Output: None
# Processing: Check that explain reports every stage.
# Changed by: Sourish
# Date: 2026-10-22
def test_explain_reports_every_stage(engine):
    (top, *_) = engine.explain("count the words in text", language="javascript")["results"]
    assert {"bm25_rank", "vector_rank", "rrf_rank", "cross_encoder_score", "final_score"} <= set(top)


# Input: tmp_path
# Output: None
# Processing: Check that find_callers lists each call site on one line with its span and enclosing function, and the instructions steer agents to it.
# Changed by: Claude
# Date: 2026-12-22
def test_find_callers_tool(tmp_path):
    from backend.mcp_server.server import INSTRUCTIONS, find_callers

    (tmp_path / "lib.py").write_text("def price(n):\n    return n\n")
    (tmp_path / "shop.py").write_text("import lib\n\n\ndef checkout(cart):\n    # price(0)\n    return lib.price(\n        cart,\n    )\n")
    (tmp_path / "ui.js").write_text("function show(p) {\n  return 'price(' + price(p);\n}\n")
    reply = find_callers(str(tmp_path), "price")
    assert reply == {"callers": "shop.py:6-8  return lib.price(  @checkout 4-8\nui.js:2  return 'price(' + price(p);  @show 1-3",
                     "count": 2}
    assert "find_callers(path, name)" in INSTRUCTIONS and "instead of grep" in INSTRUCTIONS


# Input: engine
# Output: None
# Processing: Check that server registers the library tools and no whiteboard tools.
# Changed by: Claude Code
# Date: 2026-12-12
def test_server_registers_the_tools(engine):
    from backend.mcp_server.server import mcp

    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == {
        "search_helpers", "use_helper", "suggest_reusable_code", "save_to_my_library", "publish_to_library", "outline_code", "read_lines", "read_symbol", "find_callers", "find_helpers_in_file", "get_helper", "list_categories", "model_status",
        "rerank_candidates", "check_file_against_library", "recommend_for_file", "explain_ranking",
        "batch_search", "ask_llm", "list_library_sources", "discover_library_sources", "add_to_library",
    }
    # The whiteboard is changed only through Plovane itself: no whiteboard tools here.
    assert not any(name.startswith("plovane_") for name in names)


# Input: monkeypatch
# Output: None
# Processing: Check that ask llm without a key names the variable.
# Changed by: Sourish
# Date: 2026-10-22
def test_ask_llm_without_a_key_names_the_variable(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert llm.ask("hi")["error"].startswith("ANTHROPIC_API_KEY is not set")
    assert "error" in llm.ask("hi", provider="other")


# Input: monkeypatch
# Output: None
# Processing: Check that DeepSeek is called at its own address with the OpenAI-style body.
# Changed by: Sourish
# Date: 2026-10-22
def test_ask_llm_reaches_deepseek(monkeypatch):
    sent = {}

    # Input: url (str), headers (dict), body (dict)
    # Output: dict
    # Processing: Record the request and answer like DeepSeek's API.
    # Changed by: Sourish
    # Date: 2026-10-22
    def fake_post(url, headers, body):
        sent.update(url=url, headers=headers, body=body)
        return {"choices": [{"message": {"content": "hello"}}], "usage": {"total_tokens": 3}}

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(llm, "_post", fake_post)
    reply = llm.ask("hi", provider="deepseek", system="be brief", max_tokens=50)
    assert reply == {"provider": "deepseek", "model": "deepseek-chat", "text": "hello", "usage": {"total_tokens": 3}}
    assert sent["url"] == "https://api.deepseek.com/chat/completions"
    assert sent["headers"] == {"authorization": "Bearer test-key"}
    assert sent["body"] == {"model": "deepseek-chat", "max_tokens": 50, "messages": [
        {"role": "system", "content": "be brief"}, {"role": "user", "content": "hi"}]}
    assert llm.configured()["deepseek"] is True
