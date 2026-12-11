# Easy Mail Outbound

This separate local plugin starts the existing Easy Mail MCP gateway over stdio. It does not include credentials or a mail relay. SMTP remains local and uses the distinct `yandex_smtp` Windows Credential Manager record; the existing Yandex Mail MCP token remains separate.

## Local setup

1. Install this plugin from the `Easy Mail Local Testing` repository marketplace in ChatGPT Desktop.
2. Ensure `%USERPROFILE%\Documents\ChatGPT\Easy Mail CS\.venv\Scripts\easy-mail.exe` exists, or edit `EASY_MAIL_REPO_ROOT` in `mcp.json` to your checkout.
3. Follow [Yandex's OAuth instructions](https://m.yandex.ru/support/yandex-360/business/mail/ru/web/security/oauth.html): sign in, create a separate application, select **Web services**, keep the debug redirect URI `https://oauth.yandex.ru/verification_code`, and grant only **Send mail via Yandex.Mail SMTP** (`mail:smtp`). Create the application and copy its ClientID.
4. Open `https://oauth.yandex.ru/authorize?response_type=token&client_id=<ClientID>` with that ClientID and authorize the app for the intended mailbox.
5. In a local interactive terminal run `easy-mail auth smtp set`. The command prompts for the mailbox address if it is not already configured, then prompts for the OAuth token without echoing it. It stores the token and sender address in Windows Credential Manager. The address can also be supplied by `YANDEX_EMAIL`; a process environment value takes precedence and an invalid value fails closed. Never send the token through ChatGPT or put it in plugin configuration, Git, or logs.
6. `easy-mail verify-smtp` checks TLS and SMTP AUTH only; it does not submit a message. It reads the saved sender address from Windows Credential Manager, so the Desktop launcher does not need to inherit a PowerShell environment. Yandex documents XOAUTH2 SMTP at `smtp.yandex.com:465`; the account's mail-client access and organization policy must also permit SMTP.
7. Keep sending disabled. `easy-mail send disable` sets the local gate to false; enabling requires the explicit local CLI phrase and is a separate owner action.
8. Before any send, inspect and approve the exact operation locally with `easy-mail approve <operation_id>`. A ChatGPT request alone is not consent.

## Terminal-only fallback

When a Desktop plugin host is unavailable, run `easy-mail terminal-send` in an interactive local terminal. It uses the same local `OutboxService`, journal, attachment validation, and loopback approval channel: enter recipients, subject, body, and `.xlsx` paths; inspect the exact preview and attachment SHA-256; then type the operation-specific approval phrase. A confirmed draft is sent once through the same SMTP adapter. This is a local CLI workflow, not evidence that ChatGPT Desktop called the plugin. It refuses to run while sending is disabled; enable it separately with `easy-mail send enable` only after SMTP authorization has been verified.

The recommended sequence after owner authorization is `easy-mail auth smtp set`, `easy-mail verify-smtp`, then `easy-mail send enable`. To send one message without a plugin, run `easy-mail terminal-send`. SMTP acceptance is reported separately from recipient delivery.

The gateway validates attachment names, MIME types, size limits and SHA-256. It stores message bodies and attachment bytes only in volatile memory; SQLite records operation metadata. A restart loses prepared payloads and marks interrupted SMTP outcomes `unknown`; uncertain operations are never retried and block later sends until the owner reconciles them locally.

The `easy-mail-local-spike` remains a separate synthetic-only plugin. Do not install this Outbound plugin for synthetic acceptance tests. No live SMTP AUTH or message submission is part of package setup.
