# EM-001 Read-only Mail Integration

## Acceptance matrix

| Criterion | Status | Evidence / limitation |
|---|---|---|
| Ten read-only MCP tools | Pass | Existing Site deployment `appgdep_6b1aa5e730188191ad3c44ed58f177f1` succeeded with `has_mcp=true`; ten read-only tool definitions are available in the connected ChatGPT plugin. |
| Private Site home and status | Pass | Latest deployment `appgdep_6b1aa5e730188191ad3c44ed58f177f1`; `GET /` requires Sites identity, shows MCP availability and fetches authorization state through `get_auth_status`. No secret value is rendered. |
| Plugin metadata | Partial | Site title is `Easy Mail` and all ten tool descriptions are present in Site source. The generated private plugin still shows the prior health-probe description in this conversation; Sites metadata editing exposes title only. |
| Site owner authorization | Implemented locally | Existing Site policy is custom owner-only; Worker rejects requests without Sites-injected identity. Live auth is through Sites. |
| Provider allowlist | Implemented locally | Only folder listing, folder messages, search, read body and message metadata are called upstream. Mutation names fail before network access. |
| Current provider schemas | Pass, captured previously | 13 official tool schemas are retained in `../research/live-yandex-mcp-schemas.json`; Site argument mapping uses the captured search and pagination contract. |
| Inbox and Sent resolution | Implemented locally | Uses provider folder names/symbols and fails on missing/ambiguous results; synthetic test covers ambiguity. |
| Pagination and ordering | Implemented locally | Provider cursor is passed alone on continuation. Results sort only within a page; output states provider global ordering is not guaranteed. |
| Message content and metadata | Live pass | Exact-marker synthetic Inbox item searched and read through the ChatGPT plugin. Metadata included Reply-To, References and attachment fields; values are not copied here. |
| Attachment transfer | Live pass | Synthetic XLSX retrieved (4,925 bytes). SHA-256 matched expected `81d2d8f81d849ba4589ddcf270e838a2c4794d02c23767e2c0e3d4e934421988`. Redirects are rejected manually; OAuth is not forwarded. XLSX cell analysis was not performed. |
| Secret storage | Pass | `YANDEX_MCP_TOKEN` is configured as a Sites secret. Sites redacts its value; live `get_auth_status` is `configured:true, authenticated:true`. |
| Read-only OAuth scope | Unverified for MCP | Yandex documents `mail:imap_ro` for IMAP clients; no MCP-specific read-only scope was established. Stolen-token authority remains a risk. |
| Live auth through ChatGPT | Pass | `get_auth_status` returned `configured:true, authenticated:true` after deployment with environment revision 2. |
| Live inbox/Sent/search/read | Partial | Exact-marker search, message read and Inbox folder disambiguation passed. Direct Inbox/Sent page calls were not made to avoid exposing unrelated mailbox entries. |
| Live XLSX analysis/hash | Hash pass; analysis pending | Attachment retrieval and expected SHA-256 comparison passed. Workbook cell analysis was not performed. |
| No write operations | Pass by source inspection + tests | No SMTP, send, draft, delete, move or label mutation tools are in the published source contract. |

## Synthetic verification

Run from the Site source directory:

```powershell
node --test tests/worker.test.mjs
node scripts/build.mjs
```

Run root project checks with `python scripts/check.py`. Synthetic tests do not establish live provider or ChatGPT plugin behavior.

## Completion rule

EM-001 remains incomplete until the direct Inbox/Sent page operations and XLSX analysis are accepted. Authentication, exact-marker search, message read, metadata, attachment retrieval and SHA-256 comparison have been verified through the connected ChatGPT plugin. No message content is reproduced here.
