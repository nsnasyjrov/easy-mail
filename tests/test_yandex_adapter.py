from __future__ import annotations

from types import SimpleNamespace

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from easy_mail.yandex_mcp import YandexMailAdapter, YandexMailError, _http_status_code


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


def test_http_status_is_found_inside_mcp_exception_group():
    class HttpFailure(Exception):
        response = SimpleNamespace(status_code=401)

    error = ExceptionGroup("transport errors", [RuntimeError(), HttpFailure()])

    assert _http_status_code(error) == 401


def test_ambiguous_statuses_inside_exception_group_fail_closed():
    class HttpFailure(Exception):
        def __init__(self, status):
            self.response = SimpleNamespace(status_code=status)

    error = ExceptionGroup("transport errors", [HttpFailure(401), HttpFailure(403)])

    assert _http_status_code(error) is None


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


@pytest.mark.asyncio
async def test_generic_search_query_adapts_to_official_yandex_subject_query():
    client = FakeClient([ToolSpec("mail.search_messages", {"subject_query": {}, "limit": {}})])
    adapter = YandexMailAdapter(client)

    await adapter.search_messages("unique-synthetic-marker", limit=5)

    assert client.calls == [
        ("mail.search_messages", {"subject_query": "unique-synthetic-marker", "limit": 5})
    ]


@pytest.mark.asyncio
async def test_attachment_lookup_accepts_live_yandex_hid_field():
    class AttachmentClient:
        async def list_tools(self):
            return ["mail.get_message"]

        async def call_tool(self, name, arguments):
            assert name == "mail.get_message"
            return {
                "structuredContent": {
                    "items": [
                        {
                            "attachments": [
                                {
                                    "hid": "synthetic-hid",
                                    "file_name": "test-attachment.xlsx",
                                    "download_link": "https://cdn.yandex.net/file",
                                    "size": 4925,
                                    "content_type": (
                                        "application/vnd.openxmlformats-officedocument.spreadsheetml."
                                        "sheet"
                                    ),
                                }
                            ]
                        }
                    ]
                }
            }

    adapter = YandexMailAdapter(AttachmentClient())
    result = await adapter.get_attachment("synthetic-message", "synthetic-hid")

    assert result["file_name"] == "test-attachment.xlsx"
    assert result["download_link"] == "https://cdn.yandex.net/file"


@pytest.mark.asyncio
async def test_schema_adaptation_works_over_real_mcp_session():
    server = FastMCP("Yandex synthetic server")
    observed = {}

    @server.tool(name="mail.search_messages", description="Search synthetic mail")
    def search(text: str, folder: str | None = None):
        observed.update(text=text, folder=folder)
        return {"result": "matched"}

    class SessionToolClient:
        def __init__(self, session):
            self.session = session

        async def list_tools(self):
            return (await self.session.list_tools()).tools

        async def call_tool(self, name, arguments):
            return await self.session.call_tool(name, arguments)

    async with create_connected_server_and_client_session(server) as session:
        adapter = YandexMailAdapter(SessionToolClient(session))
        details = await adapter.list_tool_details()
        result = await adapter.search_messages("invoice")

    assert details[0]["description"] == "Search synthetic mail"
    assert "text" in details[0]["inputSchema"]["properties"]
    assert observed == {"text": "invoice", "folder": None}
    assert result == {"result": "matched"}
