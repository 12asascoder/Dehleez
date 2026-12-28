"""SQLite storage. Only summaries are kept, never audio or transcripts."""
import json
import sqlite3
import time

from . import config

_db: sqlite3.Connection | None = None


def connect() -> sqlite3.Connection:
    global _db
    if _db is None:
        config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _db = sqlite3.connect(config.DB_PATH, isolation_level=None)
        config.DB_PATH.chmod(0o600)
        _db.execute("PRAGMA secure_delete = ON")  # overwrite deleted rows
        _db.execute("""CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL, gate TEXT NOT NULL, summary TEXT NOT NULL)""")
        _db.execute("""CREATE TABLE IF NOT EXISTS tokens (
            hash TEXT PRIMARY KEY, kind TEXT NOT NULL, expires REAL NOT NULL)""")
    return _db


def save_message(gate: str, summary: dict) -> int:
    purge()
    return connect().execute(
        "INSERT INTO messages (created, gate, summary) VALUES (?, ?, ?)",
        (time.time(), gate, json.dumps(summary, ensure_ascii=False))).lastrowid


def add_to_message(message_id: int, **more):
    row = connect().execute("SELECT summary FROM messages WHERE id = ?", (message_id,)).fetchone()
    if row:
        connect().execute("UPDATE messages SET summary = ? WHERE id = ?",
                          (json.dumps(json.loads(row[0]) | more, ensure_ascii=False), message_id))


def message(message_id: int) -> dict | None:
    row = connect().execute("SELECT id, created, gate, summary FROM messages WHERE id = ?", (message_id,)).fetchone()
    return row and {"id": row[0], "created": row[1], "gate": row[2], **json.loads(row[3])}


def clear():
    connect().execute("DELETE FROM messages")


def messages() -> list[dict]:
    purge()
    rows = connect().execute("SELECT id, created, gate, summary FROM messages ORDER BY id")
    return [{"id": i, "created": c, "gate": g, **json.loads(s)} for i, c, g, s in rows]


def purge():
    connect().execute("DELETE FROM messages WHERE created < ?",
                      (time.time() - config.KEEP_HOURS * 3600,))
    connect().execute("DELETE FROM tokens WHERE expires < ?", (time.time(),))
