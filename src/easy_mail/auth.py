from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from typing import Protocol

import httpx
import keyring

SERVICE_NAME = "easy-mail"


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...


class WindowsKeyringStore:
    """Use the operating system credential store; never write credentials to files."""

    def get(self, name: str) -> str | None:
        self._ensure_secure_backend()
        return keyring.get_password(SERVICE_NAME, name)

    def set(self, name: str, value: str) -> None:
        self._ensure_secure_backend()
        keyring.set_password(SERVICE_NAME, name, value)

    @staticmethod
    def _ensure_secure_backend() -> None:
        backend = keyring.get_keyring()
        if sys.platform != "win32" or "windows" not in backend.__class__.__module__.casefold():
            raise RuntimeError("Easy Mail requires the Windows Credential Manager keyring backend")


class OAuthTokenProvider:
    def __init__(
        self,
        token_name: str,
        store: SecretStore,
        *,
        client_id: str | None = None,
        token_url: str = "https://oauth.yandex.ru/token",
    ) -> None:
        self.token_name = token_name
        self.store = store
        self.client_id = client_id
        self.token_url = token_url

    def __call__(self) -> str:
        access_token = self.store.get(f"{self.token_name}_access_token")
        if not access_token:
            raise RuntimeError(f"{self.token_name} authorization is not configured")
        expires_at = self.store.get(f"{self.token_name}_expires_at")
        if not expires_at or datetime.fromisoformat(expires_at) > datetime.now(UTC):
            return access_token
        refresh_token = self.store.get(f"{self.token_name}_refresh_token")
        client_secret = self.store.get("oauth_client_secret")
        if not refresh_token or not client_secret or not self.client_id:
            raise RuntimeError(f"{self.token_name} authorization expired; reconnect required")
        try:
            response = httpx.post(
                self.token_url,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                    "client_id": self.client_id,
                    "client_secret": client_secret,
                },
                timeout=15,
                follow_redirects=False,
            )
            response.raise_for_status()
            payload = response.json()
            token = payload["access_token"]
            if not isinstance(token, str) or not token:
                raise ValueError("missing access token")
            self.store.set(f"{self.token_name}_access_token", token)
            if payload.get("refresh_token"):
                self.store.set(f"{self.token_name}_refresh_token", payload["refresh_token"])
            expires = int(payload.get("expires_in", 0))
            if expires:
                self.store.set(
                    f"{self.token_name}_expires_at",
                    (datetime.now(UTC) + timedelta(seconds=expires)).isoformat(),
                )
            return token
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                f"{self.token_name} token refresh failed; reconnect required"
            ) from exc
