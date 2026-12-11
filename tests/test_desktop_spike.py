from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import anyio
import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_SOURCE = REPO_ROOT / ".agents" / "plugins" / "easy-mail-local-spike"


@pytest.mark.skipif(sys.platform != "win32", reason="Desktop spike launcher is Windows-specific")
def test_copied_desktop_plugin_starts_isolated_synthetic_stdio_server(tmp_path):
    plugin_copy = tmp_path / "desktop-plugin-cache" / "easy-mail-local-spike"
    plugin_copy.parent.mkdir()
    shutil.copytree(PLUGIN_SOURCE, plugin_copy)
    config = json.loads((plugin_copy / "mcp.json").read_text(encoding="utf-8"))
    server_config = config["mcpServers"]["easy-mail-local"]
    args = [
        str(value).replace("${PLUGIN_ROOT}", str(plugin_copy))
        for value in server_config["args"]
    ]
    launcher = (plugin_copy / "start.ps1").read_text(encoding="utf-8")
    assert "$env:EASY_MAIL_REPO_ROOT" in launcher
    assert "--synthetic-mode" in launcher
    assert "Join-Path $PSScriptRoot '..\\..\\..'" not in launcher
    runtime_root = REPO_ROOT
    if not (runtime_root / ".venv" / "Scripts" / "easy-mail.exe").is_file():
        runtime_root = Path.home() / "Documents" / "ChatGPT" / "Easy Mail CS"
    assert (runtime_root / ".venv" / "Scripts" / "easy-mail.exe").is_file()

    parameters = StdioServerParameters(
        command=server_config["command"],
        args=args,
        cwd=plugin_copy,
        env={
            "EASY_MAIL_REPO_ROOT": str(runtime_root),
            "PYTHONPATH": str(REPO_ROOT / "src"),
        },
    )

    async def inspect_plugin():
        async with stdio_client(parameters) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()
                tools = await client.list_tools()
                assert "get_mail_status" in {tool.name for tool in tools.tools}
                status = await client.call_tool("get_mail_status", {})
                blocked = await client.call_tool("search_messages", {"query": "synthetic"})
                return status.structuredContent, blocked.isError

    status, mail_access_blocked = anyio.run(inspect_plugin)

    assert status["synthetic_mode"] is True
    assert status["send_enabled"] is False
    assert mail_access_blocked is True
    assert not Path(status["data_dir"]).exists()
