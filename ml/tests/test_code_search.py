"""Finding reusable code on the web for one need: GitHub code search, packages people use, Hugging Face models."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

import pytest

from ml.ingest import code_search
from ml.ingest.code_search import Pace, find_code, find_models, imports_of, keywords, packages_for, task_of

ISBN_FILE = '''import re
import isbnlib


def is_isbn13(code):
    """Check an ISBN-13 number's check digit."""
    digits = [int(c) for c in code if c.isdigit()]
    return len(digits) == 13 and sum(d * (3 if i % 2 else 1) for i, d in enumerate(digits)) % 10 == 0


def unrelated(x):
    """Add one."""
    return x + 1
'''


# Input: monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: Every test starts with empty caches and a token, so GitHub code search is allowed.
# Changed by: Claude Code
# Date: 2026-12-14
@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setattr(code_search, "_repos", {})
    monkeypatch.setattr(code_search, "_packages", {})


# Input: routes (dict[str, Any])
# Output: Any
# Processing: A stand-in for http_json answering by the start of the URL (None for anything else, like a 404).
# Changed by: Claude Code
# Date: 2026-12-14
def fake_json(routes: dict[str, Any]) -> Any:
    # Input: url (str), **_ (Any)
    # Output: Any
    # Processing: The first route whose prefix starts the URL.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def fetch(url: str, **_: Any) -> Any:
        return next((answer for prefix, answer in routes.items() if url.startswith(prefix)), None)

    return fetch


# Input: files (dict[str, str])
# Output: Any
# Processing: A stand-in for http_bytes serving raw GitHub files by the end of their URL.
# Changed by: Claude Code
# Date: 2026-12-14
def fake_bytes(files: dict[str, str]) -> Any:
    # Input: url (str), **_ (Any)
    # Output: bytes | None
    # Processing: The file whose name ends the URL.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def fetch(url: str, **_: Any) -> bytes | None:
        return next((text.encode() for name, text in files.items() if url.endswith(name)), None)

    return fetch


# Input: None
# Output: None
# Processing: A need's words put what it is about first: generic verbs last, version numbers dropped.
# Changed by: Claude Code
# Date: 2026-12-14
def test_keywords_put_the_subject_first() -> None:
    assert keywords("validate an ISBN-10 or ISBN-13 number") == ["isbn", "validate", "number"]
    assert keywords("retry failed HTTP requests with backoff")[:2] == ["requests", "backoff"]
    assert task_of("summarize book reviews") == "summarization" and task_of("make a slug") is None


# Input: None
# Output: None
# Processing: The pace waits when a minute's code searches are used up, and not before.
# Changed by: Claude Code
# Date: 2026-12-14
def test_the_pace_waits_for_the_rate_limit() -> None:
    now, slept = [0.0], []
    pace = Pace(per_minute=2, clock=lambda: now[0], sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)))
    pace.wait()
    pace.wait()
    assert slept == []
    pace.wait()
    assert slept and 59 <= slept[0] <= 61


# Input: None
# Output: None
# Processing: Imports are read as outside packages: not the standard library, Node's own modules or the repository's own code.
# Changed by: Claude Code
# Date: 2026-12-14
def test_imports_are_outside_packages_only() -> None:
    assert imports_of(ISBN_FILE + "from mytool import x\n", "mytool/core.py", "me/mytool") == {"isbnlib"}
    js = "const fs = require('fs');\nimport slugify from 'slugify';\nimport { a } from './local';\nimport x from '@scope/pkg/sub';"
    assert imports_of(js, "src/a.js", "me/app") == {"slugify", "@scope/pkg"}


# Input: None
# Output: None
# Processing: Code search returns the matching function with its pinned link and licence, refuses an unlicensed repository, and needs a token.
# Changed by: Claude Code
# Date: 2026-12-14
def test_find_code_names_the_function_and_refuses_unlicensed_code(monkeypatch: pytest.MonkeyPatch) -> None:
    commit = "a" * 40
    routes = {
        "https://api.github.com/search/code": {"items": [
            {"repository": {"full_name": "good/isbn", "fork": False}, "path": "isbn/check.py",
             "html_url": f"https://github.com/good/isbn/blob/{commit}/isbn/check.py"},
            {"repository": {"full_name": "closed/isbn", "fork": False}, "path": "check.py",
             "html_url": f"https://github.com/closed/isbn/blob/{commit}/check.py"}]},
        "https://api.github.com/repos/good/isbn": {"license": {"spdx_id": "MIT"}, "stargazers_count": 120, "size": 50},
        "https://api.github.com/repos/closed/isbn": {"license": None, "stargazers_count": 5, "size": 50},
        "https://api.github.com/search/repositories": {"items": []},
    }
    monkeypatch.setattr(code_search, "package_of", lambda *a, **k: None)
    report = find_code("validate an ISBN-13", "python", fetch_json=fake_json(routes),
                       fetch_bytes=fake_bytes({"check.py": ISBN_FILE}), pace=Pace(per_minute=100, sleep=lambda s: None))
    assert [(f["repo"], f["function"]["name"]) for f in report["found"]] == [("good/isbn", "is_isbn13")]
    assert report["found"][0]["url"].startswith(f"https://github.com/good/isbn/blob/{commit}/isbn/check.py#L")
    assert report["refused"][0]["repo"] == "closed/isbn" and "licence" in report["refused"][0]["reason"]
    monkeypatch.delenv("GITHUB_TOKEN")
    with pytest.raises(code_search.ConnectorError, match="token"):
        find_code("validate an ISBN", "python", fetch_json=fake_json(routes))


# Input: None
# Output: None
# Processing: A package that other projects' code for the need imports is offered with its install line; one that is not about the need, or whose licence fails, is not.
# Changed by: Claude Code
# Date: 2026-12-14
def test_packages_people_import_for_the_need_are_offered() -> None:
    routes = {
        "https://pypi.org/pypi/tenacity/json": {"info": {"name": "tenacity", "summary": "Retry code until it succeeds",
                                                        "license": "Apache 2.0"}},
        "https://pypi.org/pypi/requests/json": {"info": {"name": "requests", "summary": "Python HTTP for Humans.",
                                                        "license": "Apache 2.0"}},
        "https://pypi.org/pypi/retrylib/json": {"info": {"name": "retrylib", "summary": "Retry things",
                                                        "license": "GPL-3.0"}},
        "https://api.github.com/search/repositories": {"items": []},
    }
    votes = Counter({"requests": 9, "tenacity": 3, "retrylib": 2, "rare": 1})
    found = packages_for("retry failed HTTP requests with backoff", "python", votes, fetch_json=fake_json(routes),
                         fetch_bytes=fake_bytes({}))
    assert [(p["install"], p["license"], p["used_by"]) for p in found] == [("pip install tenacity", "Apache-2.0", 3)]


# Input: None
# Output: None
# Processing: A repository tagged with the need's topic that publishes a package is offered, found through its manifest and checked against the registry.
# Changed by: Claude Code
# Date: 2026-12-14
def test_a_popular_repository_tagged_with_the_need_gives_its_package() -> None:
    routes = {
        "https://api.github.com/search/repositories": {"items": [
            {"full_name": "un33k/python-slugify", "description": "Returns unicode slugs", "stargazers_count": 1600,
             "license": {"spdx_id": "MIT"}, "language": "Python"}]},
        "https://pypi.org/pypi/python-slugify/json": {"info": {"project_urls": {"Source": "https://github.com/un33k/python-slugify"}}},
    }
    files = {"pyproject.toml": '[project]\nname = "python-slugify"\n'}
    found = packages_for("make a URL slug from a title", "python", Counter(), fetch_json=fake_json(routes),
                         fetch_bytes=fake_bytes(files))
    assert found[0]["install"] == "pip install python-slugify" and found[0]["stars"] == 1600


# Input: None
# Output: None
# Processing: An AI task gets the most downloaded model whose licence passes, with the line that runs it.
# Changed by: Claude Code
# Date: 2026-12-14
def test_models_for_an_ai_task_pass_the_licence_gate() -> None:
    routes = {"https://huggingface.co/api/models": [
        {"id": "closed/sum", "pipeline_tag": "summarization", "tags": ["license:other"], "downloads": 9_000_000},
        {"id": "facebook/bart-large-cnn", "pipeline_tag": "summarization", "tags": ["license:mit"], "downloads": 1_000_000}]}
    models = find_models("summarize book reviews", fetch_json=fake_json(routes))
    assert [m["model"] for m in models] == ["facebook/bart-large-cnn"]
    assert 'pipeline("summarization", model="facebook/bart-large-cnn")' in models[0]["use"]
    assert json.dumps(models)  # plain data, ready for the agent
