# Easy Mail Sites MCP security design

## Current probe

The separate owner-private Site exposes only `health_check`. Sites authenticates access before forwarding MCP requests; the Worker also requires the injected `oai-authenticated-user-id`. The endpoint accepts only bounded JSON POST requests to `/mcp`, has no mailbox tools and contains no Yandex OAuth token. No Site runtime secret was created.

The Site MCP tool is installed in the account. The user supplied a successful result from a new ChatGPT chat: `structuredContent.status` was `ok`, and the tool returned `Easy Mail MCP is healthy`. The tool is not exposed to this existing API conversation, so an independent repeat here is unavailable.

## Future read-only mailbox route

Before enabling mailbox access, authorize moving a dedicated Yandex OAuth access token into the Site's encrypted runtime secrets. Keep it out of source, build archives, browser bundles and logs. Prefer provider-enforced read-only scopes if Yandex offers them; otherwise enforce the read-only boundary in the Worker regardless of token scope. The token currently in Windows Credential Manager remains local.

The Worker should call only the pinned official Yandex Mail MCP endpoint and dispatch a fixed allowlist of observed read tools: `mail.search_messages`, `mail.list_folders`, `mail.list_messages_in_folder`, `mail.list_labels`, `mail.list_messages_by_label`, `mail.read_message`, and `mail.get_message`. Attachment retrieval is a separate fixed operation that accepts a message ID and attachment HID, obtains metadata through the official MCP, and fetches only a non-templated HTTPS GET link from an approved Yandex host, without redirects and within the existing 20 MiB limit.

Do not expose generic `tools/call`, arbitrary remote URLs, caller-selected provider credentials, or the observed mutation tools (`create_draft`, `update_draft`, `delete_message`, label mutations, and `move_messages`). Validate every argument against the captured schemas, cap response and attachment sizes, use short request timeouts, return `private, no-store`, and log neither content nor identifiers. Unknown tool names and malformed requests fail closed.

After provisioning and user connection, verify search/read/attachment calls from ChatGPT in a new chat where the Site plugin is available. Report platform authentication, user connection, and Yandex token validity as separate checks.
