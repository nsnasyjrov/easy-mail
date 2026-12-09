from __future__ import annotations

import asyncio

import httpx

from easy_mail.gateway import MailGateway, create_server


class MemorySecretStore:
    def __init__(self):
        self.values = {"gateway_http_token": "synthetic-http-token"}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


def test_http_mcp_rejects_missing_and_invalid_bearer_tokens(tmp_path):
    server = create_server(MailGateway(data_dir=tmp_path, store=MemorySecretStore()))

    async def requests():
        transport = httpx.ASGITransport(app=server.streamable_http_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            no_token = await client.post(
                "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            )
            wrong_token = await client.post(
                "/mcp",
                headers={"Authorization": "Bearer wrong"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            )
        return no_token, wrong_token

    no_token, wrong_token = asyncio.run(requests())

    assert no_token.status_code == 401
    assert wrong_token.status_code == 401
