# EM-001 — ChatGPT Read-only Mail Integration

**Status: accepted.** The private Site-backed MCP route passed independent live acceptance from ChatGPT. No mail was sent, modified, or deleted.

## Acceptance matrix

| Criterion | Status | Evidence / limitation |
|---|---|---|
| Private Site and authentication boundary | Pass | Existing owner-only Site exposes `/` and `/mcp`; Worker requires Sites-injected identity and keeps the Yandex token in a Sites Secret. Live `get_auth_status` returned configured and authenticated. |
| Ten read-only MCP tools | Pass | Connected ChatGPT discovered and called the read-only tool set. Server-side allowlist contains only folder listing, search, message read/metadata and attachment operations; no generic upstream proxy or mailbox mutation. |
| Official provider schemas and argument mapping | Pass | All 13 official Yandex MCP tool schemas are captured in `docs/research/live-yandex-mcp-schemas.json`; adapter mapping is covered by transport tests and live calls. |
| Inbox and Sent listing | Pass | Independent live acceptance called `list_inbox` and `list_sent` from ChatGPT. |
| Search, read and metadata | Pass | Independent live acceptance called `search_messages`, `read_message` and `get_message_metadata` for the synthetic test message. |
| Attachment retrieval and integrity | Pass | ChatGPT retrieved the test XLSX; SHA-256 independently matched the original and cells A1:C2 were read. No message content or personal addresses are recorded here. |
| Runtime secret handling | Pass | The token is configured as a Sites Secret; live auth confirms the Worker can use it. The value was not read or reported. |
| No write operations | Pass | Published tools and fixed upstream allowlist are read-only. No SMTP or mailbox mutation was invoked. |
| Site/plugin presentation metadata | Pass with cosmetic limitation | The existing private Site and MCP tools are callable. A legacy short plugin description may remain in presentation metadata; it does not change tool behavior or authorization. |

## Verification

The live checks above are the user's report of independent execution in ChatGPT. Earlier implementation checks include Site Worker tests/build and root Python tests, Ruff and MyPy. Commit `ea3989ee2402a5dc14aa0a5f5fd3e3a61a57027a` was published to `codex/em-001-read-only-integration`; GitHub Actions run [48556490593](https://github.com/nsnasyjrov/easy-mail/actions/runs/48556490593) passed Ubuntu Python 3.12/3.13 and Windows Python 3.13. The existing Site deployment was not changed for this closure.

## Residual risks and limits

- **OAuth scope:** the actual scope of the official Yandex MCP token is opaque and a distinct read-only scope has not been verified. The Worker allowlist constrains requests routed through Easy Mail, not direct use of a stolen token against Yandex.
- **Global ordering:** inbox and sent results are paginated; sorting is page-local and provider-global ordering is not guaranteed.
- **Corporate-data boundary:** the connected mailbox contains corporate correspondence, as clarified by the user. EM-001 live calls ran against that mailbox and used a synthetic test message; this does not establish employer authorization to process or disclose corporate data. No new bulk import is authorized by EM-003.
- **Outbound mail:** SMTP OAuth and live submission are outside EM-001 and remain unverified; this acceptance did not authorize a real send.

EM-001 is closed. The next scoped work is specified in [EM-002 — Secure Outbound Mail](EM-002-secure-outbound-mail.md).
