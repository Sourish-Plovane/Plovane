"""The whiteboard's local HTTP API, for the desktop app and the CLI.

    python -m backend.whiteboard.server --project /path/to/project     # 127.0.0.1:8700

Handbook §4.1: HTTP on 127.0.0.1, JSON, prefix ``/api/v1/``, and every
response is the ``{"ok", "data", "error"}`` envelope.

    GET  /api/v1/whiteboard/board       the board to draw, with resolved styles
    GET  /api/v1/whiteboard/commands    every slash command, for autocomplete and help
    POST /api/v1/whiteboard/command     {"command": "/block add service auth", "confirm"?, "dry_run"?}
    POST /api/v1/whiteboard/op          {"op": "block.add", "args": {...}, "confirm"?, "dry_run"?}
    POST /api/v1/whiteboard/undo        undo the last change
    POST /api/v1/whiteboard/redo        redo it
    POST /api/v1/whiteboard/traffic     requests the app handled ({"method","path","status",...} or
                                        {"requests": [...]}): arrows go green/red, attacks are flagged
    GET  /api/v1/whiteboard/log         ?actor=NAME&last=N
    GET  /api/v1/whiteboard/diagram/nested             the nested diagram's top level (see ops/nested_draw.py)
    GET  /api/v1/whiteboard/diagram/nested/zoom        ?where=api/routes, one group opened (drawn once, cached)
    POST /api/v1/whiteboard/diagram/nested/apply       {"where": ""}: draw that level as blocks and arrows

board, board/file, command, op, undo, redo and prompt/* act on one whiteboard: the
.plo file named by an X-Plovane-Board header or ?board= (default whiteboard.plo).

    GET  /api/v1/whiteboard/board/file   person only: the board as a .plo file of commands (#72)
    GET  /api/v1/whiteboard/boards       every whiteboard (.plo file) in the project, for the tabs
    GET  /api/v1/whiteboard/events      live changes as Server-Sent Events (httpOnly events cookie set with the
                                        page; ?token= still works for pages on another origin, and is never logged)
    GET  /api/v1/whiteboard/events/recent  ?after=SEQ, the same events as JSON
    GET  /api/v1/whiteboard/agents/presence       which outside agents are online right now
    POST /api/v1/whiteboard/agents/<name>/token   person only: make an agent and its API token
    DELETE /api/v1/whiteboard/agents/<name>/token person only: revoke it
    GET  /api/v1/whiteboard/providers   Claude / DeepSeek / OpenAI: configured or not
    POST /api/v1/whiteboard/explorer    person only: open the File explorer whiteboard and keep it in step with disk
    POST /api/v1/whiteboard/providers/<name>/key  person only: save an API key
    GET  /api/v1/whiteboard/secrets     every provider's key state, masked (…last 4); see secret_store.py
    PUT  /api/v1/whiteboard/secrets/<provider>    person only: {"key"} from the secure key box; DELETE removes it
    POST /api/v1/whiteboard/secrets/<provider>/test  person only: {"confirm": true}, one real request to the provider
    POST /api/v1/whiteboard/atlas/setup  person only: {"message"} or {"provider"}; Atlas's setup answer and card
    POST /api/v1/whiteboard/agent/run   person only: let Claude or DeepSeek work on the board
    GET  /api/v1/whiteboard/agent/runs[/<id>]     run status;  POST .../<id>/stop stops one
    GET  /api/v1/whiteboard/agents/<name>/chat     ?since=N, the chat with one agent
    POST /api/v1/whiteboard/agents/<name>/chat     {"message": "..."}, see agent_chat.py
    DELETE /api/v1/whiteboard/agents/<name>/chat   forget that chat
    POST /api/v1/whiteboard/autopilot   person only: {"task": "..."}; Atlas plans, splits and coordinates agents
    GET  /api/v1/whiteboard/autopilot[/<id>]       the latest job, or one job: plan, workers, Atlas's messages
    POST /api/v1/whiteboard/autopilot/<id>/answer  person only: {"text": "..."}, answer Atlas's question
    POST /api/v1/whiteboard/autopilot/<id>/stop    person only: stop the job

Every /api/v1/ request carries ``Authorization: Bearer <token>`` (see
auth.py): the person's token from .plovane/server.json or the served page,
or an agent's token, which holds it to that agent's grants. Without one the
server answers 401. The server binds to 127.0.0.1 only: it can change files
on this machine.
"""

from __future__ import annotations

import argparse
import atexit
import hashlib
import hmac
import json
import logging
import re
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from flask import Flask, Response, g, jsonify, request, send_from_directory, stream_with_context

from backend.whiteboard import board_ai, llm_agent, secret_store
from backend.whiteboard.ops import legibility
from backend.whiteboard.ops.agents import instructions_for
from backend.whiteboard.agent_chat import AgentChat
from backend.whiteboard.auth import Auth, new_token, remove_server_file, write_server_file
from backend.whiteboard.auth_bridge import EVENTS_COOKIE, EVENTS_PATH
from backend.whiteboard import explorer
from backend.whiteboard.engine import BOARD_AI, USER, Workspace, board_name
from backend.whiteboard.registry import OpError
from backend.whiteboard.store import MAIN_BOARD
from backend.whiteboard.events import EventBus
from backend.whiteboard.store import now

STATUS = {"INVALID_ARGS": 400, "INVALID_COMMAND": 400, "UNKNOWN_COMMAND": 400, "UNKNOWN_OPERATION": 400,
          "INVALID_STYLE": 400, "INVALID_PATH": 400, "FORBIDDEN": 403, "NOT_FOUND": 404, "CONFLICT": 409,
          "AMBIGUOUS": 409, "TESTS_FAILED": 409, "INTERNAL": 500,
          "UNAUTHENTICATED": 401, "INVALID_PLAN": 422, "LLM_UNAVAILABLE": 503, "MODEL_UNAVAILABLE": 503}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
"""Host headers the API answers to; anything else is a DNS-rebinding attempt from a web page."""
SECRET_IN_URL = re.compile(r"([?&](?:token|access_token|refresh_token|key)=)[^&\s\"#]*|(/reset-password/)[^\s?\"#]+",
                           re.IGNORECASE)
"""A token in a query string (?token=, &access_token=...) or a reset link's path: what the request log must not show."""


# Input: text (str)
# Output: str
# Processing: The text with every query token and reset-link token replaced by [redacted].
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def redact_url_secrets(text: str) -> str:
    return SECRET_IN_URL.sub(lambda m: (m.group(1) or m.group(2)) + "[redacted]", text)


class RedactTokens(logging.Filter):
    """Removes tokens from the werkzeug request log ("GET /events?token=... HTTP/1.1" 200)."""

    # Input: record (logging.LogRecord)
    # Output: bool
    # Processing: Format the record once, redact URL tokens in it and keep it (always True).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a malformed record is left to logging's own error path
            return True
        clean = redact_url_secrets(message)
        if clean != message:
            record.msg, record.args = clean, ()
        return True


# Input: none
# Output: None
# Processing: Put one RedactTokens filter on the werkzeug logger (the dev server's access log); calling again adds none.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def install_log_redaction() -> None:
    logger = logging.getLogger("werkzeug")
    if not any(isinstance(f, RedactTokens) for f in logger.filters):
        logger.addFilter(RedactTokens())


# Input: person_token (str)
# Output: str
# Processing: The events cookie's value: an HMAC of the person token, so the cookie only opens the event stream and is never a bearer token.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def events_key(person_token: str) -> str:
    return hmac.new(person_token.encode(), b"plovane-events-cookie", hashlib.sha256).hexdigest()


# Input: text (str)
# Output: Any
# Processing: Parse a model's JSON reply, tolerating a ```json fence around it.
# Changed by: Claude Code
# Date: 2026-11-09
def parse_model_json(text: str) -> Any:
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    return json.loads(fenced.group(1) if fenced else text)


# Input: text (str)
# Output: str
# Processing: Drop a ```json ... ``` fence some models put around a JSON-only reply.
# Changed by: Claude
# Date: 2026-11-10
def strip_fence(text: str) -> str:
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
        body = body.rsplit("```", 1)[0]
    return body.strip()


# Input: none
# Output: list[dict[str, str]]
# Processing: Every slash command with one example, for the planner's prompt.
# Changed by: Claude
# Date: 2026-11-10
def command_reference() -> list[dict[str, str]]:
    from backend.whiteboard.commands import COMMANDS
    from backend.whiteboard.registry import OPERATIONS

    return [{"command": "/" + c.phrase, "example": c.example, "does": OPERATIONS[c.op].summary}
            for c in COMMANDS]


PROJECT_WRITES = ("files", "folders_created", "folders_removed")
"""Change-report keys that mean a plan would touch the project's files, which the whiteboard AI may not do."""


# Input: text (str)
# Output: tuple[str, list[str], str]
# Processing: Parse a planner reply into (summary, commands, problem); problem is "" when valid, and no commands is a valid answer.
# Changed by: Claude Code
# Date: 2026-12-12
def check_plan(text: str) -> tuple[str, list[str], str]:
    from backend.whiteboard.commands import parse
    from backend.whiteboard.registry import OPERATIONS, OpError

    try:
        plan = parse_model_json(text)
    except json.JSONDecodeError:
        return "", [], "the reply was not JSON"
    if not isinstance(plan, dict):
        return "", [], "the reply was not a JSON object"
    commands = plan.get("commands")
    summary = str(plan.get("summary", ""))
    if not isinstance(commands, list) or any(not isinstance(c, str) for c in commands):
        return summary, [], "commands must be an array of strings (empty when nothing on the board should change)"
    if len(commands) > 40:
        return summary, [], "the plan has more than 40 commands"
    bad = []
    for command in commands:
        try:
            op, args = parse(command)
        except OpError as exc:
            bad.append(f"{command!r}: {exc.message}")
            continue
        if op not in OPERATIONS:
            bad.append(f"{command!r}: unknown operation")
    if bad:
        return summary, [], "invalid commands: " + "; ".join(bad[:8])
    return summary, commands, ""


# Input: workspace (Workspace), chat (AgentChat | None), person_token (str | None), lock (threading.RLock | None), autopilot (Autopilot | None)
# Output: Flask
# Processing: Build the Flask app over one project's workspace; with a person token every API call needs a token; accounts mode adds a sign-in page; tests inject chat and autopilot.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def create_app(workspace: Workspace, chat: AgentChat | None = None, *, person_token: str | None = None,
               lock: threading.RLock | None = None, autopilot: Any = None) -> Flask:
    app = Flask("plovane-whiteboard")
    install_log_redaction()  # the access log never shows ?token= (EventSource from another origin still sends it)
    lock = lock or threading.RLock()  # one operation at a time: the board is shared state
    frontend = Path(__file__).resolve().parents[2] / "frontend" / "whiteboard"
    cli_frontend = frontend.parent / "cli"
    auth_frontend = frontend.parent / "landing-film"
    pending_runs: dict[str, dict[str, Any]] = {}
    """Prompts whose commands stopped to ask for confirmation, by run id."""
    chat = chat or AgentChat(workspace, lock)
    chat.lock = lock  # agent turns and HTTP requests must take the same board lock
    from backend.whiteboard.autopilot import Autopilot

    pilot = autopilot or Autopilot(workspace, lock, chat)
    auth = Auth(workspace.store.dir, person_token) if person_token else None
    from backend.whiteboard import auth_bridge

    auth_bridge.install(app, frontend, workspace.store.dir)  # sign-in page, /auth routes, /me (accounts mode only)
    bus = EventBus()
    workspace.listeners.append(bus.publish)
    from backend.whiteboard import tasks as task_display

    # Task events reach browsers only for this project (several apps may run in one test process).
    task_file = workspace.root / ".plovane" / task_display.FILE
    task_display.LISTENERS.append(lambda event, path: bus.publish(event) if path == task_file else None)
    from backend.whiteboard import widgets as widget_display

    widget_file = workspace.root.resolve() / ".plovane" / widget_display.FILE  # live widget values and agent lights
    widget_display.LISTENERS.append(lambda event, path: bus.publish(event) if path == widget_file else None)
    from backend.whiteboard.presence import ACTIVE_SECONDS, Presence, describe

    presence = Presence()
    app.config["plovane_presence"] = presence

    # Input: name (str), doing (str), came (bool)
    # Output: None
    # Processing: Tell the pages an agent has just come online, so its bubble stops saying "Not connected".
    # Changed by: Claude Code
    # Date: 2026-11-27
    def announce_online(name: str, doing: str, came: bool) -> None:
        if came:
            bus.publish({"at": now(), "kind": "agent", "type": "online", "actor": name, "agent": name, "doing": doing})

    # Input: event (dict[str, Any])
    # Output: None
    # Processing: Any event an agent causes (an ask it made, a run's steps) counts as it being there.
    # Changed by: Claude Code
    # Date: 2026-11-27
    def note_event(event: dict[str, Any]) -> None:
        name = event.get("actor")
        if name and name != USER and event.get("type") != "online":
            announce_online(name, "", presence.seen(name))

    bus.listeners.append(note_event)

    board_versions: dict[str | None, int] = {}
    last_boards: dict[tuple[str, str], tuple[tuple[int, int, int], dict[str, Any]]] = {}

    # Input: event (dict[str, Any])
    # Output: None
    # Processing: Count each whiteboard's change events (None: events of no whiteboard that a board reply shows, such as tasks and widgets), so /board knows when the answer it last sent is still current; agents' chatter counts for none.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def note_board_change(event: dict[str, Any]) -> None:
        if event.get("board"):
            board_versions[event["board"]] = board_versions.get(event["board"], 0) + 1
        elif event.get("kind") != "agent":
            board_versions[None] = board_versions.get(None, 0) + 1

    bus.listeners.append(note_board_change)

    # Input: name (str)
    # Output: tuple[int, int, int]
    # Processing: What a board reply for this whiteboard depends on, as change counts: the whiteboard, the main one (agents and the project's about line are shared) and the events of no whiteboard.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def board_version(name: str) -> tuple[int, int, int]:
        return board_versions.get(name, 0), board_versions.get(MAIN_BOARD, 0), board_versions.get(None, 0)

    # Input: none
    # Output: dict[str, dict[str, Any]]
    # Processing: Presence of outside agents, plus the whiteboard AI itself while jobs are in its line.
    # Changed by: Claude Code
    # Date: 2026-11-27
    def presence_now() -> dict[str, dict[str, Any]]:
        from backend.whiteboard.ai_queue import queue_for

        seen = presence.snapshot()
        line = queue_for(workspace.root).waiting()
        if line:
            more = f", {len(line) - 1} waiting" if len(line) > 1 else ""
            seen[BOARD_AI] = {"online": True, "busy": True, "ago": 0.0, "doing": f"working for {line[0]}{more}"}
        return seen
    boards: dict[str, Workspace] = {MAIN_BOARD: workspace}
    """Every open whiteboard (.plo file), by name; each tab in the page shows one."""
    app.config["plovane_boards"] = boards
    runs: dict[str, dict[str, Any]] = {}
    app.config["plovane_bus"] = bus
    app.config["plovane_lock"] = lock

    # Input: page (Path)
    # Output: Response
    # Processing: An HTML page with the person token in a meta tag, plus the httpOnly events cookie so EventSource needs no ?token=.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def page_with_token(page: Path) -> Response:
        html = page.read_text(encoding="utf-8")
        if auth:
            meta = f'<meta name="plovane-token" content="{auth.person_token}">'
            html = html.replace("<head>", "<head>\n  " + meta, 1)
        response = Response(html, mimetype="text/html")
        response.headers["Cache-Control"] = "no-store"
        if auth:
            response.set_cookie(EVENTS_COOKIE, events_key(auth.person_token), httponly=True, samesite="Strict",
                                path=EVENTS_PATH)
        return response

    # Input: none
    # Output: bool
    # Processing: True for a GET of the event stream carrying this server's events cookie (and, with accounts on, a live sign-in session).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def events_cookie_ok() -> bool:
        if not auth or request.method != "GET" or request.path not in (EVENTS_PATH, EVENTS_PATH + "/recent"):
            return False
        cookie = request.cookies.get(EVENTS_COOKIE) or ""
        if not hmac.compare_digest(cookie, events_key(auth.person_token)):
            return False
        accounts = app.config.get("plovane_accounts")
        if accounts is not None and accounts.enabled:
            return accounts.session(request.cookies.get(auth_bridge.COOKIE)) is not None
        return True

    # Input: none
    # Output: Response | None
    # Processing: Refuse API calls from a non-local Host or without a valid token or events cookie (sign-in routes excepted); record who is calling.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.before_request
    def authenticate():
        g.actor = None
        if not request.path.startswith("/api/"):
            return None
        host = (request.host or "").rsplit(":", 1)[0]
        if host not in LOCAL_HOSTS:
            return send({"ok": False, "data": None, "error": {"code": "FORBIDDEN",
                         "message": f"the whiteboard API only answers on 127.0.0.1, not {host!r}"}})
        if auth is None or auth_bridge.open_path(request.path):
            return None  # the sign-in routes answer before the person has a token
        header = request.headers.get("Authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else request.args.get("token")
        if not token and events_cookie_ok():
            g.actor = USER  # the page's own event stream, by its httpOnly cookie: no token in the URL
            return None
        kind, name = auth.identify(token)
        if kind == "none":
            return send({"ok": False, "data": None, "error": {"code": "UNAUTHENTICATED", "message":
                         "send Authorization: Bearer <token>: the person's token is in .plovane/server.json; "
                         "an agent's comes from 'plovane agent token <name>'"}})
        g.actor = USER if kind == "person" else name
        return None

    # Input: none
    # Output: None
    # Processing: Note an agent's request as presence; a held-open event stream only counts as seen, not busy.
    # Changed by: Claude Code
    # Date: 2026-11-27
    @app.before_request
    def note_agent():
        g.present = None
        if not request.path.startswith("/api/"):
            return None
        name = actor()
        if not name or name == USER:
            return None
        doing = describe(request.method, request.path, request.get_json(silent=True) if request.is_json else None)
        if request.path.endswith("/events"):
            announce_online(name, "watching the board", presence.seen(name, "watching the board"))
            return None
        announce_online(name, doing, presence.begin(name, doing))
        g.present = name
        return None

    # Input: error (BaseException | None)
    # Output: None
    # Processing: The agent's request is over; it stays online a little longer.
    # Changed by: Claude Code
    # Date: 2026-11-27
    @app.teardown_request
    def agent_done(error: BaseException | None = None) -> None:
        name = g.pop("present", None)
        if name:
            presence.end(name)

    # Input: none
    # Output: HTML response
    # Processing: Serve the standalone whiteboard from the existing local API origin.
    # Changed by: Codex
    # Date: 2026-11-07
    @app.get("/whiteboard")
    def whiteboard_page():
        return page_with_token(frontend / "index.html")

    # Input: none
    # Output: HTML response
    # Processing: Serve the projects library page (each person's projects, shared boards and GitHub).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.get("/whiteboard/projects")
    def projects_page():
        return page_with_token(frontend / "projects.html")

    # Input: none
    # Output: HTML response
    # Processing: Serve the prototype click-to-open whiteboard (spaces, overlays, checks) next to the current one.
    # Changed by: Claude Code
    # Date: 2026-11-23
    @app.get("/whiteboard/next")
    def whiteboard_next_page():
        return page_with_token(frontend / "next" / "index.html")

    # Input: none
    # Output: JPEG response
    # Processing: Serve the Plovane logo stored at the frontend root.
    # Changed by: Codex
    # Date: 2026-11-07
    @app.get("/whiteboard/logo.jpeg")
    def whiteboard_logo():
        return send_from_directory(frontend.parent, "1770049027667.jpeg")

    # Input: none
    # Output: SVG response
    # Processing: Serve the transparent Plovane mark for light and dark themes.
    # Changed by: Codex
    # Date: 2026-12-18
    @app.get("/whiteboard/plovane-mark.svg")
    def whiteboard_mark():
        return send_from_directory(frontend.parent, "plovane-mark.svg")

    # Input: none
    # Output: PNG response
    # Processing: Serve the existing transparent Plovane mark for the main whiteboard header.
    # Changed by: Codex
    # Date: 2026-12-18
    @app.get("/whiteboard/brand-mark.png")
    def whiteboard_brand_mark():
        return send_from_directory(frontend.parent / "landing" / "img", "logo.png")

    # Input: none
    # Output: PNG response
    # Processing: Serve the dark-theme Plovane logo (gold mark on a dark tile) used by the whiteboard and the app.
    # Changed by: Claude Code
    # Date: 2026-12-10
    @app.get("/whiteboard/logo.png")
    def whiteboard_logo_dark():
        return send_from_directory(frontend.parent, "logo-dark.png")

    # Input: asset (str)
    # Output: CSS or JavaScript response
    # Processing: Serve only files inside the standalone whiteboard directory.
    # Changed by: Codex
    # Date: 2026-11-07
    @app.get("/whiteboard/<path:asset>")
    def whiteboard_asset(asset: str):
        return send_from_directory(frontend, asset)

    # Input: one public auth-page asset name
    # Output: static email sign-in page asset
    # Processing: Serve only the frontend auth mockup files; no authentication is performed here.
    # Changed by: Codex
    # Date: 2026-12-16
    @app.get("/auth/<path:asset>")
    def auth_page_asset(asset: str):
        allowed_assets = {"login.html", "verify-email.html", "login-code.html", "password-reset.html", "auth.css", "auth.js", "img/logo.png"}
        if asset not in allowed_assets:
            return "Not found", 404
        return send_from_directory(auth_frontend, asset)

    # Input: none
    # Output: HTML response
    # Processing: Serve the embedded command-line frontend from the same local origin.
    # Changed by: Codex
    # Date: 2026-11-09
    @app.get("/cli/")
    def cli_page():
        return page_with_token(cli_frontend / "index.html")

    # Input: asset (str)
    # Output: CSS or JavaScript response
    # Processing: Serve only files inside the CLI frontend directory.
    # Changed by: Codex
    # Date: 2026-11-09
    @app.get("/cli/<path:asset>")
    def cli_asset(asset: str):
        return send_from_directory(cli_frontend, asset)

    # Input: reply (dict[str, Any])
    # Output: tuple
    # Processing: Send an envelope with the HTTP status its error implies.
    # Changed by: Sourish
    # Date: 2026-10-22
    def send(reply: dict[str, Any]):
        if reply["ok"]:
            return jsonify(reply), 200
        return jsonify(reply), STATUS.get(reply["error"]["code"], 400)

    # Input: none
    # Output: dict[str, Any]
    # Processing: The request's JSON body, or an empty dict.
    # Changed by: Sourish
    # Date: 2026-10-22
    def body() -> dict[str, Any]:
        raw = request.get_json(silent=True)
        return raw if isinstance(raw, dict) else {}

    # Input: none
    # Output: str
    # Processing: Who is calling: an agent named in the header, or the person.
    # Changed by: Sourish
    # Date: 2026-10-22
    def actor() -> str:
        if auth is not None:
            return g.actor
        return request.headers.get("X-Plovane-Agent") or USER

    # Input: none
    # Output: tuple | None
    # Processing: A FORBIDDEN reply unless the person is calling.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def person_only():
        if actor() != USER:
            return send({"ok": False, "data": None, "error": {"code": "FORBIDDEN",
                         "message": "only the person can do this, not an agent"}})
        return None

    # Input: code (str), message (str)
    # Output: tuple
    # Processing: An error envelope with its HTTP status.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def fail(code: str, message: str):
        return send({"ok": False, "data": None, "error": {"code": code, "message": message}})

    # Input: exc (OpError)
    # Output: tuple
    # Processing: An operation error raised outside an operation (e.g. an unknown whiteboard) as an envelope.
    # Changed by: Claude Code
    # Date: 2026-11-15
    @app.errorhandler(OpError)
    def op_error(exc: OpError):
        return fail(exc.code, exc.message)

    # Input: none
    # Output: Workspace
    # Processing: The whiteboard this request is for (X-Plovane-Board header or ?board=), opening it on first use.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def current() -> Workspace:
        name = board_name(workspace.root, request.headers.get("X-Plovane-Board") or request.args.get("board")
                          or (body().get("board") if request.is_json else None) or MAIN_BOARD)
        return open_board(name)

    # Input: name (str)
    # Output: Workspace
    # Processing: An open whiteboard by file name, opening it on first use.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def open_board(name: str) -> Workspace:
        opened = boards.get(name)
        if opened is not None:
            return opened  # already open: no need to wait for the board lock (a long import may hold it)
        with lock:
            if name not in boards:
                if not (workspace.root / name).is_file():
                    raise OpError("NOT_FOUND", f"no whiteboard {name}; make one with /board new")
                opened = Workspace(workspace.root, library=workspace._library, llm=workspace._llm, board=name,
                                   main=workspace)
                opened.listeners.append(bus.publish)
                boards[name] = opened
            return boards[name]

    watch: dict[str, explorer.Watcher] = {}

    # Input: none
    # Output: dict[str, Any]
    # Processing: Import new files onto the File explorer whiteboard (and mark deleted ones missing), skipping the import (and its board lock) when neither the files nor that whiteboard changed since the last one; then redraw the main whiteboard from the code if the import ran or a redraw is still owed. The person did not ask for this import, so it is no undo step and leaves redo alone.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def sync_explorer() -> dict[str, Any]:
        target = open_board(explorer.FILE_EXPLORER)
        tree = explorer.tree_fingerprint(workspace.root)  # before the import: a file changed during it counts next time
        saved = explorer.unchanged_since_sync(workspace.store.dir, workspace.root, tree)
        if saved is not None:
            if redraw.get("owed"):
                redraw_from_code()
            return {"ok": True, "error": None, "data": {"result": {
                "files_found": int(saved.get("files_found") or 0), "blocks_added": [], "routes_found": 0,
                "unchanged": True}}}
        with lock:
            reply = target.execute("project.import", {}, actor=USER, record=False)
            if reply["ok"]:
                found = (reply.get("data") or {}).get("result", {}).get("files_found", 0)
                explorer.save_sync(workspace.store.dir, workspace.root, tree, found)
        redraw_from_code()
        return reply

    redraw: dict[str, Any] = {"running": False, "owed": False}

    # Input: none
    # Output: None
    # Processing: Redraw the main whiteboard from the code in the background when the code changed (its fingerprint differs from the drawing's), if it was drawn that way (or holds only agents and the file boxes code writes leave), the last redraw was long enough ago and the person is not part-way through undoing (a redraw would wipe what they can redo); without a working AI, draw the import arrows between the files instead.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def redraw_from_code() -> None:
        drawn = workspace.board.view.get("diagram")
        # File and folder boxes appear when an agent writes code; they are not a drawing the person made.
        empty = all(b.kind in CODE_MIRRORS for b in workspace.board.blocks.values())
        if not drawn and not empty:
            redraw["owed"] = False
            return  # drawn by hand (or by an agent's own sketches): leave it to them
        if redraw["running"] or \
                time.time() - float((drawn or {}).get("at", redraw.get("tried", 0))) < explorer.REDRAW_GAP:
            redraw["owed"] = True  # too soon: the next sync tries again even if no file changed by then
            return
        redraw["owed"] = False
        if workspace.store.load_history()["redo"]:
            return  # the person just undid something: redrawing now would take away their redo
        if drawn:
            # Each redraw is a paid AI call: only when the code is not what the drawing was made from.
            from backend.whiteboard.ops.diagram import code_signature
            now_code = code_signature(workspace.root)
            known = drawn.get("code") or redraw.get("code")
            if known is None:
                redraw["code"] = now_code  # drawn before fingerprints: take the drawing as up to date
                return
            if known == now_code:
                return
            redraw["code"] = now_code
        redraw["tried"] = time.time()
        redraw["running"] = True

        # Input: none
        # Output: None
        # Processing: Draw the main whiteboard from the code under the lock, report real failures, and clear the running flag. The import arrows drawn without an AI are no undo step.
        # Changed by: Claude Code
        # Date: 2026-12-24
        def run() -> None:
            try:
                with lock:
                    reply = workspace.execute("diagram.draw", {}, actor=USER)
                    if not reply["ok"] and reply["error"]["code"] == "LLM_UNAVAILABLE":
                        # No working AI: still show how the files use each other.
                        workspace.execute("project.import", {"arrows": True}, actor=USER, record=False)
                if not reply["ok"] and reply["error"]["code"] not in ("LLM_UNAVAILABLE", "NOT_FOUND"):
                    print(f"plovane: could not redraw from the code: {reply['error']['message']}", file=sys.stderr)
            finally:
                redraw["running"] = False

        threading.Thread(target=run, name="plovane-diagram", daemon=True).start()

    # Input: none
    # Output: None
    # Processing: Start keeping the File explorer in step with the disk (once per server).
    # Changed by: Claude Code
    # Date: 2026-12-10
    def start_watch() -> None:
        if "files" not in watch and app.config.get("plovane_watch", True):
            watch["files"] = explorer.Watcher(workspace.root, sync_explorer)
            watch["files"].start()

    # Input: target (Workspace)
    # Output: dict[str, Any]
    # Processing: One whiteboard's board envelope (with overlays and what each widget shows), after picking up changes other processes made.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def board_reply(target: Workspace) -> dict[str, Any]:
        from backend.whiteboard.ops import live
        from backend.whiteboard.ops.arrows import arrow_record
        from backend.whiteboard.overlays import overlay_state
        from backend.whiteboard.widgets import view as widget_view
        from backend.whiteboard.bases import state as bases_state

        with lock:
            target.sync()
            current = target.board
            data = {
                "project": str(target.root),
                "file": target.board_file,  # which whiteboard (.plo) this is
                "file_error": target.plo_error,
                "board": current.to_dict(),
                "readable": legibility.settings(current, actor()),  # the asker's text targets and theme neutrals
                "block_styles": {b.id: current.resolved_style(b) for b in current.blocks.values()},
                "absolute": {b.id: current.absolute(b) for b in current.blocks.values()},
                "arrows": [arrow_record(a) for a in current.arrows.values()],
                "access": target.access_map(),  # which agents reach each block, for the chips
                "live": live.snapshot(target),  # agents working, API pass/fail, attacks (ops/live.py)
                "about": target.main.board.view.get("about", ""),  # what the whole project is
                "overlays": overlay_state(target, current, actor()),  # overlay definitions, view and results
                "widgets": widget_view(target, current),  # what each widget shows now, and agents' lights
                "bases": bases_state(target, current, actor()),  # the bases, setups and links, and which ones this person uses
                "presence": presence_now(),  # agents online now (presence.py) and the whiteboard AI's line
                "seq": bus.seq,
            }
        from backend.whiteboard.explorer import hidden_build_output

        data["hidden_build"] = hidden_build_output(target.root)  # dist/ and build/ folders left out, for a note on the board
        return {"ok": True, "data": data, "error": None}

    # Input: none
    # Output: dict[str, Any]
    # Processing: Every slash command as an envelope.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def commands_reply() -> dict[str, Any]:
        from backend.whiteboard.commands import COMMANDS
        from backend.whiteboard.registry import OPERATIONS

        listing = [{"command": "/" + c.phrase, "op": c.op, "example": c.example,
                    "summary": OPERATIONS[c.op].summary, "confirms": OPERATIONS[c.op].confirm is True,
                    "people_only": not OPERATIONS[c.op].agents} for c in COMMANDS]
        return {"ok": True, "data": {"commands": listing}, "error": None}

    # Input: none
    # Output: tuple
    # Processing: The board plus each block's and arrow's resolved style; while a long operation holds the board lock past BOARD_WAIT, the answer last sent (marked stale) if this board has not changed since, instead of waiting.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.get("/api/v1/whiteboard/board")
    def board():
        target = current()
        key = (target.board_file, actor())
        if lock.acquire(timeout=BOARD_WAIT):
            try:
                version = board_version(target.board_file)
                reply = board_reply(target)
            finally:
                lock.release()
            if reply.get("ok"):
                last_boards[key] = (version, reply)
            return send(reply)
        kept = last_boards.get(key)
        if kept and kept[0] == board_version(target.board_file):
            # A long operation (a project import, a redraw) holds the board lock but has not changed this board
            # yet: answer with the board as last sent; its change event makes the page ask again when it lands.
            return send({**kept[1], "data": {**kept[1]["data"], "stale": True}})
        return send(board_reply(target))

    # Input: none
    # Output: tuple
    # Processing: Every whiteboard (.plo file) in the project, the main one first, for the tabs.
    # Changed by: Claude Code
    # Date: 2026-11-15
    @app.get("/api/v1/whiteboard/boards")
    def board_list():
        from backend.whiteboard.ops.boardfile import whiteboards

        return send({"ok": True, "data": {"main": MAIN_BOARD, "boards": whiteboards(workspace.root)}, "error": None})

    # Input: none
    # Output: tuple
    # Processing: The board as a .plo whiteboard file (JSON full of commands) for the browser to download; person only.
    # Changed by: Claude Code
    # Date: 2026-11-15
    @app.get("/api/v1/whiteboard/board/file")
    def board_file_download():
        from backend.whiteboard.ops.boardfile import board_file

        refused = person_only()
        if refused:
            return refused
        target = current()
        with lock:
            target.sync()
            content = board_file(target.board, target.root.name, agents=target.is_main)
        stem = target.root.name if target.is_main else Path(target.board_file).stem
        name = "".join(c if c.isalnum() or c in "-_" else "-" for c in stem) or "whiteboard"
        return send({"ok": True, "data": {"name": f"{name}.plo", "file": content}, "error": None})

    # Input: none
    # Output: tuple
    # Processing: The command reference for autocomplete and help.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.get("/api/v1/whiteboard/commands")
    def commands():
        return send(commands_reply())

    # Input: none
    # Output: tuple
    # Processing: Run a plain-English prompt straight away: search verified code, read the code as background context, ask Claude, DeepSeek or OpenAI for slash commands (one retry) and apply them as one undoable batch. Only commands that need confirmation (deleting things) stop and ask; send run_id and confirm then.
    # Changed by: Claude Code
    # Date: 2026-12-12
    @app.post("/api/v1/whiteboard/prompt/run")
    def prompt_run():
        from backend.whiteboard.registry import OpError

        raw = body()
        if raw.get("run_id"):
            return confirm_run(raw)
        prompt = raw.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            return send({"ok": False, "data": None, "error": {"code": "INVALID_ARGS", "message": "prompt is required"}})
        try:
            provider = llm_agent.canonical(raw.get("provider") or __import__("os").environ.get(
                "PLOVANE_LLM_PROVIDER", "anthropic"))
        except llm_agent.AgentError as exc:
            return fail("INVALID_ARGS", str(exc))
        target = current()
        try:
            with lock:
                code = target.execute("code.context", {}, actor=actor())
                project = code["data"]["result"] if code["ok"] else {}
            context = {
                "request": prompt.strip(),
                "code": project,
                # The only commands that exist. Without this list models invent ones like /tree.
                "command_reference": command_reference(),
            }
            system = ("You are Plovane's whiteboard assistant. You change only the drawing: what the whiteboard shows. "
                      "You never write, create or delete code, files or folders; Plovane's agents do that. "
                      "\"code\" is what you see of the project: each file, what it imports, serves, calls and reaches, "
                      "and what is already on the whiteboard. Draw from it: every service, database, queue, outside API "
                      "and arrow you draw must be there in the code, and refer to existing blocks by their id. For "
                      "those, use ONE /sketch command with short lines separated by ';' (e.g. '/sketch service orders; "
                      "database postgres; orders -> postgres \"reads\"'), with arrows labelled by the request "
                      "('POST /orders') or what they do; never give coordinates. To redraw the whole diagram from the "
                      "code, use /diagram. You may also change how the board looks: layout, layers, notes, overlays, "
                      "views and focus. If the request asks for something the code does not have yet, do not draw it: "
                      "return no commands and say in the summary that it is not in the code yet and that an agent can "
                      "build it (the person types /AGENT-NAME and the request). Every command must start with a "
                      "command name in command_reference and follow its example; never invent one. "
                      "Return JSON only: {\"summary\": string, \"commands\": [slash-command strings, or none]}.")
            usage: dict[str, Any] = {}
            problem = ""
            for _ in range(2):  # one retry, told exactly what was wrong
                if problem:
                    context["previous_reply_was_rejected"] = problem
                llm_reply = target.llm_result(json.dumps(context, ensure_ascii=False), system=system,
                                              provider=provider)
                for key, value in (llm_reply.get("usage") or {}).items():
                    if isinstance(value, (int, float)):
                        usage[key] = usage.get(key, 0) + value
                summary, commands, problem = check_plan(llm_reply["text"])
                if not problem and commands:
                    problem = writes_project(target, commands)
                if problem:
                    continue
                if not commands:  # nothing to draw, e.g. the code does not have it yet: the summary says why
                    return send({"ok": True, "data": {"status": "unchanged", "summary": summary, "commands": [],
                                                      "tokens": usage, "provider": provider}, "error": None})
                reply = apply_run(target, prompt.strip(), commands, usage, confirm=False)
                if not reply["ok"] and reply["error"]["code"] not in ("FORBIDDEN", "UNAUTHENTICATED"):
                    problem = f"applying it failed: {reply['error']['message']}"
                    continue
                if reply["ok"] and reply["data"].get("status") == "needs_confirmation":
                    run_id = uuid.uuid4().hex
                    pending_runs[run_id] = {"prompt": prompt.strip(), "commands": commands, "tokens": usage,
                                            "actor": actor(), "board": target.board_file}
                    reply["data"].update(run_id=run_id, summary=summary, commands=commands)
                elif reply["ok"]:
                    reply["data"].update(summary=summary, commands=commands, tokens=usage, provider=provider)
                return send(reply)
            if "project's files" in problem:
                return send({"ok": False, "data": None, "error": {
                    "code": "INVALID_PLAN",
                    "message": "The whiteboard AI only changes the drawing, and that would need code written. "
                               "Ask an agent instead: type /AGENT-NAME and what to build."}})
            return send({"ok": False, "data": None, "error": {
                "code": "INVALID_PLAN",
                "message": f"The AI could not turn that into whiteboard changes ({problem}). Try rephrasing, "
                           "or use a / command directly."}})
        except OpError as exc:
            return send({"ok": False, "data": None, "error": {"code": exc.code, "message": exc.message}})

    # Input: target (Workspace), commands (list[str])
    # Output: str
    # Processing: Dry-run a plan; a problem naming the paths when it would write to the project's files, else "".
    # Changed by: Claude Code
    # Date: 2026-12-12
    def writes_project(target: Workspace, commands: list[str]) -> str:
        with lock:
            preview = target.execute("batch", {"commands": commands}, actor=actor(), dry_run=True)
        if not preview["ok"]:
            return ""  # applying it reports the real error
        data = preview["data"] or {}
        changes = data.get("changes") or (data.get("preview") or {}).get("changes") or {}
        paths = sorted({str(p) for key in PROJECT_WRITES for p in changes.get(key, [])})
        if not paths:
            return ""
        return ("these commands would change the project's files (" + ", ".join(paths[:8]) + "); the whiteboard AI "
                "only changes the drawing, so draw what the code already has, or return no commands")

    # Input: target (Workspace), prompt (str), commands (list[str]), tokens (dict), confirm (bool)
    # Output: dict[str, Any]
    # Processing: Apply a prompt's commands as one batch, and log which prompt made which change.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def apply_run(target: Workspace, prompt: str, commands: list[str], tokens: dict[str, Any],
                  confirm: bool) -> dict[str, Any]:
        with lock:
            target.prompt_context = {"prompt": prompt, "tokens": tokens}
            try:
                reply = target.execute("batch", {"commands": commands}, actor=actor(), confirm=confirm)
            finally:
                target.prompt_context = None
        if reply["ok"] and reply["data"].get("status") != "needs_confirmation":
            files = reply["data"].get("changes", {}).get("files", [])
            workspace.store.append_log({
                "at": now(), "actor": actor(), "op": "prompt.provenance",
                "args": {"prompt": prompt, "token_usage": tokens},
                "ok": True, "detail": {"files": files, "commands": commands},
            })
        return reply

    # Input: raw (dict)
    # Output: tuple
    # Processing: Apply a prompt's commands that stopped to ask, once the person confirms.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def confirm_run(raw: dict[str, Any]):
        run = pending_runs.get(raw["run_id"]) if isinstance(raw.get("run_id"), str) else None
        if not run:
            return fail("NOT_FOUND", "that change expired; send the prompt again")
        if run["actor"] != actor():
            return fail("FORBIDDEN", "that change belongs to someone else")
        target = boards.get(run["board"], workspace)
        reply = apply_run(target, run["prompt"], run["commands"], run["tokens"], confirm=bool(raw.get("confirm")))
        if reply["ok"] and reply["data"].get("status") != "needs_confirmation":
            pending_runs.pop(raw["run_id"], None)
        return send(reply)

    # Input: op_name (str)
    # Output: tuple | None
    # Processing: Refuse a board change from an outside agent: only the person and the whiteboard AI change the board; agents ask.
    # Changed by: Claude Code
    # Date: 2026-11-25
    def ask_only(op_name: str):
        from backend.whiteboard.registry import OPERATIONS, changes_board

        spec = OPERATIONS.get(op_name)
        if actor() in (USER, BOARD_AI) or spec is None or not changes_board(spec):
            return None
        return fail("FORBIDDEN", f"{spec.command} changes the board; agents ask the whiteboard AI instead "
                                 "(plovane_ask over MCP, or POST /api/v1/whiteboard/ask {\"message\": ...})")

    # Input: none
    # Output: tuple
    # Processing: Run a slash command. A library operation first waits for the models outside the lock.
    # Changed by: Claude Code
    # Date: 2026-11-21
    @app.post("/api/v1/whiteboard/command")
    def command():
        raw = body()
        if not isinstance(raw.get("command"), str):
            return send({"ok": False, "data": None, "error": {"code": "INVALID_ARGS", "message": "command is required"}})
        from backend.whiteboard.commands import parse
        from backend.whiteboard.registry import OpError as _OpError

        try:
            denied = ask_only(parse(raw["command"])[0])
        except _OpError:
            denied = None  # the engine reports the parse error itself
        if denied:
            return denied
        target = current()
        library_ready(workspace, command=raw["command"])  # outside the lock: the board stays responsive
        with lock:
            target.current_command = raw["command"]
            try:
                reply = target.command(raw["command"], actor=actor(), confirm=bool(raw.get("confirm")),
                                       dry_run=bool(raw.get("dry_run")))
            finally:
                target.current_command = None
        return send(reply)

    # Input: none
    # Output: tuple
    # Processing: Run a structured operation. A library operation first waits for the models outside the lock.
    # Changed by: Claude Code
    # Date: 2026-11-21
    @app.post("/api/v1/whiteboard/op")
    def op():
        raw = body()
        if not isinstance(raw.get("op"), str) or not isinstance(raw.get("args", {}), dict):
            return send({"ok": False, "data": None, "error": {"code": "INVALID_ARGS",
                                                             "message": "op (string) and args (object) are required"}})
        denied = ask_only(raw["op"])
        if denied:
            return denied
        target = current()
        library_ready(workspace, op=raw["op"], args=raw.get("args") or {})  # outside the lock: the board stays responsive
        with lock:
            reply = target.execute(raw["op"], raw.get("args") or {}, actor=actor(),
                                   confirm=bool(raw.get("confirm")), dry_run=bool(raw.get("dry_run")))
        return send(reply)

    # Input: where (str), apply (bool)
    # Output: tuple
    # Processing: One level of the nested diagram: drawn (AI or folders) outside the board lock, then answered or applied by diagram.nested.
    # Changed by: Claude
    # Date: 2026-12-21
    def nested_reply(where: str, apply: bool = False):
        from backend.whiteboard.engine import Context
        from backend.whiteboard.ops import nested_draw
        from backend.whiteboard.store import FileJournal

        target = current()
        reading = Context(target, FileJournal(target.root), actor(), True, False)
        try:
            reading.require(None, "read")
            nested_draw.nested_level(reading, where)  # a slow model call holds no board lock; the op reuses it
        except OpError:
            pass  # the operation below reports the same problem
        with lock:
            return send(target.execute("diagram.nested", {"where": where, "apply": apply}, actor=actor()))

    # Input: none
    # Output: tuple
    # Processing: The nested diagram's top level (groups, import counts, /sketch lines); AI only when nested_ai_drawing is on.
    # Changed by: Claude
    # Date: 2026-12-21
    @app.get("/api/v1/whiteboard/diagram/nested")
    def nested_top():
        return nested_reply("")

    # Input: none
    # Output: tuple
    # Processing: Open one group of the nested diagram (?where=api/routes); drawn on first open, then cached.
    # Changed by: Claude
    # Date: 2026-12-21
    @app.get("/api/v1/whiteboard/diagram/nested/zoom")
    def nested_zoom():
        where = str(request.args.get("where") or "").strip()
        if not where:
            return fail("INVALID_ARGS", "where (a group path such as api or api/routes) is required")
        return nested_reply(where)

    # Input: none
    # Output: tuple
    # Processing: Draw one level ({"where": ""} for the top) on this whiteboard as blocks and arrows, one undo step.
    # Changed by: Claude
    # Date: 2026-12-21
    @app.post("/api/v1/whiteboard/diagram/nested/apply")
    def nested_apply():
        return nested_reply(str(body().get("where") or "").strip(), True)

    # Input: none
    # Output: tuple
    # Processing: One file's functions and classes (?path=api/routes.py) with line ranges, methods and the calls between them.
    # Changed by: Claude
    # Date: 2026-12-22
    @app.get("/api/v1/whiteboard/code/functions")
    def code_functions():
        from backend.whiteboard.functions import file_functions

        reply = file_functions(workspace.root, str(request.args.get("path") or ""))
        if reply.get("error"):
            return fail(reply["error"], reply["message"])
        return send({"ok": True, "data": reply, "error": None})

    # Input: none (?path=src/app.py)
    # Output: tuple
    # Processing: One file's text for the person's code reader (as code.open answers), read without the board lock so a big file opens without waiting behind /board.
    # Changed by: Claude Code
    # Date: 2026-12-22
    @app.get("/api/v1/whiteboard/code/text")
    def code_text():
        from backend.whiteboard.ops.code import version_of
        from backend.whiteboard.store import FileJournal

        refused = person_only()
        if refused:
            return refused
        rel = str(request.args.get("path") or "").strip().strip("/")
        files = FileJournal(workspace.root)
        try:
            if not rel or files.is_dir(rel):
                return fail("INVALID_ARGS", f"{rel!r} is not a file in the project")
            content = files.read(rel)
        except OpError as exc:
            return fail(exc.code, exc.message)
        return send({"ok": True, "data": {"result": {"path": rel, "line": 1, "content": content, "version": version_of(content)}},
                     "error": None})

    # Input: none
    # Output: tuple
    # Processing: Take requests the app handled (one, or {"requests": [...]}) for live API status and attack checks.
    # Changed by: Claude Code
    # Date: 2026-11-18
    @app.post("/api/v1/whiteboard/traffic")
    def traffic():
        raw = body()
        batch = raw.get("requests") if isinstance(raw.get("requests"), list) else [raw]
        with lock:
            reply = workspace.execute("traffic.record", {"requests": batch}, actor=actor())
        return send(reply)

    # Input: none
    # Output: tuple
    # Processing: Undo the last change.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.post("/api/v1/whiteboard/undo")
    def undo():
        denied = ask_only("history.undo")
        if denied:
            return denied
        target = current()
        with lock:
            return send(target.execute("history.undo", actor=actor()))

    # Input: none
    # Output: tuple
    # Processing: Redo the last undone change.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.post("/api/v1/whiteboard/redo")
    def redo():
        denied = ask_only("history.redo")
        if denied:
            return denied
        target = current()
        with lock:
            return send(target.execute("history.redo", actor=actor()))

    # Input: none
    # Output: tuple
    # Processing: The operation log, optionally for one actor.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.get("/api/v1/whiteboard/log")
    def log():
        last = request.args.get("last", type=int)
        entries = workspace.store.read_log(actor=request.args.get("actor"), last=last or 100)
        return send({"ok": True, "data": {"entries": entries}, "error": None})

    # Input: none
    # Output: Response
    # Processing: Stream every change as Server-Sent Events, resuming after Last-Event-ID or ?after.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.get("/api/v1/whiteboard/events")
    def events():
        start = request.headers.get("Last-Event-ID") or request.args.get("after")
        after = int(start) if start and str(start).isdigit() else bus.seq
        response = Response(stream_with_context(bus.stream(after)), mimetype="text/event-stream")
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Accel-Buffering"] = "no"
        return response

    # Input: none
    # Output: tuple
    # Processing: Events after ?after=SEQ as JSON, for clients that cannot hold a stream open.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.get("/api/v1/whiteboard/events/recent")
    def events_recent():
        after = request.args.get("after", default=0, type=int)
        return send({"ok": True, "data": {"seq": bus.seq, "events": bus.since(after)}, "error": None})

    # Input: none
    # Output: tuple
    # Processing: Which outside agents are online, busy and what they last did, for the bubbles.
    # Changed by: Claude Code
    # Date: 2026-11-27
    @app.get("/api/v1/whiteboard/agents/presence")
    def agents_presence():
        return send({"ok": True, "data": {"presence": presence_now(), "active_seconds": ACTIVE_SECONDS}, "error": None})

    # Input: name (str)
    # Output: tuple
    # Processing: Person only: add the agent if new, optionally grant it access, and issue its API token.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.post("/api/v1/whiteboard/agents/<name>/token")
    def agent_token(name: str):
        denied = person_only()
        if denied:
            return denied
        if auth is None:
            return fail("CONFLICT", "this server runs without tokens (test mode); start it with "
                                    "python -m backend.whiteboard.server")
        raw = body()
        with lock:
            prepared = ensure_agent(name, raw.get("access"), raw.get("path") or ".")
            if prepared is not None:
                return send(prepared)
            token = auth.issue(name)
        bus.publish({"at": now(), "kind": "agent", "type": "token", "actor": USER, "agent": name})
        return send({"ok": True, "error": None, "data": {
            "agent": name, "token": token, "grants": workspace.board.agents[name].grants,
            "use": "send it as 'Authorization: Bearer <token>'; it is shown once"}})

    # Input: name (str)
    # Output: tuple
    # Processing: Person only: revoke every token an agent has.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.delete("/api/v1/whiteboard/agents/<name>/token")
    def agent_token_revoke(name: str):
        denied = person_only()
        if denied:
            return denied
        if auth is None or not auth.revoke(name):
            return fail("NOT_FOUND", f"agent {name!r} has no token")
        return send({"ok": True, "data": {"agent": name, "revoked": True}, "error": None})

    # Input: name (str), access (str | None), path (str)
    # Output: dict[str, Any] | None
    # Processing: Add an agent if missing and grant it access when asked; an error envelope on failure.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def ensure_agent(name: str, access: str | None, path: str) -> dict[str, Any] | None:
        if name not in workspace.board.agents:
            added = workspace.execute("agent.add", {"name": name}, actor=USER)
            if not added["ok"]:
                return added
        if access and access != "existing":
            granted = workspace.execute("agent.grant", {"agent": name, "path": path, "mode": access},
                                        actor=USER, confirm=True)
            if not granted["ok"]:
                return granted
        return None

    # Input: none
    # Output: tuple
    # Processing: Which AI providers are set up, with their models; never the keys.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.get("/api/v1/whiteboard/providers")
    def providers():
        own = llm_agent.own_status()  # your trained model, when served: it only draws
        mine = {"provider": own["provider"], "label": own["label"], "configured": own["running"],
                "model": own["model"], "base_url": own["base_url"], "own": True, "draws_only": True}
        return send({"ok": True, "data": {"providers": llm_agent.providers() + [mine]}, "error": None})

    # Input: none
    # Output: tuple
    # Processing: Open the File explorer whiteboard: create it if needed, import the files, and keep it in step.
    # Changed by: Claude Code
    # Date: 2026-12-10
    @app.post("/api/v1/whiteboard/explorer")
    def file_explorer():
        denied = person_only()
        if denied:
            return denied
        try:
            created = explorer.ensure_board(workspace)
        except RuntimeError as exc:
            return fail("INVALID_ARGS", str(exc))
        reply = sync_explorer()
        start_watch()
        if not reply["ok"]:
            return send(reply)
        result = reply["data"].get("result", {})
        return send({"ok": True, "error": None, "data": {
            "board": explorer.FILE_EXPLORER, "created": created, "files_found": result.get("files_found", 0),
            "blocks_added": len(result.get("blocks_added", [])), "routes_found": result.get("routes_found", 0)}})

    # Input: name (str)
    # Output: tuple
    # Processing: Person only: save a provider's API key in the secret store and use it now.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.post("/api/v1/whiteboard/providers/<name>/key")
    def provider_key(name: str):
        denied = person_only()
        if denied:
            return denied
        key = body().get("key")
        if not isinstance(key, str) or len(key.strip()) < 8:
            return fail("INVALID_ARGS", "key is required")
        try:
            provider = llm_agent.save_key(name, key.strip())
        except llm_agent.AgentError as exc:
            return fail("INVALID_ARGS", str(exc))
        return send({"ok": True, "data": {"provider": provider, "configured": True}, "error": None})

    # The secure key box and Atlas's "set up my agents" answer (keys stay in the keychain or a private file).
    secret_store.register(app, send=send, body=body, fail=fail, person_only=person_only)

    # Input: none
    # Output: tuple
    # Processing: Anyone (the person or an agent) asks the whiteboard AI for a board change; waits for its summary.
    # Changed by: Claude Code
    # Date: 2026-11-25
    @app.post("/api/v1/whiteboard/ask")
    def ask_board_ai():
        raw = body()
        message = raw.get("message")
        if not isinstance(message, str) or not message.strip():
            return fail("INVALID_ARGS", "message is required")
        requester = actor()
        target = current()

        # Input: event (dict[str, Any])
        # Output: None
        # Processing: Publish one of the whiteboard AI's steps live.
        # Changed by: Claude Code
        # Date: 2026-11-25
        def on_step(event: dict[str, Any]) -> None:
            bus.publish({"at": now(), "kind": "agent", "actor": BOARD_AI, "requester": requester, **event})

        try:
            result = board_ai.ask(target, message, requester=requester, lock=lock,
                                  provider=raw.get("provider"), model=raw.get("model"), on_step=on_step)
        except llm_agent.AgentError as exc:
            return fail("LLM_UNAVAILABLE", str(exc))
        return send({"ok": True, "data": result, "error": None})

    # Input: none
    # Output: tuple
    # Processing: Person only: build the board from the project (import from the code, then the whiteboard AI organises it).
    # Changed by: Claude Code
    # Date: 2026-11-25
    @app.post("/api/v1/whiteboard/build")
    def build_board():
        denied = person_only()
        if denied:
            return denied
        raw = body()
        target = current()

        # Input: event (dict[str, Any])
        # Output: None
        # Processing: Publish one of the whiteboard AI's build steps live.
        # Changed by: Claude Code
        # Date: 2026-11-25
        def on_step(event: dict[str, Any]) -> None:
            bus.publish({"at": now(), "kind": "agent", "actor": BOARD_AI, "requester": "build", **event})

        try:
            result = board_ai.build(target, lock=lock, provider=raw.get("provider"), model=raw.get("model"),
                                    on_step=on_step, organise=raw.get("organise", True) is not False)
        except llm_agent.AgentError as exc:
            return fail("LLM_UNAVAILABLE", str(exc))
        return send({"ok": True, "data": result, "error": None})

    # Input: none
    # Output: tuple
    # Processing: Person only: start Claude, DeepSeek or OpenAI working on the board as an agent added in the CLI.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.post("/api/v1/whiteboard/agent/run")
    def agent_run():
        denied = person_only()
        if denied:
            return denied
        raw = body()
        task = raw.get("prompt")
        if not isinstance(task, str) or not task.strip():
            return fail("INVALID_ARGS", "prompt is required")
        try:
            provider = llm_agent.canonical(raw.get("provider") or "anthropic")
        except llm_agent.AgentError as exc:
            return fail("INVALID_ARGS", str(exc))
        if not llm_agent.api_key(provider):
            return fail("LLM_UNAVAILABLE", f"no API key for {provider}: add one in Settings or run "
                                           f"'plovane connect {'claude' if provider == 'anthropic' else provider}'")
        name = str(raw.get("agent") or ("claude" if provider == "anthropic" else provider))
        if name not in workspace.board.agents:
            # Agents are added in the Plovane CLI, not from the whiteboard.
            return fail("NOT_FOUND", f"no agent {name!r}: add it in the Plovane CLI first "
                                     f"(plovane agent add {name} --access read-write)")
        if any(r["agent"] == name and r["status"] == "running" for r in runs.values()):
            return fail("CONFLICT", f"agent {name!r} is already running; stop it first")
        access = raw.get("access", "read-write")
        with lock:
            prepared = ensure_agent(name, access, raw.get("path") or ".")
        if prepared is not None:
            return send(prepared)
        run_id = uuid.uuid4().hex[:12]
        stop = threading.Event()
        record = {"id": run_id, "agent": name, "provider": provider, "model": llm_agent.model_for(provider, raw.get("model")),
                  "prompt": task.strip(), "status": "running", "started": now(), "steps": [], "result": None,
                  "error": None, "_stop": stop}
        runs[run_id] = record

        # Input: event (dict[str, Any])
        # Output: None
        # Processing: Keep a run's step and publish it as a live event.
        # Changed by: Claude Code
        # Date: 2026-11-09
        def on_step(event: dict[str, Any]) -> None:
            record["steps"].append(event)
            bus.publish({"at": now(), "kind": "agent", "actor": name, "run": run_id, **event})

        # Input: none
        # Output: None
        # Processing: Run the agent loop to the end and record how it finished.
        # Changed by: Claude Code
        # Date: 2026-11-09
        def work() -> None:
            client = llm_agent.LocalClient(workspace, lock, name, board_reply, commands_reply)
            try:
                profile = workspace.board.agents.get(name)
                result = llm_agent.run(task.strip(), provider=provider, client=client,
                                       model=raw.get("model") or (profile.model if profile else None) or None,
                                       max_steps=int(raw.get("max_steps") or 30), on_step=on_step, stop=stop,
                                       instructions=instructions_for(workspace.board, name))
                record.update(status=result["status"], result=result)
            except Exception as exc:  # noqa: BLE001  (report any failure to the person)
                record.update(status="error", error=str(exc))
            record["finished"] = now()
            bus.publish({"at": now(), "kind": "agent", "actor": name, "run": run_id, "type": "finished",
                         "status": record["status"], "error": record["error"],
                         "summary": (record["result"] or {}).get("summary")})

        bus.publish({"at": now(), "kind": "agent", "actor": name, "run": run_id, "type": "started",
                     "provider": provider, "model": record["model"], "prompt": record["prompt"]})
        threading.Thread(target=work, name=f"plovane-agent-{run_id}", daemon=True).start()
        return send({"ok": True, "data": public_run(record), "error": None})

    # Input: record (dict[str, Any])
    # Output: dict[str, Any]
    # Processing: A run without its private stop flag.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def public_run(record: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in record.items() if not k.startswith("_")}

    # Input: none
    # Output: tuple
    # Processing: Every agent run this server started, newest first.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.get("/api/v1/whiteboard/agent/runs")
    def agent_runs():
        listing = sorted((public_run(r) for r in runs.values()), key=lambda r: r["started"], reverse=True)
        return send({"ok": True, "data": {"runs": listing}, "error": None})

    # Input: run_id (str)
    # Output: tuple
    # Processing: One run's status, steps and result.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.get("/api/v1/whiteboard/agent/runs/<run_id>")
    def agent_run_status(run_id: str):
        record = runs.get(run_id)
        return send({"ok": True, "data": public_run(record), "error": None}) if record else fail(
            "NOT_FOUND", f"no run {run_id!r}")

    # Input: run_id (str)
    # Output: tuple
    # Processing: Person only: ask a running agent to stop after its current step.
    # Changed by: Claude Code
    # Date: 2026-11-09
    @app.post("/api/v1/whiteboard/agent/runs/<run_id>/stop")
    def agent_run_stop(run_id: str):
        denied = person_only()
        if denied:
            return denied
        record = runs.get(run_id)
        if not record:
            return fail("NOT_FOUND", f"no run {run_id!r}")
        record["_stop"].set()
        return send({"ok": True, "data": {"id": run_id, "stopping": record["status"] == "running"}, "error": None})

    # Input: name (str)
    # Output: tuple
    # Processing: The chat with one agent: grants, running flag and events from ?since=N.
    # Changed by: Claude
    # Date: 2026-11-09
    @app.get("/api/v1/whiteboard/agents/<name>/chat")
    def agent_chat_read(name: str):
        since = max(request.args.get("since", default=0, type=int), 0)
        return send({"ok": True, "data": chat.snapshot(name, since), "error": None})

    # Input: name (str)
    # Output: tuple
    # Processing: Send the agent a message; its reply arrives through the GET above.
    # Changed by: Claude
    # Date: 2026-11-09
    @app.post("/api/v1/whiteboard/agents/<name>/chat")
    def agent_chat_send(name: str):
        message = body().get("message")
        if not isinstance(message, str) or not message.strip():
            return send({"ok": False, "data": None, "error": {"code": "INVALID_ARGS", "message": "message is required"}})
        try:
            return send({"ok": True, "data": chat.send(name, message.strip()), "error": None})
        except LookupError as exc:
            return send({"ok": False, "data": None, "error": {"code": "NOT_FOUND", "message": str(exc)}})
        except RuntimeError as exc:
            return send({"ok": False, "data": None, "error": {"code": "CONFLICT", "message": str(exc)}})

    # Input: name (str)
    # Output: tuple
    # Processing: Forget the chat with one agent.
    # Changed by: Claude
    # Date: 2026-11-09
    @app.delete("/api/v1/whiteboard/agents/<name>/chat")
    def agent_chat_reset(name: str):
        try:
            chat.reset(name)
        except RuntimeError as exc:
            return send({"ok": False, "data": None, "error": {"code": "CONFLICT", "message": str(exc)}})
        return send({"ok": True, "data": {"agent": name, "cleared": True}, "error": None})

    # Input: none
    # Output: tuple
    # Processing: Start an autopilot job: Atlas plans the task, splits it across agents and coordinates them; person only.
    # Changed by: Claude Code
    # Date: 2026-12-16
    @app.post("/api/v1/whiteboard/autopilot")
    def autopilot_start():
        denied = person_only()
        if denied:
            return denied
        try:
            return send({"ok": True, "data": pilot.start(str(body().get("task") or "")), "error": None})
        except ValueError as exc:
            return fail("INVALID_ARGS", str(exc))
        except RuntimeError as exc:
            return fail("CONFLICT", str(exc))

    # Input: job_id (str | None)
    # Output: tuple
    # Processing: One autopilot job's view, or the latest job's when no id is given.
    # Changed by: Claude Code
    # Date: 2026-12-16
    @app.get("/api/v1/whiteboard/autopilot")
    @app.get("/api/v1/whiteboard/autopilot/<job_id>")
    def autopilot_status(job_id: str | None = None):
        try:
            return send({"ok": True, "data": pilot.status(job_id) if job_id else pilot.latest(), "error": None})
        except LookupError as exc:
            return fail("NOT_FOUND", str(exc))

    # Input: job_id (str), action (str)
    # Output: tuple
    # Processing: Answer Atlas's question or stop a job; person only.
    # Changed by: Claude Code
    # Date: 2026-12-16
    @app.post("/api/v1/whiteboard/autopilot/<job_id>/<action>")
    def autopilot_act(job_id: str, action: str):
        denied = person_only()
        if denied:
            return denied
        try:
            if action == "answer":
                text = body().get("text")
                if not isinstance(text, str) or not text.strip():
                    return fail("INVALID_ARGS", "text is required")
                return send({"ok": True, "data": pilot.answer(job_id, text), "error": None})
            if action == "stop":
                return send({"ok": True, "data": pilot.stop(job_id), "error": None})
            return fail("NOT_FOUND", f"no autopilot action {action!r}")
        except LookupError as exc:
            return fail("NOT_FOUND", str(exc))
        except RuntimeError as exc:
            return fail("CONFLICT", str(exc))

    # Input: none
    # Output: tuple
    # Processing: Liveness.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.get("/healthz")
    def healthz():
        return send({"ok": True, "data": {"project": str(workspace.root), "auth": auth is not None},
                     "error": None})

    from backend.whiteboard.collab import register as register_collab  # shared boards: /api/v1/whiteboard/collab/*

    register_collab(app, workspace=workspace, lock=lock, open_board=open_board, current=current, send=send,
                    person_only=person_only)

    from backend.whiteboard.projects import register as register_projects  # the projects library: /api/v1/whiteboard/projects

    register_projects(app, workspace=workspace, send=send, person_only=person_only,
                      user_fn=lambda: app.config["plovane_collab"].user_fn())
    return app


# Input: workspace (Workspace), lock (threading.RLock), interval (float), boards (dict[str, Workspace] | None)
# Output: threading.Thread
# Processing: Watch every open whiteboard's cache and .plo file, and reload one (announcing it) when something else writes it.
# Changed by: Claude Code
# Date: 2026-11-15
def start_watcher(workspace: Workspace, lock: threading.RLock, interval: float = 0.5,
                  boards: dict[str, Workspace] | None = None) -> threading.Thread:
    # Input: none
    # Output: None
    # Processing: Poll the stamps forever; git pull, a teammate's push or a hand edit shows up within a second.
    # Changed by: Claude Code
    # Date: 2026-11-15
    def watch() -> None:
        while True:
            time.sleep(interval)
            for board in list((boards or {workspace.board_file: workspace}).values()):
                if board.store.board_changed():
                    with lock:
                        board.sync()

    thread = threading.Thread(target=watch, name="plovane-board-watcher", daemon=True)
    thread.start()
    return thread


# Input: pid (int), state_dir (Path)
# Output: threading.Thread
# Processing: Exit the server when the process that started it (the desktop app) dies, so no orphan holds the port.
# Changed by: Claude Code
# Date: 2026-11-09
def start_parent_watch(pid: int, state_dir: Path) -> threading.Thread:
    import os

    # Input: none
    # Output: None
    # Processing: Check every second that the parent is alive; remove server.json and exit when not.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def watch() -> None:
        while True:
            time.sleep(1.0)
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                remove_server_file(state_dir)
                os._exit(0)
            except PermissionError:
                pass  # alive, owned by someone else

    thread = threading.Thread(target=watch, name="plovane-parent-watch", daemon=True)
    thread.start()
    return thread


BOARD_WAIT = 0.25
"""Seconds GET /board waits for the board lock before answering with the board as last sent, when that is unchanged."""
CODE_MIRRORS = frozenset({"agent", "file", "folder"})
"""Block kinds that are not a hand-made drawing: agents, and the boxes written code leaves on the board."""

LIBRARY_OPS = frozenset({"library.rank", "library.discover", "library.insert", "library.palette", "library.suggest", "library.save", "library.publish",
                         "library.cite", "block.replace", "template.fill"})
"""Operations that need the code library's models loaded."""


# Input: engine (Any)
# Output: None
# Processing: Let the library engine remember each search for two minutes, so a search run outside the board lock (library_ready) is answered instantly when the operation repeats it inside.
# Changed by: Claude Code
# Date: 2026-11-21
def remember_searches(engine: Any) -> None:
    if getattr(engine, "_plovane_searches", None) is not None or not hasattr(engine, "search"):
        return
    original, cache = engine.search, {}

    # Input: query (str), args, kwargs (Any)
    # Output: dict[str, Any]
    # Processing: A recent identical search's answer, else a fresh one.
    # Changed by: Claude Code
    # Date: 2026-11-21
    def search(query: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        key = (query, args, tuple(sorted(kwargs.items())))
        hit = cache.get(key)
        if hit and time.time() - hit[0] < 120:
            return hit[1]
        answer = original(query, *args, **kwargs)
        cache[key] = (time.time(), answer)
        while len(cache) > 64:
            cache.pop(next(iter(cache)))
        return answer

    engine.search, engine._plovane_searches = search, cache


# Input: workspace (Workspace), op (str | None), command (str | None), args (dict | None)
# Output: None
# Processing: Before a library operation takes the board lock, load the models (about 10 s the first time) and run its search here, so the rest of the board keeps working meanwhile.
# Changed by: Claude Code
# Date: 2026-11-21
def library_ready(workspace: Workspace, op: str | None = None, command: str | None = None,
                  args: dict[str, Any] | None = None) -> None:
    if op is None and command:
        from backend.whiteboard.commands import parse

        try:
            op, args = parse(command)
        except Exception:  # noqa: BLE001  (a bad command is reported by the normal path)
            return
    if op not in LIBRARY_OPS:
        return
    try:
        engine = workspace.library()
        remember_searches(engine)
        args = args or {}
        if op == "library.rank" and args.get("query"):
            count = int(args.get("k", 5))
            engine.search(args["query"], language=args.get("language"), k=count * 3 if args.get("category") else count)
    except Exception:  # noqa: BLE001  (missing models or bad arguments: the operation itself reports it)
        pass


# Input: none
# Output: threading.Thread | None
# Processing: Load the library model in the background, outside the board lock, so the first search does not freeze the board.
# Changed by: Claude Code
# Date: 2026-11-09
def start_library_warmup() -> threading.Thread | None:
    import os

    entries = Path(__file__).resolve().parents[2] / "ml" / "data" / "entries.jsonl"
    if os.environ.get("PLOVANE_NO_WARMUP") or not entries.exists():
        return None

    # Input: none
    # Output: None
    # Processing: Build the shared engine once; a failure only means the first search loads it instead.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def warm() -> None:
        try:
            from ml.serving.engine import get_engine

            get_engine()
        except Exception:  # noqa: BLE001  (missing torch or weights: library ops report it themselves)
            pass

    thread = threading.Thread(target=warm, name="plovane-library-warmup", daemon=True)
    thread.start()
    return thread


# Input: argv (list[str] | None)
# Output: None
# Processing: Run the local server for one project, with a fresh person token recorded in server.json.
# Changed by: Claude Code
# Date: 2026-11-09
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Plovane whiteboard local API")
    parser.add_argument("--project", default=".", help="the project folder the whiteboard edits")
    parser.add_argument("--port", type=int, default=8700)
    parser.add_argument("--exit-with", type=int, default=None, metavar="PID",
                        help="stop when this process (the desktop app) is gone")
    args = parser.parse_args(argv)
    try:  # `kill -USR1 <pid>` prints every thread's stack to the terminal, to see what a frozen server waits on
        import faulthandler
        import signal

        faulthandler.register(signal.SIGUSR1, all_threads=True)
    except (AttributeError, ImportError, ValueError):  # Windows has no SIGUSR1
        pass
    llm_agent.load_saved_keys()
    workspace = Workspace(args.project)
    token = new_token()
    lock = threading.RLock()
    app = create_app(workspace, person_token=token, lock=lock)
    workspace.store.ensure()
    try:
        from backend.whiteboard.widgets import WidgetStore
        WidgetStore(workspace.root).settle()  # turns don't survive a restart: no agent is still working
    except Exception:  # noqa: BLE001 - a bad widgets file must not stop the server
        pass
    write_server_file(workspace.store.dir, args.port, workspace.root, token)
    atexit.register(remove_server_file, workspace.store.dir)
    start_watcher(workspace, lock, boards=app.config["plovane_boards"])
    board_ai.start_project_watcher(workspace, lock, publish=app.config["plovane_bus"].publish)
    start_library_warmup()
    if args.exit_with:
        start_parent_watch(args.exit_with, workspace.store.dir)
    print(f"Plovane whiteboard for {workspace.root} on http://127.0.0.1:{args.port}/whiteboard", flush=True)
    app.run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()
