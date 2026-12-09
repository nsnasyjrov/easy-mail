from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from easy_mail.auth import OAuthTokenProvider, delete_oauth_token, set_oauth_token


class MemorySecretStore:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


def test_expired_oauth_token_is_deleted_and_requires_manual_reconnect():
    store = MemorySecretStore()
    store.set("yandex_mcp_access_token", "never-log-this")
    store.set("yandex_mcp_refresh_token", "refresh-secret")
    store.set("yandex_mcp_expires_at", (datetime.now(UTC) - timedelta(seconds=1)).isoformat())
    provider = OAuthTokenProvider("yandex_mcp", store)

    with pytest.raises(RuntimeError, match="reconnect required") as error:
        provider()

    assert "never-log-this" not in str(error.value)
    assert store.get("yandex_mcp_access_token") is None
    assert store.get("yandex_mcp_refresh_token") is None
    assert store.get("yandex_mcp_expires_at") is None


def test_missing_oauth_expiry_fails_closed():
    store = MemorySecretStore()
    store.set("yandex_mcp_access_token", "access-secret")

    with pytest.raises(RuntimeError, match="expired; reconnect required") as error:
        OAuthTokenProvider("yandex_mcp", store)()

    assert "access-secret" not in str(error.value)
    assert store.get("yandex_mcp_access_token") is None


def test_stored_oauth_token_with_control_characters_is_deleted_without_disclosure():
    store = MemorySecretStore()
    store.set("yandex_mcp_access_token", "bad\x1ftoken")
    store.set("yandex_mcp_expires_at", (datetime.now(UTC) + timedelta(hours=1)).isoformat())
    provider = OAuthTokenProvider("yandex_mcp", store)

    with pytest.raises(RuntimeError, match="malformed; reconnect required") as error:
        provider()

    assert "bad" not in str(error.value)
    assert store.get("yandex_mcp_access_token") is None
    assert store.get("yandex_mcp_expires_at") is None


def test_oauth_install_replaces_related_secrets_and_delete_clears_all():
    store = MemorySecretStore()
    store.set("yandex_smtp_refresh_token", "old-refresh")

    set_oauth_token(store, "yandex_smtp", "new-access", 60)
    assert store.get("yandex_smtp_access_token") == "new-access"
    assert store.get("yandex_smtp_expires_at") is not None
    assert store.get("yandex_smtp_refresh_token") is None
    assert store.get("yandex_smtp_expiry_policy") is None


def test_oauth_expiry_may_be_unknown_with_explicit_provider_validation_policy():
    store = MemorySecretStore()

    set_oauth_token(store, "yandex_mcp", "new-access", None)

    assert store.get("yandex_mcp_expires_at") is None
    assert store.get("yandex_mcp_expiry_policy") == "provider"
    assert OAuthTokenProvider("yandex_mcp", store)() == "new-access"

    delete_oauth_token(store, "yandex_mcp")
    assert store.get("yandex_mcp_expiry_policy") is None

    delete_oauth_token(store, "yandex_smtp")
    assert store.get("yandex_smtp_access_token") is None
    assert store.get("yandex_smtp_expires_at") is None
    assert store.get("yandex_smtp_refresh_token") is None


@pytest.mark.parametrize("token", ["bad\ttoken", "bad\x1ftoken", "bad\x7ftoken", "токен"])
def test_oauth_install_rejects_non_printable_or_non_ascii_token(token):
    store = MemorySecretStore()

    with pytest.raises(ValueError, match="OAuth access token is invalid"):
        set_oauth_token(store, "yandex_mcp", token, 60)

    assert store.values == {}
