from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS questions (
 question_id TEXT PRIMARY KEY, question_text TEXT NOT NULL, question_hash TEXT NOT NULL UNIQUE,
 company TEXT, role TEXT, tags_json TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL,
 confidence REAL NOT NULL DEFAULT 0, review_reason TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 answer_count INTEGER NOT NULL DEFAULT 0, last_answered_at TEXT
);
CREATE TABLE IF NOT EXISTS sources (
 source_id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES questions(question_id),
 source_type TEXT NOT NULL, source_url TEXT, source_excerpt TEXT, event_id TEXT NOT NULL UNIQUE,
 captured_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
 attempt_id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES questions(question_id),
 session_id TEXT NOT NULL UNIQUE, user_id_hash TEXT NOT NULL, answer_text TEXT NOT NULL,
 answered_at TEXT NOT NULL, grading_status TEXT NOT NULL, rubric_version TEXT NOT NULL,
 dimension_scores_json TEXT, total_score REAL, feedback TEXT, improvements_json TEXT,
 graded_at TEXT, grading_error_code TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
 session_id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES questions(question_id),
 local_day TEXT NOT NULL, status TEXT NOT NULL, sent_at TEXT NOT NULL,
 expires_at TEXT NOT NULL, recipient_id TEXT NOT NULL, UNIQUE(recipient_id,local_day)
);
CREATE TABLE IF NOT EXISTS app_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inbound_events (
 event_id TEXT PRIMARY KEY, sender_id TEXT NOT NULL, message_type TEXT NOT NULL,
 content_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
 last_error TEXT, received_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS inbound_status_idx ON inbound_events(status, received_at);
CREATE INDEX IF NOT EXISTS questions_status_idx ON questions(status, created_at);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: str):
        # A plain SQLite :memory: database belongs to one connection. Use a
        # named shared-cache database so this class can safely open short-lived
        # connections while preserving its schema and data.
        self.path = f"file:dailypm-{uuid.uuid4().hex}?mode=memory&cache=shared" if path == ":memory:" else path
        self._uri = path == ":memory:"
        if path != ":memory:":
            Path(path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._memory_anchor = sqlite3.connect(self.path, uri=True) if self._uri else None
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            conn.execute("CREATE INDEX IF NOT EXISTS sessions_recipient_status_idx ON sessions(recipient_id,status,expires_at)")
            conn.execute("CREATE TABLE IF NOT EXISTS mirror_jobs(job_id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,object_id TEXT NOT NULL,payload_json TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'queued',attempts INTEGER NOT NULL DEFAULT 0,last_error TEXT,updated_at TEXT NOT NULL,UNIQUE(kind,object_id))")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level="IMMEDIATE", uri=self._uri)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def set_state(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO app_state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def get_state(self, key: str) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM app_state WHERE key=?", (key,)).fetchone()
            return row[0] if row else None

    def enqueue_event(self, event_id: str, sender_id: str, message_type: str, content: dict) -> bool:
        now = now_iso()
        with self.connect() as conn:
            cur = conn.execute("INSERT OR IGNORE INTO inbound_events(event_id,sender_id,message_type,content_json,status,received_at,updated_at) VALUES(?,?,?,?,?,?,?)", (event_id,sender_id,message_type,json.dumps(content,ensure_ascii=False),"queued",now,now))
            return cur.rowcount == 1

    def claim_events(self, limit: int = 20) -> list[sqlite3.Row]:
        with self.connect() as conn:
            conn.execute("UPDATE inbound_events SET status=CASE WHEN attempts>=8 THEN 'failed' ELSE 'retry' END,updated_at=? WHERE status='processing'",(now_iso(),))
            rows = conn.execute("SELECT * FROM inbound_events WHERE status IN ('queued','retry') AND attempts < 8 ORDER BY received_at LIMIT ?", (limit,)).fetchall()
            for row in rows:
                conn.execute("UPDATE inbound_events SET status='processing',attempts=attempts+1,updated_at=? WHERE event_id=?", (now_iso(),row['event_id']))
            return rows

    def finish_event(self, event_id: str, error: str | None = None) -> None:
        with self.connect() as conn:
            if error:
                conn.execute("UPDATE inbound_events SET status=CASE WHEN attempts>=8 THEN 'failed' ELSE 'retry' END,last_error=?,updated_at=? WHERE event_id=?", (error,now_iso(),event_id))
            else:
                conn.execute("UPDATE inbound_events SET status='done',last_error=NULL,updated_at=? WHERE event_id=?", (now_iso(),event_id))
