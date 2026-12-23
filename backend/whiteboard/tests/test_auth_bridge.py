"""Whiteboard sign-in through the account service (auth_bridge), against a fake service.

Covers each route and its errors, that the service's tokens stay on the server
(httpOnly cookie only), that the page carries the person token only once
signed in, that person/agent bearer checks still work, and local mode.
"""

from __future__ import annotations

import json
import os
import stat
import threading
from pathlib import Path

import pytest

from backend.whiteboard import auth_bridge
from backend.whiteboard.auth_bridge import COOKIE, FLOW_COOKIE, Accounts, friendly_error, mode_from_env
from backend.whiteboard.server import create_app
from fake_auth_service import RESET_TOKEN, SIGNIN_CODE, SIGNUP_CODE, create_fake, transport_for
from whiteboard_helpers import project

PERSON = "person-token-for-auth-test"
EMAIL = "ada@example.com"
PASSWORD = "correct horse"
JSON = {"Origin": "http://localhost"}  # the test client's host


# Input: tmp_path (Path), otp (bool), mode (str)
# Output: tuple
# Processing: A whiteboard app in the given mode wired to a fresh fake service; returns (app, client, fake).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def board(tmp_path: Path, otp: bool = False, mode: str = "accounts"):
    ws = project(tmp_path / "proj", {"app.py": "x = 1\n"})
    app = create_app(ws, person_token=PERSON, lock=threading.RLock())
    fake = create_fake(otp=otp)
    accounts = Accounts(ws.store.dir, mode=mode, origin="http://fake-auth", transport=transport_for(fake))
    app.config["plovane_accounts"] = accounts
    return app, app.test_client(), fake


# Input: client (FlaskClient), route (str), payload (dict)
# Output: Response
# Processing: POST JSON to one sign-in route the way the page does.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def post(client, route: str, payload: dict | None = None):
    return client.post(f"/api/v1/whiteboard/auth/{route}", json=payload or {}, headers=JSON)


# Input: client (FlaskClient), fake (Flask)
# Output: None
# Processing: Register and confirm one account (signs this client in).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def signed_up(client, fake) -> None:
    assert post(client, "register", {"email": EMAIL, "password": PASSWORD}).get_json()["data"]["next"] == "verify"
    reply = post(client, "verify-email", {"email": EMAIL, "code": SIGNUP_CODE, "password": PASSWORD})
    assert reply.get_json()["data"]["signed_in"] is True


# Input: tmp_path (Path)
# Output: None
# Processing: Without a session /whiteboard is the sign-in page with no person token; after sign-up it is the board with the token.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_page_gated_until_signed_in(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    page = client.get("/whiteboard").get_data(as_text=True)
    assert 'id="auth-root"' in page and PERSON not in page
    assert PERSON not in client.get("/cli/").get_data(as_text=True)
    assert client.get("/api/v1/whiteboard/me").get_json()["data"] == {"mode": "accounts", "user": None}
    signed_up(client, fake)
    page = client.get("/whiteboard").get_data(as_text=True)
    assert PERSON in page and 'id="auth-root"' not in page
    me = client.get("/api/v1/whiteboard/me").get_json()["data"]
    assert me["mode"] == "accounts" and me["user"]["email"] == EMAIL


# Input: tmp_path (Path)
# Output: None
# Processing: Register -> code -> signed in: the cookie is httpOnly, tokens never reach the page, the session file is private.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_register_code_signs_in_and_keeps_tokens_server_side(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    reply = post(client, "register", {"email": EMAIL, "password": PASSWORD})
    assert reply.status_code == 200 and reply.get_json()["data"] == {"signed_in": False, "next": "verify", "email": EMAIL}
    wrong = post(client, "verify-email", {"email": EMAIL, "code": "111 111", "password": PASSWORD})
    assert wrong.status_code == 401 and wrong.get_json()["error"]["code"] == "CODE_INVALID"
    reply = post(client, "verify-email", {"email": EMAIL, "code": "123 456", "password": PASSWORD})
    assert reply.get_json()["data"]["signed_in"] is True
    text = reply.get_data(as_text=True)
    assert "at-" not in text and "rt-" not in text and "access_token" not in text and "sb-" not in text
    cookie = reply.headers.get("Set-Cookie", "")
    assert cookie.startswith(COOKIE + "=") and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    path = tmp_path / "proj" / ".plovane" / auth_bridge.SESSIONS_FILE
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    stored = json.loads(path.read_text())
    assert len(stored) == 1 and next(iter(stored.values()))["access_token"].startswith("at-")
    assert client.get_cookie(COOKIE).value not in path.read_text()  # only its hash is kept
    assert {c[2] for c in fake.config["calls"]} == {auth_bridge.DEFAULT_APP_ID}


# Input: tmp_path (Path)
# Output: None
# Processing: Login with OTP: password, then the code; the challenge stays in a server flow; wrong and expired codes say so.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_login_with_otp(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    signed_up(client, fake)
    post(client, "logout")
    fake.config["otp"] = True
    reply = post(client, "login", {"email": EMAIL, "password": PASSWORD})
    data = reply.get_json()["data"]
    assert data == {"signed_in": False, "next": "otp", "email": EMAIL}
    assert "ch-" not in reply.get_data(as_text=True) and FLOW_COOKIE in reply.headers.get("Set-Cookie", "")
    assert post(client, "resend", {"step": "otp"}).get_json()["data"] == {"sent": True}
    wrong = post(client, "verify-otp", {"code": "000000"})
    assert wrong.status_code == 401 and wrong.get_json()["error"]["code"] == "CODE_INVALID"
    assert post(client, "verify-otp", {"code": SIGNIN_CODE}).get_json()["data"]["signed_in"] is True
    assert client.get("/api/v1/whiteboard/me").get_json()["data"]["user"]["email"] == EMAIL
    other = app.test_client()
    expired = post(other, "verify-otp", {"code": SIGNIN_CODE})  # no flow: took too long / new browser
    assert expired.status_code == 401 and expired.get_json()["error"]["code"] == "CODE_EXPIRED"


# Input: tmp_path (Path)
# Output: None
# Processing: Login errors become clear codes: wrong password, no account, taken email, weak password, rate limit, service down.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_login_and_register_errors(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    signed_up(client, fake)
    post(client, "logout")
    wrong = post(client, "login", {"email": EMAIL, "password": "not it at all"})
    assert wrong.status_code == 401 and wrong.get_json()["error"]["code"] == "WRONG_PASSWORD"
    missing = post(client, "login", {"email": "nobody@example.com", "password": PASSWORD})
    assert missing.get_json()["error"]["code"] == "ACCOUNT_NOT_FOUND"
    taken = post(client, "register", {"email": EMAIL, "password": PASSWORD})
    assert taken.status_code == 409 and taken.get_json()["error"]["code"] == "EMAIL_TAKEN"
    weak = post(client, "register", {"email": "b@example.com", "password": "short"})
    assert weak.get_json()["error"]["code"] == "WEAK_PASSWORD"
    fake.config["down"] = True
    down = post(client, "login", {"email": EMAIL, "password": PASSWORD})
    assert down.status_code == 502 and down.get_json()["error"]["code"] == "SERVICE_UNREACHABLE"
    assert friendly_error(429, {"error": "rate_limited", "message": "Too many requests"}, "login")[0] == "RATE_LIMITED"
    assert friendly_error(401, {"error": "unauthorized", "message": "Account is inactive"}, "login")[0] == "ACCOUNT_INACTIVE"
    assert friendly_error(401, {"error": {"message": "OTP challenge expired"}}, "otp")[0] == "CODE_EXPIRED"


# Input: tmp_path (Path)
# Output: None
# Processing: A login that comes back unverified goes to the code step (a new code sent) instead of the board.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_unverified_login_asks_for_code(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    post(client, "register", {"email": EMAIL, "password": PASSWORD})
    reply = post(client, "login", {"email": EMAIL, "password": PASSWORD}).get_json()["data"]
    assert reply == {"signed_in": False, "next": "verify", "email": EMAIL, "reason": "unverified"}
    assert fake.config["calls"][-1][0] == "resend-verification"
    assert client.get("/api/v1/whiteboard/me").get_json()["data"]["user"] is None


# Input: tmp_path (Path)
# Output: None
# Processing: Forgot sends the email request; the reset page is served; a good token resets, an old one says the link expired.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_forgot_and_reset(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    signed_up(client, fake)
    post(client, "logout")
    assert post(client, "forgot-password", {"email": EMAIL}).get_json()["data"] == {"sent": True}
    assert 'id="auth-root"' in client.get(f"/reset-password/{RESET_TOKEN}").get_data(as_text=True)
    old = post(client, "reset-password", {"token": "used", "password": "brand new pass"})
    assert old.status_code == 401 and old.get_json()["error"]["code"] == "LINK_EXPIRED"
    assert post(client, "reset-password", {"token": RESET_TOKEN, "password": "brand new pass"}).get_json()["ok"]
    assert post(client, "login", {"email": EMAIL, "password": "brand new pass"}).get_json()["data"]["signed_in"]


# Input: tmp_path (Path)
# Output: None
# Processing: Sign-out ends the session here and at the service and clears the cookie; the page asks to sign in again.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_sign_out(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    signed_up(client, fake)
    reply = post(client, "logout")
    assert reply.get_json()["data"] == {"signed_in": False}
    assert fake.config["calls"][-1][0] == "logout" and fake.config["calls"][-1][1]["session_id"].startswith("sess-")
    assert client.get_cookie(COOKIE) is None
    assert client.get("/api/v1/whiteboard/me").get_json()["data"]["user"] is None
    assert PERSON not in client.get("/whiteboard").get_data(as_text=True)


# Input: tmp_path (Path)
# Output: None
# Processing: Bearer checks are unchanged: no token is refused, the person token works, agents stay out of person-only routes.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_person_and_agent_tokens_still_checked(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    signed_up(client, fake)
    assert client.get("/api/v1/whiteboard/board").status_code == 401  # the cookie alone is not the token
    person = {"Authorization": f"Bearer {PERSON}"}
    assert client.get("/api/v1/whiteboard/board", headers=person).status_code == 200
    agent = client.post("/api/v1/whiteboard/agents/helper/token", headers=person).get_json()["data"]["token"]
    refused = client.post("/api/v1/whiteboard/agents/other/token", headers={"Authorization": f"Bearer {agent}"})
    assert refused.status_code == 403


# Input: tmp_path (Path)
# Output: None
# Processing: current_user() gives the browser's user, else the last person signed in to this server; None in local mode.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_current_user_helper(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    with app.test_request_context("/api/v1/whiteboard/board"):
        assert auth_bridge.current_user() is None
    signed_up(client, fake)
    cookie = client.get_cookie(COOKIE).value
    with app.test_request_context("/x", headers={"Cookie": f"{COOKIE}={cookie}"}):
        user = auth_bridge.current_user()
        assert user["email"] == EMAIL and user["id"].startswith("user-")
        assert auth_bridge.current_access_token().startswith("at-")
        assert auth_bridge.current_supabase_jwt().startswith("sb-")
    with app.test_request_context("/x"):  # an agent or the CLI: no cookie
        assert auth_bridge.current_user()["email"] == EMAIL
    app.config["plovane_accounts"].mode = "local"
    with app.test_request_context("/x", headers={"Cookie": f"{COOKIE}={cookie}"}):
        assert auth_bridge.current_user() is None


# Input: tmp_path (Path)
# Output: None
# Processing: An access token that has run out is refreshed through the service and stored.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_access_token_refresh(tmp_path: Path) -> None:
    clock = [1000.0]
    fake = create_fake()
    accounts = Accounts(tmp_path, mode="accounts", origin="http://f", transport=transport_for(fake), clock=lambda: clock[0])
    cookie = accounts.start_session({"user": {"id": "u1", "email": EMAIL}, "session_id": "s",
                                     "tokens": {"access_token": "at-old", "refresh_token": "rt-old",
                                                "access_token_expires_in": 60}})
    key = auth_bridge.digest(cookie)
    assert accounts.access_token(key) == "at-old"
    clock[0] += 120
    assert accounts.access_token(key) == "at-refreshed"
    assert accounts.supabase_token(key) == "sb-refreshed"
    assert accounts.session(cookie)["refresh_token"] == "rt-refreshed"
    clock[0] += auth_bridge.SESSION_DAYS * 86400
    assert accounts.session(cookie) is None


# Input: tmp_path (Path)
# Output: None
# Processing: Local mode (the default): the board opens as before, the sign-in routes are off, /me says local.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_local_mode_keeps_board_open(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path, mode="local")
    assert PERSON in client.get("/whiteboard").get_data(as_text=True)
    assert client.get("/api/v1/whiteboard/me").get_json()["data"] == {"mode": "local", "user": None}
    assert post(client, "login", {"email": EMAIL, "password": PASSWORD}).status_code == 404
    assert fake.config["calls"] == []
    assert mode_from_env({}) == "local"
    assert mode_from_env({"PLOVANE_AUTH_ORIGIN": "http://127.0.0.1:8000"}) == "accounts"
    assert mode_from_env({"PLOVANE_AUTH_ORIGIN": "http://x", "PLOVANE_AUTH_MODE": "local"}) == "local"


# Input: tmp_path (Path)
# Output: None
# Processing: Sign-in posts from another site's page or as a plain form are refused.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_cross_site_posts_refused(tmp_path: Path) -> None:
    app, client, fake = board(tmp_path)
    evil = client.post("/api/v1/whiteboard/auth/login", json={"email": EMAIL, "password": PASSWORD},
                       headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    form = client.post("/api/v1/whiteboard/auth/login", data={"email": EMAIL, "password": PASSWORD})
    assert form.status_code == 415
    assert fake.config["calls"] == []


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: The origin and mode come from the environment; the app id defaults to the desktop app's.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_settings_from_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLOVANE_AUTH_ORIGIN", "http://auth.test:9000/")
    monkeypatch.delenv("PLOVANE_AUTH_MODE", raising=False)
    monkeypatch.delenv("PLOVANE_AUTH_APP_ID", raising=False)
    accounts = Accounts(tmp_path)
    assert accounts.enabled and accounts.origin == "http://auth.test:9000"
    assert accounts.app_id == auth_bridge.DEFAULT_APP_ID


# Input: client (FlaskClient), path (str)
# Output: int
# Processing: The status of a GET without any bearer token (the event stream is closed unread).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def status_without_token(client, path: str) -> int:
    response = client.get(path)
    status = response.status_code
    response.close()
    return status


# Input: tmp_path (Path)
# Output: None
# Processing: The page sets an httpOnly events cookie that opens only GET /events (no ?token=); sign-out closes it in accounts mode.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_events_cookie_replaces_query_token(tmp_path: Path) -> None:
    from backend.whiteboard.server import EVENTS_COOKIE, EVENTS_PATH

    app, client, fake = board(tmp_path, mode="local")
    assert status_without_token(client, EVENTS_PATH) == 401  # no page loaded yet: no cookie
    page = client.get("/whiteboard")
    header = next(h for h in page.headers.getlist("Set-Cookie") if h.startswith(EVENTS_COOKIE + "="))
    assert "HttpOnly" in header and "SameSite=Strict" in header and f"Path={EVENTS_PATH}" in header
    assert PERSON not in header  # an HMAC of the person token, never the token itself
    assert status_without_token(client, EVENTS_PATH) == 200
    assert status_without_token(client, EVENTS_PATH + "/recent") == 200
    assert client.get("/api/v1/whiteboard/board").status_code == 401  # the cookie opens the stream only
    value = header.split(";", 1)[0].split("=", 1)[1]
    assert client.get("/api/v1/whiteboard/board", headers={"Authorization": f"Bearer {value}"}).status_code == 401
    other = app.test_client()
    other.set_cookie(EVENTS_COOKIE, "forged", path=EVENTS_PATH)
    assert status_without_token(other, EVENTS_PATH) == 401
    assert status_without_token(other, f"{EVENTS_PATH}?token={PERSON}") == 200  # other-origin pages still work

    app, client, fake = board(tmp_path / "accounts")
    signed_up(client, fake)
    client.get("/whiteboard")
    assert status_without_token(client, EVENTS_PATH) == 200
    post(client, "logout")
    assert status_without_token(client, EVENTS_PATH) == 401


# Input: none
# Output: None
# Processing: The werkzeug access log line of a ?token= or reset-link request shows [redacted], not the token.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_request_log_redacts_tokens() -> None:
    import logging

    from backend.whiteboard.server import RedactTokens, install_log_redaction, redact_url_secrets

    install_log_redaction()
    install_log_redaction()
    logger = logging.getLogger("werkzeug")
    assert sum(isinstance(f, RedactTokens) for f in logger.filters) == 1
    secret = "s3cr3t-person-token"
    record = logger.makeRecord("werkzeug", logging.INFO, __file__, 1, '127.0.0.1 - - [x] "%s" %s %s',
                               (f"GET /api/v1/whiteboard/events?after=4&token={secret} HTTP/1.1", "200", "-"), None)
    for f in logger.filters:
        f.filter(record)
    line = record.getMessage()
    assert secret not in line and "token=[redacted]" in line and "after=4" in line
    assert redact_url_secrets("GET /reset-password/abc.def HTTP/1.1") == "GET /reset-password/[redacted] HTTP/1.1"
    assert redact_url_secrets("GET /x?a=1&access_token=zzz&b=2") == "GET /x?a=1&access_token=[redacted]&b=2"
    assert redact_url_secrets("GET /api/v1/whiteboard/board HTTP/1.1") == "GET /api/v1/whiteboard/board HTTP/1.1"
