from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Protocol, cast
from urllib.parse import urlparse

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

DEFAULT_YANDEX_MCP_URL = "https://mcp.360.yandex.net/v1/mail/mcp"


class YandexMailError(RuntimeError):
    pass


class ToolClient(Protocol):
    async def list_tools(self) -> list[Any]: ...

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...


class YandexMailAdapter:
    """A narrow wrapper over Yandex's published mail MCP tool names."""

    def __init__(self, client: ToolClient) -> None:
        self.client = client

    async def list_capabilities(self) -> list[str]:
        return [_tool_name(tool) for tool in await self.client.list_tools()]

    async def search_messages(self, query: str, *, limit: int | None = None) -> Any:
        arguments: dict[str, Any] = {"query": query}
        if limit is not None:
            arguments["limit"] = limit
        return await self._call("mail.search_messages", arguments)

    async def read_message(self, message_id: str) -> Any:
        return await self._call("mail.read_message", {"message_id": message_id})

    async def get_message(self, message_id: str) -> Any:
        return await self._call("mail.get_message", {"message_id": message_id})

    async def get_attachment(self, message_id: str, attachment_id: str) -> Any:
        """Yandex returns metadata and temporary links, not attachment bytes."""
        metadata = await self.get_message(message_id)
        attachments = _find_attachments(metadata)
        for attachment in attachments:
            if str(attachment.get("id", attachment.get("attachment_id", ""))) == attachment_id:
                return attachment
        raise YandexMailError("attachment was not found in message metadata")

    async def _call(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        available = await self.client.list_tools()
        tool = next((item for item in available if _tool_name(item) == tool_name), None)
        if tool is None:
            raise YandexMailError(f"required Yandex Mail tool is unavailable: {tool_name}")
        result = await self.client.call_tool(
            tool_name, _adapt_arguments(arguments, _input_properties(tool))
        )
        if getattr(result, "isError", False) or (
            isinstance(result, Mapping) and result.get("isError") is True
        ):
            raise YandexMailError(f"Yandex Mail tool failed: {tool_name}")
        if isinstance(result, Mapping) and "structuredContent" in result:
            return result["structuredContent"]
        structured = getattr(result, "structuredContent", None)
        if structured is not None:
            return structured
        return result


class RemoteYandexMailClient:
    def __init__(
        self, token_provider: Callable[[], str], *, url: str = DEFAULT_YANDEX_MCP_URL
    ) -> None:
        parsed = urlparse(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "mcp.360.yandex.net"
            or parsed.path != "/v1/mail/mcp"
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Yandex MCP URL must use the official HTTPS Mail endpoint")
        self.token_provider = token_provider
        self.url = url

    async def _request(self, operation: str, *args: Any) -> Any:
        headers = {"Authorization": f"OAuth {self.token_provider()}"}
        try:
            async with streamablehttp_client(self.url, headers=headers) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    if operation == "list":
                        response = await session.list_tools()
                        return [item.name for item in response.tools]
                    name, arguments = args
                    return await session.call_tool(name, arguments)
        except Exception as exc:
            # Library exceptions may include request URLs and headers; keep tool errors generic.
            raise YandexMailError("Yandex Mail MCP connection failed") from exc

    async def list_tools(self) -> list[Any]:
        return cast(list[Any], await self._request("list"))

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        return await self._request("call", name, arguments)


def _find_attachments(value: Any) -> list[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        for key in ("attachments", "files"):
            candidate = value.get(key)
            if isinstance(candidate, list):
                return [item for item in candidate if isinstance(item, Mapping)]
        for nested in value.values():
            result = _find_attachments(nested)
            if result:
                return result
    elif isinstance(value, list):
        for item in value:
            result = _find_attachments(item)
            if result:
                return result
    return []


def _tool_name(tool: Any) -> str:
    if isinstance(tool, str):
        return tool
    name = getattr(tool, "name", None)
    return name if isinstance(name, str) else ""


def _input_properties(tool: Any) -> set[str]:
    schema = getattr(tool, "inputSchema", None)
    properties = schema.get("properties") if isinstance(schema, Mapping) else None
    return set(properties) if isinstance(properties, Mapping) else set()


def _adapt_arguments(arguments: dict[str, Any], properties: set[str]) -> dict[str, Any]:
    if not properties:
        return arguments
    adapted: dict[str, Any] = {}
    aliases = {
        "query": ("query", "text", "search_query", "search_text"),
        "message_id": ("message_id", "messageId", "id"),
    }
    for key, value in arguments.items():
        if key in properties:
            adapted[key] = value
            continue
        for candidate in aliases.get(key, ()):
            if candidate in properties:
                adapted[candidate] = value
                break
    return adapted
