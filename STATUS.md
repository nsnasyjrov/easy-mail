# EM-001 Status

**State:** the existing owner-only Site serves its status page and MCP endpoint. The Worker transport now matches the working Python MCP client for Streamable HTTP negotiation and uses manual redirect handling compatible with the Sites Worker runtime. Live `get_auth_status` reports `configured: true, authenticated: true`. Read-only acceptance succeeded for the synthetic test message and XLSX attachment. The secret value was never read or exposed. Branch: `codex/em-001-read-only-integration`.

**Root branch baseline before this remediation:** `530212ddb05f5a1d900d15f307896410c3d3a12e`.

## Implemented in this branch

- Site Worker exposes exactly ten owner-authenticated MCP tools: `health_check`, `get_auth_status`, `list_folders`, `list_inbox`, `list_sent`, `search_messages`, `read_message`, `get_message_metadata`, `list_attachments`, and `get_attachment`.
- Yandex calls use the fixed official endpoint and an explicit allowlist. Mutation tools and arbitrary provider calls are rejected locally.
- Inbox/Sent folders resolve from live folder metadata and fail closed on ambiguity. Search maps only to captured Yandex arguments; cursor continuation passes only the opaque cursor. Result sorting is page-local and marked as not provider-guaranteed.
- Provider calls, response bodies, attachment downloads, input and outputs are bounded. Redirects use manual mode and are rejected on 3xx, so the Worker never follows a redirect with OAuth or attachment requests. OAuth is sent only to Yandex MCP, never to attachment hosts. Mail text and files are marked untrusted.
- `GET /` shows service availability and Yandex authorization status without rendering secrets. It requires the Sites-injected identity. `/mcp` and all ten tools remain intact. Latest deployment `appgdep_6b1aa5e730188191ad3c44ed58f177f1` succeeded (`has_mcp=true`, environment revision 2); Site source commit `d597ff77971b75787862e06d01a993e1eec4e056`.
- The existing Site access policy remains custom/owner-only. Sites metadata confirms the `YANDEX_MCP_TOKEN` key is marked secret; its value remains redacted. Live `get_auth_status` confirms the Worker reads and successfully uses the configured credential.
- The connected ChatGPT plugin exposes all ten tools in this conversation. Live calls through it succeeded for auth status, folders, exact-marker search, message read, metadata and attachment retrieval.
- The Sites UI provides the owner path: open [Sites](https://chatgpt.com/sites), choose Easy Mail → **More actions → Settings**. The official interface does not expose a stable direct settings URL. Changes take effect after publishing.

## Verification

- `node --test sites/easy-mail-readonly-mcp/tests/worker.test.mjs`: 21 passed, including JSON/SSE responses, accepted headers, session propagation, negotiated protocol version, safe staged diagnostics and redirect rejection.
- Live Site acceptance used only the synthetic marker `EM000-LIVE-20261209T172005Z-E95850`. Search returned two same-marker messages across folders; the Inbox item was selected unambiguously. Read and metadata calls succeeded. The attachment was 4,925 bytes; Worker SHA-256 matched the expected original `81d2d8f81d849ba4589ddcf270e838a2c4794d02c23767e2c0e3d4e934421988`. Message body, addresses and IDs were not included in this report.
- Root `scripts/check.py`: 71 Python tests passed, Ruff passed, MyPy passed. Site Worker build and `node --check` passed.
- Wire comparison used the installed Python `mcp==1.30.0` client against a synthetic HTTP transport. Both clients sent `Accept: application/json, text/event-stream`; post-initialize requests carried the negotiated `MCP-Protocol-Version` and `Mcp-Session-Id`. No real token was used for the comparison.
- GitHub Actions run [48531522831](https://github.com/nsnasyjrov/easy-mail/actions/runs/48531522831) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13, including Site Worker tests and build.
- After the private-home-page change, GitHub Actions run [48535255778](https://github.com/nsnasyjrov/easy-mail/actions/runs/48535255778) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13.

## Blockers

1. Direct `list_inbox` and `list_sent` page calls were not made; the test message was located through the exact marker search and selected from Inbox folder metadata. XLSX cell analysis was not performed; only bounded retrieval and digest comparison were verified.
2. Read-only scope of the Yandex OAuth token remains unverified. No SMTP authorization or send operation was performed.
3. Keep the existing secret and Site private. Do not expose message content, addresses or identifiers in reports.

See [EM-001 acceptance matrix](docs/specs/EM-001-read-only-integration.md), [security model](docs/security.md), and [handoff](HANDOFF.md).
