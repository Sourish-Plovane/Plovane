"""When the library has nothing that fits, search falls back to GitHub (network faked here)."""

from types import SimpleNamespace

from ml.serving import github_fallback as gf


class FakeEngine:
    """A library whose search answers weak until GitHub's find is added."""

    # Input: has_find (bool)
    # Output: None
    # Processing: Hold one entry when the GitHub find has been added.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def __init__(self, has_find: bool) -> None:
        entry = SimpleNamespace(id="acme_slugs:slugify", name="slugify", signature="(text)",
                                description="Turn text into a URL slug.", license="MIT",
                                source_url="https://github.com/acme/slugs", code="def slugify(text): ...")
        self.by_id = {entry.id: entry} if has_find else {}

    # Input: query (str), **kwargs
    # Output: dict
    # Processing: One weak, unrelated result.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def search(self, query, **kwargs):
        return {"ok": True, "error": None, "data": {"recommendations": [
            {"block_id": "x:make_str", "name": "make_str", "signature": "(value)", "comments": "Make a string.",
             "license": "BSD-3-Clause", "fit": "weak"}]}}


# Input: monkeypatch
# Output: None
# Processing: A weak library answer triggers the GitHub search; the find comes first, marked from github.
# Changed by: Claude Code
# Date: 2026-12-16
def test_weak_result_falls_back_to_github(monkeypatch):
    engines = iter([FakeEngine(False), FakeEngine(True)])
    current = {"engine": next(engines)}
    monkeypatch.setattr(gf, "get_engine", lambda: current["engine"])
    monkeypatch.setattr(gf, "reload_engine", lambda: current.update(engine=next(engines)))
    monkeypatch.setattr(gf, "enabled", lambda: True)
    report = {"added": [{"repo": "acme/slugs", "url": "https://github.com/acme/slugs", "license": "MIT"}],
              "functions": [{"repo": "acme/slugs", "function": {"name": "slugify"}, "stars": 120}],
              "packages": ["pip install python-slugify"], "refused": []}
    monkeypatch.setattr(gf, "look_on_github", lambda query, language: report)
    out = gf.search("slugify a string", language="python", k=3)
    top = out["data"]["recommendations"][0]
    assert top["id"] == "acme_slugs:slugify" and top["from"] == "github" and top["stars"] == 120
    assert out["data"]["github"]["added"] == ["acme/slugs (MIT)"]
    assert out["data"]["github"]["install_instead"] == ["pip install python-slugify"]


# Input: monkeypatch
# Output: None
# Processing: No GitHub search when the library fits, the language is unsupported, or the fallback is off.
# Changed by: Claude Code
# Date: 2026-12-16
def test_no_fallback_when_not_needed(monkeypatch):
    called = []
    monkeypatch.setattr(gf, "look_on_github", lambda *a: called.append(a) or {})
    monkeypatch.setattr(gf, "get_engine", lambda: FakeEngine(False))
    monkeypatch.setattr(gf, "enabled", lambda: True)
    gf.search("slugify", language="cpp")
    gf.search("slugify", language="python", online=False)
    monkeypatch.setattr(gf, "enabled", lambda: False)
    gf.search("slugify", language="python")
    assert called == []
    assert not gf.nothing_fits({"data": {"recommendations": [{"fit": "strong"}]}})
    assert gf.nothing_fits({"data": {"recommendations": []}})
