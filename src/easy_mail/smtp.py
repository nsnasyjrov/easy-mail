from __future__ import annotations

import re
import smtplib
import ssl
from collections.abc import Callable
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Any, cast

from easy_mail.models import EmailDraft
from easy_mail.outbox import DeliveryUnknown


class SmtpError(RuntimeError):
    pass


def xoauth2_payload(username: str, access_token: str) -> bytes:
    if any(char in username + access_token for char in ("\x00", "\r", "\n")):
        raise ValueError("XOAUTH2 credentials contain invalid control characters")
    return f"user={username}\x01auth=Bearer {access_token}\x01\x01".encode()


class SmtpAdapter:
    def __init__(
        self,
        username: str,
        token_provider: Callable[[], str],
        *,
        host: str = "smtp.yandex.com",
        port: int = 465,
        timeout: float = 30,
    ) -> None:
        self.username = username
        self.token_provider = token_provider
        self.host = host
        self.port = port
        self.timeout = timeout

    def build_message(self, draft: EmailDraft) -> bytes:
        if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", self.username):
            raise ValueError("SMTP mailbox address is invalid")
        message = EmailMessage()
        message["From"] = self.username
        message["To"] = ", ".join(draft.to)
        if draft.cc:
            message["Cc"] = ", ".join(draft.cc)
        message["Subject"] = draft.subject
        message["Message-ID"] = draft.message_id or make_msgid()
        if draft.in_reply_to:
            message["In-Reply-To"] = draft.in_reply_to
        if draft.references:
            message["References"] = " ".join(draft.references)
        message.set_content(draft.body)
        for attachment in draft.attachments:
            maintype, subtype = attachment.content_type.split("/", 1)
            message.add_attachment(
                attachment.data,
                maintype=maintype,
                subtype=subtype,
                filename=attachment.filename,
            )
        return message.as_bytes()

    def send(self, draft: EmailDraft) -> str:
        message_id = draft.message_id or make_msgid()
        draft = draft.model_copy(update={"message_id": message_id})
        raw_message = self.build_message(draft)
        token = self.token_provider()
        context = ssl.create_default_context()
        smtp: smtplib.SMTP_SSL | None = None
        try:
            smtp = smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout, context=context)
            smtp.ehlo()
            smtp.auth(
                "XOAUTH2",
                cast(Any, lambda _challenge: xoauth2_payload(self.username, token)),
            )
            code, _response = smtp.mail(self.username)
            if code != 250:
                raise SmtpError(f"SMTP sender rejected with status {code}")
            recipients = [*draft.to, *draft.cc, *draft.bcc]
            for recipient in recipients:
                code, _response = smtp.rcpt(recipient)
                if code not in (250, 251):
                    raise SmtpError(f"SMTP recipient rejected with status {code}")
            try:
                code, _response = smtp.data(raw_message)
            except (smtplib.SMTPServerDisconnected, OSError, TimeoutError) as exc:
                raise DeliveryUnknown from exc
            if code < 200 or code >= 300:
                raise SmtpError(f"SMTP message rejected with status {code}")
        except DeliveryUnknown:
            raise
        except SmtpError:
            raise
        except smtplib.SMTPException as exc:
            raise SmtpError("SMTP connection or authentication failed") from exc
        except (OSError, TimeoutError) as exc:
            raise SmtpError("SMTP connection failed before message submission") from exc
        finally:
            if smtp is not None:
                try:
                    smtp.close()
                except OSError:
                    pass
        return message_id
