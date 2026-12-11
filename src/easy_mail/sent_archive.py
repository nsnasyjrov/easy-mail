from __future__ import annotations

import hashlib
import imaplib
import re
import ssl
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from typing import Protocol, cast


class SentArchiveError(RuntimeError):
    """The Sent copy could not be safely verified."""


class SentArchiveOutcomeUnknown(SentArchiveError):
    """APPEND may have succeeded; reconcile by Message-ID before retrying."""


class ImapClient(Protocol):
    def authenticate(
        self, mechanism: str, authobject: Callable[[bytes], bytes | None]
    ) -> object: ...
    def list(self, directory: str | None = None, pattern: str | None = None) -> object: ...
    def select(self, mailbox: str, readonly: bool = False) -> object: ...
    def uid(self, command: str, *args: str) -> object: ...
    def append(
        self, mailbox: str, flags: str | None, date_time: object, message: bytes
    ) -> object: ...
    def logout(self) -> object: ...


@dataclass(frozen=True)
class SentArchiveResult:
    mailbox: str
    attachment_sha256: tuple[str, ...]


class YandexSentArchiver:
    def __init__(
        self,
        username: str,
        token_provider: Callable[[], str],
        *,
        imap_factory: Callable[[], ImapClient] | None = None,
        append_scope_confirmed: Callable[[], bool] | None = None,
        host: str = "imap.yandex.com",
        port: int = 993,
        timeout: float = 30,
    ) -> None:
        self.username = username
        self.token_provider = token_provider
        self.append_scope_confirmed = append_scope_confirmed or (lambda: True)
        if imap_factory is None:

            def create_imap() -> ImapClient:
                return cast(
                    ImapClient,
                    imaplib.IMAP4_SSL(
                        host, port, ssl_context=ssl.create_default_context(), timeout=timeout
                    ),
                )

            self.imap_factory = create_imap
        else:
            self.imap_factory = imap_factory

    def verify_authorization(self) -> str:
        if not self.append_scope_confirmed():
            raise SentArchiveError("Yandex mail:imap_full permission is not confirmed locally")
        client = self.imap_factory()
        try:
            client.authenticate("XOAUTH2", _xoauth2_auth(self.username, self.token_provider()))
            mailbox = _discover_sent(client)
            _require_ok(client.select(mailbox, readonly=True), "cannot select Sent mailbox")
            return mailbox
        except SentArchiveError:
            raise
        except (OSError, TimeoutError, imaplib.IMAP4.abort, imaplib.IMAP4.error):
            raise SentArchiveError("IMAP authorization or connection failed") from None
        finally:
            try:
                client.logout()
            except (OSError, imaplib.IMAP4.abort, imaplib.IMAP4.error):
                pass

    def append_and_verify(
        self,
        mime_bytes: bytes,
        *,
        message_id: str,
        attachments: Sequence[tuple[str, str]],
        append_if_missing: bool = True,
    ) -> SentArchiveResult:
        if not re.fullmatch(r"<[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+>", message_id):
            raise SentArchiveError("invalid Message-ID")
        parsed = BytesParser(policy=policy.default).parsebytes(mime_bytes)
        if parsed.get("Message-ID") != message_id:
            raise SentArchiveError("MIME Message-ID mismatch")
        client = self.imap_factory()
        try:
            token = self.token_provider()
            client.authenticate("XOAUTH2", _xoauth2_auth(self.username, token))
            mailbox = _discover_sent(client)
            _require_ok(client.select(mailbox, readonly=False), "cannot select Sent mailbox")
            existing = _find_by_message_id(client, message_id)
            if len(existing) > 1:
                raise SentArchiveError("duplicate Message-ID in Sent mailbox")
            if existing:
                return _verify(existing[0], message_id, attachments, mailbox)
            if not append_if_missing:
                raise SentArchiveError("no existing Sent copy found; automatic APPEND is disabled")
            try:
                response = client.append(mailbox, None, None, mime_bytes)
            except (OSError, TimeoutError, imaplib.IMAP4.abort, imaplib.IMAP4.error):
                raise SentArchiveOutcomeUnknown(
                    "Sent APPEND outcome is unknown; reconcile Message-ID before retry"
                ) from None
            _require_ok(response, "Sent APPEND was rejected")
            found = _find_by_message_id(client, message_id)
            if len(found) != 1:
                raise SentArchiveOutcomeUnknown(
                    "Sent APPEND was accepted but the copy could not be uniquely verified"
                )
            return _verify(found[0], message_id, attachments, mailbox)
        finally:
            try:
                client.logout()
            except (OSError, imaplib.IMAP4.abort, imaplib.IMAP4.error):
                pass


def _xoauth2_auth(username: str, token: str) -> Callable[[bytes], bytes | None]:
    payload = f"user={username}\x01auth=Bearer {token}\x01\x01"
    if any(char in payload for char in ("\x00", "\r", "\n")) or not payload.isascii():
        raise SentArchiveError("IMAP OAuth credentials are invalid")

    def callback(_challenge: bytes) -> bytes:
        return payload.encode("ascii")

    return callback


def _require_ok(response: object, error: str) -> list[object]:
    if not isinstance(response, tuple) or len(response) != 2 or response[0] != "OK":
        raise SentArchiveError(error)
    data: object = response[1]
    return data if isinstance(data, list) else []


def _discover_sent(client: ImapClient) -> str:
    response = client.list("", "*")
    rows = _require_ok(response, "cannot list IMAP mailboxes")
    matches: list[str] = []
    for row in rows:
        if not isinstance(row, bytes):
            continue
        match = re.match(rb"\(([^)]*)\)\s+(?:\"(?:[^\"\\]|\\.)*\"|NIL)\s+(.+)$", row)
        if match is None or not re.search(rb"(?:^|\s)\\Sent(?:\s|$)", match.group(1), re.I):
            continue
        raw_name = match.group(2).strip()
        if raw_name.startswith(b'"') and raw_name.endswith(b'"'):
            raw_name = re.sub(rb"\\([\\\"])", rb"\1", raw_name[1:-1])
        elif raw_name.startswith(b"{"):
            raise SentArchiveError("literal mailbox names are unsupported")
        try:
            matches.append(raw_name.decode("ascii"))
        except UnicodeDecodeError:
            raise SentArchiveError("Sent mailbox name is not valid modified UTF-7") from None
    if len(matches) != 1:
        raise SentArchiveError("IMAP special-use Sent mailbox is missing or ambiguous")
    return matches[0]


def _find_by_message_id(client: ImapClient, message_id: str) -> list[bytes]:
    response = client.uid("SEARCH", "HEADER", "Message-ID", message_id)
    rows = _require_ok(response, "Sent mailbox search failed")
    if not rows or not isinstance(rows[0], bytes) or not rows[0].strip():
        return []
    try:
        uids = rows[0].decode("ascii").split()
    except UnicodeDecodeError:
        raise SentArchiveError("IMAP returned invalid search results") from None
    found: list[bytes] = []
    for uid in uids:
        response = client.uid("FETCH", uid, "(BODY.PEEK[])")
        rows = _require_ok(response, "cannot fetch Sent message")
        raw = next(
            (
                item[1]
                for item in rows
                if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes)
            ),
            None,
        )
        if isinstance(raw, bytes):
            found.append(raw)
    return found


def _verify(
    raw: bytes,
    message_id: str,
    expected_attachments: Sequence[tuple[str, str]],
    mailbox: str,
) -> SentArchiveResult:
    message = BytesParser(policy=policy.default).parsebytes(raw)
    if message.get("Message-ID") != message_id:
        raise SentArchiveError("Sent message has a mismatched Message-ID")
    actual: list[tuple[str, str]] = []
    for part in message.iter_attachments():
        filename = part.get_filename()
        payload = part.get_payload(decode=True)
        if filename is None or not isinstance(payload, bytes):
            raise SentArchiveError("Sent attachment could not be verified")
        actual.append((filename, hashlib.sha256(payload).hexdigest()))
    expected = list(expected_attachments)
    if actual != expected:
        raise SentArchiveError("Sent attachment names or SHA-256 values do not match")
    return SentArchiveResult(mailbox, tuple(digest for _, digest in actual))


def attachment_manifest(mime_bytes: bytes) -> tuple[tuple[str, str], ...]:
    message = BytesParser(policy=policy.default).parsebytes(mime_bytes)
    result: list[tuple[str, str]] = []
    for part in message.iter_attachments():
        filename = part.get_filename()
        payload = part.get_payload(decode=True)
        if filename is None or not isinstance(payload, bytes):
            raise SentArchiveError("MIME attachment could not be verified")
        result.append((filename, hashlib.sha256(payload).hexdigest()))
    return tuple(result)
