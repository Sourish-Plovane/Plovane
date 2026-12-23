# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Plovane recommends verified, reusable code from a library, and draws a project as an editable whiteboard of blocks. Python backend and ML (`ml/`, `backend/`, `cli/`), plain-JS frontend (no bundler), Electron desktop shell. `Plovane_Handbook.md` is the design source: Part B defines every contract between blocks (B01–B16); Part A is a derived summary. If they disagree, Part B wins. Only the GUI↔backend and backend↔cloud transports (§4.1, §4.2) are "established"; other schemas are proposals, so do not infer transports.

## Commands

Python 3.11+. The desktop app expects the venv at the repo root as `.venv`.

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,neural,boost,agents]" huggingface_hub "mcp>=1.2"

python -m pytest                                   # whole suite (testpaths in pyproject.toml)
python -m pytest backend/whiteboard/tests/test_tasks.py::test_name   # single test
python ml/tests/check_comments.py ml               # comment-standard check (also run as a test)

python -m backend.whiteboard.server --project <dir>   # whiteboard at http://127.0.0.1:8700/whiteboard (--project . = Plovane itself)
python -m ml.serving.service.app                       # recommender API, 127.0.0.1:8600
python -m backend.local_backend.app                    # B03, 127.0.0.1:8701
python -m backend.cloud_server.app                     # B05, 127.0.0.1:8500
plovane open --dir <dir>                               # CLI entry (cli/app.py); also: wb, mcp, agent

cd frontend/desktop && npm install && env -u ELECTRON_RUN_AS_NODE npm start   # Electron app
cd frontend && python -m http.server 5500              # landing page at /landing/ (serve `frontend`, not `frontend/landing`)
```

Tests need no model weights, API key or network (placeholder encoder, scripted LLM; see `backend/whiteboard/tests/whiteboard_helpers.py`). `python -m ml.serving.setup` downloads weights (needs `GITHUB_TOKEN`) and builds `ml/data/entries.jsonl`; delete that file to rebuild the library. No JS build, lint or test runner exists; the frontend is checked in a browser or Electron.

Env vars: `ANTHROPIC_API_KEY` (agent chat, `/explain`), `PLOVANE_PYTHON`, `PLOVANE_NO_CROSS_ENCODER=1`, `PLOVANE_BOARD_AI_PROVIDER`/`_MODEL`/`_WATCH`, `PLOVANE_REQUIRE_AUTH`, `PLOVANE_LIBRARY_DB`, `PLOVANE_IDENTITY_DB`.

## Architecture

Flow: frontend (B01 desktop, B02 CLI) → HTTP `127.0.0.1 /api/v1` with the §4.1 envelope `{"ok","data","error"}` → `backend/local_backend` (B03) → HTTPS → `backend/cloud_server` (B05: rate limit, §8.3 auth) → `ml/serving/service` (B06 recommender), `project_ingestion` (B09 → B10 stub → `validator` B11), `library_access` (B07) → `library_db` (B08), `credits` (B16). `unverified_db` (B13) sits beside B05. `backend/README.md` has the diagram; `scripts/flow_*.py` are dry-run walkthroughs.

Two parts need several files to understand:

- **Whiteboard (`backend/whiteboard/`, UI in `frontend/whiteboard/`).** The board is mutated only through slash commands (`commands.py` → `engine.py`, with `ops/` per command family), the same path for the person and Plovane's own AI. Every change is logged and undoable. State lives in the project's `.plovane/` and `.plo` files (JSON; spec in `spec/whiteboard/`, main board `whiteboard.plo`). Rules to preserve:
  - `board_ai.py` (agent `plovane`) is the only AI that draws. Outside agents (Claude Code, Cursor) write code and ask via `POST /api/v1/whiteboard/ask`; direct board changes from them get 403. The engine also refuses board AI any change to project files.
  - Fields a person hand-edits are pinned (`meta.pinned`); the AI and auto-layout must not touch them.
  - `explorer.py` watches files and re-imports them; the board AI redraws from code.
- **ML (`ml/`).** Retrieval (keyword + bi-encoder) → Stage 1 → Stage 2 cross-encoder → Stage 3 rankers, served by Flask in `ml/serving/service`. `backend/mcp_server` exposes the library (not the whiteboard) to Claude over MCP.

Other top level: `worker/index.js` + `wrangler.jsonc` deploy the landing site (`frontend/landing/`) to Cloudflare on push to `main` (the Worker only handles `/api/*`); `supabase/` holds beta-application SQL.

## Conventions

- **Comment block on every function** (enforced by `ml/tests/test_comment_standard.py` over all non-test `.py` in `ml/` and `backend/`): directly above the `def` (above decorators), outside the docstring, these five lines in order, `# Date:` as `YYYY-MM-DD`. JS/CSS/C++ use `/** */`, HTML `<!-- -->`. Update the block in place when changing a function; never stack old ones.
  ```
  # Input: <variables and types>
  # Output: <variables and types>
  # Processing: <one line>
  # Changed by: <name>
  # Date: <YYYY-MM-DD>
  ```
- One README per folder; extend the existing one, never add a second.
- Adding, deleting or restructuring a folder needs Sourish and Nirmal to approve first. ML work is Sourish's.
- Work goes on personal branches and merges into `dev`; `main` deploys the website.
- `Log.md` is append-only: one line per agent action, `[YYYY-MM-DD HH:MM] <agent> — <action> — issue #N — <detail>`. Never edit or remove earlier lines; re-read before appending.
- `.claude/agents/` defines the Main / Backend Ai / Backend Engineer workflow (issue triage and delegation); `.claude/agents/README.md` is its source of truth.
