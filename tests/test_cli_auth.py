from __future__ import annotations

import io
import sys

import pytest

import easy_mail.cli as cli


class MemorySecretStore:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


def test_cli_imports_piped_token_without_echo_or_required_expiry(monkeypatch, capsys):
    store = MemorySecretStore()
    monkeypatch.setattr(cli, "WindowsKeyringStore", lambda: store)
    monkeypatch.setattr(sys, "argv", ["easy-mail", "auth", "mcp", "set", "--stdin"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("synthetic-access-token\r\n"))

    cli.main()

    output = capsys.readouterr().out
    assert "synthetic-access-token" not in output
    assert store.get("yandex_mcp_access_token") == "synthetic-access-token"
    assert store.get("yandex_mcp_expiry_policy") == "provider"


def test_smtp_setup_persists_sender_for_future_processes(monkeypatch, capsys):
    store = MemorySecretStore()
    monkeypatch.setattr(cli, "WindowsKeyringStore", lambda: store)
    monkeypatch.setenv("YANDEX_EMAIL", "owner@example.test")
    monkeypatch.setattr(
        sys, "argv", ["easy-mail", "auth", "smtp", "set", "--stdin"]
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO("synthetic-access-token\r\n"))

    cli.main()

    output = capsys.readouterr().out
    assert "synthetic-access-token" not in output
    assert store.get("yandex_smtp_email") == "owner@example.test"
    assert store.get("yandex_smtp_access_token") == "synthetic-access-token"


def test_verify_smtp_uses_persisted_sender_without_environment(monkeypatch, capsys):
    store = MemorySecretStore()
    store.set("yandex_smtp_email", "owner@example.test")
    verified = []

    class SyntheticSmtpAdapter:
        def __init__(self, email, _token_provider, **_kwargs):
            verified.append(email)

        def verify_authorization(self):
            return None

    monkeypatch.setattr(cli, "WindowsKeyringStore", lambda: store)
    monkeypatch.setattr(cli, "SmtpAdapter", SyntheticSmtpAdapter)
    monkeypatch.delenv("YANDEX_EMAIL", raising=False)
    monkeypatch.setattr(sys, "argv", ["easy-mail", "verify-smtp"])

    cli.main()

    assert verified == ["owner@example.test"]
    assert "No message was sent" in capsys.readouterr().out


def test_cli_refuses_stdin_token_mode_when_stdin_is_interactive(monkeypatch, capsys):
    class InteractiveInput(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setattr(sys, "argv", ["easy-mail", "auth", "mcp", "set", "--stdin"])
    monkeypatch.setattr(sys, "stdin", InteractiveInput("synthetic-access-token"))

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2
    assert "requires a pipe" in capsys.readouterr().err
