from __future__ import annotations

import sys

import keyring
import pytest

from easy_mail.auth import WindowsKeyringStore


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager backend only")
def test_windows_keyring_backend_gate_accepts_windows_backend_name(monkeypatch):
    class SyntheticWindowsBackend:
        __module__ = "keyring.backends.Windows"

    monkeypatch.setattr(keyring, "get_keyring", lambda: SyntheticWindowsBackend())
    WindowsKeyringStore._ensure_secure_backend()
