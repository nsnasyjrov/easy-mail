from __future__ import annotations

from datetime import timedelta

import pytest

from easy_mail.approval import ApprovalChannelClient, ApprovalChannelServer
from easy_mail.cli import approve_operation
from easy_mail.models import EmailDraft
from easy_mail.outbox import OutboxService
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
