# EM-001 Read-only Mail Integration

## Acceptance matrix

| Criterion | Status | Evidence / limitation |
|---|---|---|
| Ten read-only MCP tools | Deployed; discovery pending | Source commit `fba1cf72c696b9e74445c8a75dac5a45635b85b4`, deployment `appgdep_6b1a86b125ec8191b21d7277187e0dd3` succeeded with `has_mcp=true`. This conversation still has a cached one-tool health-probe schema; verify all ten in a fresh ChatGPT chat. |
| Private Site home and status | Pass | Deployment `appgdep_6b1a8ba51bb08191a886fa0d0a0261f4`; `GET /` requires Sites identity, shows MCP availability and fetches authorization state through `get_auth_status`. No secret value is rendered. |
| Plugin metadata | Partial | Site title is `Easy Mail` and all ten tool descriptions are present in Site source. The generated private plugin still shows the prior health-probe description in this conversation; Sites metadata editing exposes title only. |
| Site owner authorization | Implemented locally | Existing Site policy is custom owner-only; Worker rejects requests without Sites-injected identity. Live auth is through Sites. |
| Provider allowlist | Implemented locally | Only folder listing, folder messages, search, read body and message metadata are called upstream. Mutation names fail before network access. |
| Current provider schemas | Pass, captured previously | 13 official tool schemas are retained in `../research/live-yandex-mcp-schemas.json`; Site argument mapping uses the captured search and pagination contract. |
| Inbox and Sent resolution | Implemented locally | Uses provider folder names/symbols and fails on missing/ambiguous results; synthetic test covers ambiguity. |
| Pagination and ordering | Implemented locally | Provider cursor is passed alone on continuation. Results sort only within a page; output states provider global ordering is not guaranteed. |
| Message content and metadata | Implemented locally | Markdown body and structured fields; content marked untrusted. No remote images are fetched. Live Site call pending. |
| Attachment transfer | Implemented locally | Fixed host allowlist, HTTPS, GET, redirect rejection, no OAuth forwarding, 5 MiB bound, resource bytes and SHA-256. ChatGPT file analysis and live digest are pending. |
| Secret storage | Prepared, not configured | Key name: `YANDEX_MCP_TOKEN`. Open [Sites](https://chatgpt.com/sites) → Easy Mail → More actions → Settings, add it as a secret, then publish. No deep settings link is exposed. Token must not pass through agent chat. |
| Read-only OAuth scope | Unverified for MCP | Yandex documents `mail:imap_ro` for IMAP clients; no MCP-specific read-only scope was established. Stolen-token authority remains a risk. |
| Live auth through ChatGPT | Blocked | Requires owner-set secret, then `get_auth_status` call from ChatGPT. |
| Live inbox/Sent/search/read | Blocked | Must execute in ChatGPT after deployment and secret setup using the synthetic marker only. |
| Live XLSX analysis/hash | Blocked | Must obtain resource through ChatGPT and verify SHA-256 `81d2d8f81d849ba4589ddcf270e838a2c4794d02c23767e2c0e3d4e934421988`. |
| No write operations | Pass by source inspection + tests | No SMTP, send, draft, delete, move or label mutation tools are in the published source contract. |

## Synthetic verification

Run from the Site source directory:

```powershell
node --test tests/worker.test.mjs
node scripts/build.mjs
```

Run root project checks with `python scripts/check.py`. Synthetic tests do not establish live provider or ChatGPT plugin behavior.

## Completion rule

EM-001 remains incomplete until ChatGPT itself successfully checks Yandex auth, lists Inbox and Sent, searches the specified synthetic message, reads it, receives and analyzes the XLSX resource, and the resource digest matches the expected SHA-256. Deployment and health checks alone do not satisfy acceptance.
