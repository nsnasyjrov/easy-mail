from __future__ import annotations

import hashlib
import json
import threading
from datetime import UTC, datetime, timedelta
from typing import Protocol

from easy_mail.models import EmailDraft, OperationPreview, SendResult
from easy_mail.storage import OperationState, OutboxError, OutboxJournal


class MailSender(Protocol):
    def send(self, draft: EmailDraft) -> str: ...


class DeliveryUnknown(RuntimeError):
    """The SMTP server may have accepted the message; do not retry automatically."""


def draft_digest(draft: EmailDraft) -> tuple[str, list[str]]:
    attachment_hashes = [hashlib.sha256(item.data).hexdigest() for item in draft.attachments]
    canonical = {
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
    def __init__(self, journal: OutboxJournal, sender: MailSender) -> None:
        self._journal = journal
        self._sender = sender
        self._drafts: dict[str, EmailDraft] = {}
        self._lock = threading.Lock()

    def prepare(
        self,
        draft: EmailDraft,
        *,
        sender_email: str | None = None,
        expires_in: timedelta = timedelta(minutes=10),
    ) -> OperationPreview:
        if expires_in <= timedelta(0) or expires_in > timedelta(minutes=15):
            raise OutboxError("confirmation expiry must be between 0 and 15 minutes")
        digest, attachment_hashes = draft_digest(draft)
        expires_at = datetime.now(UTC) + expires_in
        operation_id = self._journal.create(digest, expires_at)
        self._drafts[operation_id] = draft.model_copy(deep=True)
        return OperationPreview(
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

    def confirm(self, operation_id: str, digest: str, phrase: str) -> SendResult:
        if phrase != "I CONFIRM SEND":
            raise OutboxError("explicit confirmation phrase is required")
        entry = self._journal.get(operation_id)
        if digest != entry.digest:
            raise OutboxError("confirmation digest does not match the prepared email")
        if operation_id not in self._drafts:
            raise OutboxError("prepared email is unavailable; prepare it again")
        confirmed = self._journal.confirm(operation_id)
        return SendResult(
            operation_id=operation_id,
            state=confirmed.state,
            detail="Confirmed; send_email must be called separately.",
        )

    def confirm_draft(
        self, operation_id: str, changed_draft: EmailDraft, phrase: str
    ) -> SendResult:
        digest, _ = draft_digest(changed_draft)
        return self.confirm(operation_id, digest, phrase)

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
            if draft_digest(draft)[0] != entry.digest:
                self._journal.fail(operation_id)
                self._drafts.pop(operation_id, None)
                raise OutboxError("prepared email changed after confirmation")
            try:
                message_id = self._sender.send(draft)
            except DeliveryUnknown:
                self._journal.fail(operation_id, unknown=True)
                self._drafts.pop(operation_id, None)
                return SendResult(
                    operation_id=operation_id,
                    state=OperationState.UNKNOWN,
                    detail=(
                        "SMTP result is unknown. Check the Sent folder before taking any action."
                    ),
                )
            except Exception:
                self._journal.fail(operation_id)
                self._drafts.pop(operation_id, None)
                raise
            sent = self._journal.complete(operation_id, message_id)
            self._drafts.pop(operation_id, None)
            return SendResult(
                operation_id=operation_id,
                state=sent.state,
                message_id=message_id,
                detail="SMTP accepted the message; final recipient delivery is not verified.",
            )

    def status(self, operation_id: str) -> SendResult:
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


__all__ = ["DeliveryUnknown", "OperationState", "OutboxError", "OutboxService", "draft_digest"]
