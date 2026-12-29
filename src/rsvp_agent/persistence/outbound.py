"""Durable demo outbox; uncertain sends are never automatically repeated."""

import sqlite3
from contextlib import closing, contextmanager


class SQLiteOutbox:
    def __init__(self, path):
        self.path = path
        with self.connect() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS outbound (id TEXT PRIMARY KEY, phone TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, sid TEXT UNIQUE)"
            )

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as c, c:
            yield c

    def enqueue(self, key, phone, body):
        with self.connect() as c:
            c.execute(
                "INSERT INTO outbound VALUES (?, ?, ?, 'generated', NULL)",
                (key, phone, body),
            )

    def take(self):
        with self.connect() as c:
            row = c.execute(
                "UPDATE outbound SET status='sending' WHERE id=(SELECT id FROM outbound WHERE status='generated' AND id IN (SELECT message_sid FROM inbound_messages WHERE status='completed') ORDER BY rowid LIMIT 1) RETURNING id,phone,body"
            ).fetchone()
            return row

    def submitted(self, key, sid):
        with self.connect() as c:
            c.execute(
                "UPDATE outbound SET status='submitted', sid=? WHERE id=? AND status='sending'",
                (sid, key),
            )

    def delivery(self, sid, status, repository):
        if status not in {"delivered", "read", "failed", "undelivered"}:
            return
        with self.connect() as c:
            row = c.execute(
                "SELECT phone,body,status FROM outbound WHERE sid=?", (sid,)
            ).fetchone()
            if row is None:
                raise LookupError("Unknown outbound SID")
            if row[2] == "delivered":
                return
            if status in {"delivered", "read"}:
                repository.append(row[0], "assistant", row[1], sid)
                status = "delivered"
            c.execute("UPDATE outbound SET status=? WHERE sid=?", (status, sid))


def send_pending(outbox, transport):
    row = outbox.take()
    if row is None:
        return False
    key, phone, body = row
    # On an uncertain API failure leave sending for manual reconciliation.
    sid = transport.send(phone, body=body)
    outbox.submitted(key, sid)
    return True
