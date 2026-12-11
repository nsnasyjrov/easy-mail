from __future__ import annotations

import os
import re
import sys
from datetime import UTC, datetime, timedelta
from typing import Protocol

import keyring

SERVICE_NAME = "easy-mail"
_EMAIL_PATTERN = re.compile(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+")


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...


class WindowsKeyringStore:
    """Use the operating system credential store; never write credentials to files."""

    def get(self, name: str) -> str | None:
        self._ensure_secure_backend()
        return keyring.get_password(SERVICE_NAME, name)

    def set(self, name: str, value: str) -> None:
        self._ensure_secure_backend()
        keyring.set_password(SERVICE_NAME, name, value)

    def delete(self, name: str) -> None:
        self._ensure_secure_backend()
        try:
            keyring.delete_password(SERVICE_NAME, name)
        except keyring.errors.PasswordDeleteError:
            pass

    @staticmethod
    def _ensure_secure_backend() -> None:
        backend = keyring.get_keyring()
        if sys.platform != "win32" or "windows" not in backend.__class__.__module__.casefold():
            raise RuntimeError("Easy Mail requires the Windows Credential Manager keyring backend")


def resolve_yandex_email(store: SecretStore) -> str:
    """Resolve the mailbox from this process or its persistent local credential record."""
    configured = os.environ.get("YANDEX_EMAIL")
    if configured is None:
        configured = store.get("yandex_smtp_email")
    if configured is None or configured == "":
        return ""
    if not _EMAIL_PATTERN.fullmatch(configured):
        raise ValueError("YANDEX_EMAIL is invalid; configure a single mailbox address")
    return configured


def validate_yandex_email(value: str) -> str:
    if not _EMAIL_PATTERN.fullmatch(value):
        raise ValueError("Yandex mailbox address is invalid")
    return value


class OAuthTokenProvider:
    def __init__(
        self,
        token_name: str,
        store: SecretStore,
    ) -> None:
        self.token_name = token_name
        self.store = store

    def __call__(self) -> str:
        access_token = self.store.get(f"{self.token_name}_access_token")
        if not access_token:
            raise RuntimeError(f"{self.token_name} authorization is not configured")
        if not _is_valid_access_token(access_token):
            self.invalidate()
            raise RuntimeError(f"{self.token_name} authorization is malformed; reconnect required")
        if self.store.get(f"{self.token_name}_expiry_policy") == "provider":
            return access_token
        expires_at = self.store.get(f"{self.token_name}_expires_at")
        try:
            if expires_at and datetime.fromisoformat(expires_at) > datetime.now(UTC):
                return access_token
        except (TypeError, ValueError):
            pass
        self.invalidate()
        raise RuntimeError(f"{self.token_name} authorization expired; reconnect required")

    def invalidate(self) -> None:
        delete_oauth_token(self.store, self.token_name)


def set_oauth_token(
    store: SecretStore, token_name: str, access_token: str, expires_in: int | None
) -> None:
    if not _is_valid_access_token(access_token):
        raise ValueError("OAuth access token is invalid")
    if expires_in is not None and expires_in <= 0:
        raise ValueError("OAuth token lifetime must be positive")
    delete_oauth_token(store, token_name)
    try:
        store.set(f"{token_name}_access_token", access_token)
        if expires_in is None:
            store.set(f"{token_name}_expiry_policy", "provider")
        else:
            store.set(
                f"{token_name}_expires_at",
                (datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat(),
            )
    except Exception:
        try:
            delete_oauth_token(store, token_name)
        except Exception:
            pass
        raise RuntimeError("OAuth token could not be stored; reconnect required") from None


def delete_oauth_token(store: SecretStore, token_name: str) -> None:
    for suffix in ("access_token", "expires_at", "refresh_token", "expiry_policy"):
        store.delete(f"{token_name}_{suffix}")


def _is_valid_access_token(access_token: str) -> bool:
    return bool(access_token) and all(
        char.isascii() and char.isprintable() and not char.isspace()
        for char in access_token
    )
