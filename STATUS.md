# EM-000 Status

**State:** implementation complete for local synthetic acceptance; external account checks pending.

## Implemented

- Local FastMCP server over stdio or loopback Streamable HTTP with ten typed tools.
- Official Yandex Mail MCP adapter with runtime tool discovery, search, read and metadata/temporary-link attachment fetch.
- OAuth token storage in Windows Credential Manager, optional refresh-token support in the provider, and fail-closed missing/expired authorization. Status reports token presence; live validity still needs account checks.
- SMTP over verified TLS with XOAUTH2, MIME, reply headers, Excel attachments and bounded attachment size.
- SQLite send-state journal; message content and token values are excluded from persistent storage and logs.
- Single-use preview digest confirmation and safe restart/unknown-outcome handling.

## Not verified here

- Real Yandex OAuth consent, account scopes and corporate administrator policy.
- Live Yandex MCP tool schemas and mailbox operations.
- Live SMTP OAuth authentication or message delivery.
- Actual attachment-link host availability for a particular mailbox.
- ChatGPT custom MCP discovery and Secure MCP Tunnel availability in the user's workspace.

See [EM-000 specification and acceptance matrix](docs/specs/EM-000-technical-spike.md) and [handoff](HANDOFF.md).
