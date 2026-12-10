# Easy Mail Sites MCP security design

## Platform boundary

The existing Site is private with a custom owner-only access policy. Sites authenticates each MCP caller and forwards requests only when its ACL permits access. The Worker additionally requires the injected `oai-authenticated-user-id`. This ID is Site-scoped; the Worker relies on the Sites owner-only policy instead of comparing it with the account-level owner ID. The user previously reported a successful ChatGPT `health_check` call. No OAuth token has been transferred to Site runtime secrets.

## Read-only Worker

The tracked Site Worker exposes exactly ten operations: `health_check`, `get_auth_status`, `list_folders`, `list_inbox`, `list_sent`, `search_messages`, `read_message`, `get_message_metadata`, `list_attachments`, and `get_attachment`. It calls only the pinned official Yandex endpoint using a server-side fixed allowlist: `mail.list_folders`, `mail.list_messages_in_folder`, `mail.search_messages`, `mail.read_message`, and `mail.get_message`. It does not expose a generic upstream proxy or any draft, delete, move, label, SMTP or send operation.

All inputs and provider responses are size-limited; upstream calls have timeouts and redirects are disabled. The attachment flow takes message and attachment identifiers, then accepts only HTTPS GET metadata links from exact Yandex attachment hosts. It never forwards the OAuth token to the download host, caps bytes, returns SHA-256, and labels the resource untrusted. Mail text is returned as Markdown with an explicit untrusted-content marker; remote images are not fetched. Errors are sanitized.

The Site runtime variable `YANDEX_MCP_TOKEN` must be installed by the owner through **Sites → Easy Mail → More actions → Settings**, as a hosted secret. Open the [Sites list](https://chatgpt.com/sites); no direct settings URL is exposed by the Sites API. Publish the Site to apply a newly added key. The agent must not receive the token in chat. After user confirmation that the key is installed, verify only its key name and secret flag, never its value. This follows the official [Sites management guide](https://learn.chatgpt.com/docs/sites/managing-a-site).

## OAuth scope and residual risk

Yandex's Mail OAuth documentation lists `mail:imap_ro` for read-only IMAP clients and broader IMAP/SMTP scopes. A distinct read-only scope for the official Yandex Mail MCP was not found or independently verified. The MCP token's scopes are opaque to this Worker, so the server allowlist constrains requests through Easy Mail but cannot reduce the authority of a stolen token used directly against Yandex. Store only a dedicated token and revoke it if exposure is suspected.

Sources: [Yandex Mail MCP](https://yandex.ru/dev/yandex-360/mcp/ru/mail), [Yandex OAuth scopes for mail clients](https://m.yandex.ru/support/yandex-360/business/mail/ru/web/security/oauth.html).
