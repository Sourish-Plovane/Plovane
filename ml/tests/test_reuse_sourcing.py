"""Live sources, adopt-on-use, the three-person promotion rule, and the personal library (no network)."""

from __future__ import annotations

import json
import time

import pytest

from ml.serving import adoption, federated, personal, sources

PY_FILE = '''import re


def slugify(text):
    """Turn a title into a URL slug."""
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-+", "-", text)
    text = text.strip("-")
    return text or "item"


def tiny(x):
    return x + 1
'''

GO_FILE = '''package money

// ParseCents reads "12.34" as 1234 cents.
func ParseCents(s string) (int, error) {
\tparts := strings.Split(s, ".")
\twhole, err := strconv.Atoi(parts[0])
\tif err != nil {
\t\treturn 0, err
\t}
\treturn whole * 100, nil
}
'''

COBOL_FILE = "\n".join(["       IDENTIFICATION DIVISION.", "       PROGRAM-ID. PAYROLL."] + ["       * filler"] * 40 +
                       ["       COMPUTE NET-PAY = GROSS-PAY - TAX-AMOUNT."] + ["       * filler"] * 40)


# Input: tmp_path, monkeypatch
# Output: Path
# Processing: A fresh Plovane folder, no shared service, and no shared engine to update.
# Changed by: Claude Code
# Date: 2026-12-16
@pytest.fixture
def home(tmp_path, monkeypatch):
    """A fresh Plovane folder, no shared service, and no shared engine to update."""
    monkeypatch.setenv("PLOVANE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("PLOVANE_LIBRARY_SERVICE", raising=False)
    monkeypatch.setattr("ml.serving.engine._engine", None)
    sources._found.clear()
    sources._cache.clear()
    return tmp_path / "home"


# -- adoption and promotion ----------------------------------------------------

# Input: tmp_path
# Output: None
# Processing: Check the store counts each person once and keeps counts across reopening.
# Changed by: Claude Code
# Date: 2026-12-16
def test_store_counts_distinct_people(tmp_path):
    store = adoption.AdoptionStore(tmp_path / "a.jsonl")
    assert store.record("x", "ann") == 1
    assert store.record("x", "ann") == 1
    assert store.record("x", "bob") == 2
    again = adoption.AdoptionStore(tmp_path / "a.jsonl")
    assert again.counts(["x", "y"], "bob") == {"x": {"adopters": 2, "mine": True}, "y": {"adopters": 0, "mine": False}}


# Input: home
# Output: None
# Processing: Check an entry is promoted once three different people used it.
# Changed by: Claude Code
# Date: 2026-12-16
def test_promoted_at_three_people(home):
    assert [adoption.record_use("e", u)["promoted"] for u in ("a", "b", "a", "c")] == [False, False, False, True]
    assert adoption.record_use("e", "d")["counted_on"] == "this computer"


# Input: home
# Output: None
# Processing: Check the rule: an adopter sees their pick in place, others see one unproven pick last, promoted picks stay in place.
# Changed by: Claude Code
# Date: 2026-12-16
def test_apply_promotion(home):
    for user in ("ann",):
        adoption.record_use("one", user)
        adoption.record_use("two", user)
    for user in ("a", "b", "c"):
        adoption.record_use("big", user)
    cards = [{"block_id": "one"}, {"block_id": "lib"}, {"block_id": "two"}, {"block_id": "big"}]
    mine = adoption.apply_promotion([dict(c) for c in cards], {"one", "two", "big"}, "ann")
    assert [c["block_id"] for c in mine] == ["one", "lib", "two", "big"]
    assert mine[0]["exposure"] == "you" and mine[3]["exposure"] == "everyone"
    theirs = adoption.apply_promotion([dict(c) for c in cards], {"one", "two", "big"}, "zed")
    assert [c["block_id"] for c in theirs] == ["lib", "big", "one"]  # "two" is held back: one unproven pick per list
    assert theirs[-1]["new"] is True and theirs[-1]["adopters"] == 1


# Input: tmp_path
# Output: None
# Processing: Check the shared service's adopt, adoption and publish routes.
# Changed by: Claude Code
# Date: 2026-12-16
def test_service_routes(tmp_path):
    from ml.serving.service.app import create_app
    from ml.serving.service.store import FeedbackStore

    client = create_app(engine_factory=lambda: None, store=FeedbackStore(tmp_path)).test_client()
    for user in ("a", "b", "c"):
        reply = client.post("/v1/adopt", json={"entry": "x", "user": user}).get_json()
    assert reply == {"entry": "x", "adopters": 3, "promoted": True}
    counts = client.post("/v1/adoption", json={"entries": ["x"], "user": "a"}).get_json()
    assert counts["counts"]["x"] == {"adopters": 3, "mine": True} and counts["promote_at"] == 3
    assert client.post("/v1/adopt", json={"entry": "x"}).status_code == 400
    sub = {"id": "mine:f@1", "name": "f", "language": "python", "code": "def f(): pass", "license_spdx": "MIT",
           "owner_id": "a"}
    assert client.post("/v1/publish", json={"submission": sub}).get_json()["queued"] is True
    assert json.loads((tmp_path / "submissions.jsonl").read_text())["status"] == "pending_verification"
    assert client.post("/v1/publish", json={"submission": {"id": "x"}}).status_code == 400


# -- live sources ------------------------------------------------------------------

# Input: none
# Output: None
# Processing: Check a function is cut out by the extractor (Python), the outline (Go), and a window around the match (COBOL).
# Changed by: Claude Code
# Date: 2026-12-16
def test_cut_function_any_language():
    py = sources.cut_function(PY_FILE, "text.py", "python", ["slugify", "slug"])
    assert py["name"] == "slugify" and py["code"].startswith("def slugify")
    go = sources.cut_function(GO_FILE, "money.go", "go", ["cents", "parse"])
    assert go["name"] == "ParseCents" and go["code"].rstrip().endswith("}")
    cobol = sources.cut_function(COBOL_FILE, "PAYROLL.cbl", "cobol", ["net", "pay", "tax"])
    assert cobol["window"] and "COMPUTE NET-PAY" in cobol["code"] and len(cobol["code"].splitlines()) == 61
    assert sources.cut_function("nothing here", "a.cbl", "cobol", ["payroll"]) is None
    rust = "fn levenshtein(a: &str, b: &str) -> usize {\n    a.len() + b.len()\n}\n\n#[test]\nfn levenshtein_works() {\n    assert_eq!(levenshtein(\"a\", \"b\"), 2);\n}\n"
    cut = sources.cut_function(rust, "lib.rs", "rust", ["levenshtein"])
    assert cut["name"] == "levenshtein" and cut["signature"].startswith("(a: &str")  # never the test


# Input: monkeypatch
# Output: None
# Processing: Check GitHub code results: licence gate, archived and fork repositories dropped, popular repositories first, live ids.
# Changed by: Claude Code
# Date: 2026-12-16
def test_github_code_gates_and_orders(monkeypatch):
    from ml.ingest import code_search

    sha = "a" * 40
    hits = [{"repo": f"o/{n}", "path": "money.go", "commit": sha, "url": "", "fork": False}
            for n in ("small", "gpl", "archived", "big")]
    infos = {"o/small": {"license": "MIT", "stars": 2, "archived": False, "fork": False, "description": ""},
             "o/gpl": {"license": "GPL-3.0", "stars": 900, "archived": False, "fork": False, "description": ""},
             "o/archived": {"license": "MIT", "stars": 900, "archived": True, "fork": False, "description": ""},
             "o/big": {"license": "Apache-2.0", "stars": 5000, "archived": False, "fork": False, "description": "money"}}
    monkeypatch.setattr(code_search, "github_code", lambda form, **kw: hits)
    monkeypatch.setattr(code_search, "repo_info", lambda repo, fetch: infos[repo])
    monkeypatch.setattr(code_search, "raw_file", lambda repo, commit, path, fetch: GO_FILE)
    found = sources.github_code("parse cents from a money string", "go", fetch_json=lambda *a, **k: None)
    assert [f["repo"] for f in found] == ["o/big", "o/small"]
    assert found[0]["id"] == "live:github:o/big:ParseCents@aaaaaaa" and found[0]["license"] == "Apache-2.0"
    assert found[0]["url"].endswith("money.go#L4-L11")


# Input: none
# Output: None
# Processing: Check a registry search keeps packages about the need, most downloaded first, with the install line.
# Changed by: Claude Code
# Date: 2026-12-16
def test_registry_packages():
    reply = {"crates": [{"name": "slug", "description": "Convert a string to a slug", "downloads": 9_000_000},
                        {"name": "serde", "description": "Serialization", "downloads": 99_000_000},
                        {"name": "slugify-rs", "description": "slugs", "downloads": 1000}]}
    rows = sources.registry_packages("make a url slug", "rust", fetch_json=lambda url, **k: reply)
    assert [r["package"] for r in rows] == ["slug", "slugify-rs"] and rows[0]["install"] == "cargo add slug"
    assert sources.registry_packages("make a slug", "cobol", fetch_json=lambda *a, **k: reply) == []


# Input: home
# Output: None
# Processing: Check all providers run at once; a slow one is reported still looking, and its result is cached for the next ask.
# Changed by: Claude Code
# Date: 2026-12-16
def test_find_live_budget_and_cache(home):
    row = {"id": "live:github:o/r:f@1234567", "name": "f", "code": "x", "repo": "o/r"}

    # Input: query (str), language (str)
    # Output: list[dict]
    # Processing: A registry that answers after the budget.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def slow(query, language):
        time.sleep(0.4)
        return [{"package": "p", "install": "cargo add p"}]

    first = sources.find_live("q", "rust", budget=0.1, providers={"github": lambda q, l: [row], "registry": slow})
    assert first["pending"] == ["registry"] and first["code"][0]["id"] == row["id"]
    assert sources.found(row["id"])["name"] == "f"
    time.sleep(0.6)
    again = sources.find_live("q", "rust", budget=0.1, providers={})
    assert again["packages"][0]["package"] == "p" and not again["pending"]


# Input: home, tmp_path, monkeypatch
# Output: None
# Processing: Check adopting a live find adds it to the library once (cited, licence text, tagged adopted) and counts each user.
# Changed by: Claude Code
# Date: 2026-12-16
def test_adopt_adds_once_and_counts(home, tmp_path, monkeypatch):
    from ml.ingest import connectors

    monkeypatch.setattr(connectors, "canonical_license_text", lambda spdx, fetch: "MIT License text")
    library = tmp_path / "entries.jsonl"
    library.write_text("")
    row = {"id": "live:github:acme/money:ParseCents@aaaaaaa", "name": "ParseCents", "code": GO_FILE,
           "signature": "ParseCents(s string)", "doc": "reads cents", "repo": "acme/money", "path": "money.go",
           "commit": "a" * 40, "language": "go", "license": "MIT", "stars": 50, "from": "github",
           "url": "https://github.com/acme/money/blob/" + "a" * 40 + "/money.go#L4-L11"}
    sources._found[row["id"]] = row
    first = sources.adopt(row["id"], "ann", library=library)
    second = sources.adopt(row["id"], "bob", library=library)
    assert first == {"ok": True, "entry": "acme_money:ParseCents", "added": True, "adopters": 1, "promoted": False}
    assert second["added"] is False and second["adopters"] == 2
    record = json.loads(library.read_text())
    assert record["tags"][0] == "adopted" and record["license_text"] == "MIT License text"
    assert record["attribution_header"].startswith("// Vendored from acme/money at aaaaaaaaaaaa")
    from ml.ingest.dataset import entry_from_record

    assert entry_from_record(record).language == "go"
    assert sources.adopt("live:github:x/y:z@1", "ann", library=library)["ok"] is False


# Input: none
# Output: None
# Processing: Check merging: by fit, library first within a fit, a live result taking the library's worst place when it fits as well, never a better one.
# Changed by: Claude Code
# Date: 2026-12-16
def test_merge_library_first_and_room_for_live():
    lib = [{"block_id": "a", "fit": "strong"}, {"block_id": "b", "fit": "possible"}, {"block_id": "c", "fit": "weak"}]
    live = [{"block_id": "live:1", "fit": "possible"}]
    assert [c["block_id"] for c in federated.merge(lib, live, 3)] == ["a", "b", "live:1"]
    assert [c["block_id"] for c in federated.merge(lib[:2], live, 2)] == ["a", "live:1"]  # fits as well: shown
    strong = [{"block_id": "a", "fit": "strong"}, {"block_id": "a2", "fit": "strong"}]
    assert [c["block_id"] for c in federated.merge(strong, live, 2)] == ["a", "a2"]
    assert [c["block_id"] for c in federated.merge(lib[:1] + lib[2:], live, 2)] == ["a", "live:1"]


# -- personal library ----------------------------------------------------------

# Input: home, tmp_path
# Output: None
# Processing: Check suggestions, a private save that asks to publish, no saving twice, and publishing only with a listed licence.
# Changed by: Claude Code
# Date: 2026-12-16
def test_personal_save_and_publish(home, tmp_path):
    path = tmp_path / "text.py"
    path.write_text(PY_FILE)
    picks = personal.suggest_reusable(PY_FILE, str(path))
    assert [p["name"] for p in picks] == ["slugify"]  # tiny is too short to be worth a lookup
    saved = personal.save(str(path), "slugify", "ann")
    assert saved["saved"] and saved["visibility"] == "private" and "publish" in saved["ask"]
    assert personal.suggest_reusable(PY_FILE, str(path)) == []
    assert personal.save(str(path), "slugify", "ann")["already"] == saved["id"]
    record = personal.records()[0]
    assert record["owner_id"] == "ann" and record["visibility"] == "private"
    assert personal.publish(saved["id"], "GPL-3.0", "ann")["queued"] is False
    assert personal.publish(saved["id"], "MIT", "bob")["queued"] is False
    queued = personal.publish(saved["id"], "MIT", "ann")
    assert queued["queued"] and json.loads((home / "publish_queue.jsonl").read_text())["license_spdx"] == "MIT"


# Input: home, tmp_path
# Output: None
# Processing: Check a saved entry is private: its owner's search filter keeps it (whatever its licence), anyone else's drops it.
# Changed by: Claude Code
# Date: 2026-12-16
def test_personal_entries_are_private(home, tmp_path):
    from ml.ingest.dataset import entry_from_record
    from ml.retrieval.filters import FilterSpec

    path = tmp_path / "money.go"
    path.write_text(GO_FILE)
    personal.save(str(path), "ParseCents", "ann")
    entry = entry_from_record(personal.records()[0])
    assert entry.visibility.value == "private" and entry.owner_id == "ann" and entry.license == "LicenseRef-Personal"
    assert FilterSpec(requester_id="ann").matches(entry)
    assert not FilterSpec(requester_id="bob").matches(entry)
    assert not FilterSpec().matches(entry)
