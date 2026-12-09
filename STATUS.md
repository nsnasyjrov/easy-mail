# EM-000 Status

**State:** Authenticated read-only access to the official Yandex Mail MCP is confirmed through the token in Windows Credential Manager. The synthetic message is not yet in the mailbox, so read and attachment acceptance are waiting on a user-side test message. ChatGPT Sites route is feasible but not configured or published.

## Live acceptance completed

- Credential Manager round trip succeeded. The token was inspected only as booleans; it was not printed. No provider expiry was supplied, so the explicit provider-validation policy is active.
- Authenticated `tools/list` succeeded three times and returned all 13 official tools with descriptions and `inputSchema`; the current full response is retained in [live schemas](docs/research/live-yandex-mcp-schemas.json).
- Successful tool-list latency: 575.7, 514.4 and 605.1 ms; mean 565.1 ms. An exact-marker `mail.search_messages` call succeeded in 1716.4 ms and returned zero matches.
- The live `mail.search_messages` schema uses `subject_query`; the adapter previously sent `query`. The adapter now maps the generic search string to the supported `subject_query` parameter. A synthetic contract regression test passes (8 adapter tests total).
- Current worktree verification: `python scripts/check.py` — 69 tests passed; Ruff and MyPy passed.
- Prepared a local synthetic message and XLSX under `artifacts/live-acceptance/EM000-LIVE-20261209T172005Z-E95850/`. XLSX SHA-256: `81d2d8f81d849ba4589ddcf270e838a2c4794d02c23767e2c0e3d4e934421988`. The `.eml` has a placeholder recipient and was not sent or uploaded.
- No message was read, changed, deleted, drafted, or sent. No attachment download has occurred.

## ChatGPT plugin route

- Sites can provision an owner-private MCP plugin. Its hosted MCP endpoint is authenticated by Sites, and the server receives a verified user identity. The Sites MCP server would need an allowlist limited to Yandex read operations.
- No Sites project currently exists in the account. Creating/publishing one is not a read-only operation. A hosted Worker cannot use the token currently held in Windows Credential Manager; a hosted route would require a separately authorized runtime secret or another trusted bridge. Neither has been configured. No Easy Finance project or settings were changed.
- Therefore ChatGPT tool invocation is **not verified**. Do not treat the Site/plugin as connected until a tool call succeeds in ChatGPT.

## Remaining blockers

1. User must manually place the prepared `.eml` (after replacing its placeholder recipient) into the personal test mailbox, or send an equivalent test message with the exact marker and attached XLSX. Then read-only search/read/metadata/attachment hash checks can run. This assistant will not create or send the message.
2. Before provisioning a private Sites MCP plugin, decide whether to authorize storing a Yandex read-only token as a hosted Site secret. This moves the token beyond local Credential Manager. Site creation and publication are also outside the current read-only permission.
3. SMTP OAuth/`verify-smtp` remains unconfigured and untested. No SMTP operation was attempted.

See [acceptance matrix](docs/specs/EM-000-technical-spike.md), [security model](docs/security.md), and [handoff](HANDOFF.md).
