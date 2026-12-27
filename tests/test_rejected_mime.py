from __future__ import annotations

import hashlib

import pytest
from synthetic_outbox import synthetic_outbox_service

from easy_mail.models import EmailDraft
from easy_mail.outbox import OutboxError, OutboxService
from easy_mail.protected_payload import ProtectedPayloadStore
from easy_mail.smtp import PreparedSmtpMessage
from easy_mail.storage import OutboxJournal


def test_unconfirmed_send_leaves_no_protected_mime(tmp_path):
    class Sender:
        def prepare_message(self, draft):
            raw = b"synthetic MIME"
            return PreparedSmtpMessage(draft.message_id, raw, hashlib.sha256(raw).hexdigest())

        def send_prepared(self, draft, prepared):
            pytest.fail("unconfirmed mail reached SMTP")

        def send(self, draft):
            pytest.fail("unconfirmed mail reached SMTP")

    class Archiver:
        def verify_authorization(self):
            return "Sent"

    class Protector:
        def protect(self, payload):
            return b"protected:" + payload

        def unprotect(self, payload):
            return payload.removeprefix(b"protected:")

    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    directory = tmp_path / "mime"
    service = synthetic_outbox_service(
        journal,
        Sender(),
        sent_archiver=Archiver(),
        protected_payloads=ProtectedPayloadStore(directory, protector=Protector()),
    )
    try:
        preview = service.prepare(
            EmailDraft(to=["recipient@example.test"], subject="Synthetic", body="Test")
        )
        with pytest.raises(OutboxError, match="confirmed"):
            service.send(preview.operation_id)
        assert list(directory.iterdir()) == []
    finally:
        journal.close()


def test_outbox_without_authorizer_cannot_send_even_after_local_confirmation(tmp_path):
    class Sender:
        def send(self, draft):
            pytest.fail("unconfigured authorization reached SMTP")

    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    service = OutboxService(journal, Sender())
    try:
        preview = service.prepare(
            EmailDraft(to=["recipient@example.test"], subject="Synthetic", body="Test")
        )
        service.approve_local(preview.operation_id, preview.digest)
        with pytest.raises(OutboxError, match="authorization"):
            service.send(preview.operation_id)
    finally:
        journal.close()