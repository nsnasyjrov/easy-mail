from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from easy_mail import cli


def test_synthetic_serve_uses_only_ephemeral_storage_and_credentials(monkeypatch):
    gateways = []
    original_gateway = cli.MailGateway

    def create_gateway(**kwargs):
        gateway = original_gateway(**kwargs)
        gateways.append(gateway)
        return gateway

    def forbidden_credential_manager():
        raise AssertionError("synthetic serve must not construct WindowsKeyringStore")

    class FakeServer:
        settings = SimpleNamespace(host="127.0.0.1", port=8000)

        def run(self, *, transport):
            assert transport == "stdio"
            assert gateways[0].store.get("approval_channel_token")

    monkeypatch.setattr(cli.sys, "argv", ["easy-mail", "serve", "--synthetic-mode"])
    monkeypatch.setattr(cli, "WindowsKeyringStore", forbidden_credential_manager)
    monkeypatch.setattr(cli, "MailGateway", create_gateway)
    monkeypatch.setattr(cli, "create_server", lambda _gateway: FakeServer())

    cli.main()

    gateway = gateways[0]
    assert gateway.synthetic_mode is True
    assert gateway.store.get("approval_channel_token") is None
    assert not Path(gateway.data_dir).exists()
