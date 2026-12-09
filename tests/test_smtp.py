from __future__ import annotations

from email import message_from_bytes
from email.policy import default
from io import BytesIO
from zipfile import is_zipfile

import pytest
from openpyxl import Workbook

from easy_mail.models import AttachmentInput, EmailDraft
from easy_mail.smtp import SmtpAdapter, xoauth2_payload


def test_xoauth2_payload_uses_yandex_sasl_format():
    assert xoauth2_payload("user@example.test", "token") == (
        "user=user@example.test\x01auth=Bearer token\x01\x01"
    )


def test_xoauth2_payload_rejects_non_ascii_credentials():
    with pytest.raises(ValueError, match="must be ASCII"):
        xoauth2_payload("user@example.test", "токен")


def test_mime_contains_thread_headers_and_excel_attachment():
    workbook_stream = BytesIO()
    workbook = Workbook()
    workbook.active["A1"] = "Synthetic test data"
    workbook.save(workbook_stream)
    workbook_stream.seek(0)
    workbook_bytes = workbook_stream.read()
    adapter = SmtpAdapter("user@example.test", lambda: "token")
    draft = EmailDraft(
        to=["recipient@example.test"],
        subject="Monthly report",
        body="Attached.",
        message_id="<source@example.test>",
        in_reply_to="<parent@example.test>",
        references=["<root@example.test>", "<parent@example.test>"],
        attachments=[
            AttachmentInput(
                filename="report.xlsx",
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                data=workbook_bytes,
            )
        ],
    )

    message = message_from_bytes(adapter.build_message(draft), policy=default)

    assert message["Message-ID"] == "<source@example.test>"
    assert message["In-Reply-To"] == "<parent@example.test>"
    assert "<root@example.test>" in message["References"]
    attachment = list(message.iter_attachments())[0]
    assert attachment.get_filename() == "report.xlsx"
    attachment_bytes = attachment.get_payload(decode=True)
    assert attachment_bytes == workbook_bytes
    assert is_zipfile(BytesIO(attachment_bytes))
    assert message["Subject"] == "Monthly report"
