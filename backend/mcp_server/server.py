"""Plovane's models as an MCP server (stdio).

    python -m backend.mcp_server

Basic tools: search_helpers, use_helper, outline_code, read_lines, read_symbol, find_callers, find_helpers_in_file, get_helper,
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
from ml.serving.decision import TEMPLATE_MIN_LINES
from ml.serving.engine import covered_languages, get_engine, reload_engine

INSTRUCTIONS = """\
Plovane's code library: verified, licence-checked helper functions and templates taken from
GitHub, GitLab, Hugging Face, PyPI and npm, each cited (source link at a pinned commit,
copyright holder, licence).

The library holds code in {covered}. Search only in those languages (and for config templates): elsewhere a
search finds too little to pay for itself, so write the function yourself or install a package you know.

Before writing a general-purpose function that would take you more than about 15 lines
(retrying with backoff, debouncing, parsing a format, validating input, deep merging), search
the library with search_helpers, passing the project's language and its installed packages as
dependencies. Write one-liners and tiny functions yourself: a search costs more than they do.
Each result is one line: id, name(signature) and summary, licence, and a fit: strong (use it),
possible (check the signature) or weak (nothing fits: write it yourself and do not search again
for it). Each search also looks live at GitHub code (any language, popular repositories first), package
registries and Hugging Face. Live code comes marked from: github and unchecked (treat it as a possible fit);
using it adds it to the library with its citation. data.live.install_instead names packages that already do
it. Every reply ends with advice: "use", "check" or "write". It weighs how likely the
best result is right against what writing the code yourself costs. Follow it, and take a result only when
you have no better idea: if you know a short way to write it, pass own_lines (how long yours would be)
and the advice measures the library against that. When a result says 'installed', import it from that package. Otherwise call use_helper(id, path): it writes the
helper into your file with its attribution comment and licence, so you never type the code out.
Pass path (the file you are writing) to search_helpers and a "use" is written there in the same call
(data.written): no use_helper call needed. When the advice is "write" and it names a package, installing
that package beats writing the code.
Writing a CI workflow, Dockerfile or config file? Type it yourself if it would be under about
{template_lines} lines: a template must still be read and edited for your project, which costs more than typing a
short file. For a longer one, search with language "yaml", "dockerfile" or "toml" passing own_lines, and
use_helper the template into the file (replace any fill_in placeholders it reports).
Planning several functions? batch_search them in one call. Pass with_code=True only to read the
code before choosing.

When you know the function's or class's name (the task names it, a stack trace, an import), call
read_symbol(path, name) directly ("name" or "Class.method"): one call, just that definition; do not
outline first. Use outline_code only to discover names you do not know: it lists one line per
definition, "start-end name(args)", then read_lines(path, start, end) for the part you need,
instead of reading whole files.

To find who calls a function or method (adding a parameter, renaming, changing what it returns), call
find_callers(path, name) on the project folder instead of grep: one line per call site,
"path:line[-end]  <call line>  @enclosing_function start-end", strings, comments, imports and the
definition left out. Then read_lines(path, line, end) only for the calls you must see whole, and Edit.

After you write a function that looks reusable, call suggest_reusable_code(path). For a chunk the person
wants to keep, save_to_my_library(path, name) saves it privately (only they find it in later searches), then
ask them the question its reply gives: whether to publish it to the Plovane library. Call
publish_to_library only when they say yes, with the licence they choose. Never publish without asking.

This server does not edit the whiteboard: Plovane updates it on its own as the code changes."""

mcp = MCPServer("plovane", instructions=INSTRUCTIONS.format(covered=", ".join(covered_languages()) or "no language yet",
                                                              template_lines=TEMPLATE_MIN_LINES))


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


# Input: query (str), language (str | None), k (int), dependencies (list[str] | None), drop_in_only (bool), with_code (bool), own_lines (int | None), path (str | None)
# Output: dict[str, Any]
# Processing: MCP tool: search the library with the full B06 pipeline; brief by default; with a path, a "use" is written straight in.
# Changed by: Claude Code
# Date: 2026-12-15
@mcp.tool()
def search_helpers(
    query: str, language: str | None = None, k: int = 3,
    dependencies: list[str] | None = None, drop_in_only: bool = False,
    with_code: bool = False, own_lines: int | None = None, path: str | None = None,
) -> dict[str, Any]:
    """Search the helper library for code that does what `query` describes.

    language: "python", "javascript", "typescript", "cpp", "css", "html", or
    "yaml" / "dockerfile" / "toml" for CI workflows and config templates; set it
    whenever known (a TypeScript search also sees JavaScript code). dependencies: packages the project already has. drop_in_only: only
    code that needs nothing new installed. Results come best first, without
    code: each is {id, use: "name(signature) — summary", license, fit}. Pick one,
    then call use_helper(id, path) to write it into your file, or get_helper
    to read it. with_code=True returns the code too (about five times longer).
    fit strong: use it (right 9 times in 10); possible: check the signature
    first; weak: nothing fits, write it yourself.
    Every search also looks live at GitHub code (any language, COBOL to CUDA,
    licence-cleared, popular repositories first), package registries and
    Hugging Face. Live code (ids starting live:) is marked from: github and
    unchecked: check it like a possible fit; use_helper adds it to the library
    with its citation. data.live.install_instead names packages that do it.
    data.advice decides for you, weighing how likely the best result is right
    against what writing it yourself costs: do "use" (use_helper(id)), "check"
    (get_helper(id), keep it only if it beats what you would write) or "write"
    (write it yourself). If you already know how to write it, pass own_lines
    (how long yours would be): a short idea of your own wins unless the
    library's is nearly certain. path: the file the helper is for; when the
    advice is "use" it is written there straight away (data.written), so no
    use_helper call is needed.
    """
    from ml.serving import federated

    return federated.search(query, language=language, k=k, dependencies=dependencies,
                            drop_in_only=drop_in_only, brief=not with_code, own_lines=own_lines, path=path)


# Input: block_id (str), path (str), create (bool)
# Output: dict[str, Any]
# Processing: MCP tool: write one helper, attribution first, into a file.
# Changed by: Claude Code
# Date: 2026-12-15
@mcp.tool()
def use_helper(block_id: str, path: str, create: bool = True) -> dict[str, Any]:
    """Write a library helper into a file, so you do not have to type it.

    Appends the helper (with its attribution comment and licence line) to the
    end of `path`; for Python its imports go up with the file's imports. Does
    nothing if the file already defines that name. Returns the name and
    signature to call. Prefer this to copying code from get_helper. A live
    result (id live:...) is added to the library first, with its citation.
    """
    from ml.serving import federated

    return federated.use(block_id, path, create=create)


# Input: path (str)
# Output: dict[str, Any]
# Processing: MCP tool: the chunks of a file worth saving to the person's own library.
# Changed by: Claude Code
# Date: 2026-12-16
@mcp.tool()
def suggest_reusable_code(path: str) -> dict[str, Any]:
    """Name the functions in a file that look worth keeping for reuse: at least
    6 lines, standalone, not in the library, not saved yet. Offer them to the
    person; save one with save_to_my_library(path, name)."""
    from ml.serving import personal

    file = Path(path).expanduser()
    return {"file": str(file), "suggestions": personal.suggest_reusable(file.read_text(errors="replace"), str(file),
                                                                        get_engine())}


# Input: path (str), name (str), description (str | None)
# Output: dict[str, Any]
# Processing: MCP tool: save one function to the person's private library.
# Changed by: Claude Code
# Date: 2026-12-16
@mcp.tool()
def save_to_my_library(path: str, name: str, description: str | None = None) -> dict[str, Any]:
    """Save function `name` from `path` to the person's own library, private to
    them: their later searches find it, nobody else's do. The reply's `ask` is
    the question to put to them next: publish it to the Plovane library?"""
    from ml.serving import personal

    return personal.save(path, name, description=description)


# Input: entry (str), license (str)
# Output: dict[str, Any]
# Processing: MCP tool: queue a saved entry for the public library, once the person agrees.
# Changed by: Claude Code
# Date: 2026-12-16
@mcp.tool()
def publish_to_library(entry: str, license: str = "MIT") -> dict[str, Any]:
    """Publish an entry from the person's own library to the Plovane library,
    under the licence they chose. Only after they said yes. It is verified
    (tests, not a duplicate) before it joins."""
    from ml.serving import personal

    return personal.publish(entry, license)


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
    (e.g. "axios_axios:combineURLs"), or a live result by its live: id."""
    from ml.serving import federated

    return federated.get(block_id)


# Input: path (str), max_files (int), docs (bool), as_json (bool)
# Output: dict[str, Any]
# Processing: MCP tool: names, parameter names and line ranges of a file or folder's definitions, one short line each.
# Changed by: Claude
# Date: 2026-12-22
@mcp.tool()
def outline_code(path: str, max_files: int = 200, docs: bool = False, as_json: bool = False) -> dict[str, Any]:
    """List the definitions in a source file or folder, one line each:
    "start-end name(args)" (a method follows its class, inside the class's
    range), no bodies. Use it only to discover names: if you already know
    the name, call read_symbol instead. Then read_lines for just that range.
    docs=True adds each first doc line; as_json=True gives full signatures
    as structured JSON."""
    from ml.serving.outline import outline_tree

    return outline_tree(path, max_files=max_files, text=not as_json, docs=docs)


# Input: path (str), start (int), end (int)
# Output: dict[str, Any]
# Processing: MCP tool: just the lines asked for from one file.
# Changed by: Claude Code
# Date: 2026-12-15
@mcp.tool()
def read_lines(path: str, start: int, end: int) -> dict[str, Any]:
    """Read lines start..end of a file (1-based, inclusive), e.g. one
    function's range from outline_code."""
    from ml.serving.outline import read_lines as read

    return read(path, start, end)


# Input: path (str), name (str)
# Output: dict[str, Any]
# Processing: MCP tool: one definition's code by name, or the names it could have meant.
# Changed by: Claude
# Date: 2026-12-22
@mcp.tool()
def read_symbol(path: str, name: str) -> dict[str, Any]:
    """Read one function, method or class by name from a file: "parse",
    "Parser.parse" or "Parser::parse". Call this directly whenever you know
    the name (no outline_code first); an unknown name returns did_you_mean."""
    from ml.serving.outline import read_symbol as read

    return read(path, name)


# Input: path (str), name (str)
# Output: dict[str, Any]
# Processing: MCP tool: every call site of a function or method under a file or folder, one compact line each with its enclosing function.
# Changed by: Claude
# Date: 2026-12-22
@mcp.tool()
def find_callers(path: str, name: str) -> dict[str, Any]:
    """Find who calls a function or method: every name(...) and obj.name(...)
    call under a folder (or in one file), Python and JS/TS, strings,
    comments and the definition left out. Use it instead of grep for "who
    calls X". One line per call site: "path:line[-end]  <call line>
    @enclosing_function start-end"; line-end is the call's exact span, so
    read_lines(path, line, end) shows just that call. "Class.method" is
    matched by the method name."""
    from ml.serving.references import find_callers as find

    return find(path, name)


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


# Input: queries (list[str]), language (str | None), k (int), dependencies (list[str] | None), with_code (bool)
# Output: dict[str, Any]
# Processing: MCP tool: several library searches in one call.
# Changed by: Claude Code
# Date: 2026-12-15
@mcp.tool()
def batch_search(
    queries: list[str], language: str | None = None, k: int = 3,
    dependencies: list[str] | None = None, with_code: bool = False,
    own_lines: list[int | None] | None = None,
) -> dict[str, Any]:
    """Run several library searches in one call, e.g. one per step of a plan.
    own_lines: for each query, how long your own version would be (or null);
    each result carries advice (use, check or write), as in search_helpers.
    Brief results (no code) unless with_code=True; take one with use_helper."""
    from ml.serving import federated

    return {"results": [
        {"query": q, **federated.search(q, language=language, k=k, dependencies=dependencies,
                                        brief=not with_code,
                                        own_lines=(own_lines or [])[i] if i < len(own_lines or []) else None)["data"]}
        for i, q in enumerate(queries)]}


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
