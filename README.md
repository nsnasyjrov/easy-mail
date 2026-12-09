# Easy Mail

Local-first MCP gateway for reading Yandex Mail and submitting email through SMTP XOAUTH2. EM-000 is a technical spike. Yandex documents its Mail MCP as a preview; SMTP sending is implemented separately because the official MCP does not send mail.

## Requirements

- Python 3.12 or newer on Windows.
- A personal Yandex account and separately authorized Yandex Mail MCP and SMTP tokens.
- Windows Credential Manager. Tokens are never stored in project files.

## Install and configure

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.lock.txt
.\.venv\Scripts\python -m pip install --no-deps -e .
.\.venv\Scripts\Activate.ps1
$env:YANDEX_EMAIL = "you@example.com"
easy-mail auth mcp set
easy-mail auth smtp set
```

Each token command prompts without echo and accepts printable ASCII token text only. On Windows, `getpass` reads characters through `msvcrt.getwch()`, which can bypass terminal paste handling. For clipboard import, pipe clipboard text to the explicit stdin mode; it refuses interactive stdin and never echoes the value:

```powershell
Get-Clipboard -Raw | ./.venv/Scripts/easy-mail.exe auth mcp set --stdin
```

Add `--expires-in <seconds>` when the provider supplies a lifetime. If omitted, Easy Mail records an explicit provider-validation policy and relies on provider rejection/revocation; this does not promise that the token stays valid. Tokens remain manually reconnectable, refresh tokens are not used, and delete commands clear all linked metadata. The MCP token comes from the official [Yandex Mail MCP setup page](https://yandex.ru/dev/yandex-360/mcp/ru/mail). The SMTP token must include the provider's SMTP permission. Delete tokens and expiry metadata with `easy-mail auth mcp delete` or `easy-mail auth smtp delete`.

`get_mail_status` reports token presence, not live validity. `easy-mail verify-smtp` checks TLS and SMTP AUTH without submitting a message. Live mailbox access still requires a user-authorized account.

## Run

For a local MCP client that starts the server over stdio:

```powershell
easy-mail serve
```

For a local Streamable HTTP client:

```powershell
easy-mail auth-gateway set
easy-mail serve --transport http --port 8000
```

HTTP is fixed to `127.0.0.1` and requires the locally configured Bearer token. Delete it with `easy-mail auth-gateway delete`. No public listener, TLS bypass, or remote tunnel is configured. A client must be able to reach the local port and set the Authorization header. ChatGPT's trusted MCP interface is not implemented or assumed available by this spike.

## Sending safety

Sending is disabled by default. `prepare_email` and `prepare_reply` create an immutable preview, Message-ID and digest. To approve, run `easy-mail approve <operation_id>` in a local terminal and inspect sender, all recipients, subject, body, thread headers, attachments, hashes, digest and expiry. The terminal records approval only after the exact `SEND <operation_id> <digest>` is typed. MCP has no approval token or approval capability; the old `confirm_send` tool always rejects.

Only then, if outbound sending has separately been enabled with `easy-mail send enable`, may an MCP client request `send_email`. Disable it with `easy-mail send disable`. Approval is bound to the operation, sender, recipients, message content, attachment hashes, Message-ID and journaled expiry, and can be used once. SMTP acceptance does not prove recipient delivery. An uncertain result becomes `unknown` and is never retried automatically.

SQLite stores only operation IDs, digests, state, expiry and Message-ID. Draft bodies and attachments remain in bounded memory and expire. An OS-level lock gives one process ownership of the outbox; after a crash, in-flight sends become `unknown`.

## Checks and limitations

```powershell
python scripts/check.py
```

CI runs synthetic pytest, Ruff and MyPy on Ubuntu with Python 3.12 and 3.13 and on Windows with Python 3.13. It does not use real credentials or send mail. Live Yandex search, read, metadata and bounded attachment retrieval were checked against a synthetic test message; full schemas and anonymized response shapes are recorded under `docs/research/`. The user reports a successful ChatGPT call to a separate private Site-backed MCP probe that exposes only `health_check`; SMTP authorization remains unverified.
