# EM-000 Live Integration Preparation — Handoff

## Current state

- Working branch: `codex/em-000-technical-spike`; preserve history and do not merge or start EM-001.
- Current source changes fix draft memory accounting, safe CLI preview rendering, strict parsed mailbox selection, and add Windows CI coverage.
- Local Windows 11 / Python 3.13.2 `scripts/check.py`: 58 passed, Ruff clean, MyPy clean. GitHub Actions run [48347500643](https://github.com/nsnasyjrov/easy-mail/actions/runs/48347500643) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13; pytest, Ruff and MyPy passed in all jobs.
- Project `.venv` and `easy-mail` CLI are installed. No Yandex/SMTP OAuth token or `YANDEX_EMAIL` is configured. No real mail or SMTP submission occurred.
- Approval preview sanitizes terminal controls and bidirectional formatting. Address extraction uses the structured email header parser and rejects malformed, empty, or multi-address values.

## Live blockers and next action

1. User stores the personal Yandex MCP OAuth token locally with `.\.venv\Scripts\easy-mail.exe auth mcp set` in PowerShell; token entry is hidden. Configure `YANDEX_EMAIL` to the personal test mailbox and provide a synthetic message marker plus expected attachment SHA-256. Do not send corporate mail.
2. Then run authenticated read-only MCP acceptance: live tool schemas, synthetic search/read, header shape, attachment bytes and hash comparison. Update adapter only from observed response structure.
3. User separately stores SMTP OAuth with `easy-mail auth smtp set`, then perform `easy-mail verify-smtp`. AUTH check sends no email. A separate explicit agreement is required before any SMTP submission.
4. No authenticated ChatGPT-to-local route currently exists. Easy Finance is an App-backed private personal plugin with an opaque platform app binding; its manifest is not a reusable MCP endpoint. ChatGPT-only read access is therefore not enabled. No changes were made to Easy Finance, no public listener/tunnel exists, and no paid infrastructure was created.

## Verification notes

- Use `python scripts/check.py` from the activated project environment for pytest, Ruff, and MyPy.
- `easy-mail --help` confirms the installed CLI entry point. MCP protocol and authorization scenarios run under synthetic tests. The production server process was not launched because startup initializes durable local approval-channel state.
- Do not claim live Yandex/SMTP/ChatGPT integration until a real authenticated tool call or AUTH check has completed. Never include OAuth values in chat, logs, docs, or Git.
