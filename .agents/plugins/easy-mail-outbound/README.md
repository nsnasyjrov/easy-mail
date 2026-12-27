# Easy Mail Outbound

This separate local plugin starts the existing Easy Mail MCP gateway over stdio. It does not include credentials or a mail relay. SMTP remains local and uses the distinct `yandex_smtp` Windows Credential Manager record; the existing Yandex Mail MCP token remains separate.

## Local setup

1. Install this plugin from the `Easy Mail Local Testing` repository marketplace in ChatGPT Desktop.
2. Ensure `%USERPROFILE%\Documents\ChatGPT\Easy Mail CS\.venv\Scripts\easy-mail.exe` exists, or edit `EASY_MAIL_REPO_ROOT` in `mcp.json` to your checkout.
3. Follow [Yandex's OAuth instructions](https://m.yandex.ru/support/yandex-360/business/mail/ru/web/security/oauth.html): sign in, create a separate application, select **Web services**, keep the debug redirect URI `https://oauth.yandex.ru/verification_code`, and grant only **Send mail via Yandex.Mail SMTP** (`mail:smtp`). Create the application and copy its ClientID.
4. Open `https://oauth.yandex.ru/authorize?response_type=token&client_id=<ClientID>` with that ClientID and authorize the app for the intended mailbox.
5. In a local interactive terminal run `easy-mail auth smtp set`. The command prompts for the mailbox address if it is not already configured, then prompts for the OAuth token without echoing it. It stores the token and sender address in Windows Credential Manager. The address can also be supplied by `YANDEX_EMAIL`; a process environment value takes precedence and an invalid value fails closed. Never send the token through ChatGPT or put it in plugin configuration, Git, or logs.
6. `easy-mail verify-smtp` checks TLS and SMTP AUTH only; it does not submit a message. It reads the saved sender address from Windows Credential Manager, so the Desktop launcher does not need to inherit a PowerShell environment. Yandex documents XOAUTH2 SMTP at `smtp.yandex.com:465`; the account's mail-client access and organization policy must also permit SMTP.
7. Activate a reviewed local policy only after the owner has specified its scope.
   See [EM-002-C setup](../../../docs/specs/EM-002C-outbound-automation.md).
   `easy-mail policy disable` revokes the policy and turns off the send gate.

## Sending

Use the draft tools, then request sending only for an explicit user instruction.
The local policy and platform write confirmations apply. Replies derived from incoming
mail require the separate local review. SMTP acceptance and Sent verification are
reported separately from recipient delivery.

The Windows shortcut starts the existing Secure MCP Tunnel. Its setup and limitations
are described in the EM-002-C guide. The synthetic Desktop Spike remains separate.
