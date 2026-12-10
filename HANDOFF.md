# EM-001 Read-only Integration — Handoff

## Current state

- Root branch: `codex/em-001-read-only-integration`. The existing private Site now responds on `/` with a minimal owner-authenticated status page and keeps `/mcp` with ten read-only tools (`has_mcp=true`, deployment `appgdep_6b1a8ba51bb08191a886fa0d0a0261f4`, Site source commit `cce0a96a89976b552e583dcc31d3fba1e3fe949e`). No merge, SMTP work, or Easy Finance changes.
- Site source is tracked under `sites/easy-mail-readonly-mcp/`; it uses the owner-only Site and requires Sites-injected identity, exposing only read operations.
- Site runtime secrets are empty. No Yandex token has been transferred or sent through this chat.
- Synthetic Worker tests: 17 passed; build succeeded. Full root `py -3.13 scripts/check.py` passed (71 Python tests, Ruff, MyPy). Site implementation commit `6f496d97bdb136d65506e8fe6b7ff2a8fee9c8cc`; final documentation commit `4bb2acf22aa6e326a376a9d08e812312a322b0e9`. GitHub Actions run [48535571836](https://github.com/nsnasyjrov/easy-mail/actions/runs/48535571836) passed for the final commit on Ubuntu Python 3.12/3.13 and Windows Python 3.13.
- The existing ChatGPT health call reached the deployed Site, but this conversation still exposes the cached one-tool health-probe schema. Confirm all ten tools in a fresh ChatGPT chat.
- Site title is now `Easy Mail`. The generated plugin metadata still carries the old short description; the native Site metadata tool does not expose a description field, and App-backed plugin updates preserve presentation. Resolve the visible description during plugin refresh if Sites exposes a supported setting.
- Previously verified local Yandex acceptance is documented in STATUS and EM-000 matrix; it does not count as Site/ChatGPT mail acceptance.

## Next required user action

Open [Sites](https://chatgpt.com/sites), find Easy Mail, then select **More actions → Settings**. Add `YANDEX_MCP_TOKEN` in the hosted environment values and mark it secret. Use the private test account's dedicated token; never paste it into chat or send it to the agent. Publish to apply the new key, then confirm only that it is installed. Afterwards verify the key name/secret flag without reading its value, refresh the plugin tools in a new ChatGPT chat, and run live read-only acceptance.

OpenAI's current [Sites management guide](https://learn.chatgpt.com/docs/sites/managing-a-site) documents this menu path. It provides no stable direct settings deep link; the direct entry is the [Sites list](https://chatgpt.com/sites).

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
