from __future__ import annotations

from datetime import timedelta

from easy_mail.approval import ApprovalChannelClient, ApprovalChannelServer
from easy_mail.cli import approve_operation, safe_terminal_text
from easy_mail.models import EmailDraft
from easy_mail.outbox import OutboxService
from easy_mail.storage import OutboxJournal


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
        return draft.message_id or "<synthetic@example.test>"


def test_terminal_renderer_escapes_control_and_bidi_characters():
    rendered = safe_terminal_text("subject\x1b[2J\r\n\u202ehidden")

    assert rendered == r"subject\x1b[2J\r\n\u202ehidden"
    assert "\x1b" not in rendered
    assert "\\u202e" in rendered


def test_cli_approval_preview_cannot_inject_or_hide_fields(tmp_path):
    store = MemorySecretStore()
    service = OutboxService(OutboxJournal(tmp_path / "outbox.sqlite3"), NoopSender())
    preview = service.prepare(
        EmailDraft(
            to=["recipient@example.test"],
            subject="Quarterly\x1b[2J\u202ereport",
            body="Body\r\nTo: attacker@example.test",
        ),
        sender_email="sender@example.test",
        expires_in=timedelta(minutes=5),
    )
    server = ApprovalChannelServer(service, store).start()
    lines = []
    try:
        approved = approve_operation(
            preview.operation_id,
            client=ApprovalChannelClient(store),
            input_fn=lambda _prompt: "no",
            output_fn=lines.append,
        )
    finally:
        server.close()

    assert approved is False
    output = "\n".join(lines)
    assert "\x1b" not in output
    assert "\\u202e" in output
    assert r"Body: Body\r\nTo: attacker@example.test" in output
    assert sum(line.startswith("To:") for line in output.splitlines()) == 1

