"""Configuration files (CI workflows, Dockerfiles, compose, TOML) enter the library as whole-file templates."""

from types import SimpleNamespace

from ml.ingest.categorize import categorize
from ml.ingest.extract import extract
from ml.serving.reuse import insert_helper

WORKFLOW = """# This workflow will install Python dependencies and run tests
name: Python application
on:
  push:
    branches: [ $default-branch ]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - run: pytest
"""

DOCKERFILE = """FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 8000
ENV PORT=8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0"]
"""


# Input: none
# Output: None
# Processing: A workflow becomes a yaml template described by its own name and comment, filed under build tooling.
# Changed by: Claude Code
# Date: 2026-12-16
def test_workflow_template():
    [unit] = extract(WORKFLOW, "ci/python-app.yml")
    assert unit.is_template and unit.language == "yaml" and unit.name == "python-app.yml"
    assert unit.docstring.startswith("GitHub Actions workflow: Python application")
    assert unit.self_contained
    assert categorize(unit.name, unit.language, "ci/python-app.yml") == "build-tooling"


# Input: none
# Output: None
# Processing: A Dockerfile is named with its folder and described by its base image; repo-only config is skipped.
# Changed by: Claude Code
# Date: 2026-12-16
def test_dockerfile_and_skips():
    [unit] = extract(DOCKERFILE, "fastapi/Dockerfile")
    assert unit.name == "fastapi/Dockerfile" and unit.language == "dockerfile"
    assert "built from python:3.12-slim" in unit.docstring
    assert extract(WORKFLOW, "codecov.yml") == []


# Input: tmp_path (Path)
# Output: None
# Processing: use_helper on a starter template reports the placeholders left to fill in.
# Changed by: Claude Code
# Date: 2026-12-16
def test_insert_reports_placeholders(tmp_path):
    entry = SimpleNamespace(name="python-app.yml", signature=None, language="yaml", code=WORKFLOW,
                            attribution_header="# Licence: MIT", credit=None, license="MIT")
    reply = insert_helper(entry, tmp_path / ".github/workflows/ci.yml")
    assert reply["inserted"] and reply["fill_in"] == ["$default-branch"]
    assert (tmp_path / ".github/workflows/ci.yml").read_text().startswith("# Licence: MIT\n")


# Input: none
# Output: None
# Processing: Only searches for configuration languages alone skip the cross-encoder.
# Changed by: Claude Code
# Date: 2026-12-16
def test_config_only_searches():
    from ml.ranking.pipeline import config_only
    from ml.schemas import ProjectContext, Request

    ask = lambda *langs: Request(query="ci", project_context=ProjectContext(languages=langs), k=3)  # noqa: E731
    assert config_only(ask("yaml")) and config_only(ask("Dockerfile", "toml"))
    assert not config_only(ask()) and not config_only(ask("yaml", "python"))


# Input: tmp_path (Path)
# Output: None
# Processing: Using a helper writes its licence text to THIRD_PARTY_LICENSES at the project root, once per source, as its attribution header promises.
# Changed by: Claude Code
# Date: 2026-12-20
def test_use_writes_the_licence_once_at_the_project_root(tmp_path):
    (tmp_path / ".git").mkdir()
    entry = SimpleNamespace(name="retry_call", signature="(f)", language="python", id="invl_retry:retry_call",
                            code="def retry_call(f):\n    return f()\n", credit=None, license="Apache-2.0",
                            attribution_header="# Licence: Apache-2.0 -- full text in THIRD_PARTY_LICENSES",
                            source_url="https://github.com/invl/retry", license_text="Apache License\nVersion 2.0")
    reply = insert_helper(entry, tmp_path / "app" / "backoff.py")
    notices = tmp_path / "THIRD_PARTY_LICENSES"
    assert reply["licenses_file"] == str(notices)
    assert notices.read_text() == "== https://github.com/invl/retry (Apache-2.0) ==\n\nApache License\nVersion 2.0\n"
    insert_helper(SimpleNamespace(**{**vars(entry), "name": "retry_again", "code": "def retry_again(f):\n    return f()\n"}),
                  tmp_path / "app" / "other.py")
    assert notices.read_text().count("== https://github.com/invl/retry") == 1
