"""SQLite persistence: conversations, quizzes, quiz attempts, study activity."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Dict, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, title TEXT NOT NULL, subject TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_conv_user ON conversations(user_id, updated_at DESC);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, role TEXT NOT NULL,
    content TEXT NOT NULL, meta TEXT, created_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id, id);
CREATE TABLE IF NOT EXISTS quizzes (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, subject TEXT, topic TEXT, payload TEXT NOT NULL,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS quiz_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, quiz_id TEXT NOT NULL,
    subject TEXT, topic TEXT, correct INTEGER NOT NULL, total INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_att_user ON quiz_attempts(user_id, created_at);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, kind TEXT NOT NULL,
    subject TEXT, topic TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_act_user ON activity(user_id, created_at);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: str):
        self.path = path
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        try:
            conn.execute('PRAGMA journal_mode=WAL')
        except sqlite3.DatabaseError:
            pass
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ── conversations ──
    def create_conversation(self, user_id: str, title: str, subject: Optional[str]) -> str:
        cid = uuid.uuid4().hex
        with self._conn() as c:
            c.execute('INSERT INTO conversations VALUES (?,?,?,?,?,?)',
                      (cid, user_id, title[:80] or 'New chat', subject, now(), now()))
        return cid

    def conversation_exists(self, user_id: str, cid: str) -> bool:
        with self._conn() as c:
            return c.execute('SELECT 1 FROM conversations WHERE id=? AND user_id=?',
                             (cid, user_id)).fetchone() is not None

    def list_conversations(self, user_id: str, limit: int = 50) -> List[Dict]:
        with self._conn() as c:
            rows = c.execute('SELECT id,title,subject,created_at,updated_at FROM conversations '
                             'WHERE user_id=? ORDER BY updated_at DESC LIMIT ?', (user_id, limit)).fetchall()
        return [dict(r) for r in rows]

    def add_message(self, cid: str, role: str, content: str, meta: Optional[Dict] = None) -> None:
        with self._conn() as c:
            c.execute('INSERT INTO messages(conversation_id,role,content,meta,created_at) VALUES (?,?,?,?,?)',
                      (cid, role, content, json.dumps(meta) if meta else None, now()))
            c.execute('UPDATE conversations SET updated_at=? WHERE id=?', (now(), cid))

    def get_messages(self, user_id: str, cid: str) -> Optional[List[Dict]]:
        if not self.conversation_exists(user_id, cid):
            return None
        with self._conn() as c:
            rows = c.execute('SELECT role,content,meta,created_at FROM messages WHERE conversation_id=? '
                             'ORDER BY id', (cid,)).fetchall()
        return [{'role': r['role'], 'content': r['content'],
                 'meta': json.loads(r['meta']) if r['meta'] else None,
                 'created_at': r['created_at']} for r in rows]

    def delete_conversation(self, user_id: str, cid: str) -> bool:
        with self._conn() as c:
            cur = c.execute('DELETE FROM conversations WHERE id=? AND user_id=?', (cid, user_id))
            return cur.rowcount > 0

    # ── quizzes ──
    def save_quiz(self, user_id: str, subject: str, topic: str, payload: Dict) -> str:
        qid = uuid.uuid4().hex
        with self._conn() as c:
            c.execute('INSERT INTO quizzes VALUES (?,?,?,?,?,?)',
                      (qid, user_id, subject, topic, json.dumps(payload), now()))
        return qid

    def get_quiz(self, user_id: str, qid: str) -> Optional[Dict]:
        with self._conn() as c:
            r = c.execute('SELECT * FROM quizzes WHERE id=? AND user_id=?', (qid, user_id)).fetchone()
        if not r:
            return None
        return {'id': r['id'], 'subject': r['subject'], 'topic': r['topic'],
                'payload': json.loads(r['payload'])}

    def record_attempt(self, user_id: str, quiz_id: str, subject: Optional[str], topic: str,
                       correct: int, total: int) -> None:
        with self._conn() as c:
            c.execute('INSERT INTO quiz_attempts(user_id,quiz_id,subject,topic,correct,total,created_at) '
                      'VALUES (?,?,?,?,?,?,?)', (user_id, quiz_id, subject, topic, correct, total, now()))

    # ── activity ──
    def record_activity(self, user_id: str, kind: str, subject: Optional[str], topic: Optional[str]) -> None:
        with self._conn() as c:
            c.execute('INSERT INTO activity(user_id,kind,subject,topic,created_at) VALUES (?,?,?,?,?)',
                      (user_id, kind, subject, (topic or '')[:120], now()))

    # ── progress queries ──
    def attempts(self, user_id: str) -> List[Dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                'SELECT quiz_id,subject,topic,correct,total,created_at FROM quiz_attempts '
                'WHERE user_id=? ORDER BY id DESC', (user_id,)).fetchall()]

    def activity_rows(self, user_id: str) -> List[Dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                'SELECT kind,subject,topic,created_at FROM activity WHERE user_id=? ORDER BY id DESC',
                (user_id,)).fetchall()]

    def attempt_exists(self, user_id: str, quiz_id: str) -> bool:
        with self._conn() as c:
            return c.execute('SELECT 1 FROM quiz_attempts WHERE user_id=? AND quiz_id=?',
                             (user_id, quiz_id)).fetchone() is not None
