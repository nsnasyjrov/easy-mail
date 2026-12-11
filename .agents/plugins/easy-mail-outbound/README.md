# Easy Mail Outbound

This separate local plugin starts the existing Easy Mail MCP gateway over stdio. It does not include credentials or a mail relay. SMTP remains local and uses the distinct `yandex_smtp` Windows Credential Manager record; the existing Yandex Mail MCP token remains separate.

## Local setup

1. Install this plugin from the `Easy Mail Local Testing` repository marketplace in ChatGPT Desktop.
2. Ensure `%USERPROFILE%\Documents\ChatGPT\Easy Mail CS\.venv\Scripts\easy-mail.exe` exists, or edit `EASY_MAIL_REPO_ROOT` in `mcp.json` to your checkout.
3. Register a separate OAuth application at [Yandex OAuth](https://oauth.yandex.ru/client/new), select **Web services**, keep the suggested debug redirect URI `https://oauth.yandex.ru/verification_code`, and grant only **Send mail via Yandex.Mail SMTP** (`mail:smtp`). Copy its ClientID.
4. On the owner's computer, open `https://oauth.yandex.ru/authorize?response_type=token&client_id=<ClientID>`, authorize the app, and keep the returned access token local. Run `easy-mail auth smtp set` in a local terminal and enter it at the hidden prompt. Never send the token through ChatGPT or put it in plugin configuration, Git, or logs.
5. After separate owner authorization, `easy-mail verify-smtp` checks TLS and SMTP AUTH only; it does not submit a message. The account's mail-client access and organization policy must also permit SMTP.
6. Keep sending disabled. `easy-mail send disable` sets the local gate to false; enabling requires the explicit local CLI phrase and is a separate owner action.
7. Before any send, inspect and approve the exact operation locally with `easy-mail approve <operation_id>`. A ChatGPT request alone is not consent.

The gateway validates attachment names, MIME types, size limits and SHA-256. It stores message bodies and attachment bytes only in volatile memory; SQLite records operation metadata. A restart loses prepared payloads and marks interrupted SMTP outcomes `unknown`; uncertain operations are never retried and block later sends until the owner reconciles them locally.

The `easy-mail-local-spike` remains a separate synthetic-only plugin. Do not install this Outbound plugin for synthetic acceptance tests. No live SMTP AUTH or message submission is part of package setup.
