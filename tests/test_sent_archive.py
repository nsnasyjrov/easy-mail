from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import Workbook
from synthetic_outbox import synthetic_outbox_service as OutboxService

from easy_mail.models import AttachmentInput, EmailDraft
from easy_mail.outbox import OperationState
from easy_mail.protected_payload import ProtectedPayloadStore
from easy_mail.sent_archive import (
    SentArchiveError,
    SentArchiveOutcomeUnknown,
    YandexSentArchiver,
    attachment_manifest,
)
from easy_mail.smtp import PreparedSmtpMessage
from easy_mail.storage import OutboxJournal


class SyntheticIMAP:
    def __init__(self, existing: list[bytes] | None = None):
        self.listed = [b'(\\HasNoChildren \\Sent) "/" "Sent Items"']
        self.messages = list(existing or [])
        self.appended: list[tuple[str, bytes]] = []
        self.logged_out = False
        self.raise_after_append = False

    def authenticate(self, mechanism, callback):
        assert mechanism == "XOAUTH2"
        self.auth_payload = callback(b"")
        return "OK", [b"authenticated"]

    def list(self, directory=None, pattern=None):
        return "OK", self.listed

    def select(self, mailbox, readonly=False):
        self.selected = mailbox
        self.readonly = readonly
        return "OK", [str(len(self.messages)).encode()]

    def uid(self, command, *args):
        if command == "SEARCH":
            message_id = args[-1].strip('"')
            matches = [
                str(index + 1).encode()
                for index, raw in enumerate(self.messages)
                if message_id.encode() in raw.split(b"\r\n\r\n", 1)[0]
            ]
            return "OK", [b" ".join(matches)]
        if command == "FETCH":
            index = int(args[0]) - 1
            raw = self.messages[index]
            return "OK", [(b"1 (UID 1 BODY[]", raw), b")"]
        raise AssertionError(f"unexpected IMAP UID command: {command}")

    def append(self, mailbox, flags, date_time, message):
        self.appended.append((mailbox, message))
        self.messages.append(message)
        if self.raise_after_append:
            raise TimeoutError
        return "OK", [b"APPEND completed"]

    def logout(self):
        self.logged_out = True
        return "BYE", [b"logout"]


def _synthetic_xlsx() -> bytes:
    workbook = Workbook()
    workbook.active["A1"] = "synthetic-only"
    stream = BytesIO()
    workbook.save(stream)
    content = stream.getvalue()
    with ZipFile(BytesIO(content)) as archive:
        assert "xl/workbook.xml" in archive.namelist()
    return content


def _raw_email(attachment: bytes, message_id: str = "<archive-1@example.test>") -> bytes:
    message = EmailMessage(policy=SMTP)
    message["From"] = "sender@example.test"
    message["To"] = "recipient@example.test"
    message["Subject"] = "Synthetic archive test"
    message["Message-ID"] = message_id
    message["Date"] = format_datetime(datetime(2026, 12, 11, 12, 0, tzinfo=UTC))
    message.set_content("Synthetic only.")
    message.add_attachment(
        attachment,
        maintype="application",
        subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="synthetic.xlsx",
    )
    return message.as_bytes()


def test_archiver_discovers_sent_and_appends_exact_mime_with_verified_attachment_hash():
    attachment = _synthetic_xlsx()
    mime_bytes = _raw_email(attachment)
    imap = SyntheticIMAP()
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: imap,
    )

    result = archiver.append_and_verify(
        mime_bytes,
        message_id="<archive-1@example.test>",
        attachments=[("synthetic.xlsx", hashlib.sha256(attachment).hexdigest())],
    )

    assert result.mailbox == "Sent Items"
    assert imap.appended == [("Sent Items", mime_bytes)]
    assert imap.logged_out is True
    assert result.attachment_sha256 == (hashlib.sha256(attachment).hexdigest(),)


def test_archiver_fails_closed_when_special_use_sent_is_missing():
    imap = SyntheticIMAP()
    imap.listed = [b'(\\HasNoChildren) "/" "Sent Items"']
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: imap,
    )

    with pytest.raises(SentArchiveError, match="special-use Sent"):
        archiver.append_and_verify(
            _raw_email(b""),
            message_id="<archive-1@example.test>",
            attachments=[],
        )

    assert imap.appended == []


def test_imap_preflight_selects_discovered_sent_read_only():
    imap = SyntheticIMAP()
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: imap,
    )

    assert archiver.verify_authorization() == "Sent Items"
    assert imap.selected == "Sent Items"
    assert imap.readonly is True
    assert imap.appended == []


def test_imap_preflight_rejects_unconfirmed_append_scope_before_connecting():
    connections = []
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: connections.append(True),
        append_scope_confirmed=lambda: False,
    )

    with pytest.raises(SentArchiveError, match="mail:imap_full"):
        archiver.verify_authorization()
    assert connections == []


def test_archiver_reconciles_existing_copy_without_appending_again():
    attachment = _synthetic_xlsx()
    raw = _raw_email(attachment)
    imap = SyntheticIMAP(existing=[raw])
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: imap,
    )

    result = archiver.append_and_verify(
        raw,
        message_id="<archive-1@example.test>",
        attachments=[("synthetic.xlsx", hashlib.sha256(attachment).hexdigest())],
    )

    assert result.mailbox == "Sent Items"
    assert imap.appended == []


def test_reconciliation_does_not_append_if_original_append_outcome_was_uncertain():
    attachment = _synthetic_xlsx()
    raw = _raw_email(attachment)
    imap = SyntheticIMAP()
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: imap,
    )

    with pytest.raises(SentArchiveError, match="automatic APPEND is disabled"):
        archiver.append_and_verify(
            raw,
            message_id="<archive-1@example.test>",
            attachments=[("synthetic.xlsx", hashlib.sha256(attachment).hexdigest())],
            append_if_missing=False,
        )
    assert imap.appended == []


def test_append_timeout_is_reconciled_without_a_second_append():
    attachment = _synthetic_xlsx()
    raw = _raw_email(attachment)
    imap = SyntheticIMAP()
    imap.raise_after_append = True
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: imap,
    )
    expected = [("synthetic.xlsx", hashlib.sha256(attachment).hexdigest())]

    with pytest.raises(SentArchiveOutcomeUnknown):
        archiver.append_and_verify(raw, message_id="<archive-1@example.test>", attachments=expected)

    imap.raise_after_append = False
    verified = archiver.append_and_verify(
        raw,
        message_id="<archive-1@example.test>",
        attachments=expected,
        append_if_missing=False,
    )
    assert verified.mailbox == "Sent Items"
    assert len(imap.appended) == 1


def test_archiver_refuses_duplicate_message_ids():
    attachment = _synthetic_xlsx()
    raw = _raw_email(attachment)
    imap = SyntheticIMAP(existing=[raw, raw])
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: imap,
    )

    with pytest.raises(SentArchiveError, match="duplicate Message-ID"):
        archiver.append_and_verify(
            raw,
            message_id="<archive-1@example.test>",
            attachments=[("synthetic.xlsx", hashlib.sha256(attachment).hexdigest())],
        )
    assert imap.appended == []


def test_archiver_fails_closed_when_existing_attachment_hash_differs():
    raw = _raw_email(_synthetic_xlsx())
    imap = SyntheticIMAP(existing=[raw])
    archiver = YandexSentArchiver(
        username="sender@example.test",
        token_provider=lambda: "synthetic-token",
        imap_factory=lambda: imap,
    )

    with pytest.raises(SentArchiveError, match="SHA-256"):
        archiver.append_and_verify(
            raw,
            message_id="<archive-1@example.test>",
            attachments=[("synthetic.xlsx", hashlib.sha256(b"wrong").hexdigest())],
        )


def test_outbox_to_yandex_sent_integration_uses_original_xlsx_mime(tmp_path):
    attachment = _synthetic_xlsx()
    imap = SyntheticIMAP()

    class SyntheticSender:
        sent_mime: bytes | None = None

        def prepare_message(self, draft):
            mime_bytes = _raw_email(attachment, draft.message_id)
            return PreparedSmtpMessage(
                draft.message_id,
                mime_bytes,
                hashlib.sha256(mime_bytes).hexdigest(),
            )

        def send_prepared(self, draft, prepared):
            self.sent_mime = prepared.mime_bytes
            return prepared.message_id

    class TestProtector:
        def protect(self, payload: bytes) -> bytes:
            return b"protected:" + payload

        def unprotect(self, payload: bytes) -> bytes:
            return payload.removeprefix(b"protected:")

    sender = SyntheticSender()
    archiver = YandexSentArchiver(
        "sender@example.test", lambda: "synthetic-token", imap_factory=lambda: imap
    )
    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    service = OutboxService(
        journal,
        sender,
        sent_archiver=archiver,
        protected_payloads=ProtectedPayloadStore(tmp_path / "mime", protector=TestProtector()),
    )
    preview = service.prepare(
        EmailDraft(
            to=["recipient@example.test"],
            subject="Synthetic acceptance",
            body="Synthetic-only test.",
            attachments=[
                AttachmentInput(
                    filename="synthetic.xlsx",
                    content_type=(
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    ),
                    data=attachment,
                )
            ],
        )
    )
    service.approve_local(preview.operation_id, preview.digest)

    result = service.send(preview.operation_id)

    assert result.state == OperationState.SENT_COPY_VERIFIED
    assert sender.sent_mime is not None
    assert imap.appended == [("Sent Items", sender.sent_mime)]
    assert attachment_manifest(sender.sent_mime) == (
        ("synthetic.xlsx", hashlib.sha256(attachment).hexdigest()),
    )
