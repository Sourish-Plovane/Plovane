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
