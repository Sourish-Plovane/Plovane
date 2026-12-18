"""Plovane's models as an MCP server (stdio).

    python -m backend.mcp_server

Basic tools: search_helpers, find_helpers_in_file, get_helper,
list_categories, model_status. Complex tools: rerank_candidates,
check_file_against_library, recommend_for_file, explain_ranking,
batch_search. Library tools: list_library_sources, discover_library_sources,
add_to_library. Plus ask_llm, which forwards a prompt to Claude or OpenAI.
See backend/mcp_server/README.md.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:  # mcp 2.x renamed FastMCP to MCPServer; same decorator API
    from mcp.server.mcpserver import MCPServer
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer

from ml.serving import llm
from ml.serving.engine import get_engine, reload_engine

INSTRUCTIONS = """\
Plovane's code library: verified, licence-checked helper functions and templates taken from
GitHub, GitLab, Hugging Face, PyPI and npm, each cited (source link at a pinned commit,
copyright holder, licence).

Before writing a small, general-purpose function (retrying a call, validating input, parsing,
formatting, slugs, ids, dates), search the library with search_helpers, passing the project's
language and its installed packages as dependencies. When a result's package is already
installed, import it from the package instead of copying the code. When you copy a result,
keep its attribution comment (get_helper returns it as attribution_header) and its licence.

This server does not edit the whiteboard: Plovane updates it on its own as the code changes."""

mcp = MCPServer("plovane", instructions=INSTRUCTIONS)


# Input: path (str | None), code (str | None), filename (str | None)
# Output: tuple[str, str]
# Processing: A file's source and name, from a path or pasted code.
# Changed by: Sourish
# Date: 2026-10-18
def _source(path: str | None, code: str | None, filename: str | None) -> tuple[str, str]:
    if path:
        file = Path(path).expanduser()
        return file.read_text(errors="replace"), file.name
    if code is None or not filename:
        raise ValueError("pass either path, or code together with filename (for the language)")
    return code, filename


# -- Basic ---------------------------------------------------------------------


# Input: query (str), language (str | None), k (int), dependencies (list[str] | None), drop_in_only (bool)
# Output: dict[str, Any]
# Processing: MCP tool: search the library with the full B06 pipeline.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def search_helpers(
    query: str, language: str | None = None, k: int = 5,
    dependencies: list[str] | None = None, drop_in_only: bool = False,
) -> dict[str, Any]:
    """Search the helper library for code that does what `query` describes.

    language: "python", "javascript", "typescript" or "cpp"; set it whenever
    known. dependencies: packages the project already has. drop_in_only: only
    code that needs nothing new installed. Returns the B06 envelope, best first.
    """
    return get_engine().search(query, language=language, k=k,
                               dependencies=dependencies, drop_in_only=drop_in_only)


# Input: path (str | None), code (str | None), filename (str | None), helpers_only (bool)
# Output: dict[str, Any]
# Processing: MCP tool: list the standalone helpers in one file.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def find_helpers_in_file(
    path: str | None = None, code: str | None = None, filename: str | None = None,
    helpers_only: bool = False,
) -> dict[str, Any]:
    """List the functions in one file that stand alone as reusable helpers.

    Give `path`, or paste `code` with a `filename` such as "utils.py". Each
    helper comes with its imports and paste-ready code; near helpers list the
    names they still depend on. Rule-based, no model needed.
    """
    from ml.ingest.find_helpers import find_helpers

    source, name = _source(path, code, filename)
    report = find_helpers(source, name)
    if helpers_only:
        report = {k: v for k, v in report.items() if k not in ("near_helpers", "unchecked")}
    return report


# Input: block_id (str)
# Output: dict[str, Any]
# Processing: MCP tool: one library entry in full.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def get_helper(block_id: str) -> dict[str, Any]:
    """Fetch one library entry in full, code included, by its block_id
    (e.g. "axios_axios:combineURLs")."""
    return get_engine().get(block_id)


# Input: language (str | None)
# Output: dict[str, Any]
# Processing: MCP tool: library entry counts by category and language.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def list_categories(language: str | None = None) -> dict[str, Any]:
    """What the library holds: entry counts by category and language."""
    return get_engine().categories(language)


# Input: none
# Output: dict[str, Any]
# Processing: MCP tool: loaded models, device, accuracy and LLM keys set.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def model_status() -> dict[str, Any]:
    """Which models are loaded, on what device, and their measured accuracy.
    The first call loads the models (up to a minute or two)."""
    try:
        status = get_engine().status()
    except Exception as exc:  # report a broken setup rather than crash the tool
        status = {"error": str(exc)}
    return status | {"llm_keys_set": llm.configured()}


# -- Complex -------------------------------------------------------------------


# Input: query (str), candidates (list[dict]), language (str | None)
# Output: dict[str, Any]
# Processing: MCP tool: cross-encoder scores for the caller's snippets.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def rerank_candidates(query: str, candidates: list[dict], language: str | None = None) -> dict[str, Any]:
    """Score your own code snippets against a query with the trained
    cross-encoder, best first.

    candidates: [{"name": ..., "code": ..., "docstring"?: ..., "signature"?: ...,
    "id"?: ...}]. Scores order these candidates only; they are not probabilities.
    """
    return get_engine().rerank(query, candidates, language=language)


# Input: path (str | None), code (str | None), filename (str | None)
# Output: dict[str, Any]
# Processing: MCP tool: mark each function in a file in_library, similar_exists or new.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def check_file_against_library(
    path: str | None = None, code: str | None = None, filename: str | None = None,
) -> dict[str, Any]:
    """For each function in a file, say whether the library already has it.

    verdict is "in_library" (same helper; use the library's), "similar_exists"
    (a close relative worth comparing), or "new" (a candidate to contribute).
    """
    source, name = _source(path, code, filename)
    return get_engine().check_file(source, name)


# Input: path (str | None), code (str | None), filename (str | None), k (int)
# Output: dict[str, Any]
# Processing: MCP tool: library helpers that fit what a file does.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def recommend_for_file(
    path: str | None = None, code: str | None = None, filename: str | None = None, k: int = 5,
) -> dict[str, Any]:
    """Suggest library helpers that fit what a file does, leaving out the
    ones the file already contains."""
    source, name = _source(path, code, filename)
    return get_engine().recommend_for_file(source, name, k=k)


# Input: query (str), language (str | None), k (int)
# Output: dict[str, Any]
# Processing: MCP tool: every stage's rank and score for the top results.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def explain_ranking(query: str, language: str | None = None, k: int = 5) -> dict[str, Any]:
    """Show why the top results rank where they do: keyword rank, vector rank,
    fused rank, cross-encoder score and final score for each."""
    return get_engine().explain(query, language=language, k=k)


# Input: queries (list[str]), language (str | None), k (int)
# Output: dict[str, Any]
# Processing: MCP tool: several library searches in one call.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def batch_search(queries: list[str], language: str | None = None, k: int = 3) -> dict[str, Any]:
    """Run several library searches in one call, e.g. one per step of a plan."""
    return get_engine().batch(queries, language=language, k=k)


# -- External models -----------------------------------------------------------


# -- Library ---------------------------------------------------------------------


# Input: none
# Output: dict[str, Any]
# Processing: MCP tool: where the library's code came from.
# Changed by: Claude Code
# Date: 2026-12-11
@mcp.tool()
def list_library_sources() -> dict[str, Any]:
    """The repositories the helper library was taken from: link, pinned commit,
    licence and how many entries each gave."""
    from ml.ingest.library import list_sources

    rows = list_sources()
    return {"sources": rows, "entries": sum(r["entries"] or 0 for r in rows)}


# Input: where (str), query (str), language (str | None), kind (str), limit (int)
# Output: dict[str, Any]
# Processing: MCP tool: search GitHub, GitLab, Hugging Face or npm for code to add to the library.
# Changed by: Claude Code
# Date: 2026-12-11
@mcp.tool()
def discover_library_sources(
    where: str, query: str, language: str | None = None, kind: str = "spaces", limit: int = 10,
) -> dict[str, Any]:
    """Search for repositories of reusable code. where: "github", "gitlab",
    "huggingface" (kind: "spaces", "models" or "datasets") or "npm". Each result
    has a spec to pass to add_to_library and says whether its licence is
    permissive enough to copy from. Nothing is downloaded."""
    from ml.ingest import connectors

    try:
        found = connectors.discover(where, query, language=language, kind=kind, limit=limit)
    except connectors.ConnectorError as exc:
        return {"error": str(exc)}
    return {"results": [f.as_dict() for f in found]}


# Input: sources (list[str]), per_source (int), dry_run (bool)
# Output: dict[str, Any]
# Processing: MCP tool: add sources to the library with their citations, then reload it.
# Changed by: Claude Code
# Date: 2026-12-11
@mcp.tool()
def add_to_library(sources: list[str], per_source: int = 150, dry_run: bool = False) -> dict[str, Any]:
    """Add helper functions and templates from sources to Plovane's library.
    Specs: "github:owner/repo", "gitlab:group/project", "hf:spaces/owner/name",
    "hf:owner/model", "pypi:package", "npm:package", or a repository URL.
    Each source is pinned to a commit and must have a permissive licence; every
    entry is cited (permalink, copyright holder, licence). Code already in the
    library is skipped. Use dry_run to see what would be added."""
    from ml.ingest.library import add

    report = add(sources, per_source=per_source, dry_run=dry_run)
    if report["added"] and not dry_run:
        reload_engine()
    return report


# Input: prompt (str), provider (str), model (str | None), system (str | None), max_tokens (int)
# Output: dict[str, Any]
# Processing: MCP tool: send a prompt to Claude, OpenAI or DeepSeek.
# Changed by: Sourish
# Date: 2026-10-22
@mcp.tool()
def ask_llm(
    prompt: str, provider: str = "anthropic", model: str | None = None,
    system: str | None = None, max_tokens: int = 1024,
) -> dict[str, Any]:
    """Send a prompt to a hosted model: provider "anthropic" (Claude), "openai"
    or "deepseek". Needs ANTHROPIC_API_KEY, OPENAI_API_KEY or DEEPSEEK_API_KEY
    in the server's environment. model defaults to claude-sonnet-5-5, gpt-5 or
    deepseek-chat (deepseek-reasoner for step-by-step reasoning)."""
    return llm.ask(prompt, provider=provider, model=model, system=system, max_tokens=max_tokens)


# Input: none
# Output: None
# Processing: Run over stdio.
# Changed by: Sourish
# Date: 2026-10-18
def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
