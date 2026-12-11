from __future__ import annotations

import base64
import hashlib
import json
import shutil
import sys
from io import BytesIO
from pathlib import Path

import anyio
import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from openpyxl import Workbook

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_SOURCE = REPO_ROOT / ".agents" / "plugins" / "easy-mail-outbound"


@pytest.mark.skipif(sys.platform != "win32", reason="Outbound launcher is Windows-specific")
def test_copied_outbound_package_starts_with_xlsx_and_sending_disabled(tmp_path):
    plugin_copy = tmp_path / "plugin-cache" / "easy-mail-outbound"
    plugin_copy.parent.mkdir()
    shutil.copytree(PLUGIN_SOURCE, plugin_copy)
    config = json.loads((plugin_copy / "mcp.json").read_text(encoding="utf-8"))
    server_config = config["mcpServers"]["easy-mail-outbound"]
    args = [
        str(value).replace("${PLUGIN_ROOT}", str(plugin_copy))
        for value in server_config["args"]
    ]
    # Exercise the production launcher with the safer synthetic switch added only to this copy.
    args.append("-SyntheticMode")
    runtime_root = REPO_ROOT
    if not (runtime_root / ".venv" / "Scripts" / "easy-mail.exe").is_file():
        runtime_root = Path.home() / "Documents" / "ChatGPT" / "Easy Mail CS"
    assert (runtime_root / ".venv" / "Scripts" / "easy-mail.exe").is_file()
    workbook = Workbook()
    workbook.active["A1"] = "synthetic attachment"
    content = BytesIO()
    workbook.save(content)
    xlsx = content.getvalue()

    parameters = StdioServerParameters(
        command=server_config["command"],
        args=args,
        cwd=plugin_copy,
        env={
            "EASY_MAIL_REPO_ROOT": str(runtime_root),
            "PYTHONPATH": str(REPO_ROOT / "src"),
        },
    )

    async def exercise_package():
        async with stdio_client(parameters) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()
                tool_names = {tool.name for tool in (await client.list_tools()).tools}
                assert {"get_mail_status", "mail_prepare_draft", "mail_add_attachment"} <= (
                    tool_names
                )
                status_result = await client.call_tool("get_mail_status", {})
                status = status_result.structuredContent
                assert status["synthetic_mode"] is True
                assert status["mailbox"] == "synthetic-sender@example.test"
                assert status["send_enabled"] is False
                prepared_result = await client.call_tool(
                    "mail_prepare_draft",
                    {
                        "idempotency_key": "outbound-plugin-integration",
                        "to": ["recipient@example.test"],
                        "subject": "Synthetic XLSX",
                        "body": "This must never be sent.",
                    },
                )
                assert prepared_result.isError is False
                prepared = prepared_result.structuredContent
                attached_result = await client.call_tool(
                    "mail_add_attachment",
                    {
                        "operation_id": prepared["operation_id"],
                        "expected_revision": prepared["revision"],
                        "idempotency_key": "outbound-plugin-integration-xlsx",
                        "filename": "synthetic.xlsx",
                        "content_type": (
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        ),
                        "data_base64": base64.b64encode(xlsx).decode("ascii"),
                    },
                )
                assert attached_result.isError is False
                attached = attached_result.structuredContent
                assert attached["attachment_sha256"] == [hashlib.sha256(xlsx).hexdigest()]
                blocked = await client.call_tool(
                    "mail_request_send",
                    {
                        "operation_id": attached["operation_id"],
                        "expected_revision": attached["revision"],
                    },
                )
                assert blocked.isError is True
                return status, attached, blocked.isError

    status, attached, send_blocked = anyio.run(exercise_package)

    assert status["send_enabled"] is False
    assert attached["attachment_names"] == ["synthetic.xlsx"]
    assert send_blocked is True
