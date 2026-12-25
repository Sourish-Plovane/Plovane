"""Sign-in for the whiteboard page through the Plovane account service.

The account service (plovane-auth-deploy, routes under /api/v1/auth) issues
access and refresh tokens. The page never sees them: this module calls the
service from the local server, keeps the tokens here (in memory and in
.plovane/account_sessions.json, mode 600) and gives the browser only an
httpOnly cookie that names the session.

    GET  /whiteboard, /whiteboard/next, /cli/   the sign-in page until signed in
    GET  /reset-password/<token>                choose a new password (link from the email)
    GET  /api/v1/whiteboard/me                  {mode, user} for this browser
    POST /api/v1/whiteboard/auth/register       {email, password}           -> next: verify
    POST /api/v1/whiteboard/auth/login          {email, password}           -> signed in, or next: otp / verify
    POST /api/v1/whiteboard/auth/verify-email   {email, code, password}     -> signed in, or next: otp
    POST /api/v1/whiteboard/auth/verify-otp     {code}                      -> signed in
    POST /api/v1/whiteboard/auth/resend         {email}                     a new code for the step on screen
    POST /api/v1/whiteboard/auth/forgot-password {email}
    POST /api/v1/whiteboard/auth/reset-password {token, password}
    POST /api/v1/whiteboard/auth/logout

Modes (env PLOVANE_AUTH_MODE): "local" (default) keeps the board open to
whoever can reach this machine's server, as before; "accounts" asks for a
sign-in. Setting PLOVANE_AUTH_ORIGIN (default http://127.0.0.1:8000) also
turns accounts on. The person and agent bearer tokens of auth.py are checked
exactly as before; the page only receives the person token once signed in.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from flask import Flask, Response, current_app, has_request_context, jsonify, request

from backend.whiteboard.auth import digest, read_json, write_private

SESSIONS_FILE = "account_sessions.json"
COOKIE = "plovane_session"
FLOW_COOKIE = "plovane_signin"
SESSION_DAYS = 30
FLOW_SECONDS = 15 * 60
DEFAULT_ORIGIN = "http://127.0.0.1:8000"
DEFAULT_APP_ID = "HstO3jPPl0KyVB5hx0GEBW16ksVo_KTW"
"""The desktop app's client id (APP_ID in frontend/desktop/desktop.js); a public id, not a secret."""
AUTH_PREFIX = "/api/v1/whiteboard/auth/"
ME_PATH = "/api/v1/whiteboard/me"
GATED_PAGES = ("/whiteboard", "/whiteboard/", "/whiteboard/next", "/whiteboard/projects", "/cli/")
EVENTS_COOKIE = "plovane_events"
EVENTS_PATH = "/api/v1/whiteboard/events"
"""httpOnly cookie, scoped to the event stream, that server.page_with_token sets so EventSource needs no ?token=; cleared on sign-out."""

Transport = Callable[[str, str, dict[str, Any], dict[str, str]], tuple[int, dict[str, Any]]]
"""(method, url, json body, headers) -> (HTTP status, JSON body); status 0 when the service cannot be reached."""


# Input: method (str), url (str), payload (dict[str, Any]), headers (dict[str, str])
# Output: tuple[int, dict[str, Any]]
# Processing: Call the account service over HTTP with a JSON body; status 0 when it cannot be reached.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def http_transport(method: str, url: str, payload: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode() if method != "GET" else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as reply:  # noqa: S310 (origin comes from the person's own setting)
            status, raw = reply.status, reply.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    except (urllib.error.URLError, OSError, TimeoutError):
        return 0, {}
    try:
        body = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        body = {}
    return status, body if isinstance(body, dict) else {}


# Input: environ (dict[str, str] | None)
# Output: str
# Processing: "accounts" when PLOVANE_AUTH_MODE says so or an auth origin is set; otherwise "local".
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def mode_from_env(environ: dict[str, str] | None = None) -> str:
    env = os.environ if environ is None else environ
    chosen = (env.get("PLOVANE_AUTH_MODE") or "").strip().lower()
    if chosen in ("accounts", "local"):
        return chosen
    return "accounts" if env.get("PLOVANE_AUTH_ORIGIN") else "local"


# Input: body (dict[str, Any])
# Output: str
# Processing: The service's error text, whether it came as {message} or nested as {error: {message}}.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def service_message(body: dict[str, Any]) -> str:
    nested = body.get("error") if isinstance(body.get("error"), dict) else {}
    return str(nested.get("message") or body.get("message") or "")


# Input: status (int), body (dict[str, Any]), step (str)
# Output: tuple[str, str]
# Processing: Turn a failed service answer into one of this page's error codes and a plain sentence.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def friendly_error(status: int, body: dict[str, Any], step: str) -> tuple[str, str]:
    code = str(body.get("error") if isinstance(body.get("error"), str) else "").lower()
    text = service_message(body).lower()
    if status == 0:
        return "SERVICE_UNREACHABLE", "Can't reach the Plovane sign-in service. Check that it is running and try again."
    if status == 429:
        return "RATE_LIMITED", "Too many attempts. Wait a minute and try again."
    if code == "account_not_found" or "no account found" in text:
        return "ACCOUNT_NOT_FOUND", "There is no Plovane account for this email. Create one instead."
    if "inactive" in text:
        return "ACCOUNT_INACTIVE", "This account is switched off. Contact support to turn it back on."
    if status == 409 or "already" in text:
        return "EMAIL_TAKEN", "An account with this email already exists. Sign in instead."
    if "challenge expired" in text:
        return "CODE_EXPIRED", "That code has expired. Send a new one."
    if step in ("verify", "otp") and status in (400, 401):
        return "CODE_INVALID", "That code is wrong or has expired. Check the latest email, or send a new code."
    if step == "reset" and status == 401:
        return "LINK_EXPIRED", "This reset link has expired or was already used. Ask for a new one."
    if "invalid password" in text or (step == "login" and status == 401):
        return "WRONG_PASSWORD", "Incorrect password. Try again, or reset it."
    if "8 characters" in text:
        return "WEAK_PASSWORD", "Password must be at least 8 characters."
    if status == 400:
        return "INVALID_INPUT", "Check the email address and try again."
    return "SERVICE_ERROR", service_message(body) or f"The sign-in service answered HTTP {status}. Try again."


class Accounts:
    """Talks to the account service and keeps this server's signed-in sessions."""

    # Input: state_dir (Path), mode (str | None), origin (str | None), app_id (str | None), transport (Transport | None), clock (Callable | None)
    # Output: None
    # Processing: Settings from arguments or the environment; sessions load lazily from .plovane/account_sessions.json.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def __init__(self, state_dir: Path, *, mode: str | None = None, origin: str | None = None,
                 app_id: str | None = None, transport: Transport | None = None,
                 clock: Callable[[], float] | None = None) -> None:
        self.state_dir = Path(state_dir)
        self.mode = mode or mode_from_env()
        self.origin = (origin or os.environ.get("PLOVANE_AUTH_ORIGIN") or DEFAULT_ORIGIN).rstrip("/")
        self.app_id = app_id or os.environ.get("PLOVANE_AUTH_APP_ID") or DEFAULT_APP_ID
        self.transport = transport or http_transport
        self.clock = clock or time.time
        self.path = self.state_dir / SESSIONS_FILE
        self.flows: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()

    # Input: none
    # Output: bool
    # Processing: True when the page must sign in.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @property
    def enabled(self) -> bool:
        return self.mode == "accounts"

    # Input: route (str), payload (dict[str, Any])
    # Output: tuple[int, dict[str, Any]]
    # Processing: POST to /api/v1/auth/<route> on the service with the app id header.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def call(self, route: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        headers = {"Content-Type": "application/json", "Accept": "application/json", "X-App-Id": self.app_id}
        return self.transport("POST", f"{self.origin}/api/v1/auth/{route}", payload, headers)

    # Input: none
    # Output: dict[str, Any]
    # Processing: Every stored session by the SHA-256 of its cookie, expired ones dropped.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def sessions(self) -> dict[str, Any]:
        now = self.clock()
        return {k: v for k, v in read_json(self.path).items() if isinstance(v, dict) and v.get("expires", 0) > now}

    # Input: result (dict[str, Any])
    # Output: str
    # Processing: Keep the service's tokens for a new session and return the cookie value that names it.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def start_session(self, result: dict[str, Any]) -> str:
        tokens = result.get("tokens") or {}
        user = result.get("user") or {}
        cookie = secrets.token_urlsafe(32)
        now = self.clock()
        record = {"user": {"id": user.get("id"), "email": user.get("email"),
                           "is_verified": user.get("is_verified", True)},
                  "access_token": tokens.get("access_token"), "refresh_token": tokens.get("refresh_token"),
                  "supabase_jwt": tokens.get("supabase_jwt"),
                  "access_expires": now + float(tokens.get("access_token_expires_in") or 900),
                  "session_id": result.get("session_id"), "created": now, "expires": now + SESSION_DAYS * 86400}
        with self.lock:
            table = self.sessions()
            table[digest(cookie)] = record
            write_private(self.path, table)
        return cookie

    # Input: cookie (str | None)
    # Output: dict[str, Any] | None
    # Processing: The stored session a cookie names, or None.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def session(self, cookie: str | None) -> dict[str, Any] | None:
        if not cookie:
            return None
        return self.sessions().get(digest(cookie))

    # Input: cookie (str | None)
    # Output: dict[str, Any] | None
    # Processing: Forget one session here and return what it held (so the service can be told too).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def end_session(self, cookie: str | None) -> dict[str, Any] | None:
        if not cookie:
            return None
        with self.lock:
            table = self.sessions()
            record = table.pop(digest(cookie), None)
            write_private(self.path, table)
        return record

    # Input: none
    # Output: str | None
    # Processing: The key of the most recently started session on this server (the person running it), or None.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def latest_key(self) -> str | None:
        table = self.sessions()
        return max(table, key=lambda k: table[k].get("created", 0)) if table else None

    # Input: none
    # Output: dict[str, Any] | None
    # Processing: The most recently started session on this server, or None.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def latest(self) -> dict[str, Any] | None:
        key = self.latest_key()
        return self.sessions().get(key) if key else None

    # Input: key (str | None)
    # Output: dict[str, Any] | None
    # Processing: A stored session (by key) whose tokens are current, refreshed through the service when they have run out.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def fresh(self, key: str | None) -> dict[str, Any] | None:
        record = self.sessions().get(key or "")
        if record is None:
            return None
        if record.get("access_expires", 0) > self.clock() + 30 or not record.get("refresh_token"):
            return record
        status, body = self.call("refresh", {"refresh_token": record["refresh_token"]})
        tokens = body.get("tokens") or {}
        if status != 200 or not tokens.get("access_token"):
            return None
        with self.lock:
            table = self.sessions()
            stored = table.get(key)
            if stored is not None:
                stored["access_token"] = tokens["access_token"]
                stored["refresh_token"] = tokens.get("refresh_token") or stored.get("refresh_token")
                stored["supabase_jwt"] = tokens.get("supabase_jwt")
                stored["access_expires"] = self.clock() + float(tokens.get("access_token_expires_in") or 900)
                write_private(self.path, table)
                record = stored
        return record

    # Input: key (str | None)
    # Output: str | None
    # Processing: A current access token for a stored session (by key), refreshed through the service when it has run out.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def access_token(self, key: str | None) -> str | None:
        record = self.fresh(key)
        return record.get("access_token") if record else None

    # Input: key (str | None)
    # Output: str | None
    # Processing: A current Supabase token (signed for the shared-board database) for a stored session, or None when the service gives none.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def supabase_token(self, key: str | None) -> str | None:
        record = self.fresh(key)
        return record.get("supabase_jwt") if record else None

    # Input: data (dict[str, Any])
    # Output: str
    # Processing: Hold a sign-in step's server-side state (the OTP challenge) and return the id the browser keeps.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def begin_flow(self, data: dict[str, Any]) -> str:
        flow_id = secrets.token_urlsafe(24)
        now = self.clock()
        with self.lock:
            self.flows = {k: v for k, v in self.flows.items() if v["expires"] > now}
            self.flows[flow_id] = {**data, "expires": now + FLOW_SECONDS}
        return flow_id

    # Input: flow_id (str | None)
    # Output: dict[str, Any] | None
    # Processing: The step state a browser's flow id names, if it has not run out.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def flow(self, flow_id: str | None) -> dict[str, Any] | None:
        found = self.flows.get(flow_id or "")
        return found if found and found["expires"] > self.clock() else None


# Input: none
# Output: Accounts | None
# Processing: The Accounts object of the app serving this request.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def accounts_here() -> Accounts | None:
    return current_app.config.get("plovane_accounts") if has_request_context() else None


# Input: none
# Output: dict[str, Any] | None
# Processing: The signed-in user ({id, email}) of this request's browser; for calls without the cookie (CLI, agents) the person who last signed in to this server; None in local mode or when nobody has.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def current_user() -> dict[str, Any] | None:
    accounts = accounts_here()
    if accounts is None or not accounts.enabled:
        return None
    record = accounts.session(request.cookies.get(COOKIE)) or accounts.latest()
    return dict(record["user"]) if record else None


# Input: none
# Output: str | None
# Processing: An access token of the account service for the signed-in user, for server-side calls only (never send it to the page).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def current_access_token() -> str | None:
    accounts = accounts_here()
    if accounts is None or not accounts.enabled:
        return None
    cookie = request.cookies.get(COOKIE)
    key = digest(cookie) if accounts.session(cookie) else accounts.latest_key()
    return accounts.access_token(key)


# Input: none
# Output: str | None
# Processing: The signed-in user's Supabase token (for shared whiteboards), server-side only; None when signed out or the service gives none.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def current_supabase_jwt() -> str | None:
    accounts = accounts_here()
    if accounts is None or not accounts.enabled:
        return None
    cookie = request.cookies.get(COOKIE)
    key = digest(cookie) if accounts.session(cookie) else accounts.latest_key()
    return accounts.supabase_token(key)


# Input: path (str)
# Output: bool
# Processing: True for the sign-in routes, which must answer before the person has a token.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def open_path(path: str) -> bool:
    return path.startswith(AUTH_PREFIX) or path == ME_PATH


# Input: app (Flask), frontend (Path), state_dir (Path), accounts (Accounts | None)
# Output: Accounts
# Processing: Add the sign-in page, the /auth routes and /me to the whiteboard app.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def install(app: Flask, frontend: Path, state_dir: Path, accounts: Accounts | None = None) -> Accounts:
    app.config["plovane_accounts"] = accounts or Accounts(state_dir)
    sign_in_page = frontend / "auth.html"

    # Input: none
    # Output: Response
    # Processing: The sign-in page (no person token in it).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def page() -> Response:
        response = Response(sign_in_page.read_text(encoding="utf-8"), mimetype="text/html")
        response.headers["Cache-Control"] = "no-store"
        return response

    # Input: data (dict[str, Any])
    # Output: tuple
    # Processing: A success envelope.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def ok(data: dict[str, Any]):
        return jsonify({"ok": True, "data": data, "error": None}), 200

    # Input: code (str), message (str), status (int)
    # Output: tuple
    # Processing: An error envelope.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def fail(code: str, message: str, status: int = 400):
        return jsonify({"ok": False, "data": None, "error": {"code": code, "message": message}}), status

    # Input: none
    # Output: dict[str, Any]
    # Processing: The JSON body, or an empty dict.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def body() -> dict[str, Any]:
        raw = request.get_json(silent=True)
        return raw if isinstance(raw, dict) else {}

    # Input: result (dict[str, Any])
    # Output: Response
    # Processing: Start a session from the service's tokens, set the httpOnly cookie and forget the step state.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def signed_in(result: dict[str, Any]):
        accounts = app.config["plovane_accounts"]
        cookie = accounts.start_session(result)
        user = result.get("user") or {}
        response, status = ok({"signed_in": True, "user": {"id": user.get("id"), "email": user.get("email")}})
        response.set_cookie(COOKIE, cookie, max_age=SESSION_DAYS * 86400, httponly=True, samesite="Strict", path="/")
        response.delete_cookie(FLOW_COOKIE, path=AUTH_PREFIX.rstrip("/"))
        accounts.flows.pop(request.cookies.get(FLOW_COOKIE) or "", None)
        return response, status

    # Input: data (dict[str, Any]), flow (dict[str, Any] | None)
    # Output: Response
    # Processing: Tell the page which code step comes next, keeping any challenge here behind a flow cookie.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def next_step(data: dict[str, Any], flow: dict[str, Any] | None = None):
        response, status = ok({"signed_in": False, **data})
        if flow is not None:
            flow_id = app.config["plovane_accounts"].begin_flow(flow)
            response.set_cookie(FLOW_COOKIE, flow_id, max_age=FLOW_SECONDS, httponly=True, samesite="Strict",
                                path=AUTH_PREFIX.rstrip("/"))
        return response, status

    # Input: email (str), status (int), result (dict[str, Any])
    # Output: Response
    # Processing: Act on a login-shaped answer: sign in, ask for the emailed sign-in code, or ask to confirm the email first.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def after_login(email: str, status: int, result: dict[str, Any]):
        if status != 200:
            return fail(*friendly_error(status, result, "login"), status=status if status else 502)
        if result.get("otp_required") and result.get("challenge"):
            return next_step({"next": "otp", "email": email}, {"challenge": result["challenge"], "email": email})
        if (result.get("tokens") or {}).get("access_token"):
            if result.get("email_verification_required"):
                app.config["plovane_accounts"].call("resend-verification", {"email": email})
                return next_step({"next": "verify", "email": email, "reason": "unverified"})
            return signed_in(result)
        return fail("SERVICE_ERROR", "The sign-in service did not sign you in. Try again.", 502)

    # Input: none
    # Output: Response | None
    # Processing: Show the sign-in page instead of the board (or the CLI) until this browser has signed in; check where the sign-in calls come from.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.before_request
    def gate():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return None
        if request.method == "GET" and request.path in GATED_PAGES:
            if accounts.session(request.cookies.get(COOKIE)) is None:
                return page()
            return None
        if request.path.startswith(AUTH_PREFIX) and request.method == "POST":
            origin = request.headers.get("Origin")
            if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
                return fail("FORBIDDEN", "sign-in requests must come from this page", 403)
            if not request.is_json:
                return fail("INVALID_INPUT", "send JSON", 415)
        return None

    # Input: token (str)
    # Output: Response
    # Processing: The choose-a-new-password page for a link from the reset email.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.get("/reset-password/<path:token>")
    def reset_page(token: str):
        return page()

    # Input: none
    # Output: tuple
    # Processing: This browser's account: {mode, user}; user is None until signed in (and always in local mode).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.get(ME_PATH)
    def me():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return ok({"mode": "local", "user": None})
        record = accounts.session(request.cookies.get(COOKIE))
        return ok({"mode": "accounts", "user": dict(record["user"]) if record else None})

    # Input: none
    # Output: tuple
    # Processing: Make an account; the service emails a 6-digit code, so the page moves to the code step.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(AUTH_PREFIX + "register")
    def register():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return fail("NOT_ENABLED", "accounts are off: this board runs in local mode", 404)
        raw = body()
        email, password = str(raw.get("email") or "").strip(), str(raw.get("password") or "")
        status, result = accounts.call("register", {"email": email, "password": password})
        if status not in (200, 201):
            return fail(*friendly_error(status, result, "register"), status=status if status else 502)
        if result.get("email_verification_required", True):
            return next_step({"next": "verify", "email": email})
        return after_login(email, *accounts.call("login", {"email": email, "password": password}))

    # Input: none
    # Output: tuple
    # Processing: Check email and password; signs in, or asks for the emailed sign-in code.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(AUTH_PREFIX + "login")
    def login():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return fail("NOT_ENABLED", "accounts are off: this board runs in local mode", 404)
        raw = body()
        email, password = str(raw.get("email") or "").strip(), str(raw.get("password") or "")
        return after_login(email, *accounts.call("login", {"email": email, "password": password}))

    # Input: none
    # Output: tuple
    # Processing: Confirm the email with its code; with the password the service signs in straight away.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(AUTH_PREFIX + "verify-email")
    def verify_email():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return fail("NOT_ENABLED", "accounts are off: this board runs in local mode", 404)
        raw = body()
        email, password = str(raw.get("email") or "").strip(), str(raw.get("password") or "")
        code = "".join(ch for ch in str(raw.get("code") or "") if ch.isdigit())
        payload = {"email": email, "token": code, **({"password": password} if password else {})}
        status, result = accounts.call("verify-email", payload)
        if status != 200:
            return fail(*friendly_error(status, result, "verify"), status=status if status else 502)
        if (result.get("tokens") or {}).get("access_token"):
            return signed_in(result)
        if not password:
            return ok({"signed_in": False, "next": "signin", "email": email, "verified": True})
        status, result = accounts.call("login", {"email": email, "password": password})
        result = {**result, "email_verification_required": False} if status == 200 else result
        return after_login(email, status, result)

    # Input: none
    # Output: tuple
    # Processing: Finish signing in with the emailed sign-in code; the challenge stays on this server.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(AUTH_PREFIX + "verify-otp")
    def verify_otp():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return fail("NOT_ENABLED", "accounts are off: this board runs in local mode", 404)
        flow = accounts.flow(request.cookies.get(FLOW_COOKIE))
        if flow is None or not flow.get("challenge"):
            return fail("CODE_EXPIRED", "This sign-in took too long. Enter your password again.", 401)
        code = "".join(ch for ch in str(body().get("code") or "") if ch.isdigit())
        status, result = accounts.call("verify-otp", {"challenge": flow["challenge"], "otp_code": code})
        if status != 200:
            return fail(*friendly_error(status, result, "otp"), status=status if status else 502)
        if not (result.get("tokens") or {}).get("access_token"):
            return fail("SERVICE_ERROR", "The sign-in service did not sign you in. Try again.", 502)
        return signed_in(result)

    # Input: none
    # Output: tuple
    # Processing: Send a new code for the step on screen: a sign-in code (resend-otp) or a sign-up code (resend-verification).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(AUTH_PREFIX + "resend")
    def resend():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return fail("NOT_ENABLED", "accounts are off: this board runs in local mode", 404)
        raw = body()
        flow = accounts.flow(request.cookies.get(FLOW_COOKIE))
        if raw.get("step") == "otp":
            if flow is None:
                return fail("CODE_EXPIRED", "This sign-in took too long. Enter your password again.", 401)
            status, result = accounts.call("resend-otp", {"challenge": flow["challenge"]})
            step = "otp"
        else:
            status, result = accounts.call("resend-verification", {"email": str(raw.get("email") or "").strip()})
            step = "verify"
        if status != 200:
            return fail(*friendly_error(status, result, step), status=status if status else 502)
        return ok({"sent": True})

    # Input: none
    # Output: tuple
    # Processing: Ask the service to email a reset link; the same answer whether or not the account exists.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(AUTH_PREFIX + "forgot-password")
    def forgot_password():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return fail("NOT_ENABLED", "accounts are off: this board runs in local mode", 404)
        status, result = accounts.call("forgot-password", {"email": str(body().get("email") or "").strip()})
        if status != 200:
            return fail(*friendly_error(status, result, "forgot"), status=status if status else 502)
        return ok({"sent": True})

    # Input: none
    # Output: tuple
    # Processing: Set a new password with the token from the reset link.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(AUTH_PREFIX + "reset-password")
    def reset_password():
        accounts = app.config["plovane_accounts"]
        if not accounts.enabled:
            return fail("NOT_ENABLED", "accounts are off: this board runs in local mode", 404)
        raw = body()
        status, result = accounts.call("reset-password", {"token": str(raw.get("token") or ""),
                                                          "password": str(raw.get("password") or "")})
        if status != 200:
            return fail(*friendly_error(status, result, "reset"), status=status if status else 502)
        return ok({"reset": True})

    # Input: none
    # Output: tuple
    # Processing: Sign this browser out: end the service session, forget the tokens here and clear the session and events cookies.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post(AUTH_PREFIX + "logout")
    def logout():
        accounts = app.config["plovane_accounts"]
        record = accounts.end_session(request.cookies.get(COOKIE)) if accounts.enabled else None
        if record and record.get("session_id"):
            accounts.call("logout", {"session_id": record["session_id"]})  # best effort: signed out here regardless
        response, status = ok({"signed_in": False})
        response.delete_cookie(COOKIE, path="/")
        response.delete_cookie(EVENTS_COOKIE, path=EVENTS_PATH)  # set by server.page_with_token for EventSource
        return response, status

    return app.config["plovane_accounts"]
