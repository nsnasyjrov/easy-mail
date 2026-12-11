from __future__ import annotations

import ctypes
import os
import re
import tempfile
from ctypes import wintypes
from pathlib import Path
from typing import Any, Protocol, cast


class PayloadProtector(Protocol):
    def protect(self, payload: bytes) -> bytes: ...
    def unprotect(self, payload: bytes) -> bytes: ...


class WindowsDpapiProtector:
    """Current-user DPAPI; payload bytes never reach disk in plaintext."""

    def protect(self, payload: bytes) -> bytes:
        return self._crypt(payload, protect=True)

    def unprotect(self, payload: bytes) -> bytes:
        return self._crypt(payload, protect=False)

    @staticmethod
    def _crypt(payload: bytes, *, protect: bool) -> bytes:
        if os.name != "nt":
            raise RuntimeError("protected MIME recovery requires Windows DPAPI")

        class DataBlob(ctypes.Structure):
            _fields_ = [
                ("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
            ]

        source_buffer = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload)
        source = DataBlob(len(payload), source_buffer)
        output = DataBlob()
        windll = cast(Any, ctypes).windll
        crypt32 = windll.crypt32
        crypt = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        if not crypt(ctypes.byref(source), None, None, None, None, 0x1, ctypes.byref(output)):
            raise RuntimeError("Windows DPAPI could not protect local MIME data")
        try:
            return ctypes.string_at(output.pbData, output.cbData)
        finally:
            windll.kernel32.LocalFree(output.pbData)


class ProtectedPayloadStore:
    def __init__(
        self,
        directory: Path,
        *,
        protector: PayloadProtector | None = None,
    ) -> None:
        self.directory = directory
        self.protector = protector or WindowsDpapiProtector()
        self.directory.mkdir(parents=True, exist_ok=True)

    def put(self, operation_id: str, payload: bytes) -> None:
        target = self._path(operation_id)
        encrypted = self.protector.protect(payload)
        descriptor, temporary = tempfile.mkstemp(prefix=".mime-", dir=self.directory)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(encrypted)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def get(self, operation_id: str) -> bytes:
        try:
            encrypted = self._path(operation_id).read_bytes()
            return self.protector.unprotect(encrypted)
        except FileNotFoundError:
            raise RuntimeError("protected MIME payload is unavailable") from None

    def delete(self, operation_id: str) -> None:
        self._path(operation_id).unlink(missing_ok=True)

    def _path(self, operation_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", operation_id):
            raise ValueError("invalid outbox operation identifier")
        return self.directory / f"{operation_id}.dpapi"
