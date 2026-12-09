# EM-000 Status

**State:** Final local remediation and GitHub Actions are verified. Live account acceptance is blocked on user setup of personal Yandex test credentials and a synthetic test message. No mail was sent.

## This iteration

- Fixed outbox draft accounting so every send outcome forgets a draft exactly once; success and sender/journal error regressions assert pending memory returns to zero.
- Sanitized approval preview output against terminal controls, bidi formatting and injected line breaks; all material fields remain explicit.
- Replaced regex sender extraction with RFC email header parsing and fail-closed handling for malformed or ambiguous address lists.
- Added Windows Python 3.13 to CI and a synthetic Windows keyring backend guard test.
- Updated docs and acceptance matrix. Full local check: 58 tests passed, Ruff clean and MyPy clean on Windows 11 / Python 3.13.2.
- GitHub Actions run [48347500643](https://github.com/nsnasyjrov/easy-mail/actions/runs/48347500643) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13; pytest, Ruff and MyPy passed in all three jobs.

## Environment and integration

- Project `.venv` is installed; `easy-mail` CLI is present and `--help` works. Dependencies include `mcp 1.30.0`, `keyring 25.6.0`, `httpx 0.29.0`, and `pydantic 2.11.4`.
- CLI token status check found no Yandex mailbox, MCP token, SMTP token, or gateway token configured. No token values were read or printed. MCP server process was not started because its startup writes a persistent local approval-channel secret; protocol startup and tools are covered by synthetic MCP tests.
- Official Yandex documentation describes the Mail MCP as preview and lists read and mutation tools, while stating that send is unsupported. Runtime tool descriptions and input schemas are retained by the adapter. Live schemas and compatibility remain unverified.
- Easy Finance is an existing private, App-backed personal plugin. Its manifest maps to an opaque app binding; permissions currently allow all actions for that plugin. No Easy Finance settings or files were changed. Its connector cannot be reused as a generic Easy Mail MCP route. No authenticated ChatGPT-to-local route is available without a trusted transport; no tunnel or public endpoint was created.
- SMTP OAuth has not been configured; `verify-smtp` was not run. No SMTP DATA or real message was submitted.

## Required user setup for live acceptance

1. In PowerShell at the repository root, run `.\.venv\Scripts\easy-mail.exe auth mcp set`. Enter the token only in the hidden prompt and its `expires_in` when asked. Never paste the token into chat.
2. Set `YANDEX_EMAIL` locally to the personal test mailbox, then create or receive a synthetic message with a unique marker and a harmless attachment in that account.
3. Return only that MCP token setup is complete, the marker, and the attachment's expected SHA-256 (or a local reference to the original file). Then live read-only acceptance can proceed.
4. SMTP authorization is separate: configure its token using `easy-mail auth smtp set`, then request/run `easy-mail verify-smtp`. It performs AUTH only. Do not enable sending or send a test email as part of this stage.

See [acceptance matrix](docs/specs/EM-000-technical-spike.md), [security model](docs/security.md), and [handoff](HANDOFF.md).
