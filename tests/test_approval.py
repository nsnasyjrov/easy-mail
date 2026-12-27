from __future__ import annotations

import tempfile
from datetime import timedelta
from pathlib import Path

import pytest
from synthetic_outbox import synthetic_outbox_service as OutboxService

from easy_mail.approval import ApprovalChannelClient, ApprovalChannelServer
from easy_mail.cli import approve_operation, reconcile_unknown_operation
from easy_mail.models import AttachmentInput, EmailDraft
from easy_mail.outbox import DeliveryUnknown
from easy_mail.storage import OperationState, OutboxJournal


class MemorySecretStore:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


class NoopSender:
    def send(self, draft):
        return draft.message_id or "<unexpected@example.test>"


@pytest.fixture
def approval_channel(tmp_path):
    store = MemorySecretStore()
    outbox = OutboxService(OutboxJournal(tmp_path / "outbox.sqlite3"), NoopSender())
    server = ApprovalChannelServer(outbox, store).start()
    try:
        yield outbox, store, ApprovalChannelClient(store)
    finally:
        server.close()


def test_local_cli_approval_shows_preview_and_confirms_exact_digest(approval_channel):
    outbox, _store, client = approval_channel
    preview = outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Review this"),
        sender_email="sender@example.test",
        expires_in=timedelta(minutes=5),
    )

    approved = approve_operation(
        preview.operation_id,
        client=client,
        input_fn=lambda _prompt: f"SEND {preview.operation_id} {preview.digest}",
        output_fn=lambda _line: None,
    )

    assert approved is True
    assert outbox.status(preview.operation_id).state == OperationState.CONFIRMED


def test_local_approval_channel_requires_its_secret(approval_channel):
    _outbox, store, client = approval_channel
    preview = _outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body")
    )
    store.set("approval_channel_token", "wrong-token")

    with pytest.raises(RuntimeError, match="local approval channel rejected"):
        client.get_preview(preview.operation_id)


def test_approval_is_bound_to_sender_recipients_body_and_expiry(approval_channel):
    outbox, _store, client = approval_channel
    preview = outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body"),
        sender_email="sender@example.test",
    )
    shown = client.get_preview(preview.operation_id)

    assert shown.digest == preview.digest
    assert shown.from_address == "sender@example.test"
    assert shown.to == ["recipient@example.test"]
    assert shown.body == "Body"
    assert shown.expires_at == preview.expires_at


def test_local_approval_exports_exact_attachment_bytes_for_inspection(
    approval_channel, tmp_path, monkeypatch
):
    outbox, _store, client = approval_channel
    payload = b"synthetic xlsx content"
    preview = outbox.prepare(
        EmailDraft(
            to=["recipient@example.test"],
            subject="Report",
            body="Body",
            attachments=[
                AttachmentInput(
                    filename="report.xlsx",
                    data=payload,
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            ],
        ),
        sender_email="sender@example.test",
    )
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    answers = iter(["y", f"SEND {preview.operation_id} {preview.digest}"])
    output = []
    prompts = []

    def input_fn(prompt):
        prompts.append(prompt)
        return next(answers)

    approved = approve_operation(
        preview.operation_id,
        client=client,
        input_fn=input_fn,
        output_fn=output.append,
    )

    export_line = next(line for line in output if line.startswith("Inspection copy:"))
    exported_path = export_line.split(": ", 1)[1].split(" (", 1)[0]
    assert approved is True
    assert Path(exported_path).read_bytes() == payload
    assert any("Inspect report.xlsx" in prompt for prompt in prompts)


def test_unknown_reconciliation_is_cli_only_and_does_not_reopen_operation(approval_channel):
    outbox, _store, client = approval_channel

    class UncertainSender:
        def send(self, draft):
            raise DeliveryUnknown

    outbox._sender = UncertainSender()
    preview = outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body"),
        sender_email="sender@example.test",
    )
    outbox.approve_local(preview.operation_id, preview.digest)
    assert outbox.send(preview.operation_id).state == OperationState.UNKNOWN
    output = []

    reconciled = reconcile_unknown_operation(
        preview.operation_id,
        client=client,
        input_fn=lambda _prompt: f"FOUND {preview.operation_id}",
        output_fn=output.append,
    )

    assert reconciled is True
    assert outbox.status(preview.operation_id).state == OperationState.UNKNOWN
    assert outbox._journal.has_unresolved_smtp_outcome() is False
    assert any("cannot be resent" in line for line in output)
