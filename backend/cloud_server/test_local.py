"""Localhost test server for the admin dashboard.

Starts a minimal Flask server with the AdminStore (SQLite) and serves
the admin frontend. No Supabase, no recommender, no external services.

Database is the only source of truth: admin emails + password hashes live
in the SQLite database, and /v1/admin/* endpoints verify against it directly.

Run:
    python backend/cloud_server/test_local.py

Then open: http://127.0.0.1:8500/admin
Login:     Yash02826@gmail.com / IAMABILLIONAIREYOUCANTSTOPME
"""

from __future__ import annotations

from pathlib import Path

from backend.cloud_server.admin_auth import AdminStore
from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parents[2]
ADMIN_DIR = ROOT / "frontend" / "landing" / "admin"


def create_app() -> Flask:
    app = Flask("plovane-admin-test")
    admin_store = AdminStore(path="/tmp/plovane_admin_test.sqlite")

    @app.post("/v1/admin/login")
    def admin_login():
        raw = request.get_json(silent=True)
        if not isinstance(raw, dict):
            return jsonify({"error": {"code": "INVALID_REQUEST", "message": "send a JSON object"}}), 400
        for field in ("email", "password"):
            if not isinstance(raw.get(field), str) or not raw[field]:
                return jsonify({"error": {"code": "INVALID_REQUEST", "message": f"{field} is required"}}), 400
        try:
            reply = admin_store.login(raw["email"], raw["password"])
        except ValueError as exc:
            return jsonify({"error": {"code": "UNAUTHENTICATED", "message": str(exc)}}), 401
        return jsonify(reply), 200

    @app.get("/v1/admin/verify")
    def admin_verify():
        auth = request.headers.get("Authorization", "")
        parts = auth.split(None, 1)
        token = parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else None
        admin_id = admin_store.verify(token) if token else None
        if admin_id is None:
            return jsonify({"error": {"code": "UNAUTHENTICATED", "message": "invalid or expired session"}}), 401
        return jsonify({"admin_id": admin_id, "authenticated": True}), 200

    @app.post("/v1/admin/logout")
    def admin_logout():
        auth = request.headers.get("Authorization", "")
        parts = auth.split(None, 1)
        token = parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else None
        if token:
            admin_store.logout(token)
        return jsonify({"ok": True}), 200

    @app.get("/v1/admin/admins")
    def admin_list():
        auth = request.headers.get("Authorization", "")
        parts = auth.split(None, 1)
        token = parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else None
        if admin_store.verify(token) is None:
            return jsonify({"error": {"code": "UNAUTHENTICATED", "message": "invalid or expired session"}}), 401
        return jsonify({"admins": admin_store.list_admins()}), 200

    @app.get("/v1/admin/applications")
    def admin_applications():
        auth = request.headers.get("Authorization", "")
        parts = auth.split(None, 1)
        token = parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else None
        if admin_store.verify(token) is None:
            return jsonify({"error": {"code": "UNAUTHENTICATED", "message": "invalid or expired session"}}), 401
        apps = admin_store.list_applications()
        return jsonify({"data": apps, "error": None}), 200

    @app.patch("/v1/admin/applications/<app_id>/status")
    def admin_app_status(app_id):
        auth = request.headers.get("Authorization", "")
        parts = auth.split(None, 1)
        token = parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else None
        if admin_store.verify(token) is None:
            return jsonify({"error": {"code": "UNAUTHENTICATED", "message": "invalid or expired session"}}), 401
        raw = request.get_json(silent=True)
        if not isinstance(raw, dict) or "status" not in raw:
            return jsonify({"error": {"code": "INVALID_REQUEST", "message": "status is required"}}), 400
        conn = admin_store._db()
        row = conn.execute("SELECT id FROM beta_applications WHERE id = ?", (app_id,)).fetchone()
        if row is None:
            return jsonify({"error": {"code": "NOT_FOUND", "message": "application not found"}}), 404
        conn.execute("UPDATE beta_applications SET status = ? WHERE id = ?", (raw["status"], app_id))
        return jsonify({"ok": True, "id": app_id, "status": raw["status"]}), 200

    @app.get("/admin")
    def admin_index():
        return send_from_directory(ADMIN_DIR, "index.html")

    @app.get("/admin/<path:filename>")
    def admin_assets(filename):
        return send_from_directory(ADMIN_DIR, filename)

    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True})

    return app


def main() -> None:
    app = create_app()
    print("=" * 50)
    print("Plovane Admin Test Server")
    print("=" * 50)
    print("URL:      http://127.0.0.1:8500/admin")
    print("Email:    Yash02826@gmail.com")
    print("Password: IAMABILLIONAIREYOUCANTSTOPME")
    print("DB:       /tmp/plovane_admin_test.sqlite (only source of truth)")
    print("=" * 50)
    app.run(host="127.0.0.1", port=8500, debug=True)


if __name__ == "__main__":
    main()
