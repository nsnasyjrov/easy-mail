from __future__ import annotations

import asyncio

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from easy_mail.gateway import MailGateway, create_server, default_data_dir
from easy_mail.models import EmailDraft
from easy_mail.protected_payload import ProtectedPayloadStore
from easy_mail.storage import OperationState


class MemorySecretStore:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


def test_local_mcp_client_discovers_required_tools(tmp_path):
    server = create_server(MailGateway(data_dir=tmp_path, store=MemorySecretStore()))

    async def get_names():
        async with create_connected_server_and_client_session(server) as client:
            result = await client.list_tools()
            return {tool.name: tool.inputSchema for tool in result.tools}

    names = asyncio.run(get_names())

    assert set(names) == {
        "get_mail_status",
        "list_mail_capabilities",
        "search_messages",
        "read_message",
        "get_attachment",
        "prepare_email",
        "prepare_reply",
        "confirm_send",
        "send_email",
        "get_send_status",
        "mail_prepare_draft",
        "mail_get_draft",
        "mail_update_draft",
        "mail_add_attachment",
        "mail_get_approval_status",
        "mail_request_send",
        "mail_get_send_status",
        "mail_list_outbound_history",
        "mail_cancel_draft",
        "mail_verify_sent_copy",
    }
    assert "from" not in names["mail_prepare_draft"]["properties"]
    assert "message_id" not in names["mail_prepare_draft"]["properties"]


def test_agent_cannot_confirm_send_through_mcp(tmp_path):
    gateway = MailGateway(data_dir=tmp_path, store=MemorySecretStore())
    preview = gateway.outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body"),
        sender_email="sender@example.test",
    )
    server = create_server(gateway)

    async def try_approval():
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool(
                "confirm_send",
                {
                    "operation_id": preview.operation_id,
                    "digest": preview.digest,
                    "confirmation_phrase": "I CONFIRM SEND",
                },
            )

    result = asyncio.run(try_approval())

    assert result.isError is True
    assert gateway.outbox.status(preview.operation_id).state == OperationState.PREPARED


def test_unconfirmed_send_is_blocked_through_mcp_even_when_sending_enabled(tmp_path):
    gateway = MailGateway(data_dir=tmp_path, store=MemorySecretStore())
    calls = []

    class SyntheticSender:
        def send(self, draft):
            calls.append(draft.message_id)
            return draft.message_id

    gateway.outbox._sender = SyntheticSender()
    gateway.store.set("send_enabled", "true")
    preview = gateway.outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body"),
        sender_email="sender@example.test",
    )
    server = create_server(gateway)

    async def try_send():
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool("send_email", {"operation_id": preview.operation_id})

    result = asyncio.run(try_send())

    assert result.isError is True
    assert gateway.outbox.status(preview.operation_id).state == OperationState.PREPARED
    assert calls == []


def test_sending_is_disabled_by_default(tmp_path):
    gateway = MailGateway(data_dir=tmp_path, store=MemorySecretStore())

    assert gateway.send_enabled is False


def test_gateway_resolves_sender_from_credential_store_outside_shell_environment(
    tmp_path, monkeypatch
):
    store = MemorySecretStore()
    store.set("yandex_smtp_email", "owner@example.test")
    monkeypatch.delenv("YANDEX_EMAIL", raising=False)
    gateway = MailGateway(data_dir=tmp_path, store=store)
    server = create_server(gateway)

    async def get_status():
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool("get_mail_status", {})

    status = asyncio.run(get_status()).structuredContent

    assert status["configured"] is True
    assert status["mailbox"] == "owner@example.test"
    assert status["send_enabled"] is False


def test_outbound_prepare_fails_closed_without_sender(tmp_path, monkeypatch):
    store = MemorySecretStore()
    monkeypatch.delenv("YANDEX_EMAIL", raising=False)
    gateway = MailGateway(data_dir=tmp_path, store=store)
    server = create_server(gateway)

    async def prepare():
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool(
                "mail_prepare_draft",
                {
                    "idempotency_key": "missing-sender",
                    "to": ["recipient@example.test"],
                    "subject": "Report",
                    "body": "Body",
                },
            )

    result = asyncio.run(prepare())

    assert result.isError is True
    assert gateway.outbox.list_history() == []


@pytest.mark.parametrize("email", ["not-an-email", "owner@example.test\nBcc:x@y.test"])
def test_gateway_rejects_invalid_sender_configuration(tmp_path, monkeypatch, email):
    store = MemorySecretStore()
    store.set("yandex_smtp_email", "valid@example.test")
    monkeypatch.setenv("YANDEX_EMAIL", email)

    with pytest.raises(ValueError, match="YANDEX_EMAIL is invalid"):
        MailGateway(data_dir=tmp_path, store=store)


def test_mcp_client_cannot_enable_outbound_send(tmp_path):
    gateway = MailGateway(data_dir=tmp_path, store=MemorySecretStore())
    preview = gateway.outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body"),
        sender_email="sender@example.test",
    )
    gateway.outbox.approve_local(preview.operation_id, preview.digest)
    server = create_server(gateway)

    async def try_send():
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool("send_email", {"operation_id": preview.operation_id})

    result = asyncio.run(try_send())

    assert result.isError is True
    assert gateway.outbox.status(preview.operation_id).state == OperationState.CONFIRMED


def test_new_mcp_send_tool_rejects_unapproved_request(tmp_path):
    gateway = MailGateway(data_dir=tmp_path, store=MemorySecretStore())
    calls = []

    class SyntheticSender:
        def send(self, draft):
            calls.append(draft.message_id)
            return draft.message_id

    gateway.outbox._sender = SyntheticSender()
    gateway.store.set("send_enabled", "true")
    preview = gateway.outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body"),
        sender_email="sender@example.test",
    )
    server = create_server(gateway)

    async def try_send():
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool(
                "mail_request_send",
                {"operation_id": preview.operation_id, "expected_revision": 1},
            )

    result = asyncio.run(try_send())
    assert result.isError is True
    assert gateway.outbox.status(preview.operation_id).state == OperationState.PREPARED


def test_repeated_mcp_send_returns_structured_status_without_smtp_replay(
    tmp_path, monkeypatch, activate_outbound_policy
):
    monkeypatch.delenv("YANDEX_EMAIL", raising=False)
    store = MemorySecretStore()
    store.set("yandex_smtp_email", "sender@example.test")
    activate_outbound_policy(tmp_path, store)
    gateway = MailGateway(data_dir=tmp_path, store=store)
    gateway.outbox._protected_payloads = ProtectedPayloadStore(
        tmp_path / "mime-recovery",
        protector=type(
            "SyntheticProtector",
            (),
            {
                "protect": lambda self, value: b"protected:" + value,
                "unprotect": lambda self, value: value.removeprefix(b"protected:"),
            },
        )(),
    )
    calls = []

    class SyntheticSender:
        def send(self, draft):
            calls.append(draft.message_id)
            return draft.message_id

        def prepare_message(self, draft):
            import hashlib

            from easy_mail.smtp import PreparedSmtpMessage

            raw = f"Message-ID: {draft.message_id}\r\n\r\n{draft.body}\r\n".encode()
            return PreparedSmtpMessage(draft.message_id, raw, hashlib.sha256(raw).hexdigest())

        def send_prepared(self, draft, prepared):
            calls.append(draft.message_id)
            return prepared.message_id

    class SyntheticArchiver:
        def verify_authorization(self):
            return "Sent Items"

        def append_and_verify(self, mime_bytes, *, message_id, attachments):
            return None

    gateway.outbox._sender = SyntheticSender()
    gateway.outbox._sent_archiver = SyntheticArchiver()
    gateway.store.set("send_enabled", "true")
    preview = gateway.outbox.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body"),
        sender_email="sender@example.test",
        request_key="repeat-test-prepare",
    )
    gateway.outbox.approve_local(preview.operation_id, preview.digest)
    server = create_server(gateway)

    async def send_twice():
        async with create_connected_server_and_client_session(server) as client:
            first = await client.call_tool(
                "mail_request_send",
                {"operation_id": preview.operation_id, "expected_revision": 1},
            )
            gateway.store.set("send_enabled", "false")
            second = await client.call_tool(
                "mail_request_send",
                {"operation_id": preview.operation_id, "expected_revision": 1},
            )
            return first, second

    first, second = asyncio.run(send_twice())
    assert first.isError is False
    assert second.isError is False
    assert first.structuredContent["state"] == "sent_copy_verified"
    assert second.structuredContent["state"] == "sent_copy_verified"
    assert second.structuredContent["operation_id"] == preview.operation_id
    assert calls == [preview.message_id]


def test_synthetic_mode_isolated_from_real_credentials_mail_and_smtp(monkeypatch):
    import easy_mail.gateway as gateway_module

    def forbidden_credential_manager():
        raise AssertionError("synthetic mode must not initialize Windows Credential Manager")

    monkeypatch.setattr(gateway_module, "WindowsKeyringStore", forbidden_credential_manager)
    gateway = MailGateway(synthetic_mode=True)
    synthetic_data_dir = gateway.data_dir
    try:
        assert gateway.synthetic_mode is True
        assert gateway.send_enabled is False
        assert gateway.data_dir != default_data_dir()
        assert gateway.store.get("yandex_mcp_access_token") is None
        assert gateway.store.get("yandex_smtp_access_token") is None
        assert gateway.email == "synthetic-sender@example.test"

        server = create_server(gateway)

        async def inspect_status():
            async with create_connected_server_and_client_session(server) as client:
                status = await client.call_tool("get_mail_status", {})
                remote = await client.call_tool("search_messages", {"query": "synthetic"})
                capabilities = await client.call_tool("list_mail_capabilities", {})
                return status, remote, capabilities

        status, remote, capabilities = asyncio.run(inspect_status())
        assert status.structuredContent["synthetic_mode"] is True
        assert status.structuredContent["smtp_token_configured"] is False
        assert status.structuredContent["smtp_tls"] is None
        assert remote.isError is True
        assert capabilities.structuredContent == {
            "authorized": False,
            "tools": [],
            "synthetic_mode": True,
        }
        with pytest.raises(RuntimeError, match="mail access is disabled in synthetic mode"):
            gateway.yandex()

        preview = gateway.outbox.prepare(
            EmailDraft(to=["recipient@example.test"], subject="Synthetic", body="No send"),
            sender_email=gateway.email,
        )
        gateway.outbox.approve_local(preview.operation_id, preview.digest)
        gateway.store.set("send_enabled", "true")
        with pytest.raises(RuntimeError, match="send_disabled"):
            gateway.outbox.send(preview.operation_id)
        assert gateway.outbox.status(preview.operation_id).state == OperationState.CONFIRMED
    finally:
        gateway.close()
    assert not synthetic_data_dir.exists()


def test_synthetic_mode_rejects_real_data_dir_or_credential_store(tmp_path):
    with pytest.raises(ValueError, match="does not accept an external data directory"):
        MailGateway(synthetic_mode=True, data_dir=tmp_path)
    with pytest.raises(ValueError, match="does not accept an external credential store"):
        MailGateway(synthetic_mode=True, store=MemorySecretStore())

def test_new_mcp_attachment_and_update_tools_are_idempotent(tmp_path):
    gateway = MailGateway(data_dir=tmp_path, store=MemorySecretStore())
    gateway.email = "sender@example.test"
    server = create_server(gateway)

    async def workflow():
        async with create_connected_server_and_client_session(server) as client:
            prepared = await client.call_tool(
                "mail_prepare_draft",
                {
                    "idempotency_key": "prepare-attachment",
                    "to": ["recipient@example.test"],
                    "subject": "Synthetic",
                    "body": "Original",
                },
            )
            first = prepared.structuredContent
            data = {
                "operation_id": first["operation_id"],
                "expected_revision": 1,
                "idempotency_key": "attach-1",
                "filename": "synthetic.xlsx",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "data_base64": "c3ludGhldGljLXhsc3g=",
            }
            attached = await client.call_tool("mail_add_attachment", data)
            repeated = await client.call_tool("mail_add_attachment", data)
            updated = await client.call_tool(
                "mail_update_draft",
                {
                    "operation_id": attached.structuredContent["operation_id"],
                    "expected_revision": 2,
                    "idempotency_key": "update-1",
                    "changes": {"body": "Final"},
                },
            )
            return first, attached, repeated, updated

    first, attached, repeated, updated = asyncio.run(workflow())
    assert attached.isError is False
    assert attached.structuredContent["operation_id"] == repeated.structuredContent["operation_id"]
    assert attached.structuredContent["revision"] == 2
    assert attached.structuredContent["attachment_details"][0]["size_bytes"] == len(
        b"synthetic-xlsx"
    )
    assert updated.structuredContent["revision"] == 3
    assert updated.structuredContent["body"] == "Final"
    assert gateway.outbox.status(first["operation_id"]).state == OperationState.SUPERSEDED


def test_mcp_attachment_length_is_checked_before_base64_decode(monkeypatch):
    import base64

    import easy_mail.gateway as gateway_module

    monkeypatch.setattr(gateway_module, "MAX_ATTACHMENT_BYTES", 3)
    called = False

    def forbidden_decode(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("decoder must not be called for oversized payload")

    monkeypatch.setattr(base64, "b64decode", forbidden_decode)
    try:
        gateway_module._decode_outbound_attachment("large.bin", "application/octet-stream", "A" * 5)
    except ValueError as exc:
        assert "encoded size" in str(exc)
    else:
        raise AssertionError("oversized attachment was accepted")
    assert called is False


def test_legacy_multi_attachment_aggregate_is_checked_before_decode(monkeypatch):
    import base64

    import easy_mail.gateway as gateway_module

    monkeypatch.setattr(gateway_module, "MAX_ATTACHMENT_BYTES", 4)
    monkeypatch.setattr(gateway_module, "MAX_TOTAL_ATTACHMENT_BYTES", 4)
    called = False

    def forbidden_decode(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("decoder must not be called for excessive aggregate bytes")

    monkeypatch.setattr(base64, "b64decode", forbidden_decode)
    attachments = [
        {"filename": "one.bin", "data_base64": "YWJj"},
        {"filename": "two.bin", "data_base64": "ZGVm"},
    ]
    try:
        gateway_module._make_draft(
            ["recipient@example.test"], "subject", "body", None, None, None, None, None, attachments
        )
    except ValueError as exc:
        assert "combined attachments" in str(exc)
    else:
        raise AssertionError("aggregate attachment size was accepted")
    assert called is False


def test_new_mcp_draft_tool_uses_server_configured_sender_and_idempotency(tmp_path):
    gateway = MailGateway(data_dir=tmp_path, store=MemorySecretStore())
    gateway.email = "sender@example.test"
    server = create_server(gateway)

    async def prepare_twice():
        async with create_connected_server_and_client_session(server) as client:
            args = {
                "idempotency_key": "mcp-prepare-1",
                "to": ["recipient@example.test"],
                "subject": "Synthetic",
                "body": "No live send",
            }
            first = await client.call_tool("mail_prepare_draft", args)
            second = await client.call_tool("mail_prepare_draft", args)
            return first, second

    first, second = asyncio.run(prepare_twice())
    assert first.isError is False
    assert second.isError is False
    first_data = first.structuredContent
    second_data = second.structuredContent
    assert first_data["operation_id"] == second_data["operation_id"]
    assert first_data["from_address"] == "sender@example.test"
    assert first_data["message_id"]
    assert gateway.outbox.pending_draft_count == 1
