from __future__ import annotations

import asyncio

from mcp.shared.memory import create_connected_server_and_client_session

from easy_mail.gateway import MailGateway, create_server
from easy_mail.models import EmailDraft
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
            return {tool.name for tool in result.tools}

    names = asyncio.run(get_names())

    assert names == {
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
    }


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
