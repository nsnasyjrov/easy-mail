# EM-000 Live Integration Preparation — Handoff

## Current state

- Working branch: `codex/em-000-technical-spike`; preserve history and do not merge or start EM-001.
- Current source changes include the final review fixes, non-echoing PowerShell stdin token import, optional expiry metadata, and nested MCP status extraction for auth invalidation.
- Local Windows 11 / Python 3.13.2 `scripts/check.py`: 68 passed, Ruff clean, MyPy clean. GitHub Actions run [48347860652](https://github.com/nsnasyjrov/easy-mail/actions/runs/48347860652) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13 for the previous commit; CI for the latest changes is pending.
- Project `.venv` and CLI are installed. The old MCP credential is compromised and its local Credential Manager entry has been deleted; remote revocation at Yandex is still required. SMTP OAuth and `YANDEX_EMAIL` are not configured. No message content was read and no SMTP submission occurred.
- Python Windows `getpass.win_getpass` reads console characters via `msvcrt.getwch()` rather than the shell line editor; clipboard paste behavior can depend on terminal handling. The explicit `--stdin` mode reads a PowerShell pipe only, refuses a TTY, and prints no token. User reports a one-off direct pipe successfully listed 13 tools, but that token was disclosed and is not accepted as current evidence. Actual schemas were not retained.
- Approval preview sanitizes terminal controls and bidirectional formatting. Address extraction uses the structured email header parser and rejects malformed, empty, or multi-address values.

## Live blockers and next action

1. User obtains a replacement token, copies only `access_token`, then runs `Get-Clipboard -Raw | ./.venv/Scripts/easy-mail.exe auth mcp set --stdin` from repo-root PowerShell. Add `--expires-in <seconds>` only if Yandex supplies a lifetime; otherwise use the explicit provider-validation policy.
2. Verify Credential Manager round trip without outputting values, then list actual schemas and measure live calls. User must provide the synthetic message marker and attachment reference/hash; do not search the general mailbox.
3. Perform read-only search/read/metadata/attachment retrieval and hash comparison. No message changes or sends.
4. SMTP OAuth remains separate; `easy-mail verify-smtp` checks AUTH only if configured.

## Verification notes

- Use `python scripts/check.py` from the activated project environment for pytest, Ruff, and MyPy.
- `easy-mail --help` confirms the installed CLI entry point. MCP protocol and authorization scenarios run under synthetic tests. The production server process was not launched because startup initializes durable local approval-channel state.
- ChatGPT-to-local route remains blocked: Easy Finance is an App-backed private personal plugin with an opaque app binding, not a reusable endpoint. No changes to Easy Finance, public listener/tunnel, or paid infrastructure. Never include OAuth values in chat, logs, docs, or Git.
