from __future__ import annotations

import base64
import smtplib
from email import message_from_bytes
from email.policy import default

import pytest

from easy_mail.models import EmailDraft
from easy_mail.outbox import DeliveryUnknown
from easy_mail.smtp import SmtpAdapter, SmtpError, xoauth2_payload


class SyntheticSMTP(smtplib.SMTP_SSL):
    auth_replies: list[tuple[int, bytes]] = []
    default_rcpt_code = 250
    disconnect_during_data = False
    instance: SyntheticSMTP | None = None

    def __init__(self, *args, **kwargs):
        type(self).instance = self
        self.auth_replies = list(type(self).auth_replies)
        self.commands: list[tuple[str, str]] = []
        self.rcpt_code = type(self).default_rcpt_code
        self.disconnect = type(self).disconnect_during_data
        self.submitted: bytes | None = None

    def docmd(self, command, argument=""):
        self.commands.append((command, argument))
        return self.auth_replies.pop(0)

    def ehlo(self):
        return 250, b"ok"

    def mail(self, sender):
        return 250, b"ok"

    def rcpt(self, recipient):
        return self.rcpt_code, b"ok" if self.rcpt_code == 250 else b"rejected"

    def data(self, message):
        self.submitted = message
        if self.disconnect:
            raise smtplib.SMTPServerDisconnected("synthetic disconnect")
        return 250, b"accepted"

    def close(self):
        return None


def install_synthetic_smtp(monkeypatch, *, auth_replies=None, rcpt_code=250, disconnect=False):
    SyntheticSMTP.auth_replies = auth_replies or [(235, b"authenticated")]
    SyntheticSMTP.default_rcpt_code = rcpt_code
    SyntheticSMTP.disconnect_during_data = disconnect
    monkeypatch.setattr("easy_mail.smtp.smtplib.SMTP_SSL", SyntheticSMTP)


def test_smtp_adapter_executes_stdlib_auth_initial_response(monkeypatch):
    install_synthetic_smtp(monkeypatch)
    draft = EmailDraft(to=["recipient@example.test"], subject="Hi", body="Привет")

    result = SmtpAdapter("user@example.test", lambda: "token").send(draft)

    smtp = SyntheticSMTP.instance
    assert smtp is not None
    assert result.startswith("<")
    command, argument = smtp.commands[0]
    assert command == "AUTH"
    mechanism, encoded = argument.split(" ", 1)
    assert mechanism == "XOAUTH2"
    assert base64.b64decode(encoded).decode("ascii") == xoauth2_payload(
        "user@example.test", "token"
    )
    assert smtp.submitted is not None
    assert b"Content-Transfer-Encoding: quoted-printable\r\n" in smtp.submitted
    assert b"\n" not in smtp.submitted.replace(b"\r\n", b"")
    assert b"=D0=" in smtp.submitted


def test_smtp_submission_uses_one_prepared_mime_with_stable_date_and_message_id(monkeypatch):
    install_synthetic_smtp(monkeypatch)
    draft = EmailDraft(
        to=["recipient@example.test"],
        subject="Report",
        body="Attached.",
        message_id="<stable@example.test>",
    )
    adapter = SmtpAdapter("user@example.test", lambda: "token")

    prepared = adapter.prepare_message(draft)
    result = adapter.send_prepared(draft, prepared)

    parsed = message_from_bytes(prepared.mime_bytes, policy=default)
    assert result == "<stable@example.test>"
    assert parsed["Message-ID"] == "<stable@example.test>"
    assert parsed["Date"] is not None
    assert SyntheticSMTP.instance is not None
    assert SyntheticSMTP.instance.submitted == prepared.mime_bytes


def test_smtp_auth_handles_challenge_with_empty_xoauth2_response(monkeypatch):
    challenge = base64.b64encode(b'{"status":"401"}')
    install_synthetic_smtp(
        monkeypatch, auth_replies=[(334, challenge), (235, b"ok")]
    )
    draft = EmailDraft(to=["recipient@example.test"], subject="Hi", body="Body")

    SmtpAdapter("user@example.test", lambda: "token").send(draft)

    smtp = SyntheticSMTP.instance
    assert smtp is not None
    assert smtp.commands[1] == ("", "")


def test_smtp_auth_rejection_is_sanitized(monkeypatch):
    install_synthetic_smtp(monkeypatch, auth_replies=[(535, b"invalid token")])
    draft = EmailDraft(to=["recipient@example.test"], subject="Hi", body="Body")

    with pytest.raises(SmtpError, match="authentication failed") as error:
        SmtpAdapter("user@example.test", lambda: "never-log-this-token").send(draft)

    assert "never-log-this-token" not in str(error.value)


def test_smtp_auth_rejection_invalidates_access_token(monkeypatch):
    install_synthetic_smtp(monkeypatch, auth_replies=[(535, b"revoked")])
    invalidated = []

    with pytest.raises(SmtpError):
        SmtpAdapter(
            "user@example.test", lambda: "token", on_auth_failure=lambda: invalidated.append(True)
        ).verify_authorization()

    assert invalidated == [True]


def test_smtp_authorization_check_does_not_send_message(monkeypatch):
    install_synthetic_smtp(monkeypatch)

    SmtpAdapter("user@example.test", lambda: "token").verify_authorization()

    assert SyntheticSMTP.instance is not None
    assert SyntheticSMTP.instance.submitted is None
    assert SyntheticSMTP.instance.commands[0][0] == "AUTH"


def test_rcpt_rejection_stops_before_data(monkeypatch):
    install_synthetic_smtp(monkeypatch, rcpt_code=550)
    draft = EmailDraft(to=["recipient@example.test"], subject="Hi", body="Body")

    with pytest.raises(SmtpError, match="recipient rejected"):
        SmtpAdapter("user@example.test", lambda: "token").send(draft)
    assert SyntheticSMTP.instance is not None
    assert SyntheticSMTP.instance.submitted is None


def test_disconnect_after_data_is_unknown(monkeypatch):
    install_synthetic_smtp(monkeypatch, disconnect=True)
    draft = EmailDraft(to=["recipient@example.test"], subject="Hi", body="Body")

    with pytest.raises(DeliveryUnknown):
        SmtpAdapter("user@example.test", lambda: "token").send(draft)
    assert SyntheticSMTP.instance is not None
    assert SyntheticSMTP.instance.submitted is not None
