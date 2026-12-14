"""AidBridge database layer.

SQLite is used for local development and is created automatically, so nobody
has to make tables by hand. Set AIDBRIDGE_DB to another path (or a PostgreSQL
DSN later) to move the data. All writes use parameters, so SQL injection is
not possible.
"""
import json
import os
import sqlite3
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("AIDBRIDGE_DB") or (BACKEND_DIR / "aidbridge.db"))
UPLOAD_DIR = Path(os.getenv("AIDBRIDGE_UPLOADS") or (BACKEND_DIR / "uploads"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'citizen',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    data TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS consents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    granted_at TEXT NOT NULL,
    UNIQUE(user_id, kind)
);
CREATE TABLE IF NOT EXISTS schemes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    benefits TEXT NOT NULL DEFAULT '',
    eligibility TEXT NOT NULL DEFAULT '',
    documents TEXT NOT NULL DEFAULT '',
    application_process TEXT NOT NULL DEFAULT '',
    apply_url TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    official INTEGER NOT NULL DEFAULT 0,
    jurisdiction TEXT NOT NULL DEFAULT '',
    education_level TEXT NOT NULL DEFAULT '',
    criteria TEXT NOT NULL DEFAULT '{}',
    opening_date TEXT,
    closing_date TEXT,
    deadline_source TEXT NOT NULL DEFAULT '',
    deadline_verified_at TEXT,
    verification_status TEXT NOT NULL DEFAULT 'needs_verification',
    verification_note TEXT NOT NULL DEFAULT '',
    verified_at TEXT,
    duplicate_group TEXT NOT NULL DEFAULT '',
    source_status TEXT NOT NULL DEFAULT 'pending',
    last_checked_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schemes_name ON schemes(name);
CREATE TABLE IF NOT EXISTS scheme_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scheme_id INTEGER NOT NULL REFERENCES schemes(id) ON DELETE CASCADE,
    field TEXT NOT NULL,
    expected TEXT NOT NULL,
    mandatory INTEGER NOT NULL DEFAULT 1,
    quote TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    retrieved_at TEXT NOT NULL,
    verified_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_scheme_rules_scheme ON scheme_rules(scheme_id);
CREATE TABLE IF NOT EXISTS scheme_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scheme_id INTEGER NOT NULL REFERENCES schemes(id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT '',
    change TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS saved_schemes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scheme_id INTEGER NOT NULL REFERENCES schemes(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, scheme_id)
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    mime TEXT NOT NULL,
    size INTEGER NOT NULL,
    doc_type TEXT NOT NULL DEFAULT 'other',
    doc_type_label TEXT NOT NULL DEFAULT '',
    extracted TEXT NOT NULL DEFAULT '{}',
    confidence REAL NOT NULL DEFAULT 0,
    method TEXT NOT NULL DEFAULT '',
    review_status TEXT NOT NULL DEFAULT 'needs_review',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scheme_id INTEGER REFERENCES schemes(id) ON DELETE SET NULL,
    scheme_name TEXT NOT NULL DEFAULT '',
    reference_no TEXT NOT NULL DEFAULT '',
    submitted_on TEXT,
    status TEXT NOT NULL DEFAULT 'submitted',
    status_source TEXT NOT NULL DEFAULT 'user_reported',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'info',
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL,
    user_id INTEGER,
    agent TEXT NOT NULL,
    task TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    retries INTEGER NOT NULL DEFAULT 0,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_runs_request ON agent_runs(request_id);
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scheme_id INTEGER REFERENCES schemes(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    ok INTEGER NOT NULL DEFAULT 0,
    status_code INTEGER,
    checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS translations (
    source_hash TEXT NOT NULL,
    lang TEXT NOT NULL,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    PRIMARY KEY (source_hash, lang)
);
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db():
    """Create every table and folder. Safe to call on each start."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.executescript(SCHEMA)
        _migrate(db)
        db.execute("INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('version', '2')")
    return DB_PATH


def _migrate(conn):
    """Add columns that a database made by an older version does not have."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(schemes)")}
    for name, ddl in (("source_status", "TEXT NOT NULL DEFAULT 'pending'"),
                      ("last_checked_at", "TEXT")):
        if name not in columns:
            conn.execute(f"ALTER TABLE schemes ADD COLUMN {name} {ddl}")


@contextmanager
def connect():
    """One connection per call. Commits on success, rolls back on error."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query(sql, params=()):
    with connect() as db:
        return [dict(r) for r in db.execute(sql, params).fetchall()]


def one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql, params=()):
    with connect() as db:
        cur = db.execute(sql, params)
        return cur.lastrowid


def load_json(text, default):
    try:
        value = json.loads(text) if text else default
        return value if isinstance(value, type(default)) else default
    except (TypeError, ValueError):
        return default


def audit(user_id, action, target=""):
    execute("INSERT INTO audit_logs (user_id, action, target, created_at) VALUES (?, ?, ?, ?)",
            (user_id, action, target, now()))


def notify(user_id, title, body="", kind="info"):
    execute("INSERT INTO notifications (user_id, kind, title, body, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, kind, title, body, now()))


# ---------- Local secret (never committed) ----------
SECRET_FILE = BACKEND_DIR / ".aidbridge-secret"


def local_secret():
    """Read or create the token signing secret. Never printed, never committed."""
    value = os.getenv("AIDBRIDGE_SECRET")
    if value:
        return value
    env_file = BACKEND_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("AIDBRIDGE_SECRET="):
                value = line.split("=", 1)[1].strip()
                if value:
                    return value
    if SECRET_FILE.exists():
        saved = SECRET_FILE.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    value = secrets.token_urlsafe(48)
    SECRET_FILE.write_text(value, encoding="utf-8")
    return value
