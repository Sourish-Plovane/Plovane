"""Admin authentication: database is the only source of truth.

The ``admins`` table (email + password_hash) is the sole authority on who
can access the dashboard. No Supabase Auth, no external identity providers,
no magic links. Verify by querying the DB directly.

Every admin shares one common password, stored as a PBKDF2 hash.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any, Optional


# The single shared password every admin uses.
COMMON_PASSWORD = "IAMABILLIONAIREYOUCANTSTOPME"
SESSION_TTL = timedelta(hours=24)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _future_iso(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 240000)
    return f"pbkdf2$240000${salt.hex()}${digest.hex()}"


def check_password(password: str, encoded: str) -> bool:
    try:
        scheme, iter_str, salt_hex, digest_hex = encoded.split("$")
    except ValueError:
        return False
    if scheme != "pbkdf2":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt_hex), int(iter_str))
    return hmac.compare_digest(digest.hex(), digest_hex)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS admins (
    admin_id      TEXT PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_sessions (
    session_token TEXT PRIMARY KEY,
    admin_id      TEXT NOT NULL REFERENCES admins(admin_id) ON DELETE CASCADE,
    expires_at    TEXT NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS beta_applications (
    id            TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL,
    company       TEXT NOT NULL,
    role          TEXT NOT NULL,
    team_size     TEXT NOT NULL,
    country       TEXT,
    projects      TEXT NOT NULL,
    links         TEXT,
    tools         TEXT NOT NULL DEFAULT '[]',
    plans         TEXT,
    source        TEXT,
    status        TEXT NOT NULL DEFAULT 'new'
);

CREATE INDEX IF NOT EXISTS admin_sessions_admin ON admin_sessions(admin_id);
CREATE INDEX IF NOT EXISTS admin_sessions_expires ON admin_sessions(expires_at);
CREATE INDEX IF NOT EXISTS beta_applications_created_at ON beta_applications(created_at DESC);
"""


class AdminStore:
    """SQLite-backed admin store. Database is the only source of truth."""

    def __init__(self, path: str = ":memory:",
                 ttl: timedelta = SESSION_TTL,
                 clock: Callable[[], datetime] | None = None) -> None:
        self.path = path
        self.ttl = ttl
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._seed_common_admins()

    def _db(self) -> sqlite3.Connection:
        with self._lock:
            if self._conn is None:
                self._conn = sqlite3.connect(self.path, check_same_thread=False,
                                             isolation_level=None)
                self._conn.row_factory = sqlite3.Row
                self._conn.execute("PRAGMA foreign_keys = ON")
                self._conn.executescript(SCHEMA_SQL)
            return self._conn

    def _seed_common_admins(self) -> None:
        """Seed every admin with the shared common password hash."""
        common_hash = hash_password(COMMON_PASSWORD)
        admins = [
            ("you@plovane.com", "owner"),
            ("teammate@plovane.com", None),
            ("yash02826@gmail.com", "admin"),
        ]
        conn = self._db()
        for email, note in admins:
            try:
                conn.execute(
                    "INSERT INTO admins (admin_id, email, password_hash, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    ("adm_" + uuid.uuid4().hex, email, common_hash, _now_iso()),
                )
            except sqlite3.IntegrityError:
                pass  # already seeded
        self._seed_beta_applications()

    def _seed_beta_applications(self) -> None:
        """Seed a few mock beta applications for localhost testing."""
        rows = [
            ("app_001", "2026-12-15T09:00:00Z", "Aarav Sharma", "aarav@example.com",
             "Acme Corp", "Founder", "5", "India",
             "AI-powered lead generation platform", "https://acme.example.com",
             '["Python","React","PostgreSQL"]', "Build a scraper for plovane leads", "website", "new"),
            ("app_002", "2026-12-14T14:30:00Z", "Sourish Patel", "sourish@example.com",
             "TechFlow", "Engineer", "3", "USA",
             "Real-time whiteboard collaboration tool", "https://techflow.example.com",
             '["TypeScript","WebSocket","Canvas"]', "Multi-user sketching with persistence", "referral", "invited"),
            ("app_003", "2026-12-13T11:15:00Z", "Nirmal Panchal", "nirmal@example.com",
             "Plovane Labs", "Admin", "2", "UK",
             "Admin dashboard for beta application review", None,
             '["Flask","SQLite","Supabase"]', "Common-password admin access", "direct", "declined"),
        ]
        conn = self._db()
        existing = conn.execute("SELECT count(*) FROM beta_applications").fetchone()[0]
        if existing > 0:
            return
        for r in rows:
            conn.execute(
                "INSERT INTO beta_applications "
                "(id, created_at, name, email, company, role, team_size, country, "
                "projects, links, tools, plans, source, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", r)

    def list_applications(self) -> list[dict[str, Any]]:
        rows = self._db().execute(
            "SELECT * FROM beta_applications ORDER BY created_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def register(self, email: str, password: str,
                 note: str | None = None) -> dict[str, Any]:
        admin_id = "adm_" + uuid.uuid4().hex
        try:
            self._db().execute(
                "INSERT INTO admins (admin_id, email, password_hash, created_at) "
                "VALUES (?, ?, ?, ?)",
                (admin_id, email.lower(), hash_password(password), _now_iso()),
            )
        except sqlite3.IntegrityError:
            raise ValueError("email is already registered")
        return {"admin_id": admin_id}

    def login(self, email: str, password: str) -> dict[str, Any]:
        row = self._db().execute(
            "SELECT admin_id, password_hash FROM admins WHERE lower(email) = lower(?)",
            (email,),
        ).fetchone()
        if row is None or not check_password(password, row["password_hash"]):
            raise ValueError("invalid email or password")
        token = secrets.token_urlsafe(32)
        expires_at = _future_iso(self.ttl)
        self._db().execute(
            "INSERT INTO admin_sessions "
            "(session_token, admin_id, expires_at, created_at) "
            "VALUES (?, ?, ?, ?)",
            (token, row["admin_id"], expires_at, _now_iso()),
        )
        return {"admin_id": row["admin_id"], "session_token": token,
                "expires_at": expires_at}

    def verify(self, token: str) -> Optional[str]:
        if not isinstance(token, str) or not token:
            return None
        row = self._db().execute(
            "SELECT admin_id, expires_at FROM admin_sessions WHERE session_token = ?",
            (token,),
        ).fetchone()
        if row is None:
            return None
        if row["expires_at"] <= _now_iso():
            return None
        return row["admin_id"]

    def logout(self, token: str) -> None:
        self._db().execute(
            "DELETE FROM admin_sessions WHERE session_token = ?", (token,))

    def list_admins(self) -> list[dict[str, Any]]:
        rows = self._db().execute(
            "SELECT admin_id, email, created_at FROM admins ORDER BY created_at"
        ).fetchall()
        return [dict(r) for r in rows]
