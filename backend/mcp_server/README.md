# Plovane MCP server

Gives Claude Code, Claude Desktop or any other MCP client access to Plovane's
models: the B06 helper recommender (retrieval plus the trained Stage 2
cross-encoder), the helper finder, the code library's sources, and hosted LLMs
(Claude, OpenAI). It runs locally over stdio.

It has no whiteboard tools. Only Plovane changes the whiteboard (the person
and Plovane's own AI); an outside AI writes code, and Plovane redraws the
whiteboard from it.

## Setup (once)

From the repository root:

```sh
pip install "mcp>=1.2" torch transformers numpy huggingface_hub
read -s "GITHUB_TOKEN?Paste GitHub token: "; export GITHUB_TOKEN; echo
python -m ml.serving.setup
```

Setup downloads the base encoder and the trained weights (about 1 GB) and
checks them. If `ml/data/entries.jsonl` is missing it rebuilds the library, then
loads everything once so the library embeddings are cached. It ends by
printing the exact command to register the server.

## Register it

With the Plovane CLI installed, `plovane mcp` runs the same server:

```sh
claude mcp add plovane -- plovane mcp
```

**Claude Code**, run from the repository root:

```sh
claude mcp add plovane -- python -m backend.mcp_server
```

**Claude Desktop**: add this to `~/Library/Application Support/Claude/claude_desktop_config.json`,
using your own clone path and python:

```json
{
  "mcpServers": {
    "plovane": {
      "command": "/usr/bin/python3",
      "args": ["-m", "backend.mcp_server"],
      "cwd": "/Users/you/Plovane",
      "env": {"PYTHONPATH": "/Users/you/Plovane", "ANTHROPIC_API_KEY": "..."}
    }
  }
}
```

## Tools

| Tool | Kind | What it does |
|---|---|---|
| `search_helpers` | basic | Searches the library for code that does what you describe. Results are brief by default (name, signature, one line, score, licence, and a `take` line saying how to use it); pass `with_code=true` for the code. Returns the B06 envelope (see docs/b06_recommendation_api.md). |
| `use_helper` | basic | Writes a library helper into a file, with its attribution header and licence, Python imports lifted to the top; skips it if the file already defines the name. The model never retypes the code. |
| `outline_code` | basic | Every function and class in a file or folder, with line ranges and no bodies (about 5-10% of the file's tokens). |
| `read_lines` | basic | Just lines start..end of a file, e.g. one range from `outline_code`. |
| `read_symbol` | basic | One function, method or class by name (`parse`, `Parser.parse`, `Parser::parse`); unknown names answer `did_you_mean`. |
| `find_helpers_in_file` | basic | Lists the functions in a file that stand alone, with paste-ready code. Rule-based, so no model is needed. |
| `get_helper` | basic | Returns one library entry in full by `block_id`. |
| `list_categories` | basic | Counts the library's entries by category and language. |
| `model_status` | basic | Shows what's loaded, the device, the rerank depth, measured accuracy, and which LLM keys are set (names only). |
| `rerank_candidates` | complex | Scores your own snippets against a query with the cross-encoder. |
| `check_file_against_library` | complex | Labels each function in a file `in_library`, `similar_exists` or `new`, with the closest library entry. |
| `recommend_for_file` | complex | Suggests library helpers that fit what a file does, leaving out the ones the file already has. |
| `explain_ranking` | complex | Shows each stage's rank and score for the top results. |
| `batch_search` | complex | Runs several searches in one call (brief results, like `search_helpers`). |
| `ask_llm` | external | Sends a prompt to Claude (`anthropic`), `openai` or `deepseek`. |

`find_helpers_in_file`, `check_file_against_library` and `recommend_for_file`
take either `path`, or pasted `code` plus a `filename` (the filename sets the
language).

### Library tools

| Tool | What it does |
|---|---|
| `suggest_reusable_code` | Names the functions in a file worth saving for reuse. |
| `save_to_my_library` | Saves one function to the person's private library and returns the question to ask: publish it? |
| `publish_to_library` | Queues a saved entry for the Plovane library under the licence the person chose. |
| `list_library_sources` | Where the library's code came from: link, pinned commit, licence, entries. |
| `discover_library_sources` | Searches GitHub, GitLab, Hugging Face or npm for code to add; nothing is downloaded. |
| `add_to_library` | Adds sources to the library, licence-gated and cited. |

There are no whiteboard tools. Only Plovane changes the whiteboard: the person
and Plovane's own AI. Code an outside AI writes is picked up from the files,
and Plovane's AI redraws the diagram from it.

### The cheap way to work

1. Search only for helpers you would otherwise write at more than about 15 lines; a
   three-line helper is cheaper to write than to look up. Use `batch_search` for several
   pieces at once, with the project's language and installed packages.
2. Each result is one line: `{"id", "use": "name(signature) — what it does", "license", "fit"}`.
   - `fit: strong`: use it (right 9 times in 10 on the gold set).
   - `fit: possible`: check the signature first.
   - `fit: weak`: nothing fits; write it yourself.
   - `installed: "pkg"`: that package is already a dependency, so import it from there instead of copying.
   Otherwise call `use_helper(id, path)`, which writes the code and its attribution into the file.
   - Every search also looks live, at the same time as the library (about 3 to 14 s, any language from
     COBOL to CUDA): GitHub's code (permissively licensed, not archived, not forks, popular repositories
     first, test functions skipped), the language's package registry (crates.io, RubyGems, Packagist, NuGet,
     Maven Central, pub.dev, npm) and, for AI tasks, Hugging Face models. Live code has an id starting
     `live:`, is marked `from: github` and `unchecked`, and is never labelled better than `possible`.
     `data.live.install_instead` names packages that already do the job; `data.live.models` names models.
     GitHub code search needs `GITHUB_TOKEN` (e.g. `GITHUB_TOKEN=$(gh auth token)`); without it the
     registries and Hugging Face are still searched. `PLOVANE_LIVE=0` turns live sources off.
   - `use_helper` on a live id adds that code to the library (cited at its pinned commit, licence text kept,
     tagged `adopted`) and counts the use. An adopted entry is shown in full to the people who used it,
     and to everyone once 3 different people have; until then others see it at most as one result marked
     `new` at the end of a list. Uses are counted by the shared library service when
     `PLOVANE_LIBRARY_SERVICE` names one, otherwise on this computer.
3. To change existing code: `read_symbol(path, name)` if you know the name, else `outline_code` then `read_lines`.
4. Wrote something reusable? `suggest_reusable_code(path)` names the functions worth keeping (6+ lines,
   standalone, not in the library). `save_to_my_library(path, name)` saves one privately: only that person's
   searches find it. Its reply has an `ask`: put that question to the person (publish it?) and call
   `publish_to_library(entry, license)` only if they say yes. Published code is verified before it joins.

Measured on 25 real projects (Python, JavaScript, TypeScript, C++), editing one
function this way costs 51% less than reading the whole file (price-weighted,
output at 5x input), and 70% less when the name is known. See
`ml/evaluation/token_savings.py`.

## Settings (environment variables)

| Variable | Effect |
|---|---|
| `PLOVANE_RERANK_DEPTH` | How many candidates the cross-encoder rereads. The default is 20 on CPU (a few seconds; @1 67%) and 100 on GPU (@1 70%). |
| `PLOVANE_RERANK_TOKENS` | How many tokens of query plus candidate the cross-encoder reads. 256 on CPU (twice as fast as 512, same accuracy on the 60-query set), 512 on GPU. |
| `PLOVANE_LIVE` | `0` searches the library alone, without GitHub, registries or Hugging Face. |
| `PLOVANE_LIVE_BUDGET` | Seconds a search waits for live sources (default 12); slower ones finish in the background and are cached. |
| `PLOVANE_LIBRARY_SERVICE` | URL of the shared library service that counts adoptions across people and receives published code. |
| `PLOVANE_HOME` | This person's Plovane folder (default `~/.config/plovane`): anonymous id, personal library, adoptions. |
| `PLOVANE_PERSONAL_LIBRARY` | A different file for the personal library. |
| `PLOVANE_NO_CROSS_ENCODER` | Skips the cross-encoder. Faster and needs less RAM, but @1 drops to 52%. |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DEEPSEEK_API_KEY` | Enable `ask_llm` for that provider. |
| `PLOVANE_ANTHROPIC_MODEL`, `PLOVANE_OPENAI_MODEL`, `PLOVANE_DEEPSEEK_MODEL` | Change the default model (`claude-sonnet-5-5`, `gpt-5`, `deepseek-chat`). |
| `PLOVANE_LLM_PROVIDER` | `anthropic` (the default), `openai` or `deepseek`, for the whiteboard's English blocks and `/explain`. |

## Speed (laptop CPU, measured)

The first tool call loads the models in about 10 s. On the very first start it
also embeds the library, which takes about 80 s; the result is cached in
`ml/serving/.cache/`. After that, a search takes about 4 s on a 4-core laptop CPU and a file check
takes under 1 s. The server needs about 4 GB of RAM.

## Known limits

- The accuracy numbers come from assistant-written queries and are not
  certified (issue 19).
- The `in_library` cutoff (cosine 0.92) has been checked on one file only.
- `recommend_for_file` builds its query from the file's function names and
  docstrings. It is the least reliable tool and its results are loose
  suggestions.
- Some library entries' `code` begins with stray dependency names, e.g.
  `toFormData` on its own line. That's a known ingest bug that hasn't been
  fixed yet.
