import os
import sqlite3
import threading
from contextlib import contextmanager

DATA_DIR = os.environ.get("DATA_DIR", "/data")
DB_PATH = os.path.join(DATA_DIR, "legotracker.db")
IMAGE_DIR = os.path.join(DATA_DIR, "images")

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS sets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    set_number TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    theme TEXT DEFAULT '',
    subtheme TEXT DEFAULT '',
    pieces INTEGER,
    minifigs INTEGER,
    rrp REAL,
    paid REAL,
    value_new REAL,
    value_used REAL,
    value_override REAL,
    value_source TEXT,
    value_updated TEXT,
    year INTEGER,
    retired INTEGER,
    status TEXT NOT NULL DEFAULT 'displayed',
    bags REAL,
    notes TEXT DEFAULT '',
    image_url TEXT DEFAULT '',
    added TEXT
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    color TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS set_tags (
    set_id INTEGER NOT NULL REFERENCES sets(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (set_id, tag_id)
);
CREATE TABLE IF NOT EXISTS value_history (
    set_id INTEGER NOT NULL REFERENCES sets(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    value_new REAL,
    value_used REAL,
    PRIMARY KEY (set_id, date)
);
CREATE TABLE IF NOT EXISTS collection_history (
    date TEXT PRIMARY KEY,
    total_value REAL,
    total_spent REAL,
    set_count INTEGER
);
"""

# Simple forward-only migrations: (version, sql)
MIGRATIONS: list[tuple[int, str]] = [
    (1, "ALTER TABLE sets ADD COLUMN info TEXT DEFAULT '{}'"),
    (2, "ALTER TABLE sets ADD COLUMN acquired TEXT"),
    (3, "ALTER TABLE collection_history ADD COLUMN estimated INTEGER DEFAULT 0"),
]


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


_conn: sqlite3.Connection | None = None


def init():
    global _conn
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(IMAGE_DIR, exist_ok=True)
    _conn = connect()
    with _lock:
        _conn.executescript(SCHEMA)
        ver = _conn.execute("PRAGMA user_version").fetchone()[0]
        for v, sql in MIGRATIONS:
            if v > ver:
                _conn.executescript(sql)
                _conn.execute(f"PRAGMA user_version = {v}")
        _conn.commit()


@contextmanager
def tx():
    with _lock:
        try:
            yield _conn
            _conn.commit()
        except Exception:
            _conn.rollback()
            raise


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def q1(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def get_setting(key, default=None):
    r = q1("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r and r["value"] is not None else default


def set_setting(key, value):
    with tx() as c:
        c.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, None if value is None else str(value)),
        )
