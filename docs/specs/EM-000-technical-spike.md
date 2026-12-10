# EM-000 Technical Spike

## Scope

Local Yandex Mail read/search/attachment access and guarded SMTP send through a typed MCP gateway. A separate private Site-backed MCP health-check probe validates the ChatGPT route; it has no mailbox access or OAuth secret. Task tracking, notifications, report engine, Playwright and Easy Finance integration remain out of scope.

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
| Yandex runtime tools preserve descriptions/schema | Pass live | Authenticated Credential Manager token returned all 13 live tools with descriptions and `inputSchema`; full schemas captured. Live search confirmed `subject_query` adaptation. |
| Reply headers | Partial | Live metadata includes `from`, `reply_to`, `in_reply_to`, `references` and `rfc_message_id`. Reply preparation was not performed against the real account. |
| Attachment restrictions | Pass live | Two synthetic XLSX copies downloaded through the HTTPS allowlist, with redirects disabled and 20 MiB cap; both matched original SHA-256. Adapter handles live `hid` and structured `download_link`. |
| Windows clipboard token import | Pass live | Token was saved through non-echoing `--stdin`; Credential Manager read succeeded and authenticated MCP calls returned 13 tools. Token value was never printed. |
| OAuth lifecycle and token hygiene | Partial | Local expiry and provider-validation-only lifetime are tested; malformed values clear. Current provider accepted the replacement token. Provider expiry and remote revocation remain unverified; no refresh flow. |
| Windows-specific behavior | Pass locally | Full check suite ran on Windows 11 / Python 3.13.2; synthetic keyring guard test is included. |
| GitHub Actions | Pass | Run [48366589904](https://github.com/nsnasyjrov/easy-mail/actions/runs/48366589904) passed pytest, Ruff and MyPy on Ubuntu Python 3.12/3.13 and Windows Python 3.13 for live adapter changes. |
| Easy Finance plugin availability | Partial / independent | Existing personal Easy Finance tool answered a read-only sync-status call (`status=partial`, `sync_state=completed`). No Easy Mail route/integration confirmed and plugin was not changed. |
| Outbound email | Not run by design | No SMTP authentication or submission was attempted. Earlier read-only acceptance used a synthetic test message in the connected mailbox; the user has since clarified that the mailbox also contains corporate correspondence. No mailbox-wide historical import was part of this spike. |
| ChatGPT Sites MCP probe | Pass (user-reported call) | Separate owner-only Site deployed with MCP capability and a single authenticated `health_check`; Plugin Management reports already installed. User supplied the successful ChatGPT tool result (`structuredContent.status=ok`). The tool is not exposed in this conversation for independent repetition. No Yandex token was moved to the cloud. |

## Synthetic checks

```powershell
python scripts/check.py
```

The checks use synthetic SMTP transports, in-memory MCP sessions, a temporary SQLite database, in-memory secret stores, and mocked attachment HTTP responses. They do not prove live provider compatibility.

## Remaining live acceptance blockers

1. Make the already-installed Site plugin tool available in a ChatGPT context and call `health_check`; deployment alone does not prove a ChatGPT tool invocation.
2. Before adding mailbox tools to hosted Sites, separately authorize putting a dedicated Yandex token in Site runtime secrets. The current health-only Site has no mailbox credentials or access.
3. Configure SMTP OAuth and run `easy-mail verify-smtp` if requested; no SMTP operation was attempted and no message was sent.
4. Reconcile any `unknown` send by inspecting Sent manually; do not retry automatically.
