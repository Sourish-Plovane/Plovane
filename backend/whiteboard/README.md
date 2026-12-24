# Whiteboard backend

The backend for the Plovane whiteboard. The person and Plovane's own AI edit a
project by running the same slash commands. Outside AI tools (Claude Code,
Cursor) have no whiteboard tools: they write code, and Plovane redraws the
whiteboard from it. Each visual change also changes the
project itself: folders, files, imports, route handlers and client calls.
Every change can be undone and is logged.

## The whiteboard AI owns the board

Plovane's own whiteboard AI (`board_ai.py`, agent name `plovane`) builds and
changes the board. Agents and outside AIs (Claude Code, Cursor) write code and never
draw: when they want a change they ask in plain English, and the whiteboard AI
decides the change, makes it with the commands below, and replies with what it
did. It changes the board only; the engine refuses it any change to a project
file.

- HTTP: `POST /api/v1/whiteboard/ask {"message": ...}` (person or agent),
  `POST /api/v1/whiteboard/build` (person only).
- An outside agent's direct board change over HTTP is refused (403) with a pointer to `/ask`.

Building is hybrid: `/project import` maps folders, files, import arrows,
summaries and routes from the code for free, then the whiteboard AI organises
it into services, outside systems and labelled arrows on a lightweight model.
`PLOVANE_BOARD_AI_PROVIDER` and `PLOVANE_BOARD_AI_MODEL` pick it (default: the
first provider with a key; `claude-haiku-5-5` for Claude). With no key, build
does the import only.

When code changes, whoever wrote it, the File explorer watcher (`explorer.py`) re-imports the files and the
whiteboard AI redraws the main board from the code (see "File explorer" below). While your own model is
being served, that redraw uses it.

`board_ai.py` also has a watcher that runs `/project refresh` on the board itself. It is off by default because it
would put file blocks on the main board; `PLOVANE_BOARD_AI_WATCH=1` turns it on.

## Flowcharts from the project's own docs

`/flow list README.md` numbers the Mermaid flowcharts in a file; `/flow import
README.md --diagram 2` draws one as its own whiteboard tab under
`whiteboards/flows/`. A map of parts keeps its services, databases, queues and
outside systems; a process (decisions, start and end) becomes steps with each
decision marked. Arrow labels are kept. The whiteboard AI follows a project's
own diagrams when it builds the board (`mermaid.py`).

`/flow make "POST /checkout" --depth 1` reads what the code does (Python,
`flowgraph.py`): runs of statements become steps, `if`/`else` decisions with
yes / no arrows, loops point back, `try`/`except` get error paths fed by the
raises inside them, and project calls open as groups (`--depth`) whose returns
flow back to the caller. It draws a tab and returns the flow as Mermaid text
for a README. Calls through dependency injection, events or reflection are not
followed; `/trace run` shows those.

## Readable for people, on their own theme

The browser measures every label on screen (its size, its contrast against
what is really behind it, whether it is cut off) and reports it with
`/readable report`. Where a block's text colour is automatic, the browser picks
a neutral, tinted toward the person's theme colour, that keeps WCAG contrast
(4.5:1 for AA, 7:1 for AAA) on their light or dark theme. The browser keeps
`/theme accent` in step with the person's settings.

```
/readable set --min-size 13 --contrast AA|AAA    your targets (your view only)
/readable check [target]                         what is too small, too faint, cut off or too long
/readable fix [target]                           scale small text, auto colour faint text, wrap cut-off labels
/text size|color|weight|wrap <target> <value>    target: a block, kind:<kind>, layer:<n> or all
/text shorten <block> --to "Charges cards"       a short label; the full name stays as the tooltip
```

The whiteboard AI runs `/readable check` and `/readable fix` after it changes
the board and writes short labels for what `fix` lists. Your own `/text` edits
pin the block's style, so it leaves them alone.

## Your hand edits are pinned

When you move, rename, resize, restyle, place, align or draw a block yourself,
the fields you changed are pinned (`meta.pinned`). The whiteboard AI is refused
any change to a pinned field, and automatic layout (`/sketch`, `/project import`,
or `/layout` run by the AI) leaves pinned places and sizes alone. Your own
`/layout` still arranges everything, since you asked for it. `/pin <block>` pins a
block outright; `/unpin <block>` lets it be arranged again.

## Overlays the whiteboard AI writes

The whiteboard AI decides how the board is viewed; Plovane applies that to
whatever anyone changes or runs, with no AI. An overlay is a list of if/else
rules (`overlay_rules.py`) saved in the `.plo` file. Rules can test what the code
says (`code.calls`, `code.imports`, `code.handles_errors`, `code.outside_calls`,
`code.text` with `regex`), who changed a file and when (`change.by`,
`change.age`, `change.outside` for edits made outside the whiteboard such as
Claude Code's), what ran (`test.status`, `trace.*`, live API `live.*`), and
every premade analyzer's count. On a build it reads the README and
architecture docs and fills in premade templates (`overlay_templates.py`) for
the project, e.g. one `area` overlay per part of the product:

```
/overlay template list
/overlay from area --id payments --set '{"path": "src/billing/*", "label": "Payments"}'
/overlay from failing_api_calls
/overlay rule <id> --data '{"label": ..., "rules": [{"on": "arrow", "if": {...}, "show": {...}}]}'
```

## Sketch: short lines for drawing

The whiteboard AI draws with `/sketch`, not with the detailed commands below.
One plain line per change, or several separated by `;`:
## Sketch: short lines for Plovane's AI

Plovane's AI draws with `/sketch`, not with the detailed commands below. One plain line per change, or several separated by `;`:

```
service orders, payments
database postgres
queue order-events
external stripe
orders -> payments "POST /charge"
orders, payments -> postgres
rename orders "order service"
unlink orders -> postgres
remove drivers
show
```

Each line is one small function in `ops/sketch.py`. Sketch only draws: it writes
no files and generates no endpoints, so nothing shows up on other layers. Names
are matched to existing blocks, so repeating a line changes nothing, and linking
a name that doesn't exist is refused with the closest match. The services layer
is laid out in columns after every change. All lines apply together, as one undo
step.

## Layout

```
whiteboard/
├── README.md        this file, with the full command reference at the end
├── __init__.py
├── model.py         board data: layers, blocks, arrows, endpoints, presets, templates, agents
├── registry.py      the table of operations, plus argument helpers
├── board_ai.py      the whiteboard AI: builds the board, takes requests from people and outside AIs
├── engine.py        runs operations: transactions, undo/redo, confirmation, dry-run, agent permissions
├── store.py         reads and writes .plovane/ and journals every file change
├── commands.py      parses "/block add ..." into an operation
├── codegen.py       the code the whiteboard writes (handlers, client calls, imports, file templates)
├── refactor.py      safe code changes: symbols, real references, imports that follow a move
├── sandbox.py       runs the affected tests on a temporary copy of the project before code is written
├── server.py        local HTTP API for the desktop app and CLI (127.0.0.1:8700), live events, AI runs
├── auth.py          person and agent tokens: who is calling the server
├── events.py        live change events, streamed to the whiteboard as Server-Sent Events
├── overlays.py      the overlay engine: default overlays and roles, premade analyzers, roll-up, scan cache
├── overlay_rules.py the rule engine for custom overlays (match, tags, reaches) written by an AI or a person
├── explorer.py      the File explorer whiteboard kept in step with disk, and one-click Claude Code connection
├── llm_agent.py     drives the whiteboard with Claude, DeepSeek or OpenAI over the API (tool-use loop)
└── ops/             one module per command category
    ├── layers.py      layers and zoom
    ├── project.py     real folders and files, /project import, /file save
    ├── blocks.py      add, move, group, split, merge, rename, delete, info
    ├── english.py     English step blocks, /compile, /block replace
    ├── outline.py     /blocks generate: Claude or DeepSeek groups a file's code into nested blocks
    ├── overlays.py    /overlay list|on|off|put|remove and /role list|use|put|remove
    ├── placement.py   coordinates, relative placement, align, distribute, grid, size
    ├── style.py       styles, presets, themes
    ├── arrows.py      connections, trace, dependencies
    ├── endpoints.py   API endpoints, client calls, tests, mocks, OpenAPI
    ├── templates.py   reusable layouts with library-filled slots
    ├── batch.py       many operations as one
    ├── boardfile.py   whiteboard .plo files: writing and rebuilding boards, /boards, /board new|save|load, the put commands
    ├── agents.py      agent access by path and by canvas region
    ├── library.py     /rank, /insert, /palette, /suggest, /save, /cite
    ├── code.py        open, diff, explain
    ├── health.py      security scan, alerts, health, live monitor
    ├── history.py     undo, redo, snapshots, history, Git
    └── view.py        find, focus, layout, filter
└── tests/           pytest suite for the whiteboard
```

## Running it

The easy way is the CLI (`pip install -e .` once, from the repository root):

```sh
plovane open                       # open the whiteboard for this folder; launches the desktop app if needed
plovane wb "/block add service payments"   # run one command; it shows up live in the open window
plovane serve --headless           # server only, no window (CI, SSH)
```

`plovane open`, `wb` and `agent` start the desktop app first when
nothing is running for the folder, the way `docker` starts Docker Desktop.
Without Electron they fall back to a headless server and the browser.

Directly:

```sh
python -m backend.whiteboard.server --project /path/to/project     # HTTP API for the frontend
```

On start the server writes `.plovane/server.json` (URL, pid and the person's
token, mode 600). It is the only owner of the board: before each operation it
reloads a whiteboard if another process, Git or a person changed its `.plo`
file or cache, a background watcher does the same while idle, and every
operation takes `.plovane/lock`, so two processes never interleave or
overwrite each other.

The board is saved in the project as `whiteboard.plo` and committed with the
code (see [Whiteboard files (.plo)](#whiteboard-files-plo)). The code in Git
is the source of truth: the board stores only what code can't hold
(positions, styles, layers, endpoints, presets).
`/project import` maps an existing project's folders, files and imports onto
blocks. The undo history, the operation log, previews and monitor output stay
local, and `.plovane/.gitignore` excludes them.

## Calling it from the frontend

Every reply uses the handbook's §4.1 envelope.

```http
POST /api/v1/whiteboard/command
{"command": "/endpoint add payments POST /charge --request ChargeRequest --response Receipt"}
```

```json
{"ok": true, "error": null, "data": {
  "result": {"id": "payments:POST /charge", "method": "POST", "path": "/charge",
             "handler": "services/payments/routes.py", "status": "built", "callers": []},
  "changes": {"endpoints": {"added": ["payments:POST /charge"], "removed": [], "changed": []},
              "files": ["services/payments/routes.py"]}}}
```

`changes` lists what to redraw. `notes`, when present, are messages to show
the user.

**Commands that need confirmation** reply with a preview instead of acting:

```json
{"ok": true, "error": null, "data": {"status": "needs_confirmation",
  "message": "/block delete removes a block and its code after showing dependents. ...",
  "preview": {"result": {"dependents": {"importers": ["src/orders.py"]}}, "changes": {...}}}}
```

Show the preview, and if the person agrees, send the same command again with
`"confirm": true`. `"dry_run": true` previews any command without changing
anything.

**Errors** come back as `{"ok": false, "data": null, "error": {"code", "message"}}`
with HTTP 400 (bad input), 403 (`FORBIDDEN`), 404 (`NOT_FOUND`) or 409
(`CONFLICT`, `AMBIGUOUS`, `TESTS_FAILED`).

**Drawing:** `GET /api/v1/whiteboard/board` returns the board, each block's
resolved style (its preset plus its own flags), absolute positions, and
arrows with the style that matches their type and status:
- built arrows are solid
- planned arrows are dashed
- failing arrows are red

It also returns `access`, which maps each block id to the agents that can
reach it and how, e.g. `{"src-app-py": {"claude": "read-write", "reviewer": "read"}}`.
It follows the same rules that are enforced when an agent acts. The page
draws it as agent chips on each block (✎ read-write, 👁 read only) and lists
the agents in the top bar. Granting or revoking access is a change event and
an undo step, so open whiteboards redraw the chips straight away.

**Several whiteboards.** `board`, `board/file`, `command`, `op`, `undo`,
`redo` and `prompt/*` act on one whiteboard: the `.plo` file named by an
`X-Plovane-Board` header or `?board=` (default `whiteboard.plo`). The board
reply says which in `file`, and `file_error` explains a `.plo` that could not
be read. `GET /api/v1/whiteboard/boards` lists every `.plo` in the project,
the main one first. `GET /api/v1/whiteboard/board/file` (person only) returns
`{"name", "file"}` for File → Download whiteboard: `name` is `<project>.plo`
for the main whiteboard and the file's own name for the others.

`GET /api/v1/whiteboard/commands` lists every command with an example, which
you can use for autocomplete.

**Tokens.** Every `/api/v1/` request needs `Authorization: Bearer <token>`,
or it gets 401 `UNAUTHENTICATED`. The person's token is new each time the
server starts: it is in `.plovane/server.json` and in a
`<meta name="plovane-token">` tag on the page the server serves. Agent tokens
are described below. The API also refuses any `Host` other than 127.0.0.1 or
localhost, so a web page cannot reach it through DNS rebinding.

**Live updates.** `GET /api/v1/whiteboard/events` is a Server-Sent Events
stream (`?token=` works there, because `EventSource` cannot send headers).
Each change is one event naming who made it and the command typed:

```
id: 12
event: change
data: {"seq": 12, "kind": "change", "actor": "claude", "op": "block.add",
       "command": "/block add service payments", "changes": {"blocks": {"added": ["payments"], ...}}}
```

Every event names its whiteboard in `board` (e.g. `whiteboard.plo`). `kind` is `change`, `external` (a `.plo` file or cache changed under the server),
`agent` (an AI run's steps: `started`, `thought`, `command`, `finished`) or
`hello`. Reconnecting with `Last-Event-ID` resumes where it left off.
`GET /events/recent?after=SEQ` returns the same events as JSON.

## Zooming into code

The whiteboard draws the project as boxes inside boxes. The top level shows
the services and top-level folders. Zooming into a box (scroll over it, or
double-click it) makes it fill the canvas and shows the boxes inside it:
folders hold files, and a file holds the blocks that say what its code does.
A block with nothing inside it shows its own lines of code. Zooming out, the
↑ Up button or Esc goes back up a level, and the breadcrumbs jump to any
level.

The blocks inside a file come from one of three places:

| How | Who writes them | Needs |
|---|---|---|
| `/blocks generate <file or folder> --provider claude\|deepseek` | that AI reads the file and groups the code by what it does, nesting deeper for complex parts (`--depth`, default 3) | an API key (`plovane connect deepseek`) |
| `/blocks view <file> --detail 2` (the ƒ Functions button) | the parser: one block per function, its statements inside | nothing |

The tree the AI returns looks like this:

```json
[{"name": "Charge a card", "summary": "Checks the amount and charges it.", "lines": [5, 11],
  "children": [{"name": "Check the amount", "lines": [6, 7]}]}]
```

It's checked against the file before anything is drawn:
- line ranges are clamped to the file and to their parent
- a block that overlaps the one before it is dropped, with a note
- running it again replaces that file's old AI blocks
- function, class and step blocks are left alone; the whiteboard shows the
  AI blocks in their place

`/file save <path> --content "..."` (the ✎ Edit code editor, ⌘S) writes the
file. It's refused when the file changed on disk after it was opened, and
undo puts the old text back. Function blocks get their new line numbers.
AI blocks keep their old ones until `/blocks generate` runs again.

When the whiteboard opens on a board with no files, it runs `/project import`
once, so the real folders and files are there from the start.

## Plovane's AI

Only Plovane changes the whiteboard: the person, and Plovane's own AI (Claude,
DeepSeek or OpenAI with your key). Outside AI tools such as Claude Code or
Cursor are not given whiteboard tools. They write code, the File explorer
watcher notices it, and Plovane's AI redraws the diagram from it. (They can
still use Plovane's code library over MCP: `backend/mcp_server/`.)

**Who draws.** Agents write code and never draw. Drawing commands are refused for any agent, with a message
that says why; the list is `DRAWING_OPS` in `engine.py` (`/sketch`, `/block add`, `/connect`, `/place`,
`/layout`, `/style`, `/overlay define`, `/board make` and so on).

The whiteboard is drawn by the person and by the whiteboard AI. The whiteboard AI is a hosted LLM (Claude,
DeepSeek or OpenAI, with your key) that reads the code. Plovane has no language model of its own: its
`weights/` are the library's search models.

When an agent saves code, the File explorer watcher notices it, and the whiteboard AI redraws the main board
from the code (`/diagram`, at most every 30 s). This only happens if the board is empty or was drawn that way.

Agents may still switch their own view (`/role use`, `/overlay on|off`); that changes only what the agent sees.

Plovane's agents run as named agents and are held to their grants:
- `/agent grant NAME PATH --mode read|read-write` gives access by path, and the most specific grant wins.
- `/agent region` gives access to the blocks inside a canvas rectangle.

Only a person can add agents or change access; those commands are refused when
an agent sends them. Agents are added with `plovane agent add NAME
[--access read-write]` or `/agent add NAME` in the whiteboard's CLI panel, and
`POST agent/run` refuses an agent that was not added first.

### Connecting an AI

| Way | For | How |
|---|---|---|
| API run | Claude, DeepSeek, OpenAI (or any compatible endpoint) | `plovane agent run "add a payments service" --provider deepseek`, or ✦ AI agent in the whiteboard |
| HTTP | your own scripts and agents | an agent token, sent as `Authorization: Bearer plv_…` |

Each of these acts as a named **agent**, never as the person, and every
change it makes shows up live in the open whiteboard.

- **API runs.** `llm_agent.py` gives the model three tools: `run_command`,
  `get_board` and `list_commands`. It loops until the model answers in text.
  `anthropic` uses Messages API tool use; `deepseek` and `openai` use
  chat-completions function calling. Keys come from `ANTHROPIC_API_KEY` /
  `DEEPSEEK_API_KEY` / `OPENAI_API_KEY`, or from `~/.plovane/keys.json`
  (mode 600), which `plovane connect <provider>` and the whiteboard's AI
  providers dialog write. `PLOVANE_<PROVIDER>_BASE_URL` and
  `PLOVANE_<PROVIDER>_MODEL` point a provider at another endpoint or model.
  Plain-English prompts in the whiteboard (`POST prompt/run`, applied straight away) take the same
  `provider`.
- **Agent tokens.** A person runs `plovane agent token NAME [--access read-write]`
  or presses Connect on the agent in the Agents tab. Only the token's SHA-256
  is stored, in `.plovane/agent_tokens.json`.

Endpoints, all under `/api/v1/whiteboard/`:

| Endpoint | Who | What |
|---|---|---|
| `POST agents/<name>/token` `{"access"?, "path"?}` | person | add the agent if new, optionally grant access, return a new token (shown once) |
| `DELETE agents/<name>/token` | person | revoke it |
| `GET providers` | anyone | Claude / DeepSeek / OpenAI, whether each has a key, and the model |
| `POST providers/<name>/key` `{"key"}` | person | save a key |
| `POST agent/run` `{"prompt", "provider", "model"?, "agent"?, "access"?, "max_steps"?}` | person | start a run in the background |
| `GET agent/runs`, `GET agent/runs/<id>` | anyone | run status, steps and result |
| `POST agent/runs/<id>/stop` | person | stop after the current step |

### The chat (every agent in one place)

The bottom panel holds one chat (`frontend/whiteboard/agent-chat.js`) with:

- **All**, which shows every conversation in one feed.
- **Whiteboard**, Plovane's own AI (`POST prompt/run`). It runs on your own trained model (`plovane`) while that model is being served (`python ml/training/vast_run.py serve`); otherwise it uses Claude, DeepSeek or OpenAI with your key. It only changes the drawing, and it draws from your project's code:
  - It sees each file, what it imports, serves and calls, and what is already on the board.
  - It draws only what is there. If you ask for something the code doesn't have yet, it draws nothing and says to ask an agent.
  - Every plan gets a dry run first. A plan that would create, change or delete a file or folder is refused.
  - Agents write the code. Before writing a helper, they check Plovane's library with `/rank` and `/insert`.
- One tab per agent you open.
- A roster of every agent beside the tabs, showing what each runs on and whether it is busy.

| Type | Goes to |
|---|---|
| `/deepseek-2 add retries to payments` (or `@deepseek-2 …`) | that agent |
| `/whiteboard draw the checkout flow` | the whiteboard AI, which changes only the drawing (what you see on the board); agents write code |
| `/deepseek-2` on its own | opens that agent's tab |
| plain text | the open tab's agent; in All, the whiteboard AI |
| any other `/command` | runs as a command |

A real command wins over an agent with the same name; `@name` still reaches the agent.

- **Duplicate an agent:** `/agent clone NAME [--count N] [--access false]` adds copies named `NAME-2`, `NAME-3` and so on. Copies keep the same provider, model, instructions and approvers. Access is copied too, after the person confirms; with `--access false` the copies start with none.
- **Right-click an agent** (its bubble on the canvas, its card in the Agents tab, or its row in the roster) for these actions: Open chat in new tab, Message in All, Duplicate agent, Permissions and New chat.
- **Move the chat** by dragging its grip (⠿): drop it on the left or right edge to dock it beside the whiteboard, or at the bottom to put it back. The ◧ Side / ⬓ Bottom button does the same. Drag its edge to resize it. The browser remembers its place and size.

Each agent's chat runs on that agent's own provider and model (`/agent configure NAME --provider deepseek --model …`). If those aren't set, it falls back to `PLOVANE_LLM_PROVIDER`, and then to the first key found.

## File explorer and the empty main whiteboard

The main whiteboard (`whiteboard.plo`) starts empty. It shows what you build,
drawn by Plovane's AI from the code as it is written.
The project's folders and files are on their own tab, **File explorer**
(`whiteboards/files.plo`, `explorer.py`). The server fills it from disk on first
open (`POST explorer`), then a watcher imports added files and marks deleted ones
every 2 seconds. Under File explorer, a bar of overlays switches vulnerabilities,
leaked secrets, missing login checks, errors in logs, untested code, API requests
and any custom overlay on or off.

On the empty main whiteboard a start card offers Plovane's AI: tell it what to
build, or have it draw the diagram from the code that is already there.

## Overlays

Overlays draw extra information on top of whatever the board shows: security
findings, endpoints, test health, agent access and verified library code.
They are worked out from the code and the board by premade analyzers
(`overlays.py`), never by an AI, so switching them costs no tokens; file scans
are cached until a file changes. Handbook §21.4 defines them.

```
/role use cyber                  show the Cyber security role's overlays
/overlay on test_health          add one overlay to your view
/overlay off cyber_security      switch a whole group off
/overlay list                    every overlay and whether it is on, off or mixed
```

### Custom overlays (written by an AI or a person)

An overlay can also be a **rule**: data, never code, so an AI can write one
safely and showing it costs no tokens. `overlay_rules.py` runs them.

```
/overlay define admin_db --data '{"label": "Admin routes touching the database",
  "define_tags": {"db": {"engine": "regex", "language": "any", "pattern": "db\\.execute"}},
  "match": {"node_type": "endpoint", "path": "/admin*", "reaches": {"tag": "db", "via": "calls"}}}'
/overlay suggest payments          Plovane's AI designs overlays for this project and adds the ones that check out
/overlay drop admin_db             an agent may drop only its own; a person any custom one
```

- `match` picks blocks by `node_type`, a `path` glob, `has_tag`, and `reaches` /
  `not_reaches` (following `calls`, `imports`, `contains` or `routes_to` arrows).
- A tag is defined in `define_tags` (`regex`, or `semgrep` when installed) or is
  any premade overlay, such as `leaked_secrets` or `test_health`.
- On the `arrows` channel, `match` picks where arrows start, `to` where they end
  and `via` which arrows count.
- Plovane's AI may define overlays (`/overlay define`, or `/overlay suggest`
  to design some) once it can read the whole project. A new overlay is switched on for the person straight
  away. Custom overlays on the main whiteboard show on every other whiteboard too.
- `/overlay define` checks a rule strictly and says what to fix. A `.plo` file with
  a broken rule still opens, and the panel shows why that overlay can't run.

### API requests (numbered arrows)

The **API requests** overlay draws one arrow per request route, from the code
that calls it to the code that answers it, with the number of requests seen
(`/traffic`) and green or red for the last one. Arrows an AI sketched with a
request as their label (`web -> api "POST /orders"`) count too. Zoomed out, the
arrows between two blocks are one bundle showing how many there are. Zoom in, or
click the bundle, and it splits into numbered arrows. Click a number to open
that request. `/overlay arrows` lists them.

Each person and agent has their own view (a role plus what they switched on
or off). Views stay local and are never written to the shared `.plo`. Boards
start with no overlays. The built-in checks are templates: `/overlay on NAME`,
the **＋ Checks** button in the overlay bar, or a `check NAME` line in the `.plo`
puts one on the board. Overlays and roles travel in the `.plo` as `check`,
`overlay` and `role` statements. The board reply carries
`overlays`: the definitions, roles, the caller's view, which overlays are on,
and per-block results with rolled-up counts. In the desktop app, the view bar
under the toolbar holds everything: the base picker (bases and setups), one
Overlays dropdown (on or off, focus, built-in checks to add) and a ⋯ menu with
View layer components, which describes every base, setup and overlay.

## Whiteboard files (.plo)

A whiteboard is a **`.plo`** file in the project, written in Plovane's
whiteboard language (described in
[spec/whiteboard/plo.md](../../spec/whiteboard/plo.md)). Running the file on an
empty board rebuilds the board exactly.
`whiteboard.plo` in the project root is the main whiteboard. Every other
`.plo` in the project is another whiteboard, its own drawing. The page always
opens on the main whiteboard; the others stay hidden until you click the arrow
beside its tab.

```
plo 2

# Board
theme dark

# Checks (built-in overlays)
check test_health

# Drawing
block auth service "auth" layer 1 at 400,100 size 200x100 preset service
arrow checkout-to-auth checkout -> auth api

# Widgets
widget progress train "Training on GPU" on auth {
  track task "train"
  if task.status = "failed" { color red }
}

# Agents
agent claude block agent-claude grants [{"mode": "read", "path": "src"}]
```

Atlas, Plovane's whiteboard AI, writes this language with `/plo run`. It uses
it to draw, add checks with `if` / `elif` / `else` rules, and put up widgets
that show what agents and long jobs are doing:
- progress bars;
- status lights;
- checklists;
- metrics;
- timers;
- logs;
- notes;
- highlights.

The language also has `when` reactions, which run once each time a condition
becomes true, and `ask AGENT "prompt"`, which slips a prompt into an agent's
chat. `/plo show` prints a whiteboard as `.plo`. `/plo check` finds a mistake
without running anything. Files from before the language were JSON; convert
them once with `python -m backend.whiteboard.plo upgrade FILE.plo`.

- **It is the board.** Every change rewrites the whiteboard's `.plo`, one
  command per line and always in the same order, so a Git diff shows exactly
  what moved. Commit it with the code. When the file changes under the
  whiteboard (`git pull`, a teammate, a hand edit), the board is rebuilt from
  it and open tabs redraw. Hand edits work, but the next change rewrites the
  file in its usual form, without your comments. Widgets' live values (a
  progress bar's value, a log's lines) sit beside the board in
  `.plovane/widgets.json`, so the file doesn't change on every tick.
- **A broken file is left alone.** If a `.plo` can't be read (a merge conflict,
  a bad line), the whiteboard keeps showing its last good state,
  says why, and doesn't touch the file. Fix the file, or run `/board save` to
  write the current board over it.
- **Agents belong to the project.** Only `whiteboard.plo` has `agent`
  lines. Every other whiteboard shares those agents and their access, and
  `/agent` commands run on any tab change the project's agents.
- **Separate drawings.** Each whiteboard has its own blocks, arrows, layout and
  undo history (in `.plovane/boards/`). They share the project's code, so a
  code change made from one whiteboard is the same code everywhere.
- **Only the `/board` commands write `.plo` files.** `/file save` and other
  commands refuse them, so an agent with access to the project can't rewrite
  a whiteboard or its own access.

| Command | What it does |
|---|---|
| `/boards` | lists the project's whiteboards |
| `/board new designs/payments` | makes `designs/payments.plo`, an empty whiteboard (people only) |
| `/board save` | writes this whiteboard's `.plo` now, e.g. over a broken one |
| `/board save designs/copy` | saves a copy as `designs/copy.plo` (`.plo` is added when there is no extension) |
| `/board load designs/copy.plo` | replaces this whiteboard with that file's, after confirmation; one undo step |

In the browser, the canvas toolbar starts with the main whiteboard's tab. When
the project has other whiteboards, an arrow with their count sits beside it
(**› 2**). Click it to show every whiteboard as a tab, and click a tab to
switch. Collapsing keeps the main tab and the one you're on. Reloading the page
always opens the main whiteboard again. File → New whiteboard… makes one, and
File → Open whiteboard… lists them all and can import a `.plo` from your
computer. File → Download whiteboard (.plo) saves the one you're on to your
computer. A whiteboard that arrives with `git pull` shows up under the arrow
straight away.

From a terminal: `plovane wb "/block add service pay" --board designs/payments.plo`
runs a command on that whiteboard. Without `--board` it uses the main
whiteboard.

What a file may hold is limited to the drawing:
- `block`, `arrow`, `endpoint`, `layer` and `agent` statements;
- `check`, `overlay` and `role`;
- `widget` and `when`;
- sketch lines;
- `/style`, `/place`, `/size`, `/theme`, `/grid`, `/preset define`,
  `/template put`, `/layer rename`, `/layer remove` and `/block rename`.

None of these touch project files, so a whiteboard someone sends you can't
change your code. A file can't hold `ask`, `set` or `if`. Loading is for people
only, because `agent` lines restore access.

**Moving an existing project over:** the first time a project with a
`.plovane/board.json` opens, `whiteboard.plo` is written from it.
`board.json` is now a local cache and is added to `.plovane/.gitignore`. If
it was committed before, untrack it once with
`git rm --cached .plovane/board.json`.

## Live view: what agents are doing, and whether requests pass

Nothing in this section is saved in a `.plo` file or undone. It describes the
running project, so every whiteboard tab shows the same picture
(`ops/live.py`).

- **Working on.** Every change an agent makes marks the files it touched for
  45 seconds. The file glows in the agent's colour with a pulsing 🤖 badge,
  and its folder glows faintly.
- **Orchestration.** `/agent working src/payments "add refunds"` puts a banner
  over the folder: who, what, and how many of its files the agent has touched
  so far. `/agent done` clears it. A person can set one for an agent with
  `--agent claude`.
- **API status.** Report each request the app handles and its arrow turns
  green while requests pass, red once one fails:
  - `/traffic POST /charge 500` from the command line or an agent;
  - `POST /api/v1/whiteboard/traffic` with `{"method","path","status",...}` or
    `{"requests": [...]}`;
  - the WSGI middleware for Flask or Django:
    `app.wsgi_app = PlovaneTraffic(app.wsgi_app, project=".")` from
    `backend.whiteboard.traffic`. An Express one-liner is in that file.

  Routes match templates such as `/orders/{id}`, `:id`, `<int:id>`,
  `/<int:id>-<slug>` and `[id]`.
  Rules decide pass or fail, so watching costs no tokens. Clicking a red
  arrow, or the "✗ API failing · why?" badge on the folder that handles the
  route, or `/api explain <endpoint>`, asks the AI why, only then. Without a
  working AI key you get Plovane's own reading of the status code and error
  instead, and it says so. `/api status` lists every endpoint, plus requests
  to routes not on the whiteboard.
- **Routes found in your code.** `/endpoint scan` (run by itself on a first
  `/project import`) reads the code once, with no AI: Flask and FastAPI
  decorators, `add_url_rule` and `routes=[...]` helpers with their blueprint
  prefixes (also `app.config["X_URL_PREFIX"]` when a config file sets it),
  Express `app.get(...)`, Next.js `app/**/route.ts` and `pages/api`. Each
  route becomes an endpoint on its handler file, and every `fetch`, `axios`,
  `requests` or test-client call to it gets an API arrow, so `/traffic` works
  on an existing project straight away (`ops/routes.py`).
- **Attacks.** Every reported request is checked for SQL injection, path
  traversal, script and command injection, scanners and repeated failed
  logins (5 refusals in 60 s from one address). A 🛡 badge goes on the service
  that was hit, and events are kept in `.plovane/security.log`. `/security`
  lists them; `--clear` empties the list.
- **Weak spots in code.** `/security scan [folder]` checks code line by line,
  by rule, for SQL built from text, eval/exec, shell calls, secrets written in
  code, unsafe pickle/YAML loads, raw HTML, TLS checks turned off, weak hashes,
  debug mode and open CORS. Each file shows ⚠ with a count.

## Readable code for little or no money

- **Summaries one layer up.** `/summary [folder]` gives every file tile a
  one-line "what this is", and the top of the board a line on what the
  project is.
  - **Free by default:** the summary comes from the docstring or leading
    comment, or "Defines a, b and c". The project line comes from
    package.json, pyproject or the README.
  - **One AI call:** `--provider claude` asks for every stale file at once.
  - **Shared and cached:** summaries are stored in the block's `meta` with a
    fingerprint of the file, so they travel in the `.plo` through git and are
    rewritten only when the file changes.
  - **Agent-written:** an agent that has read a file can store its own line
    with `/summary set <file> "text"`, for no extra tokens.

  `/project describe "text"` sets the project line by hand.
- **Parse degree.** On a file, the bar offers Summary, Functions, Steps,
  Detailed and Line by line. The middle three are `/blocks view --detail 1|2|3`.
- **Line by line.** `/translate <file> [--start N --end M]` puts English beside
  every line.
  - **Rules, free:** rules word assignments, returns, conditions, loops,
    calls, definitions, imports and comments, for Python, JavaScript,
    TypeScript and C-like code.
  - **AI, once:** lines no rule covers go to the AI in one call, and only with
    `--provider` (the ✦ button).
  - **Cached per line:** every AI wording is saved in
    `.plovane/translations.json` by the line's text, so the same line anywhere
    in the project is never paid for twice.

  The reply says what share was free.

## Whiteboards built for one job

`/board make structure|api|security|frontend` writes `whiteboards/<kind>.plo`,
which opens as its own tab (`ops/views.py`). Agents may run it, so the AI
builds one when its task needs it. Use `--refresh` to redraw it from the
current project. Without it, an existing file is left alone.

| Kind | What it shows |
|---|---|
| `structure` | services, folders and files, with what each agent is working on |
| `api` | services, endpoints and the calls between them, green or red per request |
| `security` | the API picture plus attacks seen and files with weak spots (it runs `/security scan`) |
| `frontend` | each page of the app, live, in its own tile, with arrows for links between pages |

`/pages` lists the pages found: Next.js `app/` and `pages/`, SvelteKit, Nuxt,
React Router `path=` routes, or plain `.html` files. `/frontend start` runs
the app's `dev` (or `start`) npm script, or a local static server for HTML
pages, and remembers its address. `/frontend start --url http://localhost:3000`
uses an app you started yourself. `/frontend stop` stops it. An agent needs
read-write access to the frontend folder to start it, because starting runs
its code.

## Drawing on the whiteboard

- **Connector dots.** Each card has dots on its edges. Drag one onto another
  block, then choose:
  - *Just draw an arrow* runs `/arrow put`, which writes no code.
  - *API call* or *Import in the code* runs `/connect`.
- **Block tray.** **＋ Blocks**, bottom left, holds service, database, queue,
  external API, folder, file, page and note. Drag one onto the board, or into
  a block, to run `/block add <kind> <name> --inside <block>`. The tray also
  offers *Make a whiteboard…*.

Every drag runs the same command you could type, so undo, the `.plo` file and
agent permissions work as usual. The frontend for all of this is
`frontend/whiteboard/live-view.js` and `live-view.css`.

## What it writes into a project

Generated code sits between `plovane:begin` and `plovane:end` comments, so
later commands change exactly what earlier ones wrote. Generated code follows
the repository's five-field comment standard.

- `/endpoint add` writes a Flask handler (Python) or an Express handler
  (JavaScript) into `<service folder>/routes.py|js`. The handler returns 501
  until someone implements it.
- `/endpoint link` writes a client function into the caller's file.
- `/connect --type import` adds the import statement. `/disconnect` removes it.
- `/insert` copies a library entry's exact code with its licence and source link.
- `/block edit` and `/compile` show the diff and run the affected tests in a
  sandbox. Nothing is written until `/compile apply`, and only if the tests
  pass.

## Changing code safely

- **Rename** follows real references, read from the Python syntax tree:
  - the definition
  - uses that aren't shadowed by a local of the same name
  - `from pkg.mod import name`, aliased or not
  - `mod.name` and `pkg.mod.name`
  - `__all__`

  A local variable or parameter that only shares the name is left alone.
- **Methods** are renamed inside their class, including their `self.` and
  `cls.` calls. A call through some other object can't be traced reliably,
  so those files are listed in the reply's `notes` for checking by hand.
- **Move and rename of files and folders** rewrite every import that pointed
  at them. A moved file's own relative imports are recomputed too.
  JavaScript relative paths are recomputed the same way.
- **Classes** are blocks that contain their methods, and methods get English
  steps like functions.

Tested end to end on a copy of this repository: after a file move, a file
rename, a function rename and a package rename, its 658 tests still passed,
and undoing all of it restored every file.

## Shared whiteboards (several people on one board)

Press **Share** in the top bar: it makes a shared copy of the open whiteboard, then
**Create invite link** (Can edit / Can view, 1 to 30 days, one person, one use). The
other person pastes the link into **Join a shared whiteboard** in their own Plovane, and
the board opens as `shared/<name>.plo`. Everyone sees who is here (avatars), each other's
cursor and selected card in their colour, and a toast when someone changes something.
Viewers get a "View only" pill and their server refuses every change. The owner changes
roles and removes people in the same panel; others can leave (their copy stays).

How it works (`collab.py`): each local server diffs its whiteboard against the last synced
state into per-field operations, pushes them to the shared store, pulls everyone's in
order and folds them in: last writer wins per block field, with a version counter per
field, so edits to different blocks (or different fields) never get lost.

**Going live (Supabase), done once by the project owner:**

1. Review `supabase/collab.sql`, then run it in the Supabase dashboard (SQL Editor, New
   query, paste, Run). It is idempotent. It creates `boards`, `board_members`, `invites`
   (token hashes only), `board_events` (append-only) and `board_presence`, with Row Level
   Security on every table, nothing for `anon`, and functions callable only by signed-in users.
2. Accounts come from plovane-auth. The policies read the caller from the JWT, so the
   account service must give each signed-in person a token **signed for this Supabase
   project** with `role: authenticated`, `sub: <plovane user id>`, `email`. The whiteboard
   takes it from `auth_bridge` (`current_supabase_jwt()`, else `current_access_token()`),
   or from `PLOVANE_SUPABASE_JWT`.
3. On each computer set `PLOVANE_SUPABASE_URL` (https://<ref>.supabase.co) and
   `PLOVANE_SUPABASE_ANON_KEY` (the public anon/publishable key), or put `url` and
   `anon_key` in `~/.plovane/supabase.json`. The service_role key is never used.

For development without Supabase, two local servers can share a file store:
`PLOVANE_COLLAB_STORE=file:/tmp/collab.json PLOVANE_COLLAB_USER=usr_a:a@example.com`.

## Your projects (the library page) and GitHub

**▤** in the top bar (or **File → Your projects…**) opens `/whiteboard/projects`: every project the
signed-in person opened on this computer, and every shared board they belong to. Each project card shows
its branch and where it stands with GitHub (unsaved changes, commits to push, new commits on GitHub, or
saved), its repository and last commit. Search covers names, folders, branches and repositories; filters
show projects on GitHub, not on GitHub, or with unsaved changes.

- Each person has their own list, recorded when they open a project, in `$PLOVANE_HOME/projects.json`
  (default `~/.plovane`, mode 600). Someone else signing in on the same computer sees only their own.
- Click a card for its details: **Save to GitHub** (commit everything on the branch and push), **Get
  updates** (fast-forward only), switch or make branches, autosave, and the list of changed files.
- **Connect GitHub** asks for a fine-grained token (Contents read/write to save, Administration read/write
  to create repositories). The server checks it with GitHub, then keeps it in the macOS keychain (or the
  private secrets file elsewhere), never in a reply, a log, a remote URL or a command line: git gets it for
  one push or pull through `GIT_ASKPASS`. Pushing to a repository you already reach with SSH or your own git
  credentials works without a token.
- **Put on GitHub** makes a private (or public) repository on your account and pushes the project, or
  connects to a repository you already have.
- A save refuses files that look like secrets (`.env`, private keys, certificates, `credentials.json`...)
  and added lines that look like keys (GitHub, Anthropic, OpenAI, AWS, Slack, private keys), and leaves
  them unstaged. Nothing is ever force-pushed; when GitHub has newer commits the save says so and keeps
  your commit. Switching branches needs every change saved first.
- **Autosave** (off by default, per person and project): every 5 to 60 minutes while the project is open in
  Plovane, when something changed.
- The branch chip in the whiteboard's top bar shows the branch and how many changes are waiting, with
  Save to GitHub and Get updates in its popover.
- **Open here** on a shared board brings it into the project open now as `shared/<name>.plo`.

Routes (person only, and only for the open project or one on the person's own list):
`GET /api/v1/whiteboard/projects`, `POST .../projects/forget`, `GET .../collab/boards`,
`POST .../collab/open`, `GET|PUT|DELETE .../github/account`, `GET .../github/status?path=`,
`POST .../github/save`, `.../github/pull`, `.../github/branch`, `.../github/connect`, `.../github/autosave`.

## The code editor

Double-click a file (or press Edit in the reader) to edit it in a tab. Every change below is one undo step:

| Keys | What it does |
| --- | --- |
| ⌘S | Save (refused if the file changed on disk meanwhile) |
| ⌘F, ⌥⌘F | Find; find and replace (match case, whole word, regular expression; every match marked) |
| Enter / ⇧Enter, ⌘G | Next / previous match |
| ⌃G | Go to line (`42` or `42:7`) |
| ⌘/ | Comment or uncomment the selected lines |
| Tab / ⇧Tab, ⌘] / ⌘[ | Indent / outdent the selected lines |
| ⌥↑ / ⌥↓, ⇧⌥↓ | Move the lines up / down; duplicate them |
| Home | First character of the line, then its start |
| ( [ { " ' ` | Close themselves (or wrap the selection); typing the closer steps over it |

"?" in the status bar lists them; the Ln/Col there opens Go to line.

## Limits

- `/block edit`, `/compile blocks-to-code`, `/blocks generate --provider` and `/explain` with AI need an LLM
  key: `ANTHROPIC_API_KEY`, or `OPENAI_API_KEY` / `DEEPSEEK_API_KEY` with
  `PLOVANE_LLM_PROVIDER=openai` / `deepseek`.
  Without a key, the edit is kept and `/explain` gives a structural summary.
  Compiling English back to code hasn't been tried with a real LLM yet.
- JavaScript and TypeScript are read with the library's heuristic extractor:
  - renames there match whole words, but only in the defining file and in the files that import it
  - classes and methods aren't mapped
  - English steps are one per line unless `--ai` is passed
- Only Python (Flask) handlers can be sent a real test request
  (`/endpoint test`). For other languages, use `/endpoint mock`.
- The sandbox runs Python tests only (pytest), chosen by file name and imports.
- `/save` checks the code and queues it in `.plovane/submissions.jsonl`. It
  joins the library only after the verification pipeline (B12 to B14), which
  isn't built yet.
- `/monitor` follows processes started by the same running server.
- `/blocks generate` reads at most 4000 lines per file and 25 files per folder.
  It hasn't been run against the real Claude or DeepSeek API yet; it has been tested
  with outlines passed in and with scripted replies.
- The nested canvas no longer draws agent regions; agent access is listed in the
  Agents tab.

## Command reference

Generated by `python -m backend.whiteboard.commands --markdown`. "Confirms" means the
command answers `needs_confirmation` first.

| Command | Operation | Confirms | What it does | Example |
|---|---|---|---|---|
| `/sketch` | `sketch` |  | Draws with short lines (service orders | a -> b "label" | remove a); all apply or none do. | `/sketch service orders; database postgres; orders -> postgres "reads"` |
| `/layer define` | `layer.define` |  | Creates a layer with its zoom range and the block types it shows. | `/layer define 1 --zoom 10-20 --show services` |
| `/layer edit` | `layer.edit` |  | Changes a layer's zoom range or contents. | `/layer edit 2 --zoom 20-40` |
| `/layer list` | `layer.list` |  | Shows all layers with their ranges and contents. | `/layer list` |
| `/layer rename` | `layer.rename` |  | Gives a layer a readable name. | `/layer rename 1 "Services"` |
| `/layer remove` | `layer.remove` | yes | Deletes a layer; its blocks move to the nearest layer. | `/layer remove 4` |
| `/zoom into` | `view.zoom_into` |  | Zooms into a specific block. | `/zoom into payments-service` |
| `/zoom out` | `view.zoom_out` |  | Moves up one layer. | `/zoom out` |
| `/zoom` | `view.zoom` |  | Jumps to a zoom level or a layer. | `/zoom 15  or  /zoom layer 2` |
| `/overlay list` | `overlay.list` |  | Lists the overlays, which are on, and the current role. | `/overlay list` |
| `/overlay on` | `overlay.on` |  | Switches an overlay (or every overlay in a group) on in your view; --person: in the person's (whiteboard AI). | `/overlay on cyber_security` |
| `/overlay off` | `overlay.off` |  | Switches an overlay (or every overlay in a group) off in your view; --person: in the person's (whiteboard AI). | `/overlay off test_health` |
| `/role list` | `role.list` |  | Lists the roles and which one you are using. | `/role list` |
| `/role use` | `role.use` |  | Uses a role (developer, cyber, reviewer, ...): shows that role's overlays. | `/role use cyber` |
| `/overlay put` | `overlay.put` |  | Defines or replaces one overlay (used by .plo files); people only. | `/overlay put db_writes --data '{"label": "DB writes", "source": "custom", ...}'` |
| `/overlay remove` | `overlay.remove` |  | Removes an overlay (and the overlays inside a group); people only. | `/overlay remove db_writes` |
| `/overlay define` | `overlay.define` |  | Defines a custom overlay from a rule (match, define_tags); AI agents may use it to fit overlays to the project. | `/overlay define admin_routes --data '{"label": "Admin routes", "match": {"node_type": "endpoint", "path": "/admin*"}}'` |
| `/overlay drop` | `overlay.drop` |  | Removes a custom overlay (an agent may drop only the ones it defined). | `/overlay drop admin_routes` |
| `/overlay suggest` | `overlay.suggest` |  | Asks Plovane's AI to design overlays that fit this project (optionally around a focus) and adds them. | `/overlay suggest payments and money handling` |
| `/overlay arrows` | `overlay.arrows` |  | Lists the numbered arrows drawn by the arrow overlays that are on (API requests and custom ones). | `/overlay arrows` |
| `/diagram` | `diagram.draw` |  | Reads the code and lets Plovane's AI draw the whiteboard diagram with arrows (one AI call, one undo step). | `/diagram  or  /diagram the payment flow` |
| `/nested` | `diagram.nested` |  | One level of the nested diagram: groups of files and imports between them (AI when nested_ai_drawing is on, else folders). | `/nested  or  /nested api/routes --apply` |
| `/context` | `code.context` |  | The code as background context: each file's summary, imports, routes served and called, outside services. | `/context` |
| `/outline` | `code.outline` |  | Signatures and line ranges of a file or folder; then /symbol or /open for one part. | `/outline src/payments` |
| `/symbol` | `code.symbol` |  | One definition's code by name (Class.method works); unknown names return did_you_mean. | `/symbol src/payments/charge.py Charger.refund` |
| `/overlay template list` | `overlay.templates` |  | Lists the premade overlay templates the whiteboard AI fills in for a project (blanks and defaults). | `/overlay template list` |
| `/overlay from` | `overlay.from_template` |  | Makes an overlay from a template (a built-in check, or a premade rule template with its blanks filled in for this project, --set '{...}'). | `/overlay from area --id payments --set '{"path": "src/billing/*", "label": "Payments"}'` |
| `/overlay rule` | `overlay.rule` |  | Writes an overlay as if/else rules (e.g. an arrow turns red when its API call fails) and shows it to the person. | `/overlay rule failing_calls --data '{"label": "Failing API calls", "rules": [{"on": "arrow", "if": {"live.ok": false}, "show": {"color": "red"}}]}'` |
| `/overlay propose` | `overlay.propose` |  | Asks a lightweight LLM to propose an overlay for the whiteboard; people only. | `/overlay propose "files hit hardest by log errors"` |
| `/role put` | `role.put` |  | Defines or replaces one role (used by .plo files); people only. | `/role put qa --data '{"label": "QA", "overlays": ["test_health"], "default_level": 2}'` |
| `/role remove` | `role.remove` |  | Removes a role; people only. | `/role remove qa` |
| `/folder create` | `folder.create` |  | Creates a real folder in the project and its block on the whiteboard. | `/folder create src/payments --right-of src/auth` |
| `/file create` | `file.create` |  | Creates a real file, optionally from a starter template. | `/file create src/payments/charge.py --template python-module` |
| `/file save` | `file.save` |  | Saves edited text to a file; refuses if it changed on disk since it was opened (base: its text or version). | `/file save src/app.py --content "..."` |
| `/folder delete` | `folder.delete` | yes | Deletes a folder after showing what depends on it. | `/folder delete src/old-cache` |
| `/file save` | `file.save` |  | Saves edited text to a file; refuses if it changed on disk since it was opened (base: its text or version). | `/file save src/app.py --content "..." --base 1a2b3c` |
| `/files` | `file.list` |  | Lists the project's files (skipping .git, node_modules and virtual environments). | `/files  or  /files src` |
| `/project import` | `project.import` |  | Maps existing folders, files and imports onto blocks; Git stays the source of truth. | `/project import` |
| `/project refresh` | `project.refresh` |  | Updates the board from the code after files changed outside the whiteboard (new, edited or deleted files). | `/project refresh --paths src/app.py,src/db.py` |
| `/block add` | `block.add` |  | Adds a block to a layer. | `/block add service "auth" --layer 1` |
| `/block move` | `block.move` |  | Moves a block on the canvas or into a group; moving a file block moves the real file. | `/block move auth --into backend` |
| `/block group` | `block.group` |  | Groups blocks into a folder or server. | `/block group auth,users --as "identity"` |
| `/block split` | `block.split` |  | Splits a block into smaller blocks. | `/block split payments --by file` |
| `/block merge` | `block.merge` | yes | Combines blocks into one. | `/block merge invoice,billing` |
| `/block rename` | `block.rename` |  | Renames a block. | `/block rename svc1 "checkout"` |
| `/pin` | `block.pin` |  | Pins a block (name, place, size, style...) so the whiteboard AI never changes it; hand edits pin on their own. | `/pin payments  or  /pin payments --fields x,y` |
| `/unpin` | `block.unpin` |  | Unpins a block so the whiteboard AI and automatic layout may arrange it again. | `/unpin payments` |
| `/block delete` | `block.delete` | yes | Removes a block and its code after showing dependents. | `/block delete old-cache` |
| `/block info` | `block.info` |  | Shows a block's code, connections, and source. | `/block info checkout` |
| `/blocks view` | `file.blocks` |  | Shows a code file as plain-English step blocks at the chosen detail level. | `/blocks view src/orders.py --detail 2` |
| `/blocks generate` | `blocks.generate` |  | Explains a file as zoomable blocks: pass summary (what the whole file does, read first when zooming in) and blocks=[{name, summary, lines: [start, end], children: [...]}] you wrote, or provider=claude or deepseek to have that AI write them. | `/blocks generate src/payments/billing.py --provider deepseek --depth 3` |
| `/blocks` | `file.blocks` |  | Shows a code file as plain-English step blocks at the chosen detail level. | `/blocks src/orders.py` |
| `/block edit` | `block.edit_text` |  | Rewrites an English block; the AI regenerates the code underneath as a reviewable diff. | `/block edit step-3 "Charge the card, retry twice on failure"` |
| `/block replace` | `block.replace` |  | Replaces a block with a verified palette block. | `/block replace step-3 --with retry_request --times 3` |
| `/compile apply` | `compile.apply` | yes | Applies a previewed compile after tests pass. | `/compile apply c_102` |
| `/compile` | `compile` | sometimes | Compiles changed blocks to code (or code to blocks), shows a diff, and runs affected tests. | `/compile blocks-to-code src/orders.py --preview` |
| `/place` | `place` |  | Places a block at exact coordinates, or relative to another block. | `/place auth --at 200,120  or  /place billing --right-of auth --gap 80` |
| `/place relative` | `place` |  | Places a block at exact coordinates, or relative to another block. | `/place relative billing --right-of auth --gap 80` |
| `/align` | `align` |  | Aligns blocks along an edge or center. | `/align auth,users,billing --top` |
| `/distribute` | `distribute` |  | Spaces blocks evenly. | `/distribute auth,users,billing --horizontal --gap 60` |
| `/grid` | `grid` |  | Sets grid size and snapping. | `/grid 20 --snap on` |
| `/coords` | `coords` |  | Shows a block's position and size. | `/coords auth` |
| `/size` | `size` |  | Sets a block's width and height, or fits it to its contents. | `/size auth 240x120  or  /size auth --fit` |
| `/style` | `style` |  | Sets visual properties on a block, or applies a saved preset. | `/style auth --preset service` |
| `/style --preset` | `style` |  | Sets visual properties on a block, or applies a saved preset. | `/style --preset auth service` |
| `/preset define` | `preset.define` |  | Saves a named style for reuse. | `/preset define service --fill #E8F0FE --border #1A73E8 --radius 12 --icon server` |
| `/theme accent` | `theme.accent` |  | Records your theme colour (and light or dark mode); text colours are neutralised to stay readable on it. | `/theme accent #7357E8 --mode dark` |
| `/theme` | `theme` |  | Changes all colors at once. | `/theme dark` |
| `/text size` | `text.size` |  | Makes a block's text bigger or smaller (a scale like 1.4), or auto; target: a block, kind:<kind>, layer:<n> or all. | `/text size payments 1.4  or  /text size kind:file auto` |
| `/text color` | `text.color` |  | Sets a block's text colour (#RRGGBB), or auto: a neutral that stays readable on the person's theme. | `/text color payments auto  or  /text color layer:1 #1F2328` |
| `/text weight` | `text.weight` |  | Makes a block's text normal or bold. | `/text weight kind:service bold` |
| `/text wrap` | `text.wrap` |  | Lets a block's label wrap onto up to 1-3 lines instead of being cut off. | `/text wrap payments 2` |
| `/text shorten` | `text.shorten` |  | Shows a shorter label on a block, written by the whiteboard AI or the person; the full name stays as the tooltip. | `/text shorten src-billing-charge-py --to "Charges cards"` |
| `/readable check` | `readable.check` |  | Lists text that is too small, too faint, cut off or too long to read, from the person's last view of the board. | `/readable check  or  /readable check layer:3` |
| `/readable fix` | `readable.fix` |  | Fixes hard-to-read text: bigger where too small, auto colour where too faint, wrapped where cut off; lists labels to shorten. | `/readable fix` |
| `/readable set` | `readable.set` |  | Sets your readability targets: the smallest text size on screen and the contrast level (AA or AAA). | `/readable set --min-size 13 --contrast AAA` |
| `/readable report` | `readable.report` |  | Records what the browser measured as hard to read (used by /readable check and fix); people only. | `/readable report --data '{"issues": []}'` |
| `/connect` | `connect` |  | Draws a typed arrow; creates or links real code. Unbuilt endpoints show as dashed "planned". | `/connect checkout -> payments --type api --endpoint "POST /charge"` |
| `/disconnect` | `disconnect` | yes | Removes a connection. | `/disconnect checkout -> payments` |
| `/connections` | `connections` |  | Lists everything a block connects to. | `/connections payments` |
| `/trace` | `trace` |  | Highlights the full path a request takes. | `/trace "POST /checkout"` |
| `/deps` | `deps` |  | Shows what a block depends on, or what depends on it. | `/deps payments --reverse` |
| `/arrow style` | `arrow.style` |  | Restyles an existing arrow. | `/arrow style checkout->payments --width 2 --dash 4` |
| `/arrow route` | `arrow.route` |  | Changes how an arrow bends. | `/arrow route checkout->payments --curve orthogonal` |
| `/arrow detail` | `arrow.detail` |  | Says where in the code an arrow happens: steps=[{"file": "src/pay.py", "function": "charge", "does": "sends the card to Stripe"}]. Shown when someone zooms into the arrow. | `/arrow detail checkout->payments --steps '[{"file": "src/pay.py", "function": "charge", "does": "sends the card to Stripe"}]'` |
| `/endpoint add` | `endpoint.add` |  | Adds an endpoint block to a service and creates the real route handler. | `/endpoint add payments POST /charge --request ChargeRequest --response Receipt` |
| `/endpoint link` | `endpoint.link` |  | Connects a block to an endpoint with an API arrow and generates the client call code. | `/endpoint link checkout -> payments:POST /charge` |
| `/endpoint unlink` | `endpoint.unlink` | yes | Removes an API connection and its client call code. | `/endpoint unlink checkout -> payments:POST /charge` |
| `/endpoint list` | `endpoint.list` |  | Lists a service's endpoints and who calls each one. | `/endpoint list payments` |
| `/endpoint info` | `endpoint.info` |  | Shows an endpoint's method, path, schemas, handler code, and callers. | `/endpoint info payments:POST /charge` |
| `/endpoint edit` | `endpoint.edit` | yes | Changes an endpoint's path, method, or schemas and flags callers that break. | `/endpoint edit payments:POST /charge --path /charges` |
| `/endpoint delete` | `endpoint.delete` | yes | Deletes an endpoint after showing every block that calls it. | `/endpoint delete payments:GET /legacy` |
| `/endpoint test` | `endpoint.test` |  | Sends a test request in the sandbox and shows the response on the arrow. | `/endpoint test payments:POST /charge --body sample` |
| `/endpoint mock` | `endpoint.mock` |  | Creates a mock response so callers can be built before the endpoint exists. | `/endpoint mock payments:POST /charge --response sample` |
| `/endpoint check` | `endpoint.check` |  | Checks every API arrow: caller request matches endpoint schema; mismatches turn red. | `/endpoint check all` |
| `/endpoint scan` | `endpoint.scan` |  | Finds the app's API routes and the code calling them; adds endpoints and API arrows (no AI). | `/endpoint scan` |
| `/outside scan` | `outside.scan` |  | Finds the outside APIs the code calls; adds external blocks and arrows (no AI). | `/outside scan` |
| `/logs scan` | `logs.scan` |  | Finds the files a log file blames for errors and badges them with how many times. | `/logs scan server.log` |
| `/logs show` | `logs.show` |  | Returns the last recorded log scan (used by the 'Errors in logs' overlay). | `/logs show` |
| `/endpoint import` | `endpoint.import` |  | Creates endpoint blocks from an OpenAPI spec. | `/endpoint import openapi.yaml` |
| `/endpoint export` | `endpoint.export` |  | Exports a service's endpoints as an OpenAPI spec. | `/endpoint export payments` |
| `/api external add` | `external.add` |  | Adds a third-party API (such as a payment provider) as an external block with its endpoints. | `/api external add stripe --spec stripe-openapi.yaml` |
| `/template create` | `template.create` |  | Saves the current layer or selection as a reusable layout template with placeholders. | `/template create "rest-api-service" --from layer 1` |
| `/template apply` | `template.apply` |  | Places a template's blocks, positions, styles, and connections in one step. | `/template apply rest-api-service --layer 1 --at 0,0 --name orders` |
| `/template list` | `template.list` |  | Shows available templates. | `/template list --layer services` |
| `/template preview` | `template.preview` |  | Shows what a template would place without placing it. | `/template preview rest-api-service` |
| `/template edit` | `template.edit` |  | Changes a template's blocks or slots. | `/template edit rest-api-service --add-slot cache` |
| `/template fill` | `template.fill` |  | Fills a template's empty slots with verified library entries. | `/template fill orders --from-library` |
| `/batch` | `batch` | sometimes | Runs many operations as one; all succeed or none do. | `/batch  (one operation per line)` |
| `/agent add` | `agent.add` |  | Places an agent on the whiteboard. | `/agent add "test-writer"` |
| `/agent grant` | `agent.grant` | yes | Gives an agent access to a path or region. | `/agent grant test-writer tests/ --mode read-write` |
| `/agent revoke` | `agent.revoke` | yes | Removes an agent's access. | `/agent revoke test-writer payments/` |
| `/agent region` | `agent.region` | yes | Grants access by canvas coordinates. | `/agent region reviewer --area 100,200,400,500 --mode read` |
| `/agent clone` | `agent.clone` | sometimes | Adds copies of an agent: same AI, model, instructions and (asking first) the same access. | `/agent clone deepseek --count 2` |
| `/agent configure` | `agent.configure` |  | Sets how an agent connects, its instructions and who may approve its access. | `/agent configure helper --connection api --provider deepseek --instructions "Only edit tests/"` |
| `/agent show` | `agent.show` |  | Highlights what an agent can see and change. | `/agent show test-writer` |
| `/agent log` | `agent.log` |  | Shows everything an agent has done. | `/agent log test-writer --last 20` |
| `/rank` | `library.rank` |  | Searches the library and live sources for a task and returns ranked slim cards. | `/rank "retry failed HTTP requests" --k 10` |
| `/discover` | `library.discover` |  | Searches GitHub's code, package registries and Hugging Face for what the library lacks: packages to install, functions to insert (added with licence and source) and models. | `/discover "calculate a daily streak" --language python` |
| `/compose` | `library.compose` |  | Plans a project from reusable code: each piece gets a package to install, a function to insert, a model, or 'write it'. | `/compose "validate an ISBN; retry failed requests; summarise reviews" --language python` |
| `/insert` | `library.insert` |  | Inserts a library entry as a block, copying the exact tested code. | `/insert hf_0412 --into data/` |
| `/palette` | `library.palette` |  | Opens a palette of verified blocks for a category. | `/palette ui-components` |
| `/library show` | `library.show` |  | Shows one verified function's code, licence and source. | `/library show ramda_ramda:curryN` |
| `/library` | `library.browse` |  | Lists every verified function in the library, filtered by words in its name or description, language and category. | `/library chunk --language python` |
| `/suggest` | `library.suggest` |  | Runs the reusability model on a block or file. | `/suggest checkout` |
| `/save` | `library.save` |  | Saves a block to your own library; asks whether to publish it to the Plovane library. | `/save normalize_batch --private` |
| `/publish` | `library.publish` |  | Publishes one of your saved entries to the Plovane library, once its tests pass. | `/publish mine:slugify@1a2b3c4d --license MIT` |
| `/cite` | `library.cite` |  | Shows which library entries a block uses. | `/cite checkout` |
| `/open` | `code.open` |  | Opens a block's code in the editor. | `/open checkout.ts` |
| `/diff` | `code.diff` |  | Shows what changed in a block. | `/diff payments --since yesterday` |
| `/explain` | `code.explain` |  | Explains a block in plain English. | `/explain charge.ts` |
| `/trace run` | `trace.run` |  | Runs a test file with coverage and records what ran; the panel colours those lines green. | `/trace run tests/test_charge.py` |
| `/trace show` | `trace.read` |  | Returns the last recorded trace, used by the whiteboard panel. | `/trace show` |
| `/scan` | `health.scan` |  | Places a security detection block over an area and scans it. | `/scan payments/` |
| `/alerts` | `health.alerts` |  | Lists active alerts on the diagram. | `/alerts --severity high` |
| `/health` | `health.check` |  | Marks blocks with failing tests or broken connections. | `/health` |
| `/monitor` | `health.monitor` |  | Runs the project and shows live values on blocks and arrows. | `/monitor start checkout` |
| `/undo` | `history.undo` |  | Undoes the last change. | `/undo` |
| `/redo` | `history.redo` |  | Redoes the last undone change. | `/redo` |
| `/snapshot` | `history.snapshot` |  | Saves the current whiteboard state. | `/snapshot "before refactor"` |
| `/history` | `history.show` |  | Shows changes over time. | `/history payments` |
| `/git status` | `git.status` |  | Shows changed blocks compared to GitHub. | `/git status` |
| `/git sync` | `git.sync` | yes | Pulls or pushes changes. | `/git sync --push` |
| `/find` | `view.find` |  | Finds and highlights a block. | `/find "stripe"` |
| `/focus` | `view.focus` |  | Dims everything except a block and its connections. | `/focus payments` |
| `/layout` | `view.layout` |  | Rearranges the canvas automatically. | `/layout left-to-right` |
| `/filter` | `view.filter` |  | Shows only certain block or arrow types. | `/filter --arrows api` |
| `/boards` | `board.list` |  | Lists the project's whiteboards (.plo files). | `/boards` |
| `/board new` | `board.new` |  | Creates a new whiteboard (.plo file) to open in its own tab. | `/board new designs/payments` |
| `/board save` | `board.save` |  | Saves the whiteboard to its .plo file, or a copy to another one. | `/board save  or  /board save designs/copy` |
| `/board load` | `board.load` | yes | Replaces the whiteboard with a saved .plo file. | `/board load  or  /board load designs/copy.plo` |
| `/block put` | `block.put` |  | Restores one block exactly (whiteboard files); does not create files. | `/block put auth --kind service --name auth --layer 1 --at 100,80 --size 200x100` |
| `/arrow put` | `arrow.put` |  | Restores one arrow exactly (whiteboard files); does not write code. | `/arrow put checkout -> auth --type api` |
| `/endpoint put` | `endpoint.put` |  | Restores one endpoint exactly (whiteboard files); does not write handlers. | `/endpoint put 'auth:POST /login' --status built` |
| `/agent put` | `agent.put` |  | Restores one agent and its access (whiteboard files). | `/agent put claude --block agent-claude --grants '[{"path":"src","mode":"read"}]'` |
| `/template put` | `template.put` |  | Restores one custom template exactly (whiteboard files). | `/template put api --blocks '[{"kind":"service","name":"api"}]' --arrows '[]'` |
| `/layer put` | `layer.put` |  | Restores one layer exactly (whiteboard files). | `/layer put 6 --name "Tests" --zoom 100-110 --show note` |
| `/board` | `board.read` |  | Reads the whiteboard: blocks, arrows, endpoints and status, for an AI to get the picture first. | `/board  or  /board --layer 3  or  /board --block payments` |
| `/agent working` | `agent.working` |  | Shows that an agent is working on a file, or orchestrating every file in a folder. | `/agent working src/payments "add refunds"` |
| `/agent done` | `agent.done` |  | Clears an agent's working marks and orchestration banners. | `/agent done src/payments` |
| `/agent activity` | `agent.activity` |  | Lists what agents are working on right now and every folder being orchestrated. | `/agent activity` |
| `/traffic` | `traffic.record` |  | Reports a request the app handled: its arrow turns green or red and attacks are flagged. | `/traffic POST /charge 500` |
| `/api status` | `api.status` |  | Shows which endpoints pass and which fail, from the requests reported so far. | `/api status` |
| `/api explain` | `api.explain` |  | Explains in plain English why an endpoint's last request failed (asks the AI only now). | `/api explain 'payments:POST /charge' --provider claude` |
| `/security scan` | `security.scan` |  | Looks through the code for weak spots: SQL built from text, eval, shell calls, secrets, raw HTML. | `/security scan src` |
| `/security` | `security.events` |  | Lists attacks seen in requests and weak spots found in the code. | `/security` |
| `/summary set` | `code.summary_set` |  | Stores your own one-line summary for a file (an agent that read it pays no extra tokens). | `/summary set src/pay.py "Charges a card and retries twice"` |
| `/summary` | `code.summary` |  | Gives each file a one-line summary shown on its tile; free by default, one AI call with --provider. | `/summary src  or  /summary --provider claude` |
| `/project describe` | `project.describe` |  | Sets the one line saying what the whole project is, shown at the top of the whiteboard. | `/project describe "A shop backend: orders, payments and emails"` |
| `/translate` | `code.translate` |  | Translates a file line by line into plain English; rules are free, the AI only words the rest. | `/translate src/pay.py --start 1 --end 40` |
| `/board make` | `board.make` |  | Builds a whiteboard for one job (structure, api, security or frontend) as its own .plo tab. | `/board make api  or  /board make frontend --refresh` |
| `/flow list` | `flow.list` |  | Lists the Mermaid flowcharts in a file (a README or docs page), numbered for /flow import. | `/flow list README.md` |
| `/flow import` | `flow.import` |  | Draws a Mermaid flowchart from the project's docs as its own whiteboard tab. | `/flow import README.md --diagram 2` |
| `/flow make` | `flow.make` |  | Draws what a function or API route does as a flowchart tab (decisions, loops, error paths), read from the Python code. | `/flow make "POST /checkout" --depth 1  or  /flow make charge` |
| `/task start` | `task.start` |  | Starts a long task on the temporary display (estimate like 45m; without one, past runs of the same kind decide). | `/task start "Train whiteboard model" --estimate 45m --at ml` |
| `/task update` | `task.update` |  | Updates a task (progress like 40%, a message, a new estimate, or --at the block it is now about). | `/task update "Train whiteboard model" --progress 40% --message "epoch 2 of 3"` |
| `/task done` | `task.done` |  | Marks a task done (or --failed); its time teaches the estimate for the next task of that kind. | `/task done "Train whiteboard model"  or  --failed` |
| `/task list` | `task.list` |  | Lists the tasks on the temporary display and how long each has left. | `/task list` |
| `/plo run` | `plo.run` |  | Runs .plo statements: drawing, overlays with if/elif/else rules, widgets, reactions, ask (Atlas writes these). | `/plo run widget progress train "Training" --  or several lines; see backend/whiteboard/plo.py` |
| `/plo check` | `plo.check` |  | Reads .plo text and says what is wrong with it, without running it. | `/plo check set train value 40` |
| `/plo show` | `plo.show` |  | Shows this whiteboard as .plo text: the drawing, checks, overlays, widgets and reactions. | `/plo show` |
| `/widget put` | `widget.put` |  | Puts a widget on the board: progress, status, checklist, metric, timer, log, note or highlight (--track task:NAME). | `/widget put train --kind progress --label "Training on GPU" --on recommender --track task:train` |
| `/widget set` | `widget.set` |  | Sets a widget's live value, text, state or color (agents report progress with this), or ticks a checklist item. | `/widget set train --value 40 --text "epoch 4 of 10"` |
| `/widget log` | `widget.log` |  | Adds a line to a log widget (the last 40 lines are kept). | `/widget log build "tests passed"` |
| `/note` | `notes.add` |  | Leaves a short handoff note for the other agents working on this project. | `/note "renamed charge() to capture(); callers updated"` |
| `/notes` | `notes.list` |  | Shows the latest handoff notes from the agents on this project. | `/notes --last 10` |
| `/planes` | `context.show` |  | Shows the agent memory: planes, contexts and their memory, the overlaps they share and the sends. | `/planes` |
| `/planes save` | `context.save` |  | Saves the context file (.plovane/context.plc) from edited text; people only. | `/planes save plc 1 ...` |
| `/remember` | `context.remember` |  | Saves a fact to your context's memory (--in PARTITION files it in a partition, --priority 1-9 says how important | `/remember "dates are ISO 8601 strings" --in decisions --priority 2` |
| `/recall` | `context.recall` |  | Shows your context's memory (the project structure apart), and the memory of the overlaps it shares. | `/recall --last 10` |
| `/send` | `context.send` |  | Sends an item from your context to another context (on any plane): it lands in that context's memory. | `/send web "the API now has /loans"` |
| `/plane add` | `context.plane` |  | Adds a plane: a separate memory space (a drive, a department) with the people who use it. People only. | `/plane add research --label "Research drive" --people sam` |
| `/context new` | `context.add` |  | Adds a context (a square of memory) to a plane; --agents moves agents into it. People only. | `/context new web --plane main --label "The web page" --agents agent-1 --at 300,60` |
| `/context join` | `context.join` |  | Moves an agent into a context, out of any other. People only. | `/context join web agent-1` |
| `/context trim` | `context.trim` |  | Trims a context to a token budget, oldest memory first (kept in .plovane/context-trimmed.jsonl). People only. | `/context trim web --budget 2000` |
| `/context layout` | `context.layout` |  | Moves context squares on the config whiteboard (and between planes). People only. | `/context layout --at '{"web": [300, 60]}'` |
| `/context move` | `context.move` |  | Moves one memory item to another context or overlap. People only. | `/context move web 0 backend+web` |
| `/context forget` | `context.forget` |  | Forgets one memory item from a context or overlap (kept in .plovane/context-trimmed.jsonl). People only. | `/context forget web 2` |
| `/context apart` | `context.apart` |  | Settles an overlap dragged apart: --keep CONTEXT, both or drop decides where its memory goes. People only. | `/context apart backend+web --keep both` |
| `/context edit` | `context.edit` |  | Renames a plane, context or overlap, or sets what a context is about. People only. | `/context edit web --label "Web page"` |
| `/context partition` | `context.partition` |  | Adds, changes or removes a partition of a context's memory: --priority 1-9, --keep-last N, --clear-after 2d, | `/context partition web scratch --priority 8 --keep-last 20 --clear-after 2d` |
| `/widget remove` | `widget.remove` |  | Removes a widget from the board. | `/widget remove train` |
| `/widget list` | `widget.list` |  | Lists the widgets on the board and what each shows now. | `/widget list` |
| `/when put` | `when.put` |  | Puts a reaction: when a condition becomes true (a task finishes, a widget passes 90%), run .plo statements once. | `/when put trained --data '{"if": {"task.train.status": "done"}, "do": "ask reviewer \"check the eval\""}'` |
| `/when remove` | `when.remove` |  | Removes a reaction. | `/when remove trained` |
| `/when check` | `when.check` |  | Checks the reactions now and runs those whose condition just became true. | `/when check` |
| `/overlay builtin` | `overlay.builtin` |  | Puts a built-in check on the board (a .plo 'check NAME' line); /overlay on shows it. | `/overlay builtin leaked_secrets` |
| `/overlay focus` | `overlay.focus` |  | Shows only what an overlay is about (the rest fades); --off shows everything again. | `/overlay focus cyber_security  or  --off` |
| `/base list` | `base.list` |  | Lists the bases (the sheets you can look at) and which one you are using. | `/base list` |
| `/base use` | `base.use` |  | Switches the sheet you look at: code (diagram and what each file does), overview, files, or the board's own. | `/base use overview` |
| `/base put` | `base.put` |  | Defines or replaces a base: its label, what is on top (flow or none) and under it (parts, folders or none). | `/base put api --data '{"label": "The API", "top": "flow", "bottom": "parts"}'` |
| `/base remove` | `base.remove` |  | Removes one of the board's own bases (the built-in ones always stay). | `/base remove api` |
| `/setup list` | `setup.list` |  | Lists the setups (premade bases with overlays) and which one you are using. | `/setup list` |
| `/setup use` | `setup.use` |  | Uses a setup (developer, security, reviewer, newcomer, product, or the board's own). | `/setup use security` |
| `/setup put` | `setup.put` |  | Defines or replaces a setup: a label, a base, its overlays, which of them are focused, and a level. | `/setup put ops --data '{"label": "Ops", "base": "overview", "overlays": ["log_errors"]}'` |
| `/setup remove` | `setup.remove` |  | Removes one of the board's own setups (the built-in ones always stay). | `/setup remove ops` |
| `/setup ask` | `setup.ask` |  | Asks the next question for assembling your setup (role, then a follow-up, then detail); applies it when done. | `/setup ask --answers '{"role": "developer"}'` |
| `/plo link` | `plo.link` |  | Links another .plo file: its overlays, bases, setups, roles, widgets and reactions join this board. | `/plo link security.plo` |
| `/plo unlink` | `plo.unlink` |  | Unlinks a .plo file and removes the overlays, bases, setups and the rest it defined. | `/plo unlink security.plo` |
| `/plo links` | `plo.links` |  | Lists the linked .plo files and what each one defines. | `/plo links` |
| `/agent ask` | `agent.ask` |  | Asks an agent something in its chat (Atlas uses it to ask for progress updates); queued if it is busy. | `/agent ask trainer "report progress with /widget set train --value N after each epoch"` |
| `/pages` | `frontend.pages` |  | Lists the app's pages, the file behind each, and the links between them. | `/pages` |
| `/frontend` | `frontend.run` |  | Starts or stops the app's dev server (npm run dev, or a static server for HTML pages). | `/frontend start  or  /frontend stop` |