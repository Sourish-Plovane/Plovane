"""A stand-in for the Plovane account service (plovane-auth-deploy), for tests.

Answers the /api/v1/auth routes the whiteboard's sign-in uses, with the same
shapes and error bodies ({error: "<code>", message}) as the real service,
keeps users in memory and sends no email: the codes are fixed.

    sign-up code (verify-email)   123456
    sign-in code (verify-otp)     654321      only when otp=True
    reset link token              reset-ok    any other token is expired

Run on its own for browser tests:
    python backend/whiteboard/tests/fake_auth_service.py --port 8749 [--otp]
"""

from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from flask import Flask, jsonify, request

SIGNUP_CODE = "123456"
SIGNIN_CODE = "654321"
RESET_TOKEN = "reset-ok"
APP_ID = "HstO3jPPl0KyVB5hx0GEBW16ksVo_KTW"


# Input: otp (bool)
# Output: Flask
# Processing: Build the fake service; app.config["calls"] records every (route, body, X-App-Id) it was sent.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def create_fake(otp: bool = False) -> Flask:
    app = Flask("fake-plovane-auth")
    users: dict[str, dict[str, Any]] = {}
    challenges: dict[str, str] = {}
    app.config.update(calls=[], users=users, otp=otp, down=False)

    # Input: error (str), message (str), status (int)
    # Output: tuple
    # Processing: The service's error body.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def err(error: str, message: str, status: int):
        return jsonify({"error": error, "message": message, "details": None}), status

    # Input: user (dict[str, Any])
    # Output: dict[str, Any]
    # Processing: A login answer with fresh tokens.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def tokens(user: dict[str, Any]) -> dict[str, Any]:
        return {"user": {"id": user["id"], "email": user["email"], "is_verified": user["verified"], "is_active": True,
                         "created_at": None},
                "tokens": {"access_token": "at-" + secrets.token_hex(8), "refresh_token": "rt-" + secrets.token_hex(8),
                           "access_token_expires_in": 900, "supabase_jwt": "sb-" + secrets.token_hex(8)},
                "session_id": "sess-" + secrets.token_hex(4), "email_verification_required": not user["verified"]}

    # Input: none
    # Output: tuple | None
    # Processing: Record the call; refuse a wrong app id like the real service does.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.before_request
    def record():
        if request.path.startswith("/_test/"):
            return None
        app.config["calls"].append((request.path.rsplit("/", 1)[-1], request.get_json(silent=True) or {},
                                    request.headers.get("X-App-Id")))
        if request.headers.get("X-App-Id") != APP_ID:
            return err("not_found", "Application not found or inactive", 404)
        return None

    # Input: none
    # Output: tuple
    # Processing: Make an unverified account.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/register")
    def register():
        body = request.get_json(silent=True) or {}
        email, password = str(body.get("email", "")).strip().lower(), str(body.get("password", ""))
        if "@" not in email:
            return err("validation_error", "Invalid request body", 400)
        if len(password) < 8:
            return err("validation_error", "Password must be at least 8 characters", 400)
        if email in users:
            return err("conflict", "Email already registered", 409)
        users[email] = {"id": "user-" + secrets.token_hex(4), "email": email, "password": password, "verified": False}
        return jsonify({"user": {"id": users[email]["id"], "email": email}, "email_verification_required": True}), 201

    # Input: none
    # Output: tuple
    # Processing: Check the password; tokens, or an OTP challenge when otp is on.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/login")
    def login():
        body = request.get_json(silent=True) or {}
        user = users.get(str(body.get("email", "")).strip().lower())
        if user is None:
            return err("account_not_found", "No account found with this email address", 401)
        if user["password"] != body.get("password"):
            return err("unauthorized", "Invalid password", 401)
        if app.config["otp"]:
            challenge = "ch-" + secrets.token_hex(8)
            challenges[challenge] = user["email"]
            return jsonify({"otp_required": True, "challenge": challenge}), 200
        return jsonify(tokens(user)), 200

    # Input: none
    # Output: tuple
    # Processing: Confirm the email with the sign-up code; with the password, sign in too (no OTP, like the service).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/verify-email")
    def verify_email():
        body = request.get_json(silent=True) or {}
        user = users.get(str(body.get("email", "")).strip().lower())
        if user is None or body.get("token") != SIGNUP_CODE:
            return err("unauthorized", "Invalid or expired verification code", 401)
        user["verified"] = True
        if body.get("password") == user["password"]:
            return jsonify({"message": "Email verified", **tokens(user)}), 200
        return jsonify({"message": "Email verified"}), 200

    # Input: none
    # Output: tuple
    # Processing: Finish an OTP sign-in.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/verify-otp")
    def verify_otp():
        body = request.get_json(silent=True) or {}
        email = challenges.get(str(body.get("challenge", "")))
        if email is None:
            return err("unauthorized", "OTP challenge expired", 401)
        if body.get("otp_code") != SIGNIN_CODE:
            return err("unauthorized", "Invalid or expired OTP code", 401)
        return jsonify(tokens(users[email])), 200

    # Input: none
    # Output: tuple
    # Processing: Pretend to send a new sign-in code.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/resend-otp")
    def resend_otp():
        if str((request.get_json(silent=True) or {}).get("challenge", "")) not in challenges:
            return err("unauthorized", "OTP challenge expired", 401)
        return jsonify({"message": "A new OTP code has been sent"}), 200

    # Input: none
    # Output: tuple
    # Processing: Pretend to send a new sign-up code.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/resend-verification")
    def resend_verification():
        return jsonify({"message": "If the address needs confirming, a new code has been sent"}), 200

    # Input: none
    # Output: tuple
    # Processing: Pretend to email a reset link.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/forgot-password")
    def forgot_password():
        return jsonify({"message": "If an account exists, a reset link has been sent"}), 200

    # Input: none
    # Output: tuple
    # Processing: Set a new password for the first account when the token is the good one.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/reset-password")
    def reset_password():
        body = request.get_json(silent=True) or {}
        if body.get("token") != RESET_TOKEN:
            return err("unauthorized", "Invalid or expired reset token", 401)
        if len(str(body.get("password", ""))) < 8:
            return err("validation_error", "Password must be at least 8 characters", 400)
        for user in users.values():
            user["password"] = body["password"]
            break
        return jsonify({"message": "Password has been reset"}), 200

    # Input: none
    # Output: tuple
    # Processing: End a session.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/logout")
    def logout():
        return jsonify({"message": "Logged out"}), 200

    # Input: none
    # Output: tuple
    # Processing: New tokens for a refresh token.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/auth/refresh")
    def refresh():
        return jsonify({"tokens": {"access_token": "at-refreshed", "refresh_token": "rt-refreshed",
                                   "access_token_expires_in": 900, "supabase_jwt": "sb-refreshed"}}), 200

    return app


# Input: fake (Flask)
# Output: Callable
# Processing: A transport for auth_bridge.Accounts that calls the fake in-process; status 0 while fake.config["down"].
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def transport_for(fake: Flask):
    client = fake.test_client()

    # Input: method (str), url (str), payload (dict[str, Any]), headers (dict[str, str])
    # Output: tuple[int, dict[str, Any]]
    # Processing: One call into the fake.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def call(method: str, url: str, payload: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, Any]]:
        if fake.config["down"]:
            return 0, {}
        sent = {k: v for k, v in headers.items() if k.lower() != "content-type"}
        reply = client.open(urlparse(url).path, method=method, json=payload, headers=sent)
        return reply.status_code, reply.get_json(silent=True) or {}

    return call


# Input: argv (list[str] | None)
# Output: None
# Processing: Serve the fake on 127.0.0.1 for browser tests.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Fake Plovane account service (no email is sent)")
    parser.add_argument("--port", type=int, default=8749)
    parser.add_argument("--otp", action="store_true", help="ask for a sign-in code after the password")
    args = parser.parse_args(argv)
    fake = create_fake(otp=args.otp)

    # Input: none
    # Output: tuple
    # Processing: Switch sign-in codes on or off while running ({"otp": true}).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @fake.post("/_test/otp")
    def set_otp():
        fake.config["otp"] = bool((request.get_json(silent=True) or {}).get("otp"))
        return jsonify({"otp": fake.config["otp"]}), 200

    print(f"fake auth service on http://127.0.0.1:{args.port}", flush=True)
    fake.run(host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    main()
