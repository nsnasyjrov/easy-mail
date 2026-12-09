# EM-000 Live Acceptance — Handoff

## Current state

- Branch: `codex/em-000-technical-spike`; no merge or EM-001 work.
- Authenticated Yandex Mail MCP access through Windows Credential Manager is verified. Full schemas for 13 tools are stored in `docs/research/live-yandex-mcp-schemas.json`.
- Search found two copies of the exact synthetic marker. Both read calls and metadata checks succeeded; message contents and personal fields were not recorded. Both XLSX attachments (4,925 bytes) downloaded and matched the original SHA-256 `81d2d8f81d849ba4589ddcf270e838a2c4794d02c23767e2c0e3d4e934421988`.
- Live Yandex attachment contract fix: `hid`, `file_name`, and structured `download_link.href`. Targeted tests: 12 passed. Full `scripts/check.py`: 71 passed; Ruff and MyPy passed. GitHub Actions [48366589904](https://github.com/nsnasyjrov/easy-mail/actions/runs/48366589904) passed on code commit `c590ed129293c8efbd9311aeb4a9ceefc779c9ac` across Ubuntu 3.12/3.13 and Windows 3.13.
- A separate owner-only Site is published with MCP capability and one `health_check` tool. No Yandex token was moved to the cloud. Plugin Management reported it already installed; the user supplied a successful new-chat ChatGPT call result (`structuredContent.status=ok`). This conversation still has no callable Site plugin tool for independent repetition.
- Site source is under ignored `sites/easy-mail-health-mxgeklvx/`. The private source repository contains the health probe only; it has no email data or secrets.

## Remaining work

1. If desired, independently repeat `health_check` in a ChatGPT context where the Site plugin is exposed. The user-provided result already confirms one successful call.
2. Before adding mailbox tools to a hosted Site, obtain separate authorization for a Yandex OAuth token in Site runtime secrets. Keep a server-side allowlist restricted to observed read tools and bounded attachment retrieval; see `docs/research/sites-mcp-security-design.md`.
3. Configure SMTP OAuth and run `easy-mail verify-smtp` only if requested. No SMTP send is part of this acceptance.

## Verification

- Run `python scripts/check.py` on the current root repository before handoff; then check GitHub Actions for the final commit.
- Keep `artifacts/live-acceptance/` and `sites/easy-mail-health-mxgeklvx/` ignored. Never log tokens, mail bodies, addresses, message IDs, signed download URLs or attachment bytes.
- Site deployment was private and owner-only. No Easy Finance changes, paid infrastructure, public listener/tunnel, mail changes, or merge.
