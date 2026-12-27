from __future__ import annotations

import io
import re
import sys

import easy_mail.cli as cli
from easy_mail.gateway import MailGateway


class MemorySecretStore:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


def test_terminal_send_uses_outbox_and_local_approval_without_network(
    monkeypatch, tmp_path, activate_outbound_policy
):
    store = MemorySecretStore()
    activate_outbound_policy(tmp_path, store)
    monkeypatch.setenv("YANDEX_EMAIL", "sender@example.test")
    gateway = MailGateway(data_dir=tmp_path, store=store)
    # This CLI unit test replaces SMTP with an in-memory sender; the archive
    # integration has separate tests with a synthetic IMAP adapter.
    gateway.outbox._sent_archiver = None
    sent = []

    class SyntheticSender:
        def send(self, draft):
            sent.append(draft)
            return draft.message_id

    gateway.outbox._sender = SyntheticSender()
    monkeypatch.setattr(cli, "MailGateway", lambda *, store: gateway)

    class InteractiveInput(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setattr(sys, "stdin", InteractiveInput())
    answers = [
        "recipient@example.test",
        "Synthetic local fallback",
        "Body from terminal",
        ".",
        "",
    ]

    def input_fn(prompt):
        if prompt.startswith("Type exactly '"):
            return re.search(r"'([^']+)'", prompt).group(1)
        return answers.pop(0)

    output = []

    cli.terminal_send(store=store, input_fn=input_fn, output_fn=output.append)

    assert len(sent) == 1
    assert sent[0].to == ["recipient@example.test"]
    assert sent[0].subject == "Synthetic local fallback"
    assert sent[0].body == "Body from terminal"
    assert any(line.startswith("Digest:") for line in output)
    assert "Status: smtp_accepted" in output
    assert answers == []
