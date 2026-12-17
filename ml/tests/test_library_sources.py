"""Growing the library from GitHub, GitLab, Hugging Face, PyPI and npm: specs,
registry lookups, the Hugging Face snapshot, adding with citations, and the
HTTP routes. No network: every remote call goes through a fake."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from ml.ingest import connectors, library
from ml.ingest.connectors import ConnectorError, Source
from ml.ingest.local_source import open_repo
from ml.ingest.provenance import SourceRef

MIT = """MIT License

Copyright (c) 2024 Ada Example

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction.
"""

GPL = "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n"

HELPERS = '''def slugify(text):
    """Turn a title into a lowercase URL slug."""
    return "-".join(text.lower().split())


def clamp(value, low, high):
    """Keep a number between a lower and an upper bound."""
    return max(low, min(high, value))
'''


# Input: root (Path), files (dict[str, str]), remote (str)
# Output: Path
# Processing: A git repository on disk with the given files committed and an origin remote.
# Changed by: Claude Code
# Date: 2026-12-11
def make_repo(root: Path, files: dict[str, str], remote: str) -> Path:
    root.mkdir(parents=True)
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "init"],
                 ["remote", "add", "origin", remote]):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    return root


# Input: repos (dict[str, Path])
# Output: Callable
# Processing: A fetch function that opens local repositories instead of downloading, keyed by source key.
# Changed by: Claude Code
# Date: 2026-12-11
def local_fetch(repos: dict[str, Path]):
    # Input: source (Source)
    # Output: LocalRepo
    # Processing: Open the local repository standing in for a source.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def fetch(source: Source):
        if source.key not in repos:
            raise ConnectorError(f"no such source {source.key}")
        repo = open_repo(repos[source.key])
        return replace(repo, owner=source.owner, repo=source.repo, subdir=source.subdir)

    return fetch


# -- Specs and registries ---------------------------------------------------------


# Input: none
# Output: None
# Processing: Check that specs and URLs for each host parse to the right source.
# Changed by: Claude Code
# Date: 2026-12-11
def test_specs_and_urls_parse_to_sources():
    assert connectors.parse_spec("github:jd/tenacity") == Source("github", "jd", "tenacity")
    assert connectors.parse_spec("github:jd/tenacity@abc123").commit == "abc123"
    assert connectors.parse_spec("https://github.com/jd/tenacity.git") == Source("github", "jd", "tenacity")
    gl = connectors.parse_spec("https://gitlab.com/group/sub/project/-/tree/main")
    assert (gl.host, gl.owner, gl.repo) == ("gitlab", "group/sub", "project")
    space = connectors.parse_spec("hf:spaces/acme/demo")
    assert (space.host, space.kind, space.spec, space.url) == (
        "huggingface", "spaces", "hf:spaces/acme/demo", "https://huggingface.co/spaces/acme/demo")
    model = connectors.parse_spec("https://huggingface.co/acme/tiny-model")
    assert (model.kind, model.spec, model.url) == ("models", "hf:acme/tiny-model", "https://huggingface.co/acme/tiny-model")
    assert connectors.repo_from_url("git+https://github.com/TehShrike/deepmerge.git") == Source("github", "TehShrike", "deepmerge")
    assert connectors.repo_from_url("git@github.com:o/r.git") == Source("github", "o", "r")
    with pytest.raises(ConnectorError):
        connectors.parse_spec("tenacity")
    with pytest.raises(ConnectorError):
        connectors.parse_spec("bitbucket:o/r")


# Input: none
# Output: None
# Processing: Check that PyPI and npm packages resolve to their repositories, an npm monorepo package to its folder.
# Changed by: Claude Code
# Date: 2026-12-11
def test_registry_packages_resolve_to_their_repositories():
    pages = {
        "https://pypi.org/pypi/tenacity/json": {"info": {
            "home_page": "https://tenacity.readthedocs.io",
            "project_urls": {"Documentation": "https://docs", "Source": "https://github.com/jd/tenacity"}}},
        "https://registry.npmjs.org/@scope%2Fpkg": {
            "dist-tags": {"latest": "2.0.0"},
            "versions": {"2.0.0": {"repository": {"type": "git", "url": "git+https://github.com/org/mono.git",
                                                  "directory": "packages/pkg"}}}},
        "https://registry.npmjs.org/tiny": {"repository": "owner/tiny"},
        "https://pypi.org/pypi/nolink/json": {"info": {"project_urls": {"Home": "https://example.com"}}},
    }
    fake = lambda url, **_: pages.get(url)  # noqa: E731
    py = connectors.resolve("pypi:tenacity", fetch_json=fake)
    assert (py.spec, py.via) == ("github:jd/tenacity", "pypi:tenacity")
    npm = connectors.resolve("npm:@scope/pkg", fetch_json=fake)
    assert (npm.spec, npm.subdir, npm.key) == ("github:org/mono", "packages/pkg", "github:org/mono#packages/pkg")
    assert connectors.resolve("npm:tiny", fetch_json=fake).spec == "github:owner/tiny"
    with pytest.raises(ConnectorError, match="does not link"):
        connectors.resolve("pypi:nolink", fetch_json=fake)
    with pytest.raises(ConnectorError, match="no PyPI package"):
        connectors.resolve("pypi:missing", fetch_json=fake)


# Input: none
# Output: None
# Processing: Check that GitHub discovery puts permissively licensed repositories first and marks the rest ineligible.
# Changed by: Claude Code
# Date: 2026-12-11
def test_github_discovery_marks_licences():
    data = {"items": [
        {"full_name": "a/gpl", "license": {"spdx_id": "GPL-3.0"}, "stargazers_count": 900},
        {"full_name": "b/none", "license": None, "stargazers_count": 500},
        {"full_name": "c/mit", "license": {"spdx_id": "MIT"}, "stargazers_count": 40, "description": "retry"},
    ]}
    found = connectors.discover("github", "retry", language="python", fetch_json=lambda url, **_: data)
    assert [f.source.spec for f in found] == ["github:c/mit", "github:a/gpl", "github:b/none"]
    assert [f.eligible for f in found] == [True, False, False]
    assert found[0].as_dict()["spec"] == "github:c/mit"
    with pytest.raises(ConnectorError):
        connectors.discover("pypi", "x")


# -- Hugging Face -------------------------------------------------------------------------


# Input: card_license (str | None), files (dict[str, bytes])
# Output: tuple[Callable, Callable]
# Processing: Fake Hugging Face API and download functions for one Space.
# Changed by: Claude Code
# Date: 2026-12-11
def fake_hub(card_license: str | None, files: dict[str, bytes]):
    sha = "f" * 40
    info = {"id": "acme/demo", "sha": sha, "cardData": {"license": card_license} if card_license else {},
            "siblings": [{"rfilename": name} for name in [*files, "model.safetensors", "README.md"]]}

    # Input: url (str)
    # Output: Any
    # Processing: The Space listing, or GitHub's licence catalogue entry.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def fetch_json(url: str, **_):
        if url.startswith("https://api.github.com/licenses/"):
            return {"body": "MIT License\n\nCopyright (c) [year] [fullname]\n\nPermission is hereby granted..."}
        assert url == "https://huggingface.co/api/spaces/acme/demo"
        return info

    downloaded: list[str] = []

    # Input: url (str)
    # Output: bytes | None
    # Processing: One file of the Space at its SHA, recording what was asked for.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def download(url: str, **_):
        name = url.split(f"/resolve/{sha}/", 1)[1]
        downloaded.append(name)
        return files.get(name)

    return fetch_json, download, downloaded


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a Space with a licence only in its card is taken as declared, flagged for review and linked to Hugging Face.
# Changed by: Claude Code
# Date: 2026-12-11
def test_huggingface_space_with_a_declared_licence(tmp_path):
    connectors._LICENSE_TEXT_CACHE.clear()
    fetch_json, download, downloaded = fake_hub("mit", {"app.py": HELPERS.encode(), "utils/text.py": b"x = 1\n"})
    source = connectors.parse_spec("hf:spaces/acme/demo")
    repo = connectors.fetch(source, dest_root=tmp_path, fetch_json=fetch_json, download=download)
    assert repo.verdict.spdx_id == "MIT" and repo.license_basis == "declared"
    assert "model.safetensors" not in downloaded  # only code is downloaded
    assert "declared as MIT in the metadata" in repo.license_text
    records = library.harvest_one(repo)
    slug = next(r for r in records if r["name"] == "slugify")
    assert slug["id"] == "huggingface_acme_demo:slugify"
    assert slug["source"] == "huggingface" and slug["source_url"] == "https://huggingface.co/spaces/acme/demo"
    assert slug["source_permalink"].startswith(f"https://huggingface.co/spaces/acme/demo/blob/{'f' * 40}/app.py#L1")
    assert slug["needs_review"] and "license_file" in slug["missing"]
    assert "huggingface.co/spaces/acme/demo" in slug["credit"]
    assert "Vendored from huggingface.co/spaces/acme/demo" in slug["attribution_header"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a Space without a permissive licence downloads no code and is not usable.
# Changed by: Claude Code
# Date: 2026-12-11
def test_huggingface_space_without_a_licence_is_refused(tmp_path):
    fetch_json, download, downloaded = fake_hub("openrail", {"app.py": HELPERS.encode()})
    repo = connectors.fetch(connectors.parse_spec("hf:spaces/acme/demo"), dest_root=tmp_path,
                            fetch_json=fetch_json, download=download)
    assert not repo.verdict.usable and downloaded == []


# -- Adding to the library ---------------------------------------------------------


@pytest.fixture
def lib(tmp_path):
    """An empty library and sources file in a temporary folder."""
    return {"library": tmp_path / "entries.jsonl", "sources_file": tmp_path / "sources.json"}


# Input: tmp_path (Path), lib (dict)
# Output: None
# Processing: Check that adding a source appends cited entries, records the source, and skips it the second time.
# Changed by: Claude Code
# Date: 2026-12-11
def test_add_appends_cited_entries_and_records_the_source(tmp_path, lib):
    repo = make_repo(tmp_path / "r", {"LICENSE": MIT, "text_tools.py": HELPERS}, "https://github.com/ada/tools.git")
    fetch = local_fetch({"github:ada/tools": repo})
    report = library.add(["github:ada/tools"], fetch_fn=fetch, **lib)
    assert report["added"] == 2 and report["sources"][0]["status"] == "added"
    records = library.read_records(lib["library"])
    slug = next(r for r in records if r["name"] == "slugify")
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    assert slug["source_permalink"] == f"https://github.com/ada/tools/blob/{sha}/text_tools.py#L1-L3"
    assert slug["credit"] == "text_tools.py from ada/tools (c) Ada Example, MIT"
    assert slug["license_spdx"] == "MIT" and slug["license_basis"] == "file"
    sources = json.loads(lib["sources_file"].read_text())
    assert sources["entries"] == 2
    assert sources["sources"][0] | {"added_at": None} == {
        "repo": "ada/tools", "commit": sha, "entries": 2, "languages": {"python": 2},
        "url": "https://github.com/ada/tools", "license": "MIT", "license_basis": "file",
        "limit": library.PER_SOURCE, "added_at": None,
    }
    again = library.add(["github:ada/tools"], fetch_fn=fetch, **lib)
    assert again["added"] == 0 and again["sources"][0]["status"] == "already"
    listed = library.list_sources(lib["sources_file"])
    assert listed[0]["spec"] == "github:ada/tools" and listed[0]["entries"] == 2


# Input: tmp_path (Path), lib (dict)
# Output: None
# Processing: Check that copied code, copyleft sources, bad specs and the per-source limit are all handled.
# Changed by: Claude Code
# Date: 2026-12-11
def test_add_skips_copies_refuses_copyleft_and_limits_each_source(tmp_path, lib):
    first = make_repo(tmp_path / "a", {"LICENSE": MIT, "a.py": HELPERS}, "https://github.com/ada/tools.git")
    copy = make_repo(tmp_path / "b", {"LICENSE": MIT, "b.py": "# a copy\n" + HELPERS},
                     "https://gitlab.com/grace/fork.git")
    gpl = make_repo(tmp_path / "c", {"LICENSE": GPL, "c.py": HELPERS}, "https://github.com/x/gpl.git")
    fetch = local_fetch({"github:ada/tools": first, "gitlab:grace/fork": copy, "github:x/gpl": gpl})
    report = library.add(["github:ada/tools", "gitlab:grace/fork", "github:x/gpl", "nonsense"],
                         fetch_fn=fetch, per_source=1, **lib)
    statuses = {row["spec"]: row for row in report["sources"]}
    assert statuses["github:ada/tools"]["entries"] == 1
    assert statuses["github:ada/tools"]["skipped"] == {"over the per-source limit": 1}
    # The fork's slugify and clamp are the same code: one is a copy of what was
    # added, the other was dropped by the limit, so it is new and is added.
    assert statuses["gitlab:grace/fork"]["skipped"].get("same code already in the library") == 1
    assert statuses["github:x/gpl"]["status"] == "rejected" and "copyleft" in statuses["github:x/gpl"]["reason"]
    assert statuses["nonsense"]["status"] == "failed"
    gitlab = [r for r in library.read_records(lib["library"]) if r["source"] == "gitlab"]
    assert gitlab and gitlab[0]["id"].startswith("gitlab_grace_fork:")
    assert "/-/blob/" in gitlab[0]["source_permalink"]


# Input: tmp_path (Path), lib (dict)
# Output: None
# Processing: Check that removing a source takes its entries out, and that a dry run writes nothing.
# Changed by: Claude Code
# Date: 2026-12-11
def test_remove_and_dry_run(tmp_path, lib):
    repo = make_repo(tmp_path / "r", {"LICENSE": MIT, "t.py": HELPERS}, "https://github.com/ada/tools.git")
    fetch = local_fetch({"github:ada/tools": repo})
    dry = library.add(["github:ada/tools"], fetch_fn=fetch, dry_run=True, **lib)
    assert dry["added"] == 2 and not lib["library"].exists()
    library.add(["github:ada/tools"], fetch_fn=fetch, **lib)
    gone = library.remove(["github:ada/tools"], **lib)
    assert gone["removed"] == 2 and library.read_records(lib["library"]) == []
    assert json.loads(lib["sources_file"].read_text())["sources"] == []


# Input: tmp_path (Path), lib (dict)
# Output: None
# Processing: Check that rebuild reproduces the library from the sources file.
# Changed by: Claude Code
# Date: 2026-12-11
def test_rebuild_reproduces_the_library(tmp_path, lib):
    repo = make_repo(tmp_path / "r", {"LICENSE": MIT, "t.py": HELPERS}, "https://github.com/ada/tools.git")
    fetch = local_fetch({"github:ada/tools": repo})
    library.add(["github:ada/tools"], fetch_fn=fetch, **lib)
    before = library.read_records(lib["library"])
    lib["library"].unlink()
    report = library.rebuild(fetch_fn=fetch, log=lambda line: None, **lib)
    assert report == {"written": 2, "failed": []}
    assert library.read_records(lib["library"]) == before


# Input: none
# Output: None
# Processing: Check that GitHub permalinks are unchanged and other hosts get their own link shape.
# Changed by: Claude Code
# Date: 2026-12-11
def test_permalinks_per_host():
    gh = SourceRef("o", "r", "a.py", "abc", start_line=2, end_line=4)
    assert gh.permalink == "https://github.com/o/r/blob/abc/a.py#L2-L4" and gh.label == "o/r"
    gl = SourceRef("g/s", "p", "a.py", "abc", base_url="https://gitlab.com", blob="-/blob")
    assert gl.permalink == "https://gitlab.com/g/s/p/-/blob/abc/a.py" and gl.label == "gitlab.com/g/s/p"


# -- Embeddings ------------------------------------------------------------------------------


# Input: tmp_path (Path)
# Output: None
# Processing: Check that only entries with new text are embedded, and that the old whole-file cache seeds the store.
# Changed by: Claude Code
# Date: 2026-12-11
def test_library_vectors_encode_only_new_entries(tmp_path):
    from ml.schemas import Entry, EntryType
    from ml.serving.engine import library_vectors

    entries = [Entry(id=f"e{i}", type=EntryType.HELPER, name=f"f{i}", description=f"does {i}",
                     category="c", language="python", code=f"def f{i}(): pass") for i in range(3)]
    calls: list[int] = []

    # Input: batch (list[Entry])
    # Output: np.ndarray
    # Processing: A fake encoder that records how many entries it was given.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def encode(batch):
        calls.append(len(batch))
        return np.ones((len(batch), 4), dtype=np.float32) * len(calls)

    legacy = tmp_path / "library-old.npy"
    np.save(legacy, np.full((2, 4), 7.0, dtype=np.float32))  # does not match three entries: ignored
    store = tmp_path / "vectors.npz"
    vectors, computed = library_vectors(entries[:2], encode, store=store, legacy=legacy)
    assert computed == 0 and calls == [] and vectors[0][0] == 7.0  # seeded from the old cache
    vectors, computed = library_vectors(entries, encode, store=store)
    assert computed == 1 and calls == [1] and vectors.shape == (3, 4)
    _, computed = library_vectors(entries, encode, store=store)
    assert computed == 0 and calls == [1]


# -- HTTP ------------------------------------------------------------------------------------


@pytest.fixture
def service(monkeypatch):
    """The model service with library functions replaced by fakes."""
    pytest.importorskip("flask")
    from ml.serving.engine import Engine
    from ml.retrieval.embedding import HashingEmbeddingModel
    from ml.serving.service.app import create_app

    changed: list[bool] = []
    calls: dict[str, list] = {"add": []}

    # Input: specs (list[str]), **kwargs
    # Output: dict[str, Any]
    # Processing: A fake add that records its call and reports one entry added.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def fake_add(specs, **kwargs):
        calls["add"].append((specs, kwargs))
        return {"added": 1, "sources": [{"spec": specs[0], "status": "added"}], "library_entries": 1,
                "dry_run": kwargs.get("dry_run", False)}

    monkeypatch.setattr(library, "add", fake_add)
    monkeypatch.setattr(library, "list_sources", lambda: [{"spec": "github:o/r", "entries": 3}])
    monkeypatch.setattr(connectors, "discover", lambda where, query, **kw: [
        connectors.Found(Source("github", "o", "r"), license="MIT", eligible=True)])
    monkeypatch.delenv("PLOVANE_ADMIN_TOKEN", raising=False)
    engine = Engine(entries=[], embedding_model=HashingEmbeddingModel())
    app = create_app(engine_factory=lambda: engine, on_library_change=lambda: changed.append(True))
    return app.test_client(), changed, calls


# Input: service (tuple)
# Output: None
# Processing: Check the library routes: list, discover, add from this machine, and add refused without the token.
# Changed by: Claude Code
# Date: 2026-12-11
def test_library_routes(service, monkeypatch):
    client, changed, calls = service
    assert client.get("/v1/library/sources").get_json() == {"sources": [{"spec": "github:o/r", "entries": 3}], "entries": 3}
    found = client.post("/v1/library/discover", json={"where": "github", "query": "retry"}).get_json()
    assert found["results"][0]["spec"] == "github:o/r" and found["results"][0]["eligible"]
    assert client.post("/v1/library/discover", json={"where": "github"}).status_code == 400

    added = client.post("/v1/library/add", json={"sources": ["pypi:tenacity"], "per_source": 20})
    assert added.status_code == 200 and added.get_json()["added"] == 1
    assert calls["add"][0][0] == ["pypi:tenacity"] and calls["add"][0][1]["per_source"] == 20
    assert changed == [True]
    assert client.post("/v1/library/add", json={"sources": []}).status_code == 400

    monkeypatch.setenv("PLOVANE_ADMIN_TOKEN", "secret")
    assert client.post("/v1/library/add", json={"sources": ["pypi:x"]}).status_code == 403
    ok = client.post("/v1/library/add", json={"sources": ["pypi:x"]}, headers={"X-Plovane-Admin-Token": "secret"})
    assert ok.status_code == 200


# -- Keeping the library up to date ---------------------------------------------------------


# Input: tmp_path (Path), lib (dict)
# Output: None
# Processing: Check that update refreshes stale sources and adds only strict-enough new ones from the watchlist.
# Changed by: Claude Code
# Date: 2026-12-12
def test_update_refreshes_stale_sources_and_adds_from_the_watchlist(tmp_path, lib):
    from datetime import datetime, timezone

    lib["sources_file"].write_text(json.dumps({"entries": 0, "sources": [
        {"repo": "old/one", "commit": "a", "entries": 1, "limit": 150, "added_at": "2026-01-01T00:00:00+00:00"},
        {"repo": "new/two", "commit": "b", "entries": 1, "limit": 150, "added_at": "2026-12-10T00:00:00+00:00"},
        {"repo": "pinned/original", "commit": "c", "entries": 9},  # original harvest: never refreshed
    ]}))
    watch = tmp_path / "watch.json"
    watch.write_text(json.dumps({"max_new": 1, "min_stars": 100, "searches": [{"where": "github", "query": "x"}]}))
    found = [
        connectors.Found(Source("github", "old", "one"), stars=999, eligible=True),   # already in
        connectors.Found(Source("github", "gpl", "x"), stars=999, eligible=False, reason="copyleft"),
        connectors.Found(Source("github", "tiny", "x"), stars=5, eligible=True),
        connectors.Found(Source("huggingface", "o", "s", kind="spaces"), stars=999, eligible=True),
        connectors.Found(Source("github", "good", "a"), stars=500, eligible=True),
        connectors.Found(Source("github", "good", "b"), stars=400, eligible=True),     # over max_new
    ]
    calls: list[tuple] = []

    # Input: specs (list[str]), **kwargs
    # Output: dict[str, Any]
    # Processing: A fake add that records each call and reports success.
    # Changed by: Claude Code
    # Date: 2026-12-12
    def fake_add(specs, **kwargs):
        calls.append((specs[0], kwargs.get("refresh", False)))
        return {"added": 3, "sources": [{"spec": specs[0], "status": "added", "entries": 3, "commit": "c"}]}

    report = library.update(watchlist=watch, discover_fn=lambda *a, **k: found, add_fn=fake_add,
                            now=datetime(2026, 12, 12, tzinfo=timezone.utc), **lib)
    assert calls == [("github:old/one", True), ("github:good/a", False)]
    assert [r["spec"] for r in report["refreshed"]] == ["github:old/one"]
    assert [a["spec"] for a in report["added"]] == ["github:good/a"]
    refused = {r["spec"]: r["reason"] for r in report["refused"]}
    assert refused["github:gpl/x"] == "copyleft" and "stars" in refused["github:tiny/x"]
    assert "declared" in refused["hf:spaces/o/s"]
    stamped = json.loads(lib["sources_file"].read_text())["sources"][0]
    assert stamped["refreshed_at"].startswith("2026-12-12")


# Input: tmp_path (Path), monkeypatch
# Output: None
# Processing: Check that schedule writes a daily launchd job that reads the token at run time, and removes it.
# Changed by: Claude Code
# Date: 2026-12-12
def test_schedule_writes_and_removes_the_daily_job(tmp_path, monkeypatch):
    plist = tmp_path / "job.plist"
    monkeypatch.setattr(library, "LAUNCH_AGENT", plist)
    ran: list[list[str]] = []
    library.schedule(4, run=lambda args, **_: ran.append(args))
    text = plist.read_text()
    assert "<integer>4</integer>" in text and "ml.ingest.library update --warm" in text
    import plistlib

    job = plistlib.loads(plist.read_bytes())  # valid plist: "&&" is escaped
    assert "&& " in job["ProgramArguments"][2] and job["StartCalendarInterval"] == {"Hour": 4, "Minute": 0}
    assert "auth token" in text and "ghp_" not in text and "github_pat_" not in text
    assert ran[-1][:2] == ["launchctl", "load"]
    library.schedule(remove=True, run=lambda args, **_: ran.append(args))
    assert not plist.exists() and ran[-1][:2] == ["launchctl", "unload"]


# Input: tmp_path (Path), lib (dict)
# Output: None
# Processing: Check that private names and punctuation-only descriptions are dropped, and that registry packages are stamped on entries.
# Changed by: Claude Code
# Date: 2026-12-12
def test_internals_are_dropped_and_packages_stamped(tmp_path, lib):
    code = HELPERS + '''

def _private(x):
    """Something internal that nobody searches for."""
    return x
'''
    repo = make_repo(tmp_path / "r", {"LICENSE": MIT, "t.py": code}, "https://github.com/jd/tenacity.git")
    fetch = local_fetch({"github:jd/tenacity": repo})
    report = library.add(["pypi:tenacity"], fetch_fn=fetch,
                         resolve_fn=lambda spec: Source("github", "jd", "tenacity", via="pypi:tenacity"), **lib)
    row = report["sources"][0]
    records = library.read_records(lib["library"])
    assert row["entries"] == 2 and not any(r["name"].startswith("_") for r in records)
    assert {r["package"] for r in records} == {"pypi:tenacity"}
    assert library.worth_keeping({"name": "dump_byte", "description": "!"}) is False
    assert library.worth_keeping({"name": "email", "description": "Validate an email address."}) is True
    assert library.tidy(**lib)["dropped"] == 0


# Input: none
# Output: None
# Processing: Clients for web services are not offered as packages for a helper need; ordinary packages are.
# Changed by: Claude Code
# Date: 2026-12-16
def test_service_clients_are_not_offered():
    from ml.serving.sources import service_client

    assert service_client({"package": "launchdarkly_api"}) and service_client({"package": "verifalia/sdk"})
    assert service_client({"package": "apiverve_filesizeformatter"}) and service_client({"package": "citypay-api-client-php"})
    assert not service_client({"package": "deep_merge"}) and not service_client({"package": "fastest-levenshtein"})
    assert not service_client({"package": "rapidfuzz"})  # "api" inside a word is not the word api
