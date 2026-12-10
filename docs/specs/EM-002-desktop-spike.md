# EM-002-A — ChatGPT Desktop synthetic spike

This package is only for local integration testing. It starts the MCP server with `--synthetic-mode`; the gateway uses a fresh temporary SQLite database and in-memory credential store, cannot access Yandex, and has an SMTP adapter that always rejects. `get_mail_status` reports `synthetic_mode: true`. No real mailbox, Credential Manager value, or SMTP submission is used.

## Install and smoke-check

1. Confirm this checkout is at `%USERPROFILE%\Documents\ChatGPT\Easy Mail CS` and contains `.venv\Scripts\easy-mail.exe`. If the checkout moves, update `EASY_MAIL_REPO_ROOT` under `mcpServers.easy-mail-local.env` in `.agents\plugins\easy-mail-local-spike\mcp.json` to the new repository path.
2. Restart ChatGPT Desktop. Open the Plugins Directory and select the repo marketplace **Easy Mail Local Testing**; install **Easy Mail Local Spike**. The plugin configuration explicitly passes `EASY_MAIL_REPO_ROOT`, so the launcher does not use a relative path from `${PLUGIN_ROOT}` and works whether the host copies plugin files to its own cache.
3. In a new local chat, invoke `get_mail_status`. Confirm `synthetic_mode: true`, `send_enabled: false`, and the `.test` sender. `data_dir` should be under a temporary `easy-mail-synthetic-*` directory. `search_messages` and `list_mail_capabilities` must not reach Yandex; remote mailbox calls are blocked.
4. Ask the local chat to create an XLSX containing only a harmless synthetic value. Prepare a draft with `mail_prepare_draft`, then attach the file with `mail_add_attachment`. Compare the returned `size_bytes` and `sha256` in `attachment_details` with the local file. Confirm state remains `prepared`.
5. Send a harmless second request in the same chat and confirm tools remain available. Close the chat and check whether the plugin process remains available from another new local chat. Restart Desktop and check tool discovery again. On a new process, the temporary journal is deliberately new and empty; it is deleted when the process exits, so prior synthetic operation history is not expected to persist.
6. Do not run `easy-mail approve`, `easy-mail send enable`, `mail_request_send`, or `send_email`. Synthetic mode rejects SMTP even if the local send flag is set.

## Evidence to record

Record Desktop app version, plugin discovery/tool invocation outcomes, whether the process survives each boundary, XLSX byte count and SHA-256, and the synthetic status only. Do not record email content or credentials. A local SDK or copied-launcher test is not a substitute for the actual Desktop invocation.
