from __future__ import annotations

import hashlib
import json
import threading
from datetime import UTC, datetime, timedelta
from email.utils import make_msgid
from typing import Protocol

from easy_mail.models import EmailDraft, OperationPreview, SendResult
from easy_mail.storage import OperationState, OutboxError, OutboxJournal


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
    ) -> OperationPreview:
        with self._lock:
            return self._prepare(
                draft, sender_email=sender_email, expires_in=expires_in
            )

    def _prepare(
        self,
        draft: EmailDraft,
        *,
        sender_email: str | None = None,
        expires_in: timedelta = timedelta(minutes=10),
    ) -> OperationPreview:
        if expires_in <= timedelta(0) or expires_in > timedelta(minutes=15):
            raise OutboxError("confirmation expiry must be between 0 and 15 minutes")
        self.cleanup_expired()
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
        operation_id = self._journal.create(digest, expires_at, message_id)
        self._drafts[operation_id] = draft.model_copy(deep=True)
        self._pending_bytes += size
        self._senders[operation_id] = sender_email
        preview = OperationPreview(
            operation_id=operation_id,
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
        )
        self._previews[operation_id] = preview
        return preview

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

    def send(self, operation_id: str) -> SendResult:
        with self._lock:
            draft = self._drafts.get(operation_id)
            if draft is None:
                entry = self._journal.get(operation_id)
                if entry.state in (OperationState.SENT, OperationState.SENDING):
                    raise OutboxError("operation was already used; send is single-use")
                if entry.state is OperationState.UNKNOWN:
                    raise OutboxError("SMTP result is unknown; automatic retry is forbidden")
                raise OutboxError("prepared email is unavailable; prepare it again")
            entry = self._journal.claim_send(operation_id)
            if draft_digest(draft, self._senders.get(operation_id))[0] != entry.digest:
                self._journal.fail(operation_id)
                self._forget(operation_id)
                raise OutboxError("prepared email changed after confirmation")
            try:
                message_id = self._sender.send(draft)
            except DeliveryUnknown:
                self._journal.fail(operation_id, unknown=True)
                self._forget(operation_id)
                return SendResult(
                    operation_id=operation_id,
                    state=OperationState.UNKNOWN,
                    detail=(
                        "SMTP result is unknown. Check the Sent folder before taking any action."
                    ),
                )
            except Exception:
                try:
                    self._journal.fail(operation_id)
                except Exception:
                    pass
                self._drafts.pop(operation_id, None)
                self._forget(operation_id)
                raise
            try:
                sent = self._journal.complete(operation_id, message_id)
            except Exception:
                # SMTP may already have accepted the message. Keep SENDING so startup recovery
                # turns it into UNKNOWN; the persisted Message-ID enables reconciliation.
                self._drafts.pop(operation_id, None)
                self._forget(operation_id)
                raise OutboxError(
                    "SMTP accepted the message but journal completion failed"
                ) from None
            self._drafts.pop(operation_id, None)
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
