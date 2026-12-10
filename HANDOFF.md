# EM-001 Read-only Integration — Handoff

## Current state

- Root branch: `codex/em-001-read-only-integration`. The existing owner-only Site responds on `/` and exposes `/mcp` with ten read-only tools (`has_mcp=true`). Latest deployment `appgdep_6b1aa5e730188191ad3c44ed58f177f1` succeeded with environment revision 2; Site source commit `d597ff77971b75787862e06d01a993e1eec4e056`. No merge, SMTP work, or Easy Finance changes.
- Site source is tracked under `sites/easy-mail-readonly-mcp/`; it uses the owner-only Site and requires Sites-injected identity, exposing only read operations.
- Sites metadata confirms `YANDEX_MCP_TOKEN` exists and is marked secret; its value remains redacted. Live `get_auth_status` reports `configured: true, authenticated: true`. The value was not read or sent through chat.
- Synthetic Worker tests: 21 passed; Site build and syntax checks succeeded. Root `scripts/check.py` passed (71 Python tests, Ruff, MyPy).
- The Python MCP SDK wire shape was captured using a synthetic HTTP transport and compared to Worker requests. JSON/SSE, Accept headers, protocol negotiation, session ID propagation and notifications are covered by regression tests.
- Live ChatGPT plugin calls succeeded for auth status, folders, exact-marker search, message read, metadata and attachment retrieval. The synthetic XLSX was 4,925 bytes; returned SHA-256 matched the expected original. Message body, addresses and message ID were not recorded here.
- Site title is now `Easy Mail`. The generated plugin metadata still carries the old short description; the native Site metadata tool does not expose a description field, and App-backed plugin updates preserve presentation. Resolve the visible description during plugin refresh if Sites exposes a supported setting.
- Earlier local Yandex acceptance is documented in STATUS and the EM-000 matrix. The Site-backed ChatGPT path has now passed synthetic-marker search, message read, metadata and attachment hash checks.

## Remaining acceptance limits

- Direct `list_inbox` and `list_sent` page calls were not made; the test message was located through exact-marker search and Inbox folder metadata. XLSX cell analysis was not performed; only retrieval and digest comparison were verified.
- Yandex MCP token's read-only scope is unverified. SMTP authorization and sending remain untested and out of scope.

OpenAI's current [Sites management guide](https://learn.chatgpt.com/docs/sites/managing-a-site) documents this menu path. It provides no stable direct settings deep link; the direct entry is the [Sites list](https://chatgpt.com/sites).

## Safety and verification

- Fixed provider endpoint: official Yandex Mail MCP. Fixed server-side read allowlist; no generic `tools/call` proxy.
- Site access remains owner-only. No outgoing email, delete, draft, move, label mutation or SMTP call is exposed.
- Yandex MCP token scopes are not locally inspectable. Yandex documents `mail:imap_ro` for IMAP clients, but no separate read-only scope for the official Mail MCP was established; a stolen MCP token may have wider permissions than this adapter.
- Never log token, message text, addresses, message IDs, signed attachment links, or attachment bytes.

## Resume

1. If further acceptance is requested, keep operations read-only and use only the synthetic test marker. Avoid mailbox page reads that could surface unrelated messages.
2. Do not replace/remove the Site secret, expose the Site, enable SMTP or modify Easy Finance without a new explicit request.

See [STATUS.md](STATUS.md) and [EM-001 acceptance matrix](docs/specs/EM-001-read-only-integration.md).
