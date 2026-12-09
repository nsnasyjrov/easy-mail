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
