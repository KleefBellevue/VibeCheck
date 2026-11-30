"""Storage. SQLite; the schema maps 1:1 onto PostgreSQL
(swap to SQLAlchemy + Postgres later without changing callers)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "app.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    handle        TEXT PRIMARY KEY,
    did           TEXT,
    display_name  TEXT,
    platform      TEXT NOT NULL DEFAULT 'bluesky',
    followers     INTEGER,
    follows       INTEGER,
    source        TEXT NOT NULL,          -- 'bluesky' | 'demo'
    self_identity TEXT NOT NULL DEFAULT '[]',  -- JSON list, opt-in, own profile only
    fetched_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS posts (
    uri         TEXT PRIMARY KEY,
    handle      TEXT NOT NULL REFERENCES users(handle) ON DELETE CASCADE,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    is_reply    INTEGER NOT NULL DEFAULT 0,
    reply_to    TEXT,
    parent_text TEXT,                     -- the post being replied to (context)
    parent_author TEXT
);
CREATE INDEX IF NOT EXISTS posts_handle ON posts(handle);
"""


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def upsert_user(con, handle, *, did=None, display_name=None, followers=None,
                follows=None, source="bluesky"):
    con.execute(
        """INSERT INTO users (handle, did, display_name, followers, follows, source, fetched_at)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(handle) DO UPDATE SET did=excluded.did,
             display_name=excluded.display_name, followers=excluded.followers,
             follows=excluded.follows, source=excluded.source,
             fetched_at=excluded.fetched_at""",
        (handle, did, display_name, followers, follows, source,
         datetime.now(timezone.utc).isoformat()))


def insert_posts(con, handle, posts):
    con.executemany(
        """INSERT OR REPLACE INTO posts (uri, handle, text, created_at, is_reply,
             reply_to, parent_text, parent_author) VALUES (?,?,?,?,?,?,?,?)""",
        [(p["uri"], handle, p["text"], p["created_at"], int(p["is_reply"]),
          p.get("reply_to"), p.get("parent_text"), p.get("parent_author")) for p in posts])


def set_self_identity(con, handle, groups):
    con.execute("UPDATE users SET self_identity = ? WHERE handle = ?",
                (json.dumps(sorted(set(groups))), handle))


def list_users(con):
    return [dict(r) for r in con.execute(
        """SELECT u.*, COUNT(p.uri) AS n_posts FROM users u
           LEFT JOIN posts p ON p.handle = u.handle
           GROUP BY u.handle ORDER BY u.fetched_at DESC""")]


def get_user(con, handle):
    r = con.execute("SELECT * FROM users WHERE handle = ?", (handle,)).fetchone()
    if not r:
        return None
    u = dict(r)
    u["self_identity"] = json.loads(u["self_identity"] or "[]")
    return u


def get_posts(con, handle):
    return [dict(r, is_reply=bool(r["is_reply"])) for r in con.execute(
        "SELECT * FROM posts WHERE handle = ? ORDER BY created_at", (handle,))]


def real_users_posts(con):
    """Posts grouped by user, excluding demo users (used for the prior)."""
    out = {}
    for r in con.execute("""SELECT p.* FROM posts p JOIN users u ON u.handle = p.handle
                           WHERE u.source != 'demo'"""):
        out.setdefault(r["handle"], []).append(dict(r, is_reply=bool(r["is_reply"])))
    return out


def delete_user(con, handle) -> int:
    n = con.execute("DELETE FROM posts WHERE handle = ?", (handle,)).rowcount
    con.execute("DELETE FROM users WHERE handle = ?", (handle,))
    return n
