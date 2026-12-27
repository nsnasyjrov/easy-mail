from __future__ import annotations

import hmac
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
    SMTP_ACCEPTED = "smtp_accepted"
    SENT = "smtp_accepted"
    SENT_COPY_PENDING = "sent_copy_pending"
    SENT_COPY_VERIFIED = "sent_copy_verified"
    FAILED = "failed"
    UNKNOWN = "unknown"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"
    PAYLOAD_LOST = "payload_lost"


class OutboxError(RuntimeError):
    pass


class OutboxInstanceLocked(OutboxError):
    pass


@dataclass(frozen=True)
class SendAuthorization:
    policy_sha256: str
    max_per_utc_day: int
    mode: str


@dataclass(frozen=True)
class JournalEntry:
    operation_id: str
    digest: str
    expires_at: datetime
    state: OperationState
    message_id: str | None
    lineage_id: str
    revision: int
    created_at: datetime
    updated_at: datetime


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
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(send_operations)")}
        if "lineage_id" not in columns:
            self._db.execute(
                "ALTER TABLE send_operations ADD COLUMN lineage_id TEXT NOT NULL DEFAULT ''"
            )
        if "revision" not in columns:
            self._db.execute(
                "ALTER TABLE send_operations ADD COLUMN revision INTEGER NOT NULL DEFAULT 1"
            )
        self._db.execute(
            "UPDATE send_operations SET lineage_id = operation_id WHERE lineage_id = ''"
        )
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS request_idempotency (
                action TEXT NOT NULL,
                request_key TEXT NOT NULL,
                request_fingerprint TEXT NOT NULL,
                operation_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(action, request_key)
            )"""
        )
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS unknown_reconciliations (
                operation_id TEXT PRIMARY KEY,
                outcome TEXT NOT NULL CHECK(outcome IN ('found', 'not_found')),
                reconciled_at TEXT NOT NULL,
                FOREIGN KEY(operation_id) REFERENCES send_operations(operation_id)
            )"""
        )
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS send_authorizations (
                operation_id TEXT PRIMARY KEY,
                policy_sha256 TEXT NOT NULL,
                mode TEXT NOT NULL,
                claimed_at TEXT NOT NULL
            )"""
        )
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS authorization_audit (
                id INTEGER PRIMARY KEY,
                operation_id TEXT NOT NULL,
                decision TEXT NOT NULL,
                reason TEXT NOT NULL,
                policy_sha256 TEXT,
                recorded_at TEXT NOT NULL
            )"""
        )
        # Normalize the internal name used by pre-EM-002-A journals.
        with self._db:
            self._db.execute(
                "UPDATE send_operations SET state = ? WHERE state = 'sent'",
                (OperationState.SMTP_ACCEPTED,),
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
                    OperationState.PAYLOAD_LOST,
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

    def create(
        self,
        digest: str,
        expires_at: datetime,
        message_id: str,
        *,
        lineage_id: str | None = None,
        revision: int = 1,
        request_type: str | None = None,
        request_key: str | None = None,
        request_fingerprint: str | None = None,
        supersede_operation_id: str | None = None,
        expected_revision: int | None = None,
    ) -> str:
        if (request_type is None) != (request_key is None) or (request_key is None) != (
            request_fingerprint is None
        ):
            raise OutboxError("idempotency action, key and fingerprint must be supplied together")
        if request_key is not None:
            self._validate_idempotency_key(request_key)
        operation_id = uuid.uuid4().hex
        now = _utc_now().isoformat()
        lineage = lineage_id or operation_id
        expired = False
        with self._lock, self._db:
            if request_key is not None:
                row = self._db.execute(
                    "SELECT request_fingerprint, operation_id FROM request_idempotency "
                    "WHERE action = ? AND request_key = ?",
                    (request_type, request_key),
                ).fetchone()
                if row is not None:
                    if row[0] != request_fingerprint:
                        raise OutboxError("idempotency key was reused with a different payload")
                    return str(row[1])
            if supersede_operation_id is not None:
                previous = self.get(supersede_operation_id)
                if previous.revision != expected_revision or previous.state not in {
                    OperationState.PREPARED,
                    OperationState.CONFIRMED,
                }:
                    raise OutboxError("stale operation or revision; update was rejected")
                if previous.expires_at <= _utc_now():
                    self._set_state(supersede_operation_id, OperationState.EXPIRED)
                    expired = True
                else:
                    lineage = previous.lineage_id
                    revision = previous.revision + 1
                    self._set_state(supersede_operation_id, OperationState.SUPERSEDED)
            if not expired:
                self._db.execute(
                    """INSERT INTO send_operations
                       (operation_id, digest, expires_at, state, message_id, created_at, updated_at,
                        lineage_id, revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        operation_id,
                        digest,
                        expires_at.isoformat(),
                        OperationState.PREPARED,
                        message_id,
                        now,
                        now,
                        lineage,
                        revision,
                    ),
                )
                if request_key is not None:
                    self._db.execute(
                        "INSERT INTO request_idempotency VALUES (?, ?, ?, ?, ?)",
                        (request_type, request_key, request_fingerprint, operation_id, now),
                    )
        if expired:
            raise OutboxError("draft has expired")
        return operation_id

    def lookup_idempotency(
        self, action: str, request_key: str, request_fingerprint: str
    ) -> str | None:
        self._validate_idempotency_key(request_key)
        with self._lock:
            row = self._db.execute(
                "SELECT request_fingerprint, operation_id FROM request_idempotency "
                "WHERE action = ? AND request_key = ?",
                (action, request_key),
            ).fetchone()
        if row is None:
            return None
        if row[0] != request_fingerprint:
            raise OutboxError("idempotency key was reused with a different payload")
        return str(row[1])

    @staticmethod
    def _validate_idempotency_key(request_key: str) -> None:
        if not request_key or len(request_key) > 200 or any(
            ord(char) < 33 for char in request_key
        ):
            raise OutboxError("idempotency key must be 1 to 200 printable non-space characters")

    def get(self, operation_id: str) -> JournalEntry:
        with self._lock:
            row = self._db.execute(
                "SELECT operation_id, digest, expires_at, state, message_id, lineage_id, revision, "
                "created_at, updated_at "
                "FROM send_operations WHERE operation_id = ?",
                (operation_id,),
            ).fetchone()
        if row is None:
            raise OutboxError("send operation not found")
        return JournalEntry(
            row[0],
            row[1],
            datetime.fromisoformat(row[2]),
            OperationState(row[3]),
            row[4],
            row[5],
            row[6],
            datetime.fromisoformat(row[7]),
            datetime.fromisoformat(row[8]),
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

    def claim_send(
        self,
        operation_id: str,
        *,
        expected_revision: int | None = None,
        expected_digest: str | None = None,
        authorization: SendAuthorization | None = None,
    ) -> JournalEntry:
        expired = False
        with self._lock, self._db:
            if self._has_unresolved_smtp_outcome_locked():
                raise OutboxError(
                    "an unresolved SMTP outcome blocks sending; reconcile it locally first"
                )
            entry = self.get(operation_id)
            allowed = {OperationState.CONFIRMED}
            if authorization is not None and authorization.mode == "policy":
                allowed.add(OperationState.PREPARED)
            if entry.state not in allowed:
                raise OutboxError(f"operation must be confirmed before send (state: {entry.state})")
            if expected_revision is not None and entry.revision != expected_revision:
                raise OutboxError("stale operation revision; send was rejected")
            if expected_digest is not None and not hmac.compare_digest(
                entry.digest, expected_digest
            ):
                raise OutboxError("operation digest changed; send was rejected")
            if entry.expires_at <= _utc_now():
                self._set_state(operation_id, OperationState.EXPIRED)
                expired = True
            else:
                now = _utc_now().isoformat()
                if authorization is not None:
                    if (
                        authorization.mode not in {"policy", "local_review"}
                        or authorization.max_per_utc_day < 1
                        or not authorization.policy_sha256
                    ):
                        raise OutboxError("invalid send authorization")
                    count = self._db.execute(
                        "SELECT COUNT(*) FROM send_authorizations "
                        "WHERE substr(claimed_at, 1, 10) = ?",
                        (now[:10],),
                    ).fetchone()[0]
                    if count >= authorization.max_per_utc_day:
                        raise OutboxError("outbound daily send limit reached")
                    self._db.execute(
                        "INSERT INTO send_authorizations VALUES (?, ?, ?, ?)",
                        (operation_id, authorization.policy_sha256, authorization.mode, now),
                    )
                    self._audit_authorization_locked(
                        operation_id,
                        "allowed",
                        authorization.mode,
                        authorization.policy_sha256,
                        now,
                    )
                cursor = self._db.execute(
                    "UPDATE send_operations SET state = ?, updated_at = ? "
                    "WHERE operation_id = ? AND state = ? AND revision = ? AND digest = ?",
                    (
                        OperationState.SENDING,
                        now,
                        operation_id,
                        entry.state,
                        entry.revision,
                        entry.digest,
                    ),
                )
                if cursor.rowcount != 1:
                    raise OutboxError("operation was already claimed")
        if expired:
            raise OutboxError("confirmation has expired")
        return self.get(operation_id)

    def record_authorization_denial(self, operation_id: str, reason: str) -> None:
        with self._lock, self._db:
            self._audit_authorization_locked(
                operation_id, "denied", reason, None, _utc_now().isoformat()
            )

    def _audit_authorization_locked(
        self,
        operation_id: str,
        decision: str,
        reason: str,
        policy_sha256: str | None,
        recorded_at: str,
    ) -> None:
        self._db.execute(
            "INSERT INTO authorization_audit "
            "(operation_id, decision, reason, policy_sha256, recorded_at) VALUES (?, ?, ?, ?, ?)",
            (operation_id, decision, reason, policy_sha256, recorded_at),
        )
        self._db.execute(
            "DELETE FROM authorization_audit WHERE id <= "
            "(SELECT COALESCE(MAX(id), 0) - 1000 FROM authorization_audit)"
        )

    def has_unresolved_smtp_outcome(self) -> bool:
        with self._lock:
            return self._has_unresolved_smtp_outcome_locked()

    def _has_unresolved_smtp_outcome_locked(self) -> bool:
        row = self._db.execute(
            """SELECT 1 FROM send_operations AS operations
               LEFT JOIN unknown_reconciliations AS reconciliations
                 ON reconciliations.operation_id = operations.operation_id
               WHERE operations.state IN (?, ?) AND reconciliations.operation_id IS NULL
               LIMIT 1""",
            (OperationState.UNKNOWN, OperationState.SENDING),
        ).fetchone()
        return row is not None

    def reconcile_unknown(self, operation_id: str, outcome: str) -> None:
        if outcome not in {"found", "not_found"}:
            raise OutboxError("reconciliation outcome must be found or not_found")
        with self._lock, self._db:
            entry = self.get(operation_id)
            if entry.state is not OperationState.UNKNOWN or not entry.message_id:
                raise OutboxError("only an unknown operation with Message-ID can be reconciled")
            existing = self._db.execute(
                "SELECT outcome FROM unknown_reconciliations WHERE operation_id = ?",
                (operation_id,),
            ).fetchone()
            if existing is not None:
                if existing[0] != outcome:
                    raise OutboxError("unknown operation was already reconciled differently")
                return
            self._db.execute(
                "INSERT INTO unknown_reconciliations VALUES (?, ?, ?)",
                (operation_id, outcome, _utc_now().isoformat()),
            )

    def complete(self, operation_id: str, message_id: str) -> JournalEntry:
        with self._lock, self._db:
            if self.get(operation_id).state is not OperationState.SENDING:
                raise OutboxError("only an active send can be completed")
            self._set_state(operation_id, OperationState.SENT, message_id)
        return self.get(operation_id)

    def mark_sent_copy_pending(self, operation_id: str) -> JournalEntry:
        with self._lock, self._db:
            if self.get(operation_id).state is OperationState.SMTP_ACCEPTED:
                self._set_state(operation_id, OperationState.SENT_COPY_PENDING)
            elif self.get(operation_id).state is not OperationState.SENT_COPY_PENDING:
                raise OutboxError("only an SMTP-accepted operation can await Sent verification")
        return self.get(operation_id)

    def mark_sent_copy_verified(self, operation_id: str) -> JournalEntry:
        with self._lock, self._db:
            if self.get(operation_id).state not in {
                OperationState.SMTP_ACCEPTED,
                OperationState.SENT_COPY_PENDING,
            }:
                raise OutboxError("only an SMTP-accepted operation can verify its Sent copy")
            self._set_state(operation_id, OperationState.SENT_COPY_VERIFIED)
        return self.get(operation_id)

    def cancel(self, operation_id: str, expected_revision: int) -> JournalEntry:
        expired = False
        with self._lock, self._db:
            entry = self.get(operation_id)
            if entry.revision != expected_revision or entry.state not in {
                OperationState.PREPARED,
                OperationState.CONFIRMED,
            }:
                raise OutboxError("operation cannot be cancelled from its current state")
            if entry.expires_at <= _utc_now():
                self._set_state(operation_id, OperationState.EXPIRED)
                expired = True
            else:
                self._set_state(operation_id, OperationState.CANCELLED)
        if expired:
            raise OutboxError("draft has expired")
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
        allowed = {
            OperationState.PREPARED: {
                OperationState.SENDING,
                OperationState.CONFIRMED,
                OperationState.FAILED,
                OperationState.EXPIRED,
                OperationState.CANCELLED,
                OperationState.SUPERSEDED,
                OperationState.PAYLOAD_LOST,
            },
            OperationState.CONFIRMED: {
                OperationState.SENDING,
                OperationState.FAILED,
                OperationState.EXPIRED,
                OperationState.CANCELLED,
                OperationState.SUPERSEDED,
                OperationState.PAYLOAD_LOST,
            },
            OperationState.SENDING: {
                OperationState.SMTP_ACCEPTED,
                OperationState.FAILED,
                OperationState.UNKNOWN,
            },
            OperationState.SMTP_ACCEPTED: {
                OperationState.SENT_COPY_PENDING,
                OperationState.SENT_COPY_VERIFIED,
            },
            OperationState.SENT_COPY_PENDING: {OperationState.SENT_COPY_VERIFIED},
        }
        terminal = {
            OperationState.SENT_COPY_VERIFIED,
            OperationState.FAILED,
            OperationState.UNKNOWN,
            OperationState.EXPIRED,
            OperationState.CANCELLED,
            OperationState.SUPERSEDED,
            OperationState.PAYLOAD_LOST,
        }
        if current in terminal and current is not state:
            raise OutboxError(f"terminal operation state cannot regress from {current}")
        if state not in allowed.get(current, set()):
            raise OutboxError(f"invalid operation state transition from {current} to {state}")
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

    def count_operations(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM send_operations").fetchone()[0])

    def list_history(self, limit: int) -> list[dict[str, str | int | None]]:
        if not 1 <= limit <= 100:
            raise OutboxError("history limit must be between 1 and 100")
        with self._lock:
            rows = self._db.execute(
                """SELECT operation_id, lineage_id, revision, digest, state, message_id,
                          created_at, updated_at
                   FROM send_operations ORDER BY created_at DESC, operation_id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [
            {
                "operation_id": row[0],
                "lineage_id": row[1],
                "revision": row[2],
                "digest": row[3],
                "state": row[4],
                "message_id": row[5],
                "created_at": row[6],
                "updated_at": row[7],
            }
            for row in rows
        ]
