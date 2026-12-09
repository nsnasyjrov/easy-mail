# Yandex integration research

Research checked against official documentation on 2026-12-09.

## Yandex Mail MCP

Yandex documents an official preview MCP service at `https://mcp.360.yandex.net/v1/mail/mcp`, with `Authorization: OAuth <token>`. Documented tools include `mail.search_messages`, `mail.get_message`, `mail.read_message`, `mail.list_messages_in_folder`, draft tools, and mailbox organization operations. The tool set and contract may change because the service is explicitly a preview. Yandex states this server **does not send email**; it can prepare drafts, which a user sends in Yandex Mail.

The MCP response may provide metadata and temporary attachment download URLs rather than file bytes. Easy Mail applies an HTTPS/Yandex-host allowlist, disables redirects, and caps a download at 20 MiB. A real mailbox is needed to validate current URL hosts and tool argument schemas.

Yandex says a search needs at least one content/sender/recipient condition; a time period alone is not enough. Folder listing is the documented route for a period-only view. The current published tool list includes read, search, draft and mailbox organization, but no send operation.

Official source: [Yandex Mail MCP](https://yandex.ru/dev/yandex-360/mcp/ru/mail).

## OAuth and SMTP XOAUTH2

Yandex documents SMTP XOAUTH2 using `smtp.yandex.com:465` and the SASL payload `user=<mailbox>\x01auth=Bearer <token>\x01\x01`. The SMTP OAuth permission is `mail:smtp`. For IMAP fallback, Yandex documents `imap.yandex.com:993` and `mail:imap_ro` (or broader `mail:imap_full`); EM-000 does not implement the IMAP fallback.

Yandex's Mail OAuth page shows a manual development token flow and the SMTP/IMAP scopes. The MCP token is issued from the Yandex Mail MCP setup page and its consent screen; the page asks users to review all requested permissions. Tokens are opaque to Easy Mail, so it cannot inspect scopes locally; successful tool initialization and SMTP authentication are the account-level checks. Expired/revoked static tokens fail closed. Refresh is supported only if a refresh token, client secret and expiry metadata are provisioned; otherwise the user reauthorizes.

Official sources: [Yandex Mail OAuth and XOAUTH2](https://yandex.ru/support/yandex-360/business/mail/ru/web/security/oauth.html), [Yandex OAuth concepts](https://yandex.ru/dev/id/doc/ru/concepts/ya-oauth-intro).

## MCP client and ChatGPT

The Python project uses the `FastMCP` server implementation shipped by the official MCP Python SDK (`mcp.server.fastmcp`) and the SDK Streamable HTTP client. OpenAI documents Streamable HTTP/SSE for remote MCP and a Secure MCP Tunnel for local/private servers. ChatGPT's current custom MCP guide says availability is for Business and Enterprise/Edu on web and remains subject to workspace permissions; the personal account's plan and tunnel availability cannot be checked from this repository.

There is no Apps SDK frontend in EM-000 because the requested server exposes tools without a UI. A custom MCP server can be added in ChatGPT through Plugins → Add custom MCP server; when local, select Tunnel and choose an available Secure MCP Tunnel. Do not expose the loopback HTTP listener directly.

Official sources: [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), [OpenAI Apps SDK quickstart](https://developers.openai.com/plugins/build/app-quickstart), [ChatGPT custom MCP connections](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt), [OpenAI custom MCP server guide](https://developers.openai.com/api/docs/guides/custom-mcp-server).

## Account and organization restrictions

The official MCP page identifies the service as a preview and says the user can revoke their own account access. An organization's administrator can arrange to disable it for all employees through Yandex support. This documentation does not reveal the policy or subscription state of any particular mailbox. The mailbox owner must check whether the service is enabled and whether organizational rules allow sending through a separately registered SMTP client. Absence of a known prohibition is not consent to process confidential mail.

## IMAP fallback

IMAP OAuth is officially supported and uses TLS on port 993 plus `mail:imap_ro`. It is not implemented in EM-000: the official Mail MCP already supplies read/search, and adding a second reader would expand the surface without resolving the send requirement.
