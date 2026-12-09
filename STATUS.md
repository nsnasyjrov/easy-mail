# EM-000 Status

**State:** EM-000-R1 remediation implemented locally; synthetic acceptance is pending final CI and repository checks. No live mailbox or send was used.

## Implemented

- FastMCP local stdio and loopback HTTP; HTTP requires a local Bearer token and outbound send is off by default.
- Separate local CLI approval channel with full preview, typed operation/digest confirmation and one-time durable state transition.
- SMTP XOAUTH2 callback follows `smtplib.SMTP.auth`, has synthetic protocol coverage, uses TLS and SMTP MIME/CRLF serialization.
- Message-ID generated at prepare and persisted before send; digest includes sender and all content/attachment identity.
- SQLite expiry persists on errors; single-instance OS lock protects startup recovery and sending; terminal states cannot regress.
- Bounded in-memory draft count/size and expired draft cleanup.
- Yandex tool descriptions and input schemas are passed through; adapter arguments are tested over an MCP session.
- Reply parsing is top-level and strict, supports Reply-To/References and fails closed on missing headers.
- OAuth is manual reconnect: expiry/revocation invalidates credentials; SMTP authorization can be checked without sending.
- GitHub Actions workflow runs synthetic pytest, Ruff and MyPy on Python 3.12 and 3.13.

## Not verified here

- Live Yandex OAuth consent, SMTP scope, token expiry/revocation behavior, tool schemas, reply metadata and attachment links.
- Any actual SMTP submission, including to a personal mailbox. None was attempted.
- ChatGPT custom MCP or trusted tunnel integration. No public port or tunnel was configured.
- Easy Finance access from Easy Mail. The existing Easy Finance personal-plugin tool responded to a read-only sync-status query (`partial`, sync completed); this proves that the existing tool is callable in this chat, not that it can route Easy Mail MCP traffic.

See [acceptance matrix](docs/specs/EM-000-technical-spike.md), [security model](docs/security.md), and [handoff](HANDOFF.md).
