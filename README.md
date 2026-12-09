# Easy Mail

Local-first MCP gateway for reading Yandex Mail and sending email through SMTP XOAUTH2. EM-000 is a technical spike; the Yandex MCP endpoint is currently documented by Yandex as a preview service.

## Requirements

- Python 3.12 or newer on Windows.
- A Yandex Mail account whose mailbox and OAuth access are enabled.
- For ChatGPT, a workspace/account that permits custom MCP connections and an available Secure MCP Tunnel. ChatGPT currently documents custom MCP connections for Business and Enterprise/Edu on web.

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

The commands prompt for tokens without echo and save them in Windows Credential Manager. The Yandex Mail MCP token is obtained from the official [Yandex Mail MCP setup page](https://yandex.ru/dev/yandex-360/mcp/ru/mail). The SMTP token must have Yandex's `mail:smtp` permission; see [Yandex OAuth for Mail](https://yandex.ru/support/yandex-360/business/mail/ru/web/security/oauth.html). Use separate tokens because the MCP consent and SMTP scope are distinct.

The service does not collect credentials in `.env`. `.env.example` contains non-secret configuration only. Configure `YANDEX_EMAIL` and optional `YANDEX_MCP_URL` in the process environment.

`get_mail_status` reports whether token values are configured; it does not claim that they are valid. `list_mail_capabilities` verifies the Yandex MCP connection. SMTP authorization is verified only by the SMTP server; the first real submission should be treated as an account acceptance test.

## Run

For a local MCP client that starts the server over stdio:

```powershell
easy-mail serve
```

For local Streamable HTTP on loopback only:

```powershell
easy-mail serve --transport http --port 8000
```

The endpoint is `http://127.0.0.1:8000/mcp`. Do not bind it to a public interface. To connect ChatGPT, configure a ChatGPT Secure MCP Tunnel and select the tunnel in the custom MCP server connection. Do not expose this endpoint through an unauthenticated public tunnel. Availability and organization policy are controlled by ChatGPT; see [Connecting custom MCP servers](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).

## Sending safety

`prepare_email` and `prepare_reply` return a complete preview and SHA-256 digest. Show the recipients, subject, body and attachment hashes to the user. Only after explicit user approval, call `confirm_send` with that exact digest and `I CONFIRM SEND`, then call `send_email`. A confirmation expires after ten minutes (maximum fifteen), is single-use, and is invalidated on any content change. SMTP acceptance is not proof of recipient delivery. If the SMTP result is uncertain, check the Sent folder; Easy Mail will not retry it.

The SQLite journal stores operation IDs, digests and state, not message content or tokens. Prepared content remains in memory and expires on process restart; an in-flight send becomes `unknown` after restart.

## Local checks

```powershell
python scripts/check.py
```

Live OAuth, Yandex account policy, attachment links, SMTP submission and ChatGPT tunnel checks require the user's real accounts and are not run by the synthetic test suite.
