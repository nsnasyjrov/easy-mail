from __future__ import annotations

import pytest

from easy_mail.yandex_mcp import YandexMailAdapter, YandexMailError


class FakeClient:
    def __init__(self, names):
        self.names = names
        self.calls = []

    async def list_tools(self):
        return self.names

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return {"structuredContent": {"messages": [{"id": "m-1"}]}}


class ToolSpec:
    def __init__(self, name, properties):
        self.name = name
        self.inputSchema = {"properties": properties}


@pytest.mark.asyncio
async def test_search_uses_discovered_official_tool_name():
    client = FakeClient(["mail.search_messages", "mail.read_message"])
    adapter = YandexMailAdapter(client)

    result = await adapter.search_messages("invoice")

    assert result == {"messages": [{"id": "m-1"}]}
    assert client.calls == [("mail.search_messages", {"query": "invoice"})]


@pytest.mark.asyncio
async def test_missing_tool_fails_closed():
    adapter = YandexMailAdapter(FakeClient(["mail.list_folders"]))

    with pytest.raises(YandexMailError, match="unavailable"):
        await adapter.search_messages("invoice")


@pytest.mark.asyncio
async def test_read_message_uses_official_tool_name():
    client = FakeClient(["mail.read_message"])
    adapter = YandexMailAdapter(client)

    await adapter.read_message("message-1")

    assert client.calls == [("mail.read_message", {"message_id": "message-1"})]


@pytest.mark.asyncio
async def test_arguments_follow_discovered_tool_schema():
    client = FakeClient([ToolSpec("mail.search_messages", {"text": {}, "limit": {}})])
    adapter = YandexMailAdapter(client)

    await adapter.search_messages("invoice")

    assert client.calls == [("mail.search_messages", {"text": "invoice"})]
