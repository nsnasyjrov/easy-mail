from __future__ import annotations

import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from importlib import import_module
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


class OutboxInstanceLocked(OutboxError):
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
        self._lock_file = path.with_suffix(path.suffix + ".lock").open("a+b")
        try:
            self._acquire_instance_lock()
        except OSError as exc:
            self._lock_file.close()
            raise OutboxInstanceLocked("another Easy Mail process owns the outbox") from exc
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
                "UPDATE send_operations SET state = ?, updated_at = ? "
                "WHERE state IN (?, ?)",
                (
                    OperationState.EXPIRED,
                    _utc_now().isoformat(),
                    OperationState.PREPARED,
                    OperationState.CONFIRMED,
                ),
            )

    def _acquire_instance_lock(self) -> None:
        if import_module("os").name == "nt":
            msvcrt = import_module("msvcrt")
            self._lock_file.seek(0)
            if self._lock_file.read(1) == b"":
                self._lock_file.write(b"0")
                self._lock_file.flush()
            self._lock_file.seek(0)
            msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl = import_module("fcntl")
            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def close(self) -> None:
        with self._lock:
            self._db.close()
            if import_module("os").name == "nt":
                msvcrt = import_module("msvcrt")
                self._lock_file.seek(0)
                msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl = import_module("fcntl")
                fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
            self._lock_file.close()

    def create(self, digest: str, expires_at: datetime, message_id: str) -> str:
        operation_id = uuid.uuid4().hex
        now = _utc_now().isoformat()
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO send_operations VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    operation_id,
                    digest,
                    expires_at.isoformat(),
                    OperationState.PREPARED,
                    message_id,
                    now,
                    now,
                ),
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
        expired = False
        with self._lock, self._db:
            entry = self.get(operation_id)
            if entry.state is not OperationState.PREPARED:
                raise OutboxError(f"operation cannot be confirmed from state {entry.state}")
            if entry.expires_at <= _utc_now():
                self._set_state(operation_id, OperationState.EXPIRED)
                expired = True
            else:
                self._set_state(operation_id, OperationState.CONFIRMED)
        if expired:
            raise OutboxError("confirmation has expired")
        return self.get(operation_id)

    def claim_send(self, operation_id: str) -> JournalEntry:
        expired = False
        with self._lock, self._db:
            entry = self.get(operation_id)
            if entry.state is not OperationState.CONFIRMED:
                raise OutboxError(f"operation must be confirmed before send (state: {entry.state})")
            if entry.expires_at <= _utc_now():
                self._set_state(operation_id, OperationState.EXPIRED)
                expired = True
            if expired:
                cursor = None
            else:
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
            if not expired and cursor is not None and cursor.rowcount != 1:
                raise OutboxError("operation was already claimed")
        if expired:
            raise OutboxError("confirmation has expired")
        return self.get(operation_id)

    def complete(self, operation_id: str, message_id: str) -> JournalEntry:
        with self._lock, self._db:
            if self.get(operation_id).state is not OperationState.SENDING:
                raise OutboxError("only an active send can be completed")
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
        current = self.get(operation_id).state
        terminal = {
            OperationState.SENT,
            OperationState.FAILED,
            OperationState.UNKNOWN,
            OperationState.EXPIRED,
        }
        if current in terminal and current is not state:
            raise OutboxError(f"terminal operation state cannot regress from {current}")
        self._db.execute(
            "UPDATE send_operations SET state = ?, message_id = COALESCE(?, message_id), "
            "updated_at = ? WHERE operation_id = ?",
            (state, message_id, _utc_now().isoformat(), operation_id),
        )

    def expire_due(self) -> int:
        now = _utc_now().isoformat()
        with self._lock, self._db:
            cursor = self._db.execute(
                "UPDATE send_operations SET state = ?, updated_at = ? "
                "WHERE state IN (?, ?) AND expires_at <= ?",
                (
                    OperationState.EXPIRED,
                    now,
                    OperationState.PREPARED,
                    OperationState.CONFIRMED,
                    now,
                ),
            )
            return cursor.rowcount
