"""Durable, atomic claims for incoming message IDs"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, Protocol

ProcessingStatus = Literal["processing", "completed", "failed"]


class MessageAlreadyClaimedError(Exception):
    """The incoming message SID has already been claimed."""


class MessageProcessingStore(Protocol):
    def claim(self, message_sid: str) -> None: ...

    def complete(self, message_sid: str) -> None: ...

    def fail(self, message_sid: str) -> None: ...


class SQLiteMessageProcessingStore:
    """Track incoming message processing using SQLite uniqueness."""

    def __init__(self, database_path: Path) -> None:
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self.database_path = database_path
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(
            self.database_path,
            timeout=10,
        )
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS inbound_messages (
                    message_sid TEXT PRIMARY KEY,
                    status TEXT NOT NULL
                        CHECK (
                            status IN (
                                'processing',
                                'completed',
                                'failed'
                            )
                        )
                )
                """
            )

    def claim(self, message_sid: str) -> None:
        if not message_sid.strip():
            raise ValueError("message_sid cannot be empty")

        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO inbound_messages (
                        message_sid,
                        status
                    )
                    VALUES (?, 'processing')
                    """,
                    (message_sid,),
                )
        except sqlite3.IntegrityError as exc:
            raise MessageAlreadyClaimedError(
                f"Message SID already claimed: {message_sid}"
            ) from exc

    def complete(self, message_sid: str) -> None:
        self._transition(message_sid, "completed")

    def fail(self, message_sid: str) -> None:
        self._transition(message_sid, "failed")

    def _transition(
        self,
        message_sid: str,
        status: Literal["completed", "failed"],
    ) -> None:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE inbound_messages
                SET status = ?
                WHERE message_sid = ?
                  AND status = 'processing'
                """,
                (status, message_sid),
            )

            if cursor.rowcount != 1:
                raise RuntimeError(f"Cannot mark message {message_sid} as {status}")
