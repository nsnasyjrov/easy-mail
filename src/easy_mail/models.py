from __future__ import annotations

import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_TOTAL_ATTACHMENT_BYTES = 20 * 1024 * 1024
_EMAIL = re.compile(r"^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$")


class AttachmentInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    filename: str = Field(min_length=1, max_length=255)
    data: bytes = Field(max_length=MAX_ATTACHMENT_BYTES)
    content_type: str = "application/octet-stream"

    @field_validator("filename")
    @classmethod
    def safe_filename(cls, value: str) -> str:
        if any(char in value for char in ("\r", "\n", "\x00")):
            raise ValueError("filename contains invalid control characters")
        normalized = value.replace("\\", "/").rsplit("/", 1)[-1]
        if not normalized:
            raise ValueError("filename must contain a name")
        return normalized

    @field_validator("content_type")
    @classmethod
    def valid_content_type(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+", value):
            raise ValueError("invalid content type")
        return value


class EmailDraft(BaseModel):
    model_config = ConfigDict(frozen=True)

    to: Annotated[list[str], Field(min_length=1, max_length=100)]
    subject: str = Field(max_length=998)
    body: str = Field(max_length=1_000_000)
    cc: list[str] = Field(default_factory=list, max_length=100)
    bcc: list[str] = Field(default_factory=list, max_length=100)
    message_id: str | None = None
    in_reply_to: str | None = None
    references: list[str] = Field(default_factory=list, max_length=100)
    attachments: list[AttachmentInput] = Field(default_factory=list, max_length=20)

    @field_validator("to", "cc", "bcc")
    @classmethod
    def valid_addresses(cls, values: list[str]) -> list[str]:
        for value in values:
            if not _EMAIL.fullmatch(value):
                raise ValueError("invalid email address")
        return values

    @field_validator("subject", "message_id", "in_reply_to")
    @classmethod
    def no_header_injection(cls, value: str | None) -> str | None:
        if value is not None and ("\r" in value or "\n" in value):
            raise ValueError("header values may not contain line breaks")
        return value

    @field_validator("references")
    @classmethod
    def safe_references(cls, values: list[str]) -> list[str]:
        if any("\r" in value or "\n" in value for value in values):
            raise ValueError("reference headers may not contain line breaks")
        return values

    @model_validator(mode="after")
    def bounded_total_attachments(self) -> EmailDraft:
        if sum(len(item.data) for item in self.attachments) > MAX_TOTAL_ATTACHMENT_BYTES:
            raise ValueError("combined attachments exceed the 20 MiB size limit")
        return self


class AttachmentMetadata(BaseModel):
    filename: str
    content_type: str
    size_bytes: int
    sha256: str


class OperationPreview(BaseModel):
    operation_id: str
    revision: int = 1
    digest: str
    expires_at: str
    from_address: str | None = None
    to: list[str]
    cc: list[str]
    bcc: list[str]
    subject: str
    body: str
    message_id: str | None
    in_reply_to: str | None
    references: list[str]
    attachment_names: list[str]
    attachment_sha256: list[str]
    attachment_details: list[AttachmentMetadata] = Field(default_factory=list)


class SendResult(BaseModel):
    operation_id: str
    state: str
    message_id: str | None = None
    detail: str
