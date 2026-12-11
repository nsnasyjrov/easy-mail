from __future__ import annotations

from pathlib import Path

import pytest

from easy_mail.protected_payload import ProtectedPayloadStore


class TestProtector:
    def protect(self, payload: bytes) -> bytes:
        return b"protected:" + payload

    def unprotect(self, payload: bytes) -> bytes:
        if not payload.startswith(b"protected:"):
            raise ValueError("bad ciphertext")
        return payload.removeprefix(b"protected:")


def test_payload_store_writes_only_protected_bytes_and_recovers_after_reopen(tmp_path: Path):
    payload = b"private MIME content"
    store = ProtectedPayloadStore(tmp_path, protector=TestProtector())
    store.put("a" * 32, payload)

    assert (tmp_path / f"{'a' * 32}.dpapi").read_bytes() == b"protected:" + payload
    assert ProtectedPayloadStore(tmp_path, protector=TestProtector()).get("a" * 32) == payload


def test_payload_store_rejects_path_traversal(tmp_path: Path):
    store = ProtectedPayloadStore(tmp_path, protector=TestProtector())
    with pytest.raises(ValueError, match="operation identifier"):
        store.put("..\\outside", b"content")
