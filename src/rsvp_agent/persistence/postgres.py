"""Event-scoped PostgreSQL storage; one transaction per conversation."""

from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import uuid4

from rsvp_agent.persistence.message_processing import MessageAlreadyClaimedError
from rsvp_agent.persistence.repositories import ConversationMessage
from rsvp_agent.rsvp_logic.guest_record import GuestRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS guests (event_id text, phone text, data jsonb NOT NULL, PRIMARY KEY(event_id,phone));
CREATE TABLE IF NOT EXISTS history (event_id text, sid text, phone text NOT NULL, role text NOT NULL, content text NOT NULL, timestamp timestamptz NOT NULL, PRIMARY KEY(event_id,sid));
CREATE TABLE IF NOT EXISTS inbound (sid text PRIMARY KEY, status text NOT NULL);
CREATE TABLE IF NOT EXISTS outbound (id text PRIMARY KEY, event_id text NOT NULL, phone text NOT NULL, body text NOT NULL, status text NOT NULL, sid text UNIQUE);
"""


class PostgresRepository:
    def __init__(self, connection, event_id):
        self.c = connection
        self.event_id = event_id

    def get_by_phone(self, phone):
        row = self.c.execute(
            "SELECT data FROM guests WHERE event_id=%s AND phone=%s FOR UPDATE",
            (self.event_id, phone),
        ).fetchone()
        return GuestRecord.model_validate(row[0]) if row else None

    def create(self, guest):
        self.c.execute(
            "INSERT INTO guests VALUES (%s,%s,%s::jsonb)",
            (self.event_id, guest.phone, guest.model_dump_json()),
        )

    def update(self, guest):
        if (
            self.c.execute(
                "UPDATE guests SET data=%s::jsonb WHERE event_id=%s AND phone=%s",
                (guest.model_dump_json(), self.event_id, guest.phone),
            ).rowcount
            != 1
        ):
            raise ValueError("Unknown guest")

    def get_recent(self, phone, limit=3):
        rows = self.c.execute(
            "SELECT sid,phone,role,content,timestamp FROM history WHERE event_id=%s AND phone=%s ORDER BY timestamp DESC,sid DESC LIMIT %s",
            (self.event_id, phone, max(0, limit)),
        ).fetchall()
        return [
            ConversationMessage(
                message_sid=r[0], phone=r[1], role=r[2], content=r[3], timestamp=r[4]
            )
            for r in reversed(rows)
        ]

    def append(self, phone, role, content, message_sid=None):
        self.c.execute(
            "INSERT INTO history VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (
                self.event_id,
                message_sid or uuid4().hex,
                phone,
                role,
                content,
                datetime.now(UTC),
            ),
        )

    def claim(self, message_sid):
        if not self.c.execute(
            "INSERT INTO inbound VALUES (%s,'processing') ON CONFLICT DO NOTHING RETURNING sid",
            (message_sid,),
        ).fetchone():
            raise MessageAlreadyClaimedError(message_sid)

    def complete(self, message_sid):
        self.c.execute(
            "UPDATE inbound SET status='completed' WHERE sid=%s", (message_sid,)
        )

    def fail(self, message_sid):
        # Outer transaction rolls back every write on failure.
        pass

    def enqueue(self, key, phone, body):
        self.c.execute(
            "INSERT INTO outbound VALUES (%s,%s,%s,%s,'generated',NULL)",
            (key, self.event_id, phone, body),
        )


class PostgresOutbox:
    def __init__(self, dsn, event_id):
        self.dsn, self.event_id = dsn, event_id

    @contextmanager
    def connect(self):
        import psycopg

        with psycopg.connect(self.dsn) as c:
            yield c

    def take(self):
        with self.connect() as c:
            return c.execute(
                "UPDATE outbound SET status='sending' WHERE id=(SELECT id FROM outbound WHERE status='generated' AND event_id=%s ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING id,phone,body",
                (self.event_id,),
            ).fetchone()

    def submitted(self, key, sid):
        with self.connect() as c:
            c.execute(
                "UPDATE outbound SET status='submitted',sid=%s WHERE id=%s AND status='sending'",
                (sid, key),
            )

    def delivery(self, sid, status, repository=None):
        if status not in {"delivered", "read", "failed", "undelivered"}:
            return
        with self.connect() as c:
            row = c.execute(
                "SELECT event_id,phone,body,status FROM outbound WHERE sid=%s FOR UPDATE",
                (sid,),
            ).fetchone()
            if not row:
                raise LookupError("Unknown outbound SID")
            if row[3] == "delivered":
                return
            if status in {"delivered", "read"}:
                PostgresRepository(c, row[0]).append(row[1], "assistant", row[2], sid)
                status = "delivered"
            c.execute("UPDATE outbound SET status=%s WHERE sid=%s", (status, sid))
