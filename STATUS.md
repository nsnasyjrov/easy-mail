# EM-000 Status

**State:** The prior MCP token is compromised, must be revoked at Yandex, and has been removed from the local Credential Manager. User-reported direct connection listed 13 tools, but it bypassed Credential Manager and used the compromised token. A replacement token is needed before protected mail reads.

## This iteration

- Fixed outbox draft accounting so every send outcome forgets a draft exactly once; success and sender/journal error regressions assert pending memory returns to zero.
- Sanitized approval preview output against terminal controls, bidi formatting and injected line breaks; all material fields remain explicit.
- Replaced regex sender extraction with RFC email header parsing and fail-closed handling for malformed or ambiguous address lists.
- Added Windows Python 3.13 to CI and a synthetic Windows keyring backend guard test.
- Hardened token input/provider handling: non-printable or non-ASCII values are rejected, and malformed stored values are cleared without disclosure.
- Added explicit non-echoing `--stdin` token import for PowerShell clipboard pipes and optional `--expires-in`; omitted expiry uses a provider-validation-only policy.
- Fixed HTTP status extraction from nested MCP transport exception groups so provider 401/403 responses invalidate credentials.
- Updated docs and acceptance matrix. Full local check after these changes: 68 tests passed, Ruff clean and MyPy clean on Windows 11 / Python 3.13.2.
- GitHub Actions run [48347860652](https://github.com/nsnasyjrov/easy-mail/actions/runs/48347860652) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13 for the previous commit. CI for clipboard import, optional expiry, and nested transport error handling is pending.

## Environment and integration

- Project `.venv` is installed; `easy-mail` CLI is present and `--help` works. Dependencies include `mcp 1.30.0`, `keyring 25.6.0`, `httpx 0.29.0`, and `pydantic 2.11.4`.
- Earlier local Credential Manager read showed a saved value with non-printable ASCII control characters; its value was never printed. Authenticated `initialize` returned empty HTTP 400 in about 591 ms, and unauthenticated tool access returned HTTP 401. The local credential entry was then deleted and verified absent; remote revocation at Yandex remains required. A later successful 13-tool listing was reported by the user from a direct PowerShell pipeline, bypassing Credential Manager; it has not been independently repeated and its schemas were not retained.
- `YANDEX_EMAIL`, SMTP OAuth, and the gateway token are not configured. MCP process startup was not run because it writes durable local approval-channel state; the protocol and authorization scenarios are covered by synthetic MCP tests.
- Official Yandex documentation describes the Mail MCP as preview and lists read and mutation tools, while stating that send is unsupported. User reports 13 live tools, but their actual schemas were not retained in this session. Search/read/attachment checks await a fresh Credential Manager token plus the synthetic message marker and attachment reference/hash.
- Easy Finance is an existing private, App-backed personal plugin. Its manifest maps to an opaque app binding; permissions currently allow all actions for that plugin. No Easy Finance settings or files were changed. Its connector cannot be reused as a generic Easy Mail MCP route. No authenticated ChatGPT-to-local route is available without a trusted transport; no tunnel or public endpoint was created.
- SMTP OAuth has not been configured; `verify-smtp` was not run. No SMTP DATA or real message was submitted.

## Required user setup for live acceptance

1. Copy only `access_token` to the clipboard. From PowerShell at the repository root, run `Get-Clipboard -Raw | ./.venv/Scripts/easy-mail.exe auth mcp set --stdin`. It rejects interactive stdin, echoes no token, and rejects control characters. Add `--expires-in <seconds>` only if a provider lifetime is known; otherwise omit it.
2. Set `YANDEX_EMAIL` locally to the personal test mailbox, then create or receive a synthetic message with a unique marker and a harmless attachment in that account.
3. Return only that MCP token setup is complete, the marker, and the attachment's expected SHA-256 (or a local reference to the original file). Then live read-only acceptance can proceed.
4. SMTP authorization is separate: configure its token using `easy-mail auth smtp set`, then request/run `easy-mail verify-smtp`. It performs AUTH only. Do not enable sending or send a test email as part of this stage.

See [acceptance matrix](docs/specs/EM-000-technical-spike.md), [security model](docs/security.md), and [handoff](HANDOFF.md).
