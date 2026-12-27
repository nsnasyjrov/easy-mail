from __future__ import annotations

import hashlib
import hmac
import os
import re
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile, ZipFile

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from easy_mail.auth import SecretStore
from easy_mail.models import AttachmentInput, EmailDraft
from easy_mail.storage import OutboxError, SendAuthorization

ContentType = Literal[
    "text/plain",
    "text/csv",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
]

_EXTENSIONS = {
    "text/plain": ".txt",
    "text/csv": ".csv",
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
}
_ADDRESS = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
)
_POLICY_LIMIT = 128 * 1024


def _address(value: str) -> str:
    if len(value) > 254 or not _ADDRESS.fullmatch(value):
        raise ValueError("policy addresses must be bare ASCII mailbox addresses")
    local, domain = value.rsplit("@", 1)
    if local.startswith(".") or local.endswith(".") or ".." in local:
        raise ValueError("invalid mailbox local part")
    return f"{local}@{domain.lower()}"


class OutboundPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    version: Literal[1]
    senders: list[str] = Field(min_length=1, max_length=20)
    recipients: list[str] = Field(min_length=1, max_length=500)
    allow_cc: bool = False
    allow_bcc: bool = False
    max_attachments: int = Field(default=0, ge=0, le=20)
    max_total_attachment_bytes: int = Field(default=0, ge=0, le=20 * 1024 * 1024)
    content_types: list[ContentType] = Field(default_factory=list, max_length=4)
    max_sends_per_utc_day: int = Field(ge=1, le=1000)
    expires_at: datetime

    @field_validator("senders", "recipients")
    @classmethod
    def validate_addresses(cls, values: list[str]) -> list[str]:
        normalized = [_address(value) for value in values]
        if len(set(normalized)) != len(normalized):
            raise ValueError("policy addresses must be unique")
        return normalized

    @field_validator("expires_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("policy expiry must include a timezone")
        return value

    @model_validator(mode="after")
    def require_attachment_limits(self) -> OutboundPolicy:
        if self.max_attachments and (not self.max_total_attachment_bytes or not self.content_types):
            raise ValueError("attachment permission requires a byte limit and content types")
        return self

    def check(self, draft: EmailDraft, sender: str | None, *, locally_confirmed: bool) -> None:
        if datetime.now(UTC) >= self.expires_at:
            raise PolicyDenied("policy_expired")
        try:
            actual_sender = _address(sender or "")
            recipients = [_address(value) for value in [*draft.to, *draft.cc, *draft.bcc]]
        except ValueError:
            raise PolicyDenied("invalid_address") from None
        if actual_sender not in self.senders:
            raise PolicyDenied("sender_not_allowed")
        if not recipients or any(value not in self.recipients for value in recipients):
            raise PolicyDenied("recipient_not_allowed")
        if (draft.cc and not self.allow_cc) or (draft.bcc and not self.allow_bcc):
            raise PolicyDenied("cc_bcc_not_allowed")
        # A reply can originate in untrusted mail. Require the separate local review.
        if (draft.in_reply_to or draft.references) and not locally_confirmed:
            raise PolicyDenied("reply_requires_local_review")
        if len(draft.attachments) > self.max_attachments:
            raise PolicyDenied("attachment_count")
        if sum(len(item.data) for item in draft.attachments) > self.max_total_attachment_bytes:
            raise PolicyDenied("attachment_size")
        for item in draft.attachments:
            if item.content_type not in self.content_types or not _valid_file(item):
                raise PolicyDenied("attachment_type")


class PolicyDenied(OutboxError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"outbound authorization denied: {reason}")


def _valid_file(item: AttachmentInput) -> bool:
    if not item.filename.lower().endswith(_EXTENSIONS[item.content_type]):
        return False
    if item.content_type in {"text/plain", "text/csv"}:
        try:
            return "\x00" not in item.data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return False
    if item.content_type == "application/pdf":
        return item.data.startswith(b"%PDF-")
    try:
        from io import BytesIO

        with ZipFile(BytesIO(item.data)) as archive:
            entries = archive.infolist()
            if len(entries) > 4096 or sum(entry.file_size for entry in entries) > 100 * 1024 * 1024:
                return False
            names = {entry.filename for entry in entries}
            if not {"[Content_Types].xml", "xl/workbook.xml"} <= names:
                return False
            return all(
                not entry.flag_bits & 1
                and not entry.filename.startswith(("/", "\\"))
                and "\\" not in entry.filename
                and ".." not in entry.filename.split("/")
                and not entry.filename.lower().endswith("vbaproject.bin")
                for entry in entries
            )
    except (BadZipFile, OSError, ValueError):
        return False


def read_policy_bytes(path: Path) -> bytes:
    try:
        with path.open("rb") as stream:
            data = stream.read(_POLICY_LIMIT + 1)
    except OSError:
        raise PolicyDenied("policy_unavailable") from None
    if len(data) > _POLICY_LIMIT:
        raise PolicyDenied("policy_invalid")
    return data


def parse_policy(data: bytes) -> OutboundPolicy:
    try:
        return OutboundPolicy.model_validate_json(data)
    except ValueError:
        raise PolicyDenied("policy_invalid") from None


def install_policy(path: Path, store: SecretStore, data: bytes) -> None:
    if len(data) > _POLICY_LIMIT:
        raise PolicyDenied("policy_invalid")
    policy = parse_policy(data)
    if policy.expires_at <= datetime.now(UTC):
        raise PolicyDenied("policy_expired")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Disable before replacing the file. Any partial installation remains closed.
    store.set("send_enabled", "false")
    store.delete("outbound_policy_sha256")
    descriptor, temporary = tempfile.mkstemp(prefix=".outbound-policy-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    store.set("outbound_policy_sha256", hashlib.sha256(data).hexdigest())
    store.set("send_enabled", "true")


def disable_policy(store: SecretStore) -> None:
    store.set("send_enabled", "false")
    store.delete("outbound_policy_sha256")


class LocalOutboundAuthorizer:
    def __init__(
        self, path: Path, store: SecretStore, sender: str, enabled: Callable[[], bool]
    ) -> None:
        self.path = path
        self.store = store
        self.sender = sender
        self.enabled = enabled

    def active_policy(self) -> tuple[OutboundPolicy, str]:
        if not self.enabled():
            raise PolicyDenied("send_disabled")
        expected = self.store.get("outbound_policy_sha256")
        if not expected:
            raise PolicyDenied("policy_not_activated")
        data = read_policy_bytes(self.path)
        digest = hashlib.sha256(data).hexdigest()
        if not hmac.compare_digest(expected, digest):
            raise PolicyDenied("policy_changed")
        policy = parse_policy(data)
        if policy.expires_at <= datetime.now(UTC):
            raise PolicyDenied("policy_expired")
        return policy, digest

    def authorize(
        self, draft: EmailDraft, sender: str | None, *, locally_confirmed: bool
    ) -> SendAuthorization:
        policy, digest = self.active_policy()
        if not self.sender or sender != self.sender:
            raise PolicyDenied("sender_mismatch")
        policy.check(draft, sender, locally_confirmed=locally_confirmed)
        return SendAuthorization(
            policy_sha256=digest,
            max_per_utc_day=policy.max_sends_per_utc_day,
            mode="local_review" if locally_confirmed else "policy",
        )

    def status(self) -> str:
        try:
            self.active_policy()
        except PolicyDenied as exc:
            return exc.reason
        return "policy"
