# EM-000 Live Acceptance — Handoff

## Current state

- Branch: `codex/em-000-technical-spike`; latest committed base was `c70976580db040214baf68f61d767738b64fca8c`. Worktree contains an adapter compatibility fix, live schema capture and acceptance notes. Do not merge or start EM-001.
- Windows Credential Manager token read and authenticated Yandex MCP access succeeded. Token value was never disclosed. Token expiry is provider-validated because Yandex supplied no lifetime.
- Official MCP returned 13 tools, full descriptions and `inputSchema`; captured in `docs/research/live-yandex-mcp-schemas.json`. Live search showed `subject_query`, so the adapter maps the generic search string accordingly.
- Latencies: authenticated tool listing 575.7 / 514.4 / 605.1 ms (mean 565.1 ms); exact-marker search 1716.4 ms, successful with zero matches.
- Synthetic `.eml` and XLSX are locally prepared at `artifacts/live-acceptance/EM000-LIVE-20261209T172005Z-E95850/`. XLSX SHA-256 is `81d2d8f81d849ba4589ddcf270e838a2c4794d02c23767e2c0e3d4e934421988`. Recipient remains a placeholder. No mailbox mutation or SMTP submission occurred.
- Targeted `tests/test_yandex_adapter.py`: 8 passed. Full `scripts/check.py`: 69 passed; Ruff and MyPy passed.

## Remaining work

1. User places the prepared test email in the personal test mailbox. Then run only the exact-marker search, read, metadata and bounded attachment retrieval/hash check. Do not search general mail or modify messages.
2. Sites list currently shows no owned Site. A private Sites MCP plugin is technically supported and Sites authenticates requests, but provisioning/publishing is not read-only and the hosted Worker cannot read Windows Credential Manager. Obtain authorization before creating/publishing a Site or copying a Yandex token into hosted runtime secrets. Verify a real ChatGPT tool call before claiming connection.
3. Configure SMTP OAuth only if the user requests it; run `easy-mail verify-smtp` without sending.

## Verification

- Run `python scripts/check.py` from the project environment before handoff.
- Keep `artifacts/live-acceptance/` local and untracked. Never print tokens, mailbox contents, or attachment bytes.
- No changes to Easy Finance, no public listener/tunnel, no paid infrastructure, no merge.
