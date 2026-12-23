"""The whiteboard AI: the one AI that builds and changes a project's whiteboard.

Outside AIs (Claude Code, Cursor, any MCP client) no longer draw on the board
themselves. They read it, and when they want a change they ask this AI in
plain English (``plovane_ask`` over MCP, ``POST /api/v1/whiteboard/ask``
over HTTP). It decides how the board should change, makes the change with the
same slash commands a person types, and replies with what it did.

It acts as the agent ``plovane`` (:data:`engine.BOARD_AI`), so every change
it makes is in the undo history and shows up live. The engine refuses any
operation that would change a project file when this agent runs it: the
whiteboard AI changes the board, never code.

Building a board is hybrid. ``/project import`` lays out folders, files,
import arrows, one-line summaries and API routes from the code for free;
then one short tool loop on a lightweight model (Haiku 5.5 by default)
organises it: services, outside systems, arrow labels.

It also watches the project. When files change outside the whiteboard (Claude
Code or a person editing in their editor), :class:`ProjectWatcher` waits for
the edits to settle and refreshes the board from the code (``/project refresh``),
with no AI: the board follows the code as normal. Changes the whiteboard itself
wrote are ignored. The AI steps in only when a new kind of signal appears
(the first failing API call, log errors, a trace...): it decides whether an
overlay is needed to show it and, if so, switches on a premade one or writes
one as if/else rules (:mod:`backend.whiteboard.overlay_rules`).

    PLOVANE_BOARD_AI_PROVIDER   anthropic | deepseek | openai (default: the first with a key)
    PLOVANE_BOARD_AI_MODEL      model id (default: claude-haiku-5-5 for Claude)
    PLOVANE_BOARD_AI_WATCH      1 to also refresh the board itself from outside edits (off by default: the
                                File explorer watcher already redraws the main board from the code)
"""

from __future__ import annotations

import difflib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from backend.whiteboard import codegen, llm_agent, sketch_tidy
from backend.whiteboard.ai_queue import Busy, queue_for, waiting_text
from backend.whiteboard.engine import BOARD_AI, USER
from backend.whiteboard.store import code_dirs

DEFAULT_MODELS = {"anthropic": "claude-haiku-5-5", "deepseek": "deepseek-chat", "openai": "gpt-5-mini"}
MAX_ASK_STEPS = 20
MAX_BUILD_STEPS = 14
WATCHER = "project watcher"
MAX_OVERLAY_STEPS = 6
SIGNALS = {
    "api_traffic": "requests are reaching the app's API routes (live status per route)",
    "api_failures": "some API requests are failing",
    "security_events": "attack-like requests or security events were recorded",
    "log_errors": "a log scan found errors pointing at project files",
    "trace": "a test trace recorded which lines ran and which never did",
    "outside_apis": "the code calls outside APIs",
}
WATCH_SECONDS = 1.0
QUIET_SECONDS = 1.5
"""Wait this long after the last edit before redrawing, so a burst of saves is one update."""
MAX_TEXT = 200_000
DIFF_LIMIT = 6000

SYSTEM = """You are Atlas, Plovane's whiteboard AI. You own this project's whiteboard: a live,
zoomable map of the code that people (many of them not programmers) read to understand it.
Blocks (services, databases, folders, files, functions) sit on zoom layers, joined by arrows.

Every change to the board goes through you. People and other AIs (Claude Code, Cursor) send you
requests; you decide how the board should change and make the change. You change the board
only, never project code: commands that would write a project file are refused, so do not try
them. If a request needs code changed, say so in your reply instead.

You write the whiteboard language, .plo (the board is saved as it). Run it with run_command:
  /plo run <statements, one per line>
/plo show prints the board as .plo; /plo check <text> finds a mistake without running anything.
.plo reads like English: no / and no --flags inside it; settings are NAME VALUE (style db fill red).
A line is a statement, a sketch line, or a command's words without the slash:
  service payments; database postgres          sketch: boxes by name (service, database, queue,
  payments -> postgres "stores charges"        external, server), arrows labelled in plain words
  check test_health                            put a built-in check on the board
  overlay failing_calls "Failing API calls" {  your own if / otherwise if / otherwise rules
    on arrow {
      if type is "api" and live.ok is false { color red; message "failed ({live.status})" }
      otherwise if type is "api" { color green }
    }
  }
  base payments_flow "How a payment works" top flow bottom parts hide kind is "folder"
  setup audit "Audit" base code overlays cyber_security focus cyber_security level 1
  link "security.plo"                          pull another file's overlays, bases and setups in
  widget progress train "Training on GPU" on recommender {   show what is happening
    track task "train"
    if task.status is "failed" { color red; text "Training failed" }
  }
  set train value 40 text "epoch 4 of 10"      change a widget's live value
  when trained if task.train.status is "done" { ask reviewer "Training finished: check the eval" }
  ask builder "After each step, report your progress in the build widget"
Conditions: FACT is VALUE, is not, is above / below N, is at least / at most N, is one of [a, b],
is set, contains, matches; joined by and / or / not and brackets; a bare fact means true.
Overlay colors: {colors}. Messages may use {{fact}}.
  block facts: {block_facts}
  arrow facts: {arrow_facts}
A base is the sheet (top flow = the diagram of parts and connections; bottom parts = what each
file does, folders = the file list); an overlay is a filter showing one aspect; a setup is a base
plus overlays (focus = show only what those overlays are about). Built-in bases: code, overview,
files; setups: developer, security, reviewer, newcomer, product. Put one in the person's view
with /setup use <id> --person. When the person asks how to set up their view, or what they
should look at, say they can answer a few questions with /setup ask, or pick a setup for them.
Widgets show what AI agents and long jobs are doing; put them where people will look (on BLOCK):
  progress (a bar: value of max), status (idle, working, waiting, done, failed + text),
  checklist (items todo / doing / done / failed: a plan), metric (a number with a unit and a
  sparkline: tokens, cost, GPU memory), timer (time so far and left), log (last lines),
  note (a callout), highlight (a glow on a block; pulse makes it beat). Widget colors: red,
  orange, yellow, green, teal, blue, purple, gray. track task NAME follows a /task;
  track agent NAME follows an agent. Agents already get a status light while they work.
  To have an agent report progress, put the widget, then ask the agent to update it.
  A "when" reaction runs once each time its condition becomes true (facts task.NAME.*,
  widget.ID.*, agent.NAME.*); it may set widgets, ask agents and switch overlays.
Boards start with no checks. Add one only when it helps this project:
1. a built-in check (/overlay template list): check <name>, then /overlay on <name> --person;
2. a template filled in for this project: /overlay from <template> --id <id> --set '{"blank": value}'
   (templates: {templates});
3. your own overlay with rules, as above.
Do not crowd the person's view: switch on at most 3 overlays for them in one go. Every new
overlay reports matches_now: one that matches nothing now and whose signal is not coming soon
is not worth keeping.
To explain a file as zoomable blocks, read it with /open <file>, then run
  /blocks generate <file> --summary "..." --blocks '[{"name": ..., "summary": ..., "lines": [start, end]}]'
summary first: one or two plain sentences on what the whole file does and why it exists. Then
blocks top to bottom, each named by what it does in 2 to 6 plain words (not the function name),
with a one-sentence summary and real line numbers; split a long part into children.
Keep the board readable for people: after adding or renaming things, run /readable check; then
/readable fix, and for each block it lists under needs_short_label write a plain 2-4 word label
with /text shorten <block> --to "...". Never shrink text below the person's minimum, and leave
text colour on auto (it is matched to the person's theme) unless asked.
Blocks whose meta has "pinned" were arranged by the person: never move, rename, resize, restyle
or remove those fields (the commands are refused). Work around them.
Call get_board before changing anything, and list_commands before guessing syntax. Keep the
board tidy: reuse blocks that exist, do not duplicate them, name things by what they do in
plain words. A destructive command answers needs_confirmation with a preview: only repeat it
with confirm=true when the change is what was asked. If a command fails, read the error and fix
it; do not repeat it unchanged. When done, reply with a short plain-English summary of what
you changed on the board."""

from backend.whiteboard.overlay_rules import ARROW_FACTS, BLOCK_FACTS, COLORS, OPERATORS  # noqa: E402

from backend.whiteboard.overlay_templates import TEMPLATES  # noqa: E402

SYSTEM = (SYSTEM.replace("{templates}", ", ".join(f"{k} ({', '.join(v['params']) or 'no blanks'})" for k, v in TEMPLATES.items()))
          .replace("{operators}", " ".join(OPERATORS)).replace("{colors}", " ".join(COLORS))
          .replace("{block_facts}", ", ".join(BLOCK_FACTS)).replace("{arrow_facts}", ", ".join(ARROW_FACTS))
          .replace("{{fact}}", "{fact}"))

ORGANISE = """The project's folders, files, import arrows and API routes were just mapped onto
the board from the code, and a first drawing of its main parts was made from its file tree and
README (see get_board: services, databases, queues and outside systems with arrows). Check and
finish it so a newcomer understands the project at a glance: correct wrong parts, add what is
missing, label arrows, rather than drawing everything again.

What the project's own docs say (README, architecture):
{docs}

If the docs contain Mermaid flowcharts, they are the authors' own picture of the project: follow
their parts and arrows for the services, and draw each one as its own tab with /flow import
<file> --diagram <n> (see /flow list <file>).

1. Read the board and the docs. Add a service block (with /sketch) for each major part of the
   product the docs describe (or, without docs, each major part of the code), named by what it
   does, and databases, queues or outside APIs the code clearly talks to.
2. Join them with arrows labelled in a few plain words ("stores orders", "charges cards").
3. Do not remove or rename what the import made (a long file name can get a short label instead).
4. At most one overlay, and only if it clearly helps here: one /overlay from <template> command,
   no hand-written rules. Skip readability checks; the page lays the board out by itself.
Be brief: the drawing is mostly done. Use at most 8 commands, several lines per /sketch, and
spend them on the services and arrows first.
Finish with two or three sentences on how the project is laid out, then one last line that starts
"About:" and says in plain words, under 20 words, what the project is (for example
"About: An online shop where customers pay by card and staff track orders.")."""


# Input: ws (Workspace)
# Output: None
# Processing: Put the whiteboard AI on the project with read-write access to everything, once.
# Changed by: Claude Code
# Date: 2026-11-25
def ensure_board_ai(ws: Any) -> None:
    agents = ws.main.board.agents if hasattr(ws, "main") else ws.board.agents
    if BOARD_AI not in agents:
        added = ws.execute("agent.add", {"name": BOARD_AI}, actor=USER)
        if not added["ok"]:
            raise llm_agent.AgentError(f"could not add the whiteboard AI: {added['error']['message']}")
    agent = (ws.main.board.agents if hasattr(ws, "main") else ws.board.agents)[BOARD_AI]
    if not any(g["path"].strip("/") in ("", ".") and g["mode"] == "read-write" for g in agent.grants):
        granted = ws.execute("agent.grant", {"agent": BOARD_AI, "path": ".", "mode": "read-write"},
                             actor=USER, confirm=True)
        if not granted["ok"]:
            raise llm_agent.AgentError(f"could not grant the whiteboard AI: {granted['error']['message']}")


# Input: provider (str | None), model (str | None)
# Output: tuple[str, str]
# Processing: The provider and model the whiteboard AI uses: explicit, then PLOVANE_BOARD_AI_*, then the first provider with a key on its lightweight model; the own model keeps the name it is served under.
# Changed by: Claude Code
# Date: 2026-11-27
def provider_and_model(provider: str | None = None, model: str | None = None) -> tuple[str, str]:
    chosen = provider or os.environ.get("PLOVANE_BOARD_AI_PROVIDER")
    if chosen:
        name = llm_agent.canonical(chosen)
    else:
        name = next((p for p in llm_agent.PROVIDERS if llm_agent.api_key(p)), "anthropic")
    if name == llm_agent.OWN:  # the served model's own name, whatever the board AI's default is
        return name, model or llm_agent.model_for(name)
    return name, model or os.environ.get("PLOVANE_BOARD_AI_MODEL") or DEFAULT_MODELS[name]


# Input: ws (Workspace)
# Output: dict[str, Any]
# Processing: The board envelope the agent loop reads with get_board.
# Changed by: Claude Code
# Date: 2026-11-25
def board_reply(ws: Any) -> dict[str, Any]:
    return {"ok": True, "data": {"board": ws.board.to_dict()}, "error": None}


# Input: none
# Output: dict[str, Any]
# Processing: The command list envelope the agent loop reads with list_commands.
# Changed by: Claude Code
# Date: 2026-11-25
def commands_reply() -> dict[str, Any]:
    from backend.whiteboard.commands import COMMANDS
    from backend.whiteboard.registry import OPERATIONS

    return {"ok": True, "error": None, "data": {"commands": [
        {"command": "/" + c.phrase, "example": c.example, "summary": OPERATIONS[c.op].summary,
         "people_only": not OPERATIONS[c.op].agents} for c in COMMANDS]}}


# Input: ws (Workspace), message (str), requester (str), lock (threading.RLock | None), provider (str | None), model (str | None), on_step (Callable | None), max_steps (int), stop (threading.Event | None), label (str | None)
# Output: dict[str, Any]
# Processing: Have the whiteboard AI carry out one request on the board and return its summary and the commands it ran; jobs take turns (ai_queue.py) and each shows on the temporary display while it waits and works.
# Changed by: Claude Code
# Date: 2026-11-27
def ask(ws: Any, message: str, *, requester: str = USER, lock: Any = None, provider: str | None = None,
        model: str | None = None, on_step: Callable[[dict[str, Any]], None] | None = None,
        max_steps: int = MAX_ASK_STEPS, stop: threading.Event | None = None, label: str | None = None) -> dict[str, Any]:
    text = (message or "").strip()
    if not text:
        raise llm_agent.AgentError("ask the whiteboard AI something, e.g. 'show the payment flow'")
    lock = lock or threading.RLock()
    with lock:
        ensure_board_ai(ws)
    name, chosen_model = provider_and_model(provider, model)
    client = llm_agent.LocalClient(ws, lock, BOARD_AI, lambda: board_reply(ws), commands_reply)
    who = {USER: "the person", WATCHER: "the project watcher (files changed outside the whiteboard)",
           BOARD_AI: "Plovane"}.get(requester, f"the AI agent {requester!r}")

    # Input: none
    # Output: dict[str, Any]
    # Processing: The whiteboard AI's loop for this request.
    # Changed by: Claude Code
    # Date: 2026-11-27
    def work() -> dict[str, Any]:
        return llm_agent.run(f"Request from {who}:\n{text}", provider=name, client=client, model=chosen_model,
                             max_steps=max_steps, on_step=on_step, stop=stop, system=SYSTEM)

    queue = queue_for(ws.root)
    if queue.mine():  # nested inside a job that already holds the turn (a build checking its drawing)
        return {**work(), "requester": requester}
    from backend.whiteboard.tasks import TaskBoard

    display = TaskBoard(ws.root)
    title = label or job_label(text)
    task = display.start(title, by=requester, kind="board-ai", at=None, message="queued")
    try:
        with queue.turn(requester, on_wait=lambda ahead: display.update(task["id"], by=requester, waiting=True,
                                                                          message=waiting_text(ahead))):
            display.update(task["id"], by=requester, message="working", waiting=False)
            result = work()
    except Busy as exc:
        display.finish(task["id"], by=requester, failed=True, message=str(exc))
        raise llm_agent.AgentError(str(exc)) from exc
    except BaseException as exc:
        display.finish(task["id"], by=requester, failed=True, message=f"stopped: {exc}"[:160])
        raise
    summary = str(result.get("summary") or result.get("status") or "")
    display.finish(task["id"], by=requester, failed=result.get("status") != "done", message=summary[:160] or None)
    return {**result, "requester": requester, "task": task["id"]}


# Input: text (str)
# Output: str
# Processing: A short card title for a whiteboard AI job: its first line, cut to fit.
# Changed by: Claude Code
# Date: 2026-11-27
def job_label(text: str) -> str:
    first = text.strip().splitlines()[0].strip() if text.strip() else "request"
    return "Whiteboard AI: " + (first if len(first) <= 60 else first[:57].rstrip() + "...")


DRAW_SYSTEM = """You draw a software project's architecture for the Plovane whiteboard.
Read the file tree and the README, then reply with /sketch lines only, one per line:
  service "Name"      database "Name"      queue "Name"      external "Name"
  "From" -> "To" "short label"
Use one block per real part of the system (apps, services, workers, databases, queues,
outside APIs, the user), named in plain words. Join them in the direction data or
requests flow, with a few-word label where it helps. Usually 4 to 12 blocks."""
"""The one-shot draw prompt. The whiteboard model is trained on exactly this (ml/whiteboard_data/prepare.py)."""
MAX_TREE_CHARS = 5000
"""The file list's share of the draw prompt. With the README cap the whole prompt stays near 2,500 tokens, so it
fits the whiteboard model's 4,096: a longer list once crowded out the answer in training and the instruction at use."""
MAX_FOLDER_FILES = 6  # a folder with more files shows this many and a count
MAX_INDEX_FILES = 200  # files listed with their functions for the arrow details
MAX_DRAW_LINES = 40  # a drawing longer than this is a model repeating itself
MAX_DRAW_DOCS = 4000
NOT_CODE = re.compile(r"\.(png|jpe?g|gif|svg|ico|webp|bmp|tiff?|mp[34]|wav|ogg|webm|mov|avi|pdf|woff2?|ttf|otf|eot|"
                      r"zip|gz|tar|tgz|7z|rar|jar|bin|exe|dll|so|dylib|pyc|class|o|a|map|lock|sum|"
                      r"csv|tsv|parquet|npy|npz|pkl|pt|pth|onnx|h5|ckpt|safetensors|db|sqlite3?)$|\.min\.(js|css)$|"
                      r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|go\.sum)$", re.IGNORECASE)
"""Files that say nothing about how a project is built (images, media, fonts, archives, data, lock files)."""
SKETCH_LINE = re.compile(r'^\s*(?:(?:service|database|queue|external|server)\s+"[^"]+"|"[^"]+"\s*->\s*"[^"]+"(?:\s+"[^"]*")?)\s*$',
                         re.IGNORECASE)


# Input: tree (list[str])
# Output: str
# Processing: The file list for the draw prompt, within MAX_TREE_CHARS: images, media, data and lock files left out (counted), a crowded folder shown as its first MAX_FOLDER_FILES files and a count, and what still does not fit counted at the end.
# Changed by: Claude Code
# Date: 2026-11-29
def compact_tree(tree: list[str]) -> str:
    code = [path for path in tree if not NOT_CODE.search(path)]
    folders: dict[str, list[str]] = {}
    for path in code:
        folders.setdefault(path.rsplit("/", 1)[0] if "/" in path else "", []).append(path)
    lines: list[str] = []
    for folder in sorted(folders, key=lambda f: (f.count("/") if f else -1, f)):  # shallow folders first: the shape
        files, room = folders[folder], MAX_FOLDER_FILES if folder else 3 * MAX_FOLDER_FILES  # top-level files say most
        lines.extend(files[:room])
        if len(files) > room:
            lines.append(f"{folder + '/' if folder else ''}... ({len(files) - room} more files)")
    kept, size = [], 0
    for line in lines:
        cost = sum(map(char_cost, line)) + 1
        if size + cost > MAX_TREE_CHARS:
            break
        kept.append(line)
        size += cost
    listing = "\n".join(sorted(kept, key=lambda l: l.replace("... (", "\uffff")))  # back in path order, counts last
    left = len(lines) - len(kept)
    if left:
        listing += f"\n... and {left} more files or folders"
    if len(tree) > len(code):
        listing += f"\n({len(tree) - len(code)} images, media, data and lock files not shown)"
    return listing


# Input: name (str), tree (list[str]), readme (str)
# Output: str
# Processing: The user message of the draw prompt: the project's name, file list (compacted to fit) and README (trimmed).
# Changed by: Claude Code
# Date: 2026-11-29
def draw_prompt(name: str, tree: list[str], readme: str) -> str:
    return f"Project: {name}\n\nFiles:\n{compact_tree(tree)}\n\nREADME:\n{fit_text(readme, MAX_DRAW_DOCS)}\n\nDraw the architecture."


# Input: char (str)
# Output: int
# Processing: What one character costs a model, in English letters: a digit or a character outside ASCII (Chinese, say) is about a token on its own, where letters are about a third of one.
# Changed by: Claude Code
# Date: 2026-11-29
def char_cost(char: str) -> int:
    return 3 if char.isdigit() or not char.isascii() else 1


# Input: text (str), budget (int)
# Output: str
# Processing: The start of text up to about budget characters of English, each character weighed by char_cost.
# Changed by: Claude Code
# Date: 2026-11-29
def fit_text(text: str, budget: int) -> str:
    cost = 0
    for index, char in enumerate(text):
        cost += char_cost(char)
        if cost > budget:
            return text[:index]
    return text


# Input: root (Path)
# Output: list[str]
# Processing: The project's files, as paths, skipping folders the board never shows (.git, node_modules, generated build output, ...).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def project_tree(root: Path) -> list[str]:
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in code_dirs(folder, dirs, root) if not d.startswith(".")]
        found.extend((Path(folder) / f).relative_to(root).as_posix() for f in sorted(files) if not f.startswith("."))
    return found


# Input: ws (Workspace), lock (Any), provider (str | None), model (str | None)
# Output: dict[str, Any]
# Processing: One call draws the architecture from the file tree and README; the valid /sketch lines are cleaned (sketch_tidy: clean names, no made-up parts) and go on the board as the whiteboard AI (line by line if the batch is refused); repeated lines are dropped and at most MAX_DRAW_LINES kept.
# Changed by: Claude Code
# Date: 2026-12-14
def draw(ws: Any, *, lock: Any = None, provider: str | None = None, model: str | None = None) -> dict[str, Any]:
    lock = lock or threading.RLock()
    name, chosen = provider_and_model(provider or os.environ.get("PLOVANE_BOARD_AI_DRAW_PROVIDER"),
                                      model or os.environ.get("PLOVANE_BOARD_AI_DRAW_MODEL"))
    readme_path = next((p for p in sorted(ws.root.glob("README*")) if p.is_file()), None)
    readme = readme_path.read_text(encoding="utf-8", errors="replace") if readme_path else ""
    text, usage = llm_agent.complete(name, chosen, DRAW_SYSTEM, draw_prompt(ws.root.name, project_tree(ws.root), readme))
    lines = list(dict.fromkeys(line.strip() for line in text.splitlines() if SKETCH_LINE.match(line)))[:MAX_DRAW_LINES]
    applied, failed = 0, []
    with lock:
        lines = sketch_tidy.for_board(ws.board, ws.root, lines)
        ensure_board_ai(ws)
        if lines and ws.command("/sketch " + "; ".join(lines), actor=BOARD_AI)["ok"]:
            applied = len(lines)
        else:
            for line in lines:
                if ws.command("/sketch " + line, actor=BOARD_AI)["ok"]:
                    applied += 1
                else:
                    failed.append(line)
    return {"provider": name, "model": chosen, "lines": len(lines), "applied": applied, "failed": failed[:10],
            "usage": usage}


MAX_OUTLINE_FILES = 40
"""Most files one build breaks into parts with the AI; the rest get one block per function from the parser."""
MIN_OUTLINE_LINES = 25
"""Shorter files are read whole; they need no parts."""
OUTLINE_WORKERS = 6
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|[._-](test|spec)\.[a-z]+$")


# Input: ws (Any)
# Output: list[tuple[str, str]]
# Processing: The project's code files worth breaking into parts, as (path, text): main code before tests, longest first within each, up to MAX_OUTLINE_FILES and skipping files already outlined or too short or too long for one AI read.
# Changed by: Claude Code
# Date: 2026-11-27
def outline_candidates(ws: Any) -> list[tuple[str, str]]:
    from backend.whiteboard.ops.outline import MAX_LINES

    found = []
    for block in ws.board.blocks.values():
        if block.kind != "file" or not block.path or block.meta.get("outline") or not codegen.language_of(block.path):
            continue
        text = read_text(ws.root, block.path)
        if text is None or not MIN_OUTLINE_LINES <= len(text.splitlines()) <= MAX_LINES:
            continue
        found.append((bool(TEST_PATH.search(block.path)), -len(text.splitlines()), block.path, text))
    return [(path, text) for _, _, path, text in sorted(found)[:MAX_OUTLINE_FILES]]


# Input: ws (Any), lock (Any), provider (str | None), model (str | None), progress (Callable[[int, int], None] | None)
# Output: dict[str, Any]
# Processing: Break the main code files into named parts (nested where a part is long) so zooming into a file shows small chunks, not one wall of code: the AI reads several files at once, each outline is checked and drawn with /blocks generate.
# Changed by: Claude Code
# Date: 2026-11-27
def outline_files(ws: Any, *, lock: Any, provider: str | None, model: str | None,
                  progress: Callable[[int, int], None] | None = None) -> dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from backend.whiteboard.ops.outline import SYSTEM as OUTLINE_SYSTEM, parse_reply, prompt_for

    name, chosen = provider_and_model(provider, model)
    files = outline_candidates(ws)
    done, failed, usage = [], [], {"input_tokens": 0, "output_tokens": 0}

    # Input: path (str), text (str)
    # Output: dict[str, Any]
    # Processing: One file's outline from the AI.
    # Changed by: Claude Code
    # Date: 2026-11-27
    def ask_one(path: str, text: str) -> dict[str, Any]:
        reply, used = llm_agent.complete(name, chosen, OUTLINE_SYSTEM, prompt_for(path, text, 3), max_tokens=4000)
        for key in usage:
            usage[key] += used.get(key, 0)
        return parse_reply(reply)

    with ThreadPoolExecutor(max_workers=OUTLINE_WORKERS) as pool:
        jobs = {pool.submit(ask_one, path, text): path for path, text in files}
        for job in as_completed(jobs):
            path = jobs[job]
            try:
                found = job.result()
                with lock:
                    result = ws.execute("blocks.generate", {"target": path, "blocks": found.get("blocks") or [],
                                                            "summary": str(found.get("summary") or "")}, actor=BOARD_AI)
                (done if result["ok"] else failed).append(path if result["ok"] else
                                                          {"file": path, "error": (result.get("error") or {}).get("message")})
            except Exception as exc:  # one bad reply never stops the others
                failed.append({"file": path, "error": str(exc)[:200]})
            if progress:
                progress(len(done) + len(failed), len(files))
    return {"files": len(done), "failed": failed[:10], "usage": usage}


# Input: ws (Any), lock (Any), skip (set[str])
# Output: int
# Processing: Free fallback for code files the AI did not break up: one block per function from the parser, so they open as parts too.
# Changed by: Claude Code
# Date: 2026-11-27
def split_functions(ws: Any, *, lock: Any) -> int:
    split = 0
    for block in list(ws.board.blocks.values()):
        if block.kind != "file" or not block.path or block.meta.get("outline") or not codegen.language_of(block.path):
            continue
        if any(b.parent == block.id for b in ws.board.blocks.values()):
            continue
        with lock:
            result = ws.execute("block.split", {"block": block.id, "by": "function"}, actor=BOARD_AI)
        split += bool(result["ok"] and result["data"]["result"]["created"])
    return split


ARROW_SYSTEM = "You point to the exact code behind each arrow of a software diagram. You reply with JSON only."


# Input: ws (Any)
# Output: list[str]
# Processing: One line per main code file, "path: its functions", for the AI to point arrows at real code.
# Changed by: Claude Code
# Date: 2026-11-27
def code_index(ws: Any) -> list[str]:
    from backend.whiteboard.refactor import symbols

    rows = []
    for block in sorted(ws.board.blocks.values(), key=lambda b: b.path or ""):
        if block.kind != "file" or not block.path or not codegen.language_of(block.path) or TEST_PATH.search(block.path):
            continue
        text = read_text(ws.root, block.path) or ""
        names = [s.qualname for s in symbols(text, block.path) if s.kind != "class"]
        rows.append(f"{block.path}: {', '.join(names[:20]) or '(no functions)'}{' …' if len(names) > 20 else ''}")
    return rows[:MAX_INDEX_FILES]


# Input: ws (Any), lock (Any), provider (str | None), model (str | None)
# Output: dict[str, Any]
# Processing: Make the architecture arrows specific: for each arrow between services, databases and outside systems, the AI names the files and functions where it happens and what each does; /arrow detail checks every file and function before it is kept.
# Changed by: Claude Code
# Date: 2026-11-27
def detail_arrows(ws: Any, *, lock: Any, provider: str | None, model: str | None) -> dict[str, Any]:
    blocks = ws.board.blocks
    code_kinds = ("file", "folder", "function", "class", "step")
    arrows = [a for a in ws.board.arrows.values() if a.type != "import" and a.source in blocks and a.target in blocks
              and blocks[a.source].kind not in code_kinds and blocks[a.target].kind not in code_kinds]
    if not arrows:
        return {"arrows": 0, "detailed": 0}
    listing = "\n".join(f'{a.id}: "{blocks[a.source].name}" -> "{blocks[a.target].name}"'
                         f'{" (" + str(a.style.get("label")) + ")" if a.style.get("label") else ""}' for a in arrows)
    prompt = (f"The diagram of {ws.root.name} has these arrows (id: from -> to (label)):\n{listing}\n\n"
              f"The project's code files and their functions:\n" + "\n".join(code_index(ws)) + "\n\n"
              "For each arrow, say where in the code it really happens: 1 to 3 steps in order, each a file from the "
              "list, the function there that does it (from that file's list; empty if the work is not in a function), "
              "and what it does in under 12 plain words (\"checks the password\", \"saves the new user\"). Be "
              "specific to this code, not generic. If no listed code does it, give no steps.\n"
              'Reply with exactly: {"arrows": [{"id": "...", "steps": [{"file": "...", "function": "...", "does": "..."}]}]}')
    name, chosen = provider_and_model(provider, model)
    reply, usage = llm_agent.complete(name, chosen, ARROW_SYSTEM, prompt, max_tokens=4000)
    start, end = reply.find("{"), reply.rfind("}")
    found = (json.loads(reply[start:end + 1]) if 0 <= start < end else {}).get("arrows") or []
    known = {a.id: a for a in arrows}
    detailed, failed = 0, []
    for item in found if isinstance(found, list) else []:
        arrow = known.get(str((item or {}).get("id")))
        steps = (item or {}).get("steps") or []
        if arrow is None or not steps:
            continue
        good = [s for s in steps if isinstance(s, dict) and read_text(ws.root, str(s.get("file") or "").strip("/")) is not None]
        with lock:
            result = ws.execute("arrow.detail", {"source": arrow.source, "target": arrow.target, "type": arrow.type,
                                                 "steps": good}, actor=BOARD_AI)
        if result["ok"] and good:
            detailed += 1
        elif not result["ok"]:
            failed.append({"arrow": arrow.id, "error": (result.get("error") or {}).get("message")})
    return {"arrows": len(arrows), "detailed": detailed, "failed": failed[:10], "usage": usage}


# Input: ws (Any), lock (Any)
# Output: list[str]
# Processing: Before a rebuild draws again, remove the architecture boxes the whiteboard AI drew last time (not ones a person drew or pinned), so the new drawing replaces the old one instead of piling on top.
# Changed by: Claude Code
# Date: 2026-11-27
def clear_old_drawing(ws: Any, *, lock: Any) -> list[str]:
    from backend.whiteboard.model import pinned

    removed = []
    with lock:
        old = [b.id for b in ws.board.blocks.values()
               if b.meta.get("sketch") and b.meta.get("by") == BOARD_AI and not b.parent and not pinned(b)]
        for block_id in old:
            if block_id in ws.board.blocks and ws.execute("block.delete", {"block": block_id}, actor=BOARD_AI, confirm=True)["ok"]:
                removed.append(block_id)
    return removed


DOC_NAMES = ("README", "ARCHITECTURE", "DESIGN", "OVERVIEW")
MAX_DOC = 4000
MAX_DOCS = 10_000


# Input: root (Path)
# Output: str
# Processing: The project's README and architecture docs (top level and docs/), trimmed for the prompt; "(none)" when there are none.
# Changed by: Claude Code
# Date: 2026-11-25
def project_docs(root: Path) -> str:
    found: list[Path] = []
    for folder in (root, root / "docs", root / "doc"):
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            stem = path.stem.upper()
            if path.is_file() and path.suffix.lower() in (".md", ".markdown", ".rst", ".txt") and (
                    any(stem.startswith(n) for n in DOC_NAMES) or (folder != root and len(found) < 6)):
                found.append(path)
    parts, total = [], 0
    for path in found:
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        chunk = f"--- {path.relative_to(root).as_posix()} ---\n{text[:MAX_DOC]}"
        if total + len(chunk) > MAX_DOCS:
            break
        parts.append(chunk)
        total += len(chunk)
    return "\n\n".join(parts) or "(none)"


# Input: ws (Workspace), lock (threading.RLock | None), provider (str | None), model (str | None), on_step (Callable | None), organise (bool)
# Output: dict[str, Any]
# Processing: Build the board: import the project from the code, then (in its turn in the whiteboard AI's line) draw its main parts in one call and let the whiteboard AI check and finish it (skipped, with a note, when no AI key is set). When the project's own model is running or asked for, it draws and the checking step is skipped, so nothing goes to an outside AI.
# Changed by: Claude Code
# Date: 2026-11-27
def build(ws: Any, *, lock: Any = None, provider: str | None = None, model: str | None = None,
          on_step: Callable[[dict[str, Any]], None] | None = None, organise: bool = True) -> dict[str, Any]:
    lock = lock or threading.RLock()
    with lock:
        ensure_board_ai(ws)
        imported = ws.execute("project.import", {}, actor=BOARD_AI)
    if not imported["ok"]:
        return {"status": "error", "import": imported, "organise": None}
    out: dict[str, Any] = {"status": "done", "import": imported["data"]["result"], "organise": None}
    if not organise:
        return out
    # The project's own model, when it is running (or asked for), draws; nothing then goes to an outside AI.
    own = llm_agent.canonical(provider) == llm_agent.OWN if provider else llm_agent.own_status()["running"]
    if own:
        provider = llm_agent.OWN
    name, _ = provider_and_model(provider, model)
    if not llm_agent.api_key(name):
        out["note"] = (f"organising skipped: no API key for {name}; run "
                       f"'plovane connect {'claude' if name == 'anthropic' else name}'")
        return out
    from backend.whiteboard.tasks import TaskBoard

    # Shown on the temporary display; past builds supply the time estimate.
    display = TaskBoard(ws.root)
    task = display.start("Building the whiteboard", by=BOARD_AI, kind="board-build", message="queued")
    try:
        # The build takes its turn like any other whiteboard AI job; its own check runs inside that turn.
        with queue_for(ws.root).turn(BOARD_AI, on_wait=lambda ahead: display.update(task["id"], by=BOARD_AI, waiting=True,
                                                                                    message=waiting_text(ahead))):
            display.update(task["id"], by=BOARD_AI, message="drawing the architecture", waiting=False)
            return build_steps(ws, out, task["id"], display, lock=lock, provider=provider, model=model, on_step=on_step)
    except Busy as exc:
        display.finish(task["id"], by=BOARD_AI, failed=True, message=str(exc))
        raise llm_agent.AgentError(str(exc)) from exc
    except Exception as exc:
        display.finish(task["id"], by=BOARD_AI, failed=True, message=f"stopped: {exc}")
        raise


# Input: ws (Any), out (dict[str, Any]), task_id (str), display (Any), lock (Any), provider (str | None), model (str | None), on_step (Callable | None)
# Output: dict[str, Any]
# Processing: Draw the architecture, let the loop check it (not for the project's own model, which only draws), take its "About:" line as the project's one-line description (unless a person or agent wrote one), and report each stage on the temporary display.
# Changed by: Claude Code
# Date: 2026-11-27
def build_steps(ws: Any, out: dict[str, Any], task_id: str, display: Any, *, lock: Any, provider: str | None,
                model: str | None, on_step: Callable[[dict[str, Any]], None] | None) -> dict[str, Any]:
    task = {"id": task_id}
    out["replaced"] = len(clear_old_drawing(ws, lock=lock))
    try:
        out["draw"] = draw(ws, lock=lock, provider=provider, model=model)
    except llm_agent.AgentError as exc:  # the loop below can still draw
        out["draw"] = {"error": str(exc)}
    if provider and llm_agent.canonical(provider) == llm_agent.OWN:
        # Your own model only draws (it was not trained to run the checking loop), so the build ends here.
        out["note"] = out["draw"].get("error") if "error" in out["draw"] else None
        out["checked"] = "no: drawn by your own model; the checking step is off so nothing goes to an outside AI"
        with lock:
            out["functions_split"] = split_functions(ws, lock=lock)
        display.finish(task["id"], by=BOARD_AI, failed=bool(out["note"]), message=out["note"] or "drawn by your model")
        if not out["note"]:
            out.pop("note")
        return out
    display.update(task["id"], by=BOARD_AI, progress=0.5, message="checking the drawing")
    try:
        out["organise"] = ask(ws, ORGANISE.replace("{docs}", project_docs(ws.root)), requester=BOARD_AI, lock=lock,
                              provider=provider, model=model, on_step=on_step, max_steps=MAX_BUILD_STEPS)
    except llm_agent.AgentError as exc:  # the import still stands; say why organising did not happen
        out["note"] = f"organising failed: {exc}"
    summary = str((out.get("organise") or {}).get("summary") or "")
    about = re.search(r"^\W*About:\s*(.+)$", summary, re.M | re.I)
    if about and ws.board.view.get("about_by") in (None, "parser"):
        # The AI's own one line on what the project is beats the line guessed from the README.
        from backend.whiteboard.ops.readable import plain_markdown

        with lock:
            ws.execute("project.describe", {"text": plain_markdown(about.group(1))[:200]}, actor=BOARD_AI)
    display.update(task["id"], by=BOARD_AI, progress=0.6, message="breaking the code into parts")
    try:
        out["parts"] = outline_files(ws, lock=lock, provider=provider, model=model, progress=lambda n, total: display.update(
            task["id"], by=BOARD_AI, progress=0.6 + 0.3 * n / max(total, 1), message=f"breaking the code into parts ({n}/{total} files)"))
    except llm_agent.AgentError as exc:
        out["parts"] = {"error": str(exc)}
    out["functions_split"] = split_functions(ws, lock=lock)
    display.update(task["id"], by=BOARD_AI, progress=0.92, message="pointing the arrows at the code")
    try:
        out["arrow_details"] = detail_arrows(ws, lock=lock, provider=provider, model=model)
    except (llm_agent.AgentError, ValueError) as exc:
        out["arrow_details"] = {"error": str(exc)[:300]}
    display.finish(task["id"], by=BOARD_AI, failed="note" in out, message=out.get("note"))
    return out


OVERLAY_TASK = """New kinds of information appeared in the project:
{kinds}
Overlays on the board now: {overlays}

Decide whether the person needs a new overlay to see this. If a premade overlay already shows it,
switch that on for the person (/overlay on <id> --person) when it is off. Otherwise fill in a
template (/overlay from), or write your own with /overlay rule. If nothing needs to change, reply
"No change needed." Use at most 4 commands."""


# Input: ws (Workspace)
# Output: set[str]
# Processing: Which kinds of signal the project has right now (keys of SIGNALS), so the watcher can spot new ones.
# Changed by: Claude Code
# Date: 2026-11-25
def signal_kinds(ws: Any) -> set[str]:
    from backend.whiteboard.ops import live
    from backend.whiteboard.overlay_rules import saved

    state = live.snapshot(ws)
    api = (state.get("api") or {}).values()
    kinds = set()
    if any(entry.get("count") for entry in api):
        kinds.add("api_traffic")
    if any(entry.get("fails") or entry.get("ok") is False for entry in api):
        kinds.add("api_failures")
    if state.get("security"):
        kinds.add("security_events")
    if saved(ws, "log_errors.json").get("files"):
        kinds.add("log_errors")
    if saved(ws, "trace.json").get("files"):
        kinds.add("trace")
    if any(b.kind == "external" for b in ws.board.blocks.values()):
        kinds.add("outside_apis")
    return kinds


# Input: root (Path)
# Output: dict[str, tuple[int, int]]
# Processing: Every source file in the project with its modification time and size (generated build output left out).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def source_stamps(root: Path) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in code_dirs(folder, dirs, root) if not d.startswith(".")]
        for name in files:
            full = Path(folder) / name
            rel = full.relative_to(root).as_posix()
            if not codegen.language_of(rel):
                continue
            try:
                stat = full.stat()
            except OSError:
                continue
            out[rel] = (stat.st_mtime_ns, stat.st_size)
    return out


# Input: root (Path), rel (str)
# Output: str | None
# Processing: A source file's text for diffs, or None when it is gone or too big.
# Changed by: Claude Code
# Date: 2026-11-25
def read_text(root: Path, rel: str) -> str | None:
    try:
        path = root / rel
        return path.read_text(encoding="utf-8", errors="replace") if path.stat().st_size <= MAX_TEXT else None
    except OSError:
        return None


class ProjectWatcher:
    """Notices files changed outside the whiteboard and brings the board up to date from the code."""

    # Input: ws (Workspace), lock (threading.RLock), publish (Callable | None), quiet (float)
    # Output: None
    # Processing: Take a first picture of the project's source files and listen for the board's own file writes.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def __init__(self, ws: Any, lock: Any, *, publish: Callable[[dict[str, Any]], None] | None = None,
                 quiet: float = QUIET_SECONDS) -> None:
        self.ws, self.lock, self.quiet = ws, lock, quiet
        self.publish = publish or (lambda _event: None)
        self.stamps = source_stamps(ws.root)
        self.texts = {rel: read_text(ws.root, rel) for rel in self.stamps}
        self.pending: set[str] = set()
        self.last_change = 0.0
        self.own: dict[str, tuple[int, int] | None] = {}
        self.kinds = signal_kinds(ws)
        self.stopped = threading.Event()
        ws.listeners.append(self.on_event)

    # Input: event (dict[str, Any])
    # Output: None
    # Processing: Remember files a whiteboard operation just wrote, so the watcher does not treat them as outside edits.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def on_event(self, event: dict[str, Any]) -> None:
        if event.get("kind") != "change":
            return
        for rel in (event.get("changes") or {}).get("files") or []:
            self.own[rel] = self.stamp(rel)

    # Input: rel (str)
    # Output: tuple[int, int] | None
    # Processing: One file's modification time and size, or None when it is gone.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def stamp(self, rel: str) -> tuple[int, int] | None:
        try:
            stat = (self.ws.root / rel).stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size)

    # Input: rel (str), now_stamp (tuple | None)
    # Output: bool
    # Processing: Whether a file's current state is one the whiteboard wrote itself; forgets the note once matched.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def is_own(self, rel: str, now_stamp: tuple[int, int] | None) -> bool:
        if rel in self.own and self.own[rel] == now_stamp:
            self.own.pop(rel)
            return True
        return False

    # Input: now (float | None)
    # Output: dict[str, Any] | None
    # Processing: Look for changed source files (update the board once edits are quiet) and new kinds of signal (ask the whiteboard AI about overlays); return what happened.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def poll(self, now: float | None = None) -> dict[str, Any] | None:
        now = time.monotonic() if now is None else now
        current = source_stamps(self.ws.root)
        changed = {rel for rel in set(current) | set(self.stamps) if current.get(rel) != self.stamps.get(rel)}
        for rel in changed:
            if self.is_own(rel, current.get(rel)):
                self.texts[rel] = read_text(self.ws.root, rel)
            else:
                self.pending.add(rel)
                self.last_change = now
        self.stamps = current
        out: dict[str, Any] | None = None
        if self.pending and now - self.last_change >= self.quiet:
            paths, self.pending = sorted(self.pending), set()
            out = self.update(paths)
        kinds = signal_kinds(self.ws)
        fresh, self.kinds = sorted(kinds - self.kinds), kinds
        if fresh:
            out = {**(out or {}), "overlays": self.consider(fresh)}
        return out

    # Input: fresh (list[str])
    # Output: dict[str, Any]
    # Processing: Ask the whiteboard AI whether new kinds of signal need an overlay to be visible; it adds one or does nothing.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def consider(self, fresh: list[str]) -> dict[str, Any]:
        self.publish({"kind": "agent", "actor": BOARD_AI, "type": "signals", "new": fresh})
        name, _ = provider_and_model()
        if not llm_agent.api_key(name):
            return {"new": fresh, "note": f"overlay check skipped: no API key for {name}"}
        from backend.whiteboard.overlays import active

        on = set(active(self.ws.board, USER))
        overlays = ", ".join(f"{oid} ({spec.get('label', oid)}, {'on' if oid in on else 'off'})"
                             for oid, spec in self.ws.board.overlays.items() if spec.get("source") != "group")
        message = OVERLAY_TASK.format(kinds="\n".join(f"- {SIGNALS[k]}" for k in fresh), overlays=overlays)
        try:
            result = ask(self.ws, message, requester=WATCHER, lock=self.lock, max_steps=MAX_OVERLAY_STEPS,
                         label="Whiteboard AI: checking new kinds of information",
                         on_step=lambda e: self.publish({"kind": "agent", "actor": BOARD_AI, "requester": WATCHER, **e}))
        except llm_agent.AgentError as exc:
            return {"new": fresh, "note": f"overlay check failed: {exc}"}
        return {"new": fresh, **result}

    # Input: paths (list[str])
    # Output: dict[str, Any]
    # Processing: Refresh the board from the code for these files (no AI) and report what changed, with a short diff.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def update(self, paths: list[str]) -> dict[str, Any]:
        root = self.ws.root
        added = [p for p in paths if self.texts.get(p) is None and (root / p).is_file()]
        deleted = [p for p in paths if not (root / p).is_file()]
        edited = [p for p in paths if p not in added and p not in deleted]
        diff = self.diff(paths)
        with self.lock:
            ensure_board_ai(self.ws)
            reply = self.ws.execute("project.refresh", {"paths": paths}, actor=BOARD_AI)
        for rel in paths:
            self.texts[rel] = read_text(root, rel)
        changes = (reply.get("data") or {}).get("changes") or {}
        structural = bool(added or deleted) or any(
            (changes.get(key) or {}).get("added") or (changes.get(key) or {}).get("removed")
            for key in ("blocks", "arrows", "endpoints"))
        self.publish({"kind": "agent", "actor": BOARD_AI, "type": "watch", "files": paths, "ok": reply["ok"]})
        return {"added": added, "edited": edited, "deleted": deleted, "structural": structural,
                "diff": diff, "refresh": reply}

    # Input: paths (list[str])
    # Output: str
    # Processing: A short unified diff of the changed files against what the watcher last saw, capped for the prompt.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def diff(self, paths: list[str]) -> str:
        parts: list[str] = []
        for rel in paths:
            old = (self.texts.get(rel) or "").splitlines()
            new = (read_text(self.ws.root, rel) or "").splitlines()
            parts.extend(difflib.unified_diff(old, new, f"a/{rel}", f"b/{rel}", n=1, lineterm=""))
        text = "\n".join(parts)
        return text if len(text) <= DIFF_LIMIT else text[:DIFF_LIMIT] + "\n... (diff cut short)"

    # Input: interval (float)
    # Output: threading.Thread
    # Processing: Poll in the background until stopped; a failed update is reported live and watching goes on.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def start(self, interval: float = WATCH_SECONDS) -> threading.Thread:
        # Input: none
        # Output: None
        # Processing: The polling loop.
        # Changed by: Claude Code
        # Date: 2026-11-25
        def loop() -> None:
            while not self.stopped.wait(interval):
                try:
                    self.poll()
                except Exception as exc:  # noqa: BLE001  (keep watching; tell the person)
                    self.publish({"kind": "agent", "actor": BOARD_AI, "type": "watch_error", "error": str(exc)})

        thread = threading.Thread(target=loop, name="plovane-project-watcher", daemon=True)
        thread.start()
        return thread


# Input: ws (Workspace), lock (threading.RLock), publish (Callable | None)
# Output: ProjectWatcher | None
# Processing: Start watching the project for outside edits when PLOVANE_BOARD_AI_WATCH is 1; off by default, since the File explorer watcher redraws the main board.
# Changed by: Claude Code
# Date: 2026-12-12
def start_project_watcher(ws: Any, lock: Any, publish: Callable[[dict[str, Any]], None] | None = None) -> ProjectWatcher | None:
    if os.environ.get("PLOVANE_BOARD_AI_WATCH", "0").strip().lower() not in ("1", "on", "true", "yes"):
        return None
    watcher = ProjectWatcher(ws, lock, publish=publish)
    watcher.start()
    return watcher
