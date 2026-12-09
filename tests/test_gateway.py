from __future__ import annotations

import asyncio

from mcp.shared.memory import create_connected_server_and_client_session

from easy_mail.gateway import MailGateway, create_server


def test_local_mcp_client_discovers_required_tools(tmp_path):
    server = create_server(MailGateway(data_dir=tmp_path))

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
