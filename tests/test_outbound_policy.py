from __future__ import annotations

import asyncio
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from easy_mail.gateway import MailGateway, create_server
from easy_mail.models import AttachmentInput, EmailDraft
from easy_mail.outbox import DeliveryUnknown, OutboxError


class MemoryStore:
    def __init__(self):
        self.values = {"yandex_smtp_email": "sender@example.test", "send_enabled": "true"}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


class RecordingSender:
    def __init__(self):
        self.calls = []
        self.unknown = False

    def send(self, draft):
        self.calls.append(draft.message_id)
        if self.unknown:
            raise DeliveryUnknown()
        return draft.message_id


def install_policy(directory, store, **changes):
    policy = {
        "version": 1,
        "senders": ["sender@example.test"],
        "recipients": ["recipient@example.test", "copy@example.test"],
        "allow_cc": False,
        "allow_bcc": False,
        "max_attachments": 2,
        "max_total_attachment_bytes": 1024,
        "content_types": ["text/plain"],
        "max_sends_per_utc_day": 10,
        "expires_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }
    policy.update(changes)
    data = json.dumps(policy, sort_keys=True).encode()
    (directory / "outbound-policy.json").write_bytes(data)
    store.set("outbound_policy_sha256", hashlib.sha256(data).hexdigest())
    return policy


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    monkeypatch.delenv("YANDEX_EMAIL", raising=False)
    store = MemoryStore()
    install_policy(tmp_path, store)
    gateway = MailGateway(data_dir=tmp_path, store=store)
    sender = RecordingSender()
    gateway.outbox._sender = sender
    gateway.outbox._sent_archiver = None
    gateway.outbox._protected_payloads = None
    yield gateway, sender, store
    gateway.close()


def prepare(gateway, **changes):
    values = {"to": ["recipient@example.test"], "subject": "Synthetic", "body": "Test"}
    values.update(changes)
    return gateway.outbox.prepare(EmailDraft(**values), sender_email=gateway.email)


def test_policy_allows_exact_draft_without_cli_and_repeated_mcp_calls_do_not_resend(gateway):
    mail, sender, _ = gateway
    preview = prepare(mail)
    server = create_server(mail)

    async def exercise():
        async with create_connected_server_and_client_session(server) as client:
            args = {"operation_id": preview.operation_id, "expected_revision": preview.revision}
            first = await client.call_tool("mail_request_send", args)
            second = await client.call_tool("mail_request_send", args)
            return first, second

    first, second = asyncio.run(exercise())
    assert first.isError is False
    assert first.structuredContent["state"] == "smtp_accepted"
    assert second.structuredContent["state"] == "smtp_accepted"
    assert sender.calls == [preview.message_id]


@pytest.mark.parametrize(
    ("draft_changes", "policy_changes"),
    [
        ({"to": ["other@example.test"]}, {}),
        ({"cc": ["copy@example.test"]}, {}),
        ({"bcc": ["copy@example.test"]}, {}),
        ({}, {"senders": ["other@example.test"]}),
        ({}, {"expires_at": "2000-01-01T00:00:00+00:00"}),
    ],
)
def test_policy_rejects_out_of_scope_without_smtp(gateway, tmp_path, draft_changes, policy_changes):
    mail, sender, store = gateway
    install_policy(tmp_path, store, **policy_changes)
    preview = prepare(mail, **draft_changes)
    with pytest.raises((OutboxError, PermissionError)):
        mail.outbox.send(preview.operation_id, preview.revision)
    assert sender.calls == []


@pytest.mark.parametrize("disable", ["gate", "revoke", "change"])
def test_revocation_and_unapproved_policy_edits_fail_closed(gateway, tmp_path, disable):
    mail, sender, store = gateway
    preview = prepare(mail)
    if disable == "gate":
        store.set("send_enabled", "false")
    elif disable == "revoke":
        store.delete("outbound_policy_sha256")
    else:
        (tmp_path / "outbound-policy.json").write_text("{}", encoding="utf-8")
    with pytest.raises((OutboxError, PermissionError)):
        mail.outbox.send(preview.operation_id, preview.revision)
    assert sender.calls == []


def test_stale_revision_and_changed_payload_cannot_send(gateway):
    mail, sender, _ = gateway
    preview = prepare(mail)
    with pytest.raises(OutboxError, match="revision"):
        mail.outbox.send(preview.operation_id, preview.revision + 1)
    mail.outbox._drafts[preview.operation_id].to.append("copy@example.test")
    with pytest.raises(OutboxError, match="changed|digest"):
        mail.outbox.send(preview.operation_id, preview.revision)
    assert sender.calls == []


def test_attachment_bytes_are_checked_against_digest_and_policy(gateway):
    mail, sender, _ = gateway
    preview = prepare(
        mail,
        attachments=[AttachmentInput(filename="test.txt", content_type="text/plain", data=b"ok")],
    )
    mail.outbox._drafts[preview.operation_id].attachments[0] = AttachmentInput(
        filename="test.txt", content_type="text/plain", data=b"changed"
    )
    with pytest.raises(OutboxError, match="changed|digest"):
        mail.outbox.send(preview.operation_id, preview.revision)
    assert sender.calls == []


def test_concurrent_requests_claim_only_once(gateway):
    mail, sender, _ = gateway
    preview = prepare(mail)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: mail.outbox.send(preview.operation_id, 1), range(2)))
    assert [result.state for result in results] == ["smtp_accepted", "smtp_accepted"]
    assert sender.calls == [preview.message_id]


def test_unknown_is_never_retried_and_blocks_other_operations(gateway):
    mail, sender, _ = gateway
    sender.unknown = True
    preview = prepare(mail)
    assert mail.outbox.send(preview.operation_id, 1).state == "unknown"
    assert mail.outbox.send(preview.operation_id, 1).state == "unknown"
    another = prepare(mail)
    with pytest.raises(OutboxError, match="unresolved"):
        mail.outbox.send(another.operation_id, 1)
    assert sender.calls == [preview.message_id]


def test_daily_limit_counts_claims_and_is_durable(gateway, tmp_path):
    mail, sender, store = gateway
    install_policy(tmp_path, store, max_sends_per_utc_day=1)
    first, second = prepare(mail), prepare(mail)
    assert mail.outbox.send(first.operation_id, 1).state == "smtp_accepted"
    with pytest.raises(OutboxError, match="limit"):
        mail.outbox.send(second.operation_id, 1)
    assert sender.calls == [first.message_id]


def test_reply_headers_require_local_review_and_cannot_trigger_automatic_send(gateway):
    mail, sender, _ = gateway
    preview = prepare(
        mail, in_reply_to="<incoming@example.test>", references=["<incoming@example.test>"]
    )
    with pytest.raises((OutboxError, PermissionError)):
        mail.outbox.send(preview.operation_id, 1)
    assert sender.calls == []


@pytest.mark.parametrize(
    "attachment",
    [
        AttachmentInput(filename="test.exe", content_type="application/octet-stream", data=b"test"),
        AttachmentInput(filename="test.txt", content_type="text/plain", data=b"x" * 1025),
        AttachmentInput(filename="test.pdf", content_type="text/plain", data=b"test"),
    ],
)
def test_attachment_policy_rejects_disallowed_bytes_or_type(gateway, attachment):
    mail, sender, _ = gateway
    preview = prepare(mail, attachments=[attachment])
    with pytest.raises((OutboxError, PermissionError)):
        mail.outbox.send(preview.operation_id, 1)
    assert sender.calls == []


def test_reply_provenance_survives_removing_thread_headers(gateway, monkeypatch):
    mail, sender, _ = gateway

    class UntrustedMailbox:
        async def get_message(self, message_id):
            return {
                "from": "recipient@example.test",
                "subject": "Synthetic incoming",
                "message_id": "<incoming@example.test>",
                "references": [],
            }

    monkeypatch.setattr(mail, "yandex", lambda: UntrustedMailbox())
    server = create_server(mail)

    async def exercise():
        async with create_connected_server_and_client_session(server) as client:
            reply = await client.call_tool(
                "prepare_reply", {"message_id": "synthetic-id", "body": "Synthetic reply"}
            )
            assert reply.isError is False
            preview = reply.structuredContent
            edited = await client.call_tool(
                "mail_update_draft",
                {
                    "operation_id": preview["operation_id"],
                    "expected_revision": preview["revision"],
                    "idempotency_key": "remove-thread",
                    "changes": {"in_reply_to": None, "references": []},
                },
            )
            assert edited.isError is False
            preview = edited.structuredContent
            return await client.call_tool(
                "mail_request_send",
                {"operation_id": preview["operation_id"], "expected_revision": preview["revision"]},
            )

    result = asyncio.run(exercise())
    assert result.isError is True
    assert sender.calls == []


@pytest.mark.parametrize("tool", ["send_email", "mail_request_send"])
def test_all_mcp_send_routes_enforce_policy_even_after_local_confirmation(gateway, tmp_path, tool):
    mail, sender, store = gateway
    install_policy(tmp_path, store, recipients=["other@example.test"])
    preview = prepare(mail)
    mail.outbox.approve_local(preview.operation_id, preview.digest)
    server = create_server(mail)

    async def exercise():
        async with create_connected_server_and_client_session(server) as client:
            args = {"operation_id": preview.operation_id}
            if tool == "mail_request_send":
                args["expected_revision"] = preview.revision
            return await client.call_tool(tool, args)

    assert asyncio.run(exercise()).isError is True
    assert sender.calls == []


def test_revoke_during_preflight_does_not_leave_recovery_copy(gateway, tmp_path):
    mail, sender, store = gateway

    class RevokingArchiver:
        def verify_authorization(self):
            store.set("send_enabled", "false")

    class PreparedSender(RecordingSender):
        def prepare_message(self, draft):
            from easy_mail.smtp import PreparedSmtpMessage

            raw = b"synthetic MIME"
            return PreparedSmtpMessage(draft.message_id, raw, hashlib.sha256(raw).hexdigest())

        def send_prepared(self, draft, prepared):
            return self.send(draft)

    from easy_mail.protected_payload import ProtectedPayloadStore

    class TestProtector:
        def protect(self, payload):
            return b"protected:" + payload

        def unprotect(self, payload):
            return payload.removeprefix(b"protected:")

    prepared_sender = PreparedSender()
    mail.outbox._sender = prepared_sender
    mail.outbox._sent_archiver = RevokingArchiver()
    mail.outbox._protected_payloads = ProtectedPayloadStore(
        tmp_path / "mime", protector=TestProtector()
    )
    preview = prepare(mail)
    with pytest.raises(OutboxError, match="send_disabled"):
        mail.outbox.send(preview.operation_id, 1)
    assert prepared_sender.calls == sender.calls == []
    assert list((tmp_path / "mime").iterdir()) == []


def test_revocation_after_durable_claim_removes_recovery_mime(gateway, tmp_path):
    from easy_mail.protected_payload import ProtectedPayloadStore
    from easy_mail.smtp import PreparedSmtpMessage

    mail, _, store = gateway

    class PreparedSender(RecordingSender):
        def prepare_message(self, draft):
            raw = b"synthetic MIME"
            return PreparedSmtpMessage(draft.message_id, raw, hashlib.sha256(raw).hexdigest())

        def send_prepared(self, draft, prepared):
            return self.send(draft)

    class Archiver:
        def verify_authorization(self):
            pass

    class RevokingProtector:
        def protect(self, payload):
            store.set("send_enabled", "false")
            return b"protected:" + payload

    sender = PreparedSender()
    mail.outbox._sender = sender
    mail.outbox._sent_archiver = Archiver()
    mail.outbox._protected_payloads = ProtectedPayloadStore(
        tmp_path / "mime", protector=RevokingProtector()
    )
    preview = prepare(mail)
    with pytest.raises(OutboxError, match="send_disabled"):
        mail.outbox.send(preview.operation_id, preview.revision)
    assert sender.calls == []
    assert mail.outbox.status(preview.operation_id).state == "failed"
    assert list((tmp_path / "mime").iterdir()) == []


def test_authorization_audit_does_not_store_message_or_recipient(gateway, tmp_path):
    mail, _, _ = gateway
    preview = prepare(mail, body="unique-private-body")
    mail.outbox.send(preview.operation_id, 1)
    rows = mail.outbox._journal._db.execute("SELECT * FROM authorization_audit").fetchall()
    assert any("allowed" in row for row in rows)
    assert "unique-private-body" not in repr(rows)
    assert "recipient@example.test" not in repr(rows)


def test_policy_claim_and_limit_survive_restart(tmp_path, monkeypatch):
    monkeypatch.delenv("YANDEX_EMAIL", raising=False)
    store = MemoryStore()
    install_policy(tmp_path, store, max_sends_per_utc_day=1)
    first = MailGateway(data_dir=tmp_path, store=store)
    sender = RecordingSender()
    first.outbox._sender = sender
    first.outbox._sent_archiver = None
    try:
        preview = prepare(first)
        assert first.outbox.send(preview.operation_id, 1).state == "smtp_accepted"
    finally:
        first.close()
    second = MailGateway(data_dir=tmp_path, store=store)
    second.outbox._sender = sender
    second.outbox._sent_archiver = None
    try:
        preview = prepare(second)
        with pytest.raises(OutboxError, match="limit"):
            second.outbox.send(preview.operation_id, 1)
        assert len(sender.calls) == 1
    finally:
        second.close()


def test_interrupted_policy_claim_is_unknown_after_restart(tmp_path, monkeypatch):
    monkeypatch.delenv("YANDEX_EMAIL", raising=False)
    store = MemoryStore()
    install_policy(tmp_path, store)
    first = MailGateway(data_dir=tmp_path, store=store)
    preview = prepare(first)
    entry = first.outbox._journal.get(preview.operation_id)
    authorization = first.outbound_authorizer.authorize(
        first.outbox._drafts[preview.operation_id], first.email, locally_confirmed=False
    )
    first.outbox._journal.claim_send(
        entry.operation_id,
        expected_revision=entry.revision,
        expected_digest=entry.digest,
        authorization=authorization,
    )
    first.close()
    second = MailGateway(data_dir=tmp_path, store=store)
    sender = RecordingSender()
    second.outbox._sender = sender
    second.outbox._sent_archiver = None
    try:
        assert second.outbox.status(preview.operation_id).state == "unknown"
        assert second.outbox.send(preview.operation_id, 1).state == "unknown"
        other = prepare(second)
        with pytest.raises(OutboxError, match="unresolved"):
            second.outbox.send(other.operation_id, 1)
        assert sender.calls == []
    finally:
        second.close()


@pytest.mark.parametrize("archive_failure", ["preflight", "append"])
def test_policy_send_preserves_separate_smtp_and_sent_outcomes(gateway, tmp_path, archive_failure):
    from easy_mail.protected_payload import ProtectedPayloadStore
    from easy_mail.smtp import PreparedSmtpMessage

    mail, _, _ = gateway

    class PreparedSender(RecordingSender):
        def prepare_message(self, draft):
            raw = f"Message-ID: {draft.message_id}\\r\\n\\r\\nSynthetic".encode()
            return PreparedSmtpMessage(draft.message_id, raw, hashlib.sha256(raw).hexdigest())

        def send_prepared(self, draft, prepared):
            return self.send(draft)

    class Archiver:
        def verify_authorization(self):
            if archive_failure == "preflight":
                raise RuntimeError("synthetic IMAP unavailable")

        def append_and_verify(self, *args, **kwargs):
            raise RuntimeError("synthetic APPEND failure")

    class Protector:
        def protect(self, payload):
            return b"protected:" + payload

        def unprotect(self, payload):
            return payload.removeprefix(b"protected:")

    sender = PreparedSender()
    mail.outbox._sender = sender
    mail.outbox._sent_archiver = Archiver()
    mail.outbox._protected_payloads = ProtectedPayloadStore(
        tmp_path / "mime", protector=Protector()
    )
    preview = prepare(mail)
    if archive_failure == "preflight":
        with pytest.raises(RuntimeError, match="IMAP unavailable"):
            mail.outbox.send(preview.operation_id, 1)
        assert sender.calls == []
        assert list((tmp_path / "mime").iterdir()) == []
    else:
        assert mail.outbox.send(preview.operation_id, 1).state == "sent_copy_pending"
        assert mail.outbox.send(preview.operation_id, 1).state == "sent_copy_pending"
        assert sender.calls == [preview.message_id]
        assert mail.outbox._protected_payloads.get(preview.operation_id)
