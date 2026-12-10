from __future__ import annotations

import hashlib
import json
import threading
from datetime import UTC, datetime, timedelta
from email.utils import make_msgid
from typing import Protocol

from easy_mail.models import (
    AttachmentInput,
    AttachmentMetadata,
    EmailDraft,
    OperationPreview,
    SendResult,
)
from easy_mail.storage import JournalEntry, OperationState, OutboxError, OutboxJournal


class MailSender(Protocol):
    def send(self, draft: EmailDraft) -> str: ...


class DeliveryUnknown(RuntimeError):
    """The SMTP server may have accepted the message; do not retry automatically."""


def draft_digest(draft: EmailDraft, sender_email: str | None = None) -> tuple[str, list[str]]:
    attachment_hashes = [hashlib.sha256(item.data).hexdigest() for item in draft.attachments]
    canonical = {
        "from": sender_email,
        "to": draft.to,
        "cc": draft.cc,
        "bcc": draft.bcc,
        "subject": draft.subject,
        "body": draft.body,
        "message_id": draft.message_id,
        "in_reply_to": draft.in_reply_to,
        "references": draft.references,
        "attachments": [
            {
                "filename": item.filename,
                "content_type": item.content_type,
                "sha256": digest,
            }
            for item, digest in zip(draft.attachments, attachment_hashes, strict=True)
        ],
    }
    serialized = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest(), attachment_hashes


def _draft_for_fingerprint(draft: EmailDraft) -> dict[str, object]:
    return {
        "to": draft.to,
        "cc": draft.cc,
        "bcc": draft.bcc,
        "subject": draft.subject,
        "body": draft.body,
        "in_reply_to": draft.in_reply_to,
        "references": draft.references,
        "attachments": [
            {
                "filename": item.filename,
                "content_type": item.content_type,
                "sha256": hashlib.sha256(item.data).hexdigest(),
            }
            for item in draft.attachments
        ],
    }


def _fingerprint(action: str, **payload: object) -> str:
    try:
        canonical = json.dumps(
            {"action": action, **payload},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        raise OutboxError("idempotency request payload is not canonical JSON") from exc
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _payload_size(draft: EmailDraft) -> int:
    return (
        len(draft.body.encode("utf-8"))
        + len(draft.subject.encode("utf-8"))
        + sum(len(item.data) for item in draft.attachments)
        + sum(len(address.encode("utf-8")) for address in [*draft.to, *draft.cc, *draft.bcc])
    )


class OutboxService:
    def __init__(
        self,
        journal: OutboxJournal,
        sender: MailSender,
        *,
        max_pending_drafts: int = 100,
        max_pending_bytes: int = 50 * 1024 * 1024,
    ) -> None:
        self._journal = journal
        self._sender = sender
        self._drafts: dict[str, EmailDraft] = {}
        self._previews: dict[str, OperationPreview] = {}
        self._senders: dict[str, str | None] = {}
        self._max_pending_drafts = max_pending_drafts
        self._max_pending_bytes = max_pending_bytes
        self._pending_bytes = 0
        self._lock = threading.RLock()

    def prepare(
        self,
        draft: EmailDraft,
        *,
        sender_email: str | None = None,
        expires_in: timedelta = timedelta(minutes=10),
        request_key: str | None = None,
    ) -> OperationPreview:
        with self._lock:
            return self._prepare(
                draft, sender_email=sender_email, expires_in=expires_in, request_key=request_key
            )

    def _prepare(
        self,
        draft: EmailDraft,
        *,
        sender_email: str | None = None,
        expires_in: timedelta = timedelta(minutes=10),
        request_key: str | None = None,
    ) -> OperationPreview:
        if expires_in <= timedelta(0) or expires_in > timedelta(minutes=15):
            raise OutboxError("confirmation expiry must be between 0 and 15 minutes")
        self.cleanup_expired()
        fingerprint = _fingerprint(
            "prepare",
            sender_email=sender_email,
            draft=_draft_for_fingerprint(draft),
            expires_in_seconds=expires_in.total_seconds(),
        )
        if request_key is not None:
            existing = self._journal.lookup_idempotency("prepare", request_key, fingerprint)
            if existing is not None:
                return self._replay_preview(existing)
        if len(self._drafts) >= self._max_pending_drafts:
            raise OutboxError("pending draft limit reached")
        message_id = make_msgid()
        draft = draft.model_copy(update={"message_id": message_id}, deep=True)
        size = len(draft.body.encode("utf-8")) + len(draft.subject.encode("utf-8"))
        size += sum(len(item.data) for item in draft.attachments)
        size += sum(len(address.encode("utf-8")) for address in [*draft.to, *draft.cc, *draft.bcc])
        if self._pending_bytes + size > self._max_pending_bytes:
            raise OutboxError("pending draft memory limit reached")
        digest, attachment_hashes = draft_digest(draft, sender_email)
        expires_at = datetime.now(UTC) + expires_in
        operation_id = self._journal.create(
            digest,
            expires_at,
            message_id,
            request_type="prepare" if request_key is not None else None,
            request_key=request_key,
            request_fingerprint=fingerprint if request_key is not None else None,
        )
        # A concurrent replay can win between lookup and create; the journal remains atomic.
        if operation_id in self._previews:
            return self._previews[operation_id].model_copy(deep=True)
        entry = self._journal.get(operation_id)
        if entry.state is not OperationState.PREPARED:
            raise OutboxError(
                f"idempotent request refers to operation {operation_id} in state {entry.state}; "
                "payload is unavailable"
            )
        self._drafts[operation_id] = draft.model_copy(deep=True)
        self._pending_bytes += size
        self._senders[operation_id] = sender_email
        preview = OperationPreview(
            operation_id=operation_id,
            revision=entry.revision,
            digest=digest,
            expires_at=expires_at.isoformat(),
            from_address=sender_email,
            to=list(draft.to),
            cc=list(draft.cc),
            bcc=list(draft.bcc),
            subject=draft.subject,
            body=draft.body,
            message_id=draft.message_id,
            in_reply_to=draft.in_reply_to,
            references=list(draft.references),
            attachment_names=[item.filename for item in draft.attachments],
            attachment_sha256=attachment_hashes,
            attachment_details=[
                AttachmentMetadata(
                    filename=item.filename,
                    content_type=item.content_type,
                    size_bytes=len(item.data),
                    sha256=attachment_hashes[index],
                )
                for index, item in enumerate(draft.attachments)
            ],
        )
        self._previews[operation_id] = preview
        return preview

    def update_draft(
        self,
        expected_operation_id: str,
        *,
        expected_revision: int,
        changes: dict[str, object],
        request_key: str,
        expires_in: timedelta = timedelta(minutes=10),
    ) -> OperationPreview:
        allowed = {"to", "cc", "bcc", "subject", "body", "in_reply_to", "references"}
        if not changes or set(changes) - allowed:
            raise OutboxError("draft update contains no supported changes or unsupported fields")
        with self._lock:
            self.cleanup_expired()
            fingerprint = _fingerprint(
                "update",
                expected_operation_id=expected_operation_id,
                expected_revision=expected_revision,
                changes=changes,
            )
            existing = self._journal.lookup_idempotency("update", request_key, fingerprint)
            if existing is not None:
                return self._replay_preview(existing)
            entry = self._journal.get(expected_operation_id)
            if entry.revision != expected_revision or entry.state not in {
                OperationState.PREPARED,
                OperationState.CONFIRMED,
            }:
                raise OutboxError("stale operation or revision; update was rejected")
            current = self._drafts.get(expected_operation_id)
            if current is None:
                raise OutboxError("draft payload is unavailable")
            data = current.model_dump()
            data.update(changes)
            data["message_id"] = None
            updated = EmailDraft.model_validate(data)
            return self._replace_operation(
                expected_operation_id,
                entry,
                updated,
                sender_email=self._senders[expected_operation_id],
                request_type="update",
                request_key=request_key,
                request_fingerprint=fingerprint,
                expires_in=expires_in,
            )

    def add_attachment(
        self,
        expected_operation_id: str,
        *,
        expected_revision: int,
        attachment: AttachmentInput,
        request_key: str,
        expires_in: timedelta = timedelta(minutes=10),
    ) -> OperationPreview:
        with self._lock:
            self.cleanup_expired()
            fingerprint = _fingerprint(
                "add_attachment",
                expected_operation_id=expected_operation_id,
                expected_revision=expected_revision,
                filename=attachment.filename,
                content_type=attachment.content_type,
                sha256=hashlib.sha256(attachment.data).hexdigest(),
            )
            existing = self._journal.lookup_idempotency(
                "add_attachment", request_key, fingerprint
            )
            if existing is not None:
                return self._replay_preview(existing)
            entry = self._journal.get(expected_operation_id)
            if entry.revision != expected_revision or entry.state not in {
                OperationState.PREPARED,
                OperationState.CONFIRMED,
            }:
                raise OutboxError("stale operation or revision; attachment was rejected")
            current = self._drafts.get(expected_operation_id)
            if current is None:
                raise OutboxError("draft payload is unavailable")
            updated = EmailDraft.model_validate(
                {
                    **current.model_dump(),
                    "message_id": None,
                    "attachments": [*current.attachments, attachment],
                }
            )
            return self._replace_operation(
                expected_operation_id,
                entry,
                updated,
                sender_email=self._senders.get(expected_operation_id),
                request_type="add_attachment",
                request_key=request_key,
                request_fingerprint=fingerprint,
                expires_in=expires_in,
            )

    def _replace_operation(
        self,
        old_operation_id: str,
        old_entry: JournalEntry,
        draft: EmailDraft,
        *,
        sender_email: str | None,
        request_type: str,
        request_key: str,
        request_fingerprint: str,
        expires_in: timedelta,
    ) -> OperationPreview:
        if expires_in <= timedelta(0) or expires_in > timedelta(minutes=15):
            raise OutboxError("confirmation expiry must be between 0 and 15 minutes")
        draft = draft.model_copy(update={"message_id": make_msgid()}, deep=True)
        old_size = _payload_size(self._drafts[old_operation_id])
        new_size = _payload_size(draft)
        if self._pending_bytes - old_size + new_size > self._max_pending_bytes:
            raise OutboxError("pending draft memory limit reached")
        digest, attachment_hashes = draft_digest(draft, sender_email)
        expires_at = datetime.now(UTC) + expires_in
        operation_id = self._journal.create(
            digest,
            expires_at,
            draft.message_id or "",
            request_type=request_type,
            request_key=request_key,
            request_fingerprint=request_fingerprint,
            supersede_operation_id=old_operation_id,
            expected_revision=old_entry.revision,
        )
        if operation_id in self._previews:
            return self._previews[operation_id].model_copy(deep=True)
        self._forget(old_operation_id)
        self._drafts[operation_id] = draft.model_copy(deep=True)
        self._pending_bytes += new_size
        self._senders[operation_id] = sender_email
        entry = self._journal.get(operation_id)
        preview = OperationPreview(
            operation_id=operation_id,
            revision=entry.revision,
            digest=digest,
            expires_at=expires_at.isoformat(),
            from_address=sender_email,
            to=list(draft.to),
            cc=list(draft.cc),
            bcc=list(draft.bcc),
            subject=draft.subject,
            body=draft.body,
            message_id=draft.message_id,
            in_reply_to=draft.in_reply_to,
            references=list(draft.references),
            attachment_names=[item.filename for item in draft.attachments],
            attachment_sha256=attachment_hashes,
            attachment_details=[
                AttachmentMetadata(
                    filename=item.filename,
                    content_type=item.content_type,
                    size_bytes=len(item.data),
                    sha256=attachment_hashes[index],
                )
                for index, item in enumerate(draft.attachments)
            ],
        )
        self._previews[operation_id] = preview
        return preview

    def _replay_preview(self, operation_id: str) -> OperationPreview:
        preview = self._previews.get(operation_id)
        if preview is not None:
            return preview.model_copy(deep=True)
        entry = self._journal.get(operation_id)
        raise OutboxError(
            f"idempotent request maps to operation {operation_id} in state {entry.state}; "
            "volatile payload is unavailable"
        )

    def approval_preview(self, operation_id: str) -> OperationPreview:
        self.cleanup_expired()
        preview = self._previews.get(operation_id)
        if preview is None:
            raise OutboxError("prepared email is unavailable or expired")
        return preview.model_copy(deep=True)

    def approve_local(self, operation_id: str, digest: str) -> SendResult:
        with self._lock:
            entry = self._journal.get(operation_id)
            if digest != entry.digest:
                raise OutboxError("confirmation digest does not match the prepared email")
            draft = self._drafts.get(operation_id)
            if draft is None:
                raise OutboxError("prepared email is unavailable; prepare it again")
            actual_digest, _ = draft_digest(draft, self._senders.get(operation_id))
            if actual_digest != digest:
                raise OutboxError("confirmation digest does not match the prepared email")
            confirmed = self._journal.confirm(operation_id)
            return SendResult(
                operation_id=operation_id,
                state=confirmed.state,
                detail="Confirmed; send_email must be called separately.",
            )

    def approve_local_draft(self, operation_id: str, changed_draft: EmailDraft) -> SendResult:
        digest, _ = draft_digest(changed_draft, self._senders.get(operation_id))
        return self.approve_local(operation_id, digest)

    def send(self, operation_id: str, expected_revision: int | None = None) -> SendResult:
        with self._lock:
            draft = self._drafts.get(operation_id)
            if draft is None:
                entry = self._journal.get(operation_id)
                if entry.state in (OperationState.SENT, OperationState.SENDING):
                    raise OutboxError("operation was already used; send is single-use")
                if entry.state is OperationState.UNKNOWN:
                    raise OutboxError("SMTP result is unknown; automatic retry is forbidden")
                if entry.state is OperationState.PAYLOAD_LOST:
                    raise OutboxError("prepared email payload was lost after restart")
                raise OutboxError("prepared email is unavailable; prepare it again")
            current = self._journal.get(operation_id)
            if expected_revision is not None and current.revision != expected_revision:
                raise OutboxError("stale operation revision; send was rejected")
            if draft_digest(draft, self._senders.get(operation_id))[0] != current.digest:
                self._journal.fail(operation_id)
                self._forget(operation_id)
                raise OutboxError("prepared email changed after confirmation")
            entry = self._journal.claim_send(operation_id)
            try:
                message_id = self._sender.send(draft)
            except DeliveryUnknown:
                self._journal.fail(operation_id, unknown=True)
                self._forget(operation_id)
                return SendResult(
                    operation_id=operation_id,
                    state=OperationState.UNKNOWN,
                    message_id=entry.message_id,
                    detail=(
                        "SMTP result is unknown. Check the Sent folder using this Message-ID "
                        "before taking any action."
                    ),
                )
            except Exception:
                try:
                    self._journal.fail(operation_id)
                except Exception:
                    pass
                self._forget(operation_id)
                raise
            if message_id != entry.message_id:
                self._journal.fail(operation_id, unknown=True)
                self._forget(operation_id)
                return SendResult(
                    operation_id=operation_id,
                    state=OperationState.UNKNOWN,
                    message_id=entry.message_id,
                    detail="SMTP returned an unexpected Message-ID; outcome requires local review.",
                )
            try:
                sent = self._journal.complete(operation_id, message_id)
            except Exception:
                # SMTP may already have accepted the message. Keep SENDING so startup recovery
                # turns it into UNKNOWN; the persisted Message-ID enables reconciliation.
                self._forget(operation_id)
                raise OutboxError(
                    "SMTP accepted the message but journal completion failed"
                ) from None
            self._forget(operation_id)
            return SendResult(
                operation_id=operation_id,
                state=sent.state,
                message_id=message_id,
                detail="SMTP accepted the message; final recipient delivery is not verified.",
            )

    def status(self, operation_id: str) -> SendResult:
        self.cleanup_expired()
        entry = self._journal.get(operation_id)
        details = {
            OperationState.SENT: "SMTP accepted the message; recipient delivery is not verified.",
            OperationState.UNKNOWN: "SMTP result is unknown; automatic retry is forbidden.",
        }
        return SendResult(
            operation_id=operation_id,
            state=entry.state,
            message_id=entry.message_id,
            detail=details.get(entry.state, f"Operation state: {entry.state}."),
        )

    def cancel(self, operation_id: str, *, expected_revision: int) -> SendResult:
        with self._lock:
            cancelled = self._journal.cancel(operation_id, expected_revision)
            self._forget(operation_id)
            return SendResult(
                operation_id=operation_id,
                state=cancelled.state,
                message_id=cancelled.message_id,
                detail="Operation cancelled locally; it cannot be sent.",
            )

    def attachment_content(self, operation_id: str, index: int) -> tuple[AttachmentMetadata, bytes]:
        with self._lock:
            draft = self._drafts.get(operation_id)
            if draft is None:
                raise OutboxError("attachment payload is unavailable")
            if not 0 <= index < len(draft.attachments):
                raise OutboxError("attachment index is out of range")
            entry = self._journal.get(operation_id)
            digest, hashes = draft_digest(draft, self._senders.get(operation_id))
            if entry.state not in {OperationState.PREPARED, OperationState.CONFIRMED}:
                raise OutboxError("attachment can only be inspected before send claim")
            if digest != entry.digest:
                raise OutboxError("draft payload failed integrity verification")
            attachment = draft.attachments[index]
            metadata = AttachmentMetadata(
                filename=attachment.filename,
                content_type=attachment.content_type,
                size_bytes=len(attachment.data),
                sha256=hashes[index],
            )
            return metadata, bytes(attachment.data)

    def reconcile_unknown(self, operation_id: str, *, outcome: str) -> SendResult:
        """Record an owner decision after checking Sent; this never retries the operation."""
        with self._lock:
            self._journal.reconcile_unknown(operation_id, outcome)
            return self.status(operation_id)

    def list_history(self, *, limit: int = 50) -> list[dict[str, str | int | None]]:
        return self._journal.list_history(limit)

    @property
    def pending_draft_count(self) -> int:
        self.cleanup_expired()
        return len(self._drafts)

    def cleanup_expired(self) -> int:
        with self._lock:
            count = self._journal.expire_due()
            expired_ids = [
                operation_id
                for operation_id in self._previews
                if self._journal.get(operation_id).state is OperationState.EXPIRED
            ]
            for operation_id in expired_ids:
                self._forget(operation_id)
            return count

    def _forget(self, operation_id: str) -> None:
        draft = self._drafts.pop(operation_id, None)
        if draft is not None:
            self._pending_bytes -= (
                len(draft.body.encode("utf-8")) + len(draft.subject.encode("utf-8"))
                + sum(len(item.data) for item in draft.attachments)
                + sum(
                    len(address.encode("utf-8"))
                    for address in [*draft.to, *draft.cc, *draft.bcc]
                )
            )
        self._previews.pop(operation_id, None)
        self._senders.pop(operation_id, None)


__all__ = ["DeliveryUnknown", "OperationState", "OutboxError", "OutboxService", "draft_digest"]
