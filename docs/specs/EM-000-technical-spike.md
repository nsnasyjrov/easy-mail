# EM-000 Technical Spike

## Scope

Local Yandex Mail read/search/attachment access and guarded SMTP send through a typed MCP gateway. Task tracking, notifications, report engine, Playwright and Easy Finance integration remain out of scope.

## Decisions

- Python 3.12+, Pydantic, FastMCP, SQLite and standard-library SMTP; no web UI or additional service.
- Official Yandex Mail MCP for read/search/metadata; SMTP XOAUTH2 for outbound mail because the official preview documents no send tool.
- Windows Credential Manager for tokens. OAuth reconnect is manual; no refresh-token exchange is implemented.
- Draft bodies and attachments remain in bounded memory; SQLite persists operation identity, digest, expiry, state and Message-ID only.
- stdio runs as a local trusted-client boundary. HTTP binds to loopback and requires a local static Bearer token. Sending stays disabled until locally enabled. A separate local CLI channel records approval; MCP cannot self-approve.

## Acceptance matrix

| Criterion | Status | Evidence / limitation |
|---|---|---|
| MCP discovers expected Easy Mail tools | Pass | In-memory MCP protocol session checks exact tool set. |
| HTTP refuses missing/invalid authorization | Pass | Starlette TestClient verifies 401 for both. Listener configured for `127.0.0.1`. |
| MCP client cannot approve via phrase | Pass | Real MCP tool call to `confirm_send` errors and leaves operation `prepared`. |
| Local CLI approval is operation/digest bound | Pass | Synthetic TCP channel test previews and locally approves exact operation/digest; wrong secret rejected. Digest covers sender, recipients, content and attachment identity; expiry is persisted in the operation. |
| Sending is locally gated | Pass | Test calls `send_email` over MCP while disabled; it errors and state stays `confirmed`. |
| SMTP XOAUTH2 protocol | Pass | Synthetic transport inherits and executes real `smtplib.SMTP.auth`: initial response, challenge, success, rejection, RCPT failure and post-DATA disconnect. |
| SMTP authorization check sends no email | Pass | Synthetic auth test observes no DATA; live provider not tested. |
| MIME encoding and SMTP serialization | Pass | Synthetic DATA checks SMTP CRLF and quoted-printable Cyrillic body. |
| Message-ID generated, digested and persisted before DATA | Pass | Prepare test checks unique ID and sender-bound digest; SQLite failure/restart tests preserve ID and recover as unknown. |
| Expired operations persist after failures | Pass | Tests inspect SQLite state after expired approval and expired send. |
| Cross-process ownership/restart safety | Pass | Second journal owner is rejected; restart transitions SENDING to UNKNOWN; concurrent same-operation call invokes sender once. |
| Draft memory bounds and expiry cleanup | Pass | Synthetic test enforces pending draft cap and cleanup; aggregate-byte cap implemented. |
| Yandex runtime tools preserve descriptions/schema | Pass synthetically | Synthetic FastMCP tool schema is discovered and adapted through actual MCP session. Live Yandex schema unavailable. |
| Reply headers | Partial | Explicit top-level schema is parsed; Reply-To/References honored and recursive spoof fields/missing headers rejected. Real Yandex output shape is not published/verified; live reply preparation remains blocked pending acceptance. |
| Attachment restrictions | Pass synthetically | Mock HTTP transport verifies trusted HTTPS download, untrusted host rejection and 20 MiB cap. Real Yandex links not checked. |
| Windows clipboard token import | Pass synthetically | CLI reads a piped token without echo, refuses TTY stdin, and validates printable ASCII. User reported a PowerShell pipe connected to 13 tools; that used a compromised token and was not independently repeated. |
| OAuth lifecycle and token hygiene | Partial | Local expiry and explicit provider-validation-only lifetime are tested; malformed stored tokens fail closed and clear. Nested MCP HTTP 401/403 exceptions invalidate credentials. Live replacement-token validity/revocation is unverified. No refresh flow. |
| Windows-specific behavior | Pass locally | Full check suite ran on Windows 11 / Python 3.13.2; synthetic keyring guard test is included. |
| GitHub Actions | Pending | Previous run [48347860652](https://github.com/nsnasyjrov/easy-mail/actions/runs/48347860652) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13; new stdin/expiry/error-group changes await CI. |
| Easy Finance plugin availability | Partial / independent | Existing personal Easy Finance tool answered a read-only sync-status call (`status=partial`, `sync_state=completed`). No Easy Mail route/integration confirmed and plugin was not changed. |
| Real email delivery | Not run by design | No real messages, credentials, corporate account or SMTP submission used. |
| ChatGPT trusted MCP/tunnel connection | Blocked | Easy Finance is an App-backed private personal plugin with an opaque app binding; its manifest is only a binding reference, not a reusable MCP endpoint. No trusted route to this local server or existing authenticated tunnel is available. Creating a public endpoint/tunnel is out of scope. ChatGPT read-only calls have not been made. |

## Synthetic checks

```powershell
python scripts/check.py
```

The checks use synthetic SMTP transports, in-memory MCP sessions, a temporary SQLite database, in-memory secret stores, and mocked attachment HTTP responses. They do not prove live provider compatibility.

## Live acceptance blockers

1. Replace the compromised MCP token using the non-echoing PowerShell stdin import, then verify the Credential Manager round trip and capture live schemas.
2. Provide the unique marker and expected hash/reference for the synthetic test message and attachment. Then run read-only search, read, metadata, download, and hash comparison.
3. Verify actual `mail.get_message` reply metadata and update the narrow parser only against observed official response structure.
4. Run SMTP `AUTH` verification on the personal account; no mail submission is part of this acceptance.
5. An authenticated, non-public ChatGPT-to-local route is required before read-only calls can be made from ChatGPT. The existing Easy Finance App binding is not transferable and was not changed.
6. Reconcile any `unknown` send by inspecting Sent manually; do not retry automatically.
