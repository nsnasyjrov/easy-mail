# EM-001 Read-only Integration — Handoff

## Current state

- Root branch: `codex/em-001-read-only-integration`; root implementation commit `617aa9591b07064626bee2836ab786014e3491a5`. The existing private Site is deployed with the read-only Worker (`has_mcp=true`, deployment `appgdep_6b1a86b125ec8191b21d7277187e0dd3`, Site source commit `fba1cf72c696b9e74445c8a75dac5a45635b85b4`). No merge, SMTP work, or Easy Finance changes.
- Site source is tracked under `sites/easy-mail-readonly-mcp/`; it uses the owner-only Site and requires Sites-injected identity, exposing only read operations.
- Site runtime secrets are empty. No Yandex token has been transferred or sent through this chat.
- Synthetic Worker tests: 15 passed; build succeeded. Full root `py -3.13 scripts/check.py` passed (71 Python tests, Ruff, MyPy). GitHub Actions run [48531522831](https://github.com/nsnasyjrov/easy-mail/actions/runs/48531522831) passed on Ubuntu 3.12/3.13 and Windows 3.13.
- The existing ChatGPT health call reached the deployed Site, but this conversation still exposes the cached one-tool health-probe schema. Confirm all ten tools in a fresh ChatGPT chat.
- Site title is now `Easy Mail`. The generated plugin metadata still carries the old short description; the native Site metadata tool does not expose a description field, and App-backed plugin updates preserve presentation. Resolve the visible description during plugin refresh if Sites exposes a supported setting.
- Previously verified local Yandex acceptance is documented in STATUS and EM-000 matrix; it does not count as Site/ChatGPT mail acceptance.

## Next required user action

Install the Yandex OAuth token directly in the private Site's runtime environment as secret `YANDEX_MCP_TOKEN`, then redeploy. Do not paste the token into chat or send it to the agent. Confirm only that the secret was installed. Afterward verify that the key exists and is secret without reading its value, refresh the plugin tools in a new ChatGPT chat, and run all live ChatGPT acceptance checks.

## Safety and verification

- Fixed provider endpoint: official Yandex Mail MCP. Fixed server-side read allowlist; no generic `tools/call` proxy.
- Site access remains owner-only. No outgoing email, delete, draft, move, label mutation or SMTP call is exposed.
- Yandex MCP token scopes are not locally inspectable. Yandex documents `mail:imap_ro` for IMAP clients, but no separate read-only scope for the official Mail MCP was established; a stolen MCP token may have wider permissions than this adapter.
- Never log token, message text, addresses, message IDs, signed attachment links, or attachment bytes.

## Resume

1. Run `python scripts/check.py` and the Site Node test/build commands.
2. Push root branch and wait for GitHub Actions.
3. Use the Sites source workflow to update and publish the existing owner-only Site after the user's secret-installed confirmation.
4. Confirm the ten-tool list in the Site-generated ChatGPT plugin and perform the live read-only acceptance using only the listed synthetic marker and expected XLSX hash.

See [STATUS.md](STATUS.md) and [EM-001 acceptance matrix](docs/specs/EM-001-read-only-integration.md).
