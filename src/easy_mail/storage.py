from __future__ import annotations

import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path


class OperationState(StrEnum):
    PREPARED = "prepared"
    CONFIRMED = "confirmed"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    UNKNOWN = "unknown"
    EXPIRED = "expired"


class OutboxError(RuntimeError):
    pass


@dataclass(frozen=True)
class JournalEntry:
    operation_id: str
    digest: str
    expires_at: datetime
    state: OperationState
    message_id: str | None


def _utc_now() -> datetime:
    return datetime.now(UTC)


class OutboxJournal:
    """Stores hashes and state only; message bodies and tokens never enter SQLite."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, timeout=30, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=30000")
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS send_operations (
                operation_id TEXT PRIMARY KEY,
                digest TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                state TEXT NOT NULL,
                message_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )"""
        )
        # A previous process may have died after DATA was started. Never replay it.
        with self._db:
            self._db.execute(
                "UPDATE send_operations SET state = ?, updated_at = ? WHERE state = ?",
                (OperationState.UNKNOWN, _utc_now().isoformat(), OperationState.SENDING),
            )
            self._db.execute(
                "UPDATE send_operations SET state = ?, updated_at = ? WHERE state IN (?, ?) ",
                (
                    OperationState.EXPIRED,
                    _utc_now().isoformat(),
                    OperationState.PREPARED,
                    OperationState.CONFIRMED,
                ),
            )

    def create(self, digest: str, expires_at: datetime) -> str:
        operation_id = uuid.uuid4().hex
        now = _utc_now().isoformat()
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO send_operations VALUES (?, ?, ?, ?, NULL, ?, ?)",
                (operation_id, digest, expires_at.isoformat(), OperationState.PREPARED, now, now),
            )
        return operation_id

    def get(self, operation_id: str) -> JournalEntry:
        with self._lock:
            row = self._db.execute(
                "SELECT operation_id, digest, expires_at, state, message_id "
                "FROM send_operations WHERE operation_id = ?",
                (operation_id,),
            ).fetchone()
        if row is None:
            raise OutboxError("send operation not found")
        return JournalEntry(
            row[0], row[1], datetime.fromisoformat(row[2]), OperationState(row[3]), row[4]
        )

    def confirm(self, operation_id: str) -> JournalEntry:
        with self._lock, self._db:
            entry = self.get(operation_id)
            if entry.state is not OperationState.PREPARED:
                raise OutboxError(f"operation cannot be confirmed from state {entry.state}")
            if entry.expires_at <= _utc_now():
                self._set_state(operation_id, OperationState.EXPIRED)
                raise OutboxError("confirmation has expired")
            self._set_state(operation_id, OperationState.CONFIRMED)
        return self.get(operation_id)

    def claim_send(self, operation_id: str) -> JournalEntry:
        with self._lock, self._db:
            entry = self.get(operation_id)
            if entry.state is not OperationState.CONFIRMED:
                raise OutboxError(f"operation must be confirmed before send (state: {entry.state})")
            if entry.expires_at <= _utc_now():
                self._set_state(operation_id, OperationState.EXPIRED)
                raise OutboxError("confirmation has expired")
            cursor = self._db.execute(
                "UPDATE send_operations SET state = ?, updated_at = ? "
                "WHERE operation_id = ? AND state = ?",
                (
                    OperationState.SENDING,
                    _utc_now().isoformat(),
                    operation_id,
                    OperationState.CONFIRMED,
                ),
            )
            if cursor.rowcount != 1:
                raise OutboxError("operation was already claimed")
        return self.get(operation_id)

    def complete(self, operation_id: str, message_id: str) -> JournalEntry:
        with self._lock, self._db:
            self._set_state(operation_id, OperationState.SENT, message_id)
        return self.get(operation_id)

    def fail(self, operation_id: str, *, unknown: bool = False) -> JournalEntry:
        with self._lock, self._db:
            self._set_state(
                operation_id, OperationState.UNKNOWN if unknown else OperationState.FAILED
            )
        return self.get(operation_id)

    def _set_state(
        self, operation_id: str, state: OperationState, message_id: str | None = None
    ) -> None:
        self._db.execute(
            "UPDATE send_operations SET state = ?, message_id = COALESCE(?, message_id), "
            "updated_at = ? WHERE operation_id = ?",
            (state, message_id, _utc_now().isoformat(), operation_id),
        )
