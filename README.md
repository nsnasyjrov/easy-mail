# Easy Mail

Local-first Yandex Mail integration. EM-000 provides local read/search and guarded SMTP components; EM-001's owner-only Site-backed ChatGPT MCP has passed read-only live acceptance. EM-003's approved target is a separate private staging Site with D1. Local synthetic implementation is authorized; cloud provisioning and deployment require separate cost/billing review and approval. ChatGPT MCP is the primary entry surface, with Workspace approval, export and recovery controls. Yandex documents its Mail MCP as a preview. The hosted read-only Mail path does not expose SMTP or mailbox mutations.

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

Verified Sent-folder archival uses a separate Yandex IMAP OAuth token. Create or extend a Yandex OAuth application with `mail:imap_full` (the provider does not offer append-only access), then store its token locally with `easy-mail auth imap set --confirm-imap-full` and check it using `easy-mail verify-imap`. This token is distinct from the existing `mail:smtp` token and is stored in Windows Credential Manager. `verify-imap` authenticates, discovers the RFC special-use `\\Sent` mailbox and selects it read-only. Before SMTP, each send verifies IMAP authorization and that a unique Sent mailbox is available. Outbound send then persists its exact MIME in a current-user DPAPI-protected local file, submits it once through SMTP, and archives and verifies the copy by Message-ID and attachment SHA-256. If archive outcome is uncertain, `mail_verify_sent_copy` searches and verifies an existing copy only; it never repeats SMTP or issues a second IMAP APPEND. Yandex does not expose a harmless preflight that proves APPEND scope without changing a mailbox; the owner must grant `mail:imap_full` explicitly. See [EM-002-B setup and acceptance](docs/specs/EM-002B-setup.md).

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

Sending is disabled until the owner activates a bounded local policy. Use
`easy-mail policy enable --file <reviewed-policy.json>` in an interactive local terminal.
The policy specifies exact senders and recipients, attachment restrictions, a UTC daily
limit and expiry. It is bound to the reviewed file in Windows Credential Manager.
`easy-mail policy disable` revokes it and disables sending. See
[EM-002-C setup](docs/specs/EM-002C-outbound-automation.md) for the schema and tunnel launcher.

For an allowed new draft, use `mail_prepare_draft`, optionally
`mail_add_attachment` or `mail_update_draft`, then `mail_request_send` with the latest
revision. Platform write confirmations remain in effect. Replies originating from incoming
mail require local review with `easy-mail approve <operation_id>`. The MCP
`confirm_send` endpoint cannot approve anything. All send routes enforce the same policy.
SMTP acceptance does not prove delivery. An uncertain result becomes `unknown` and is
never retried automatically.

SQLite stores operation and authorization metadata. Draft bodies and attachments remain
in bounded memory. An OS-level lock gives one process ownership of the outbox. Recovery
marks interrupted sends unknown and blocks subsequent sends until local reconciliation.

## EM-001 ChatGPT read-only integration

The Site source is under `sites/easy-mail-readonly-mcp/`. It exposes `health_check`, `get_auth_status`, `list_folders`, `list_inbox`, `list_sent`, `search_messages`, `read_message`, `get_message_metadata`, `list_attachments`, and `get_attachment`. Sites enforces the existing owner-only access policy; the Worker requires Sites identity and calls only a fixed Yandex read-operation allowlist.

The private Site's `YANDEX_MCP_TOKEN` is configured through the Sites runtime-secret UI and marked secret. Never paste the value into chat. EM-001 is accepted; live evidence and the remaining OAuth-scope limitation are recorded in the [acceptance matrix](docs/specs/EM-001-read-only-integration.md).

Open the owner Site through [chatgpt.com/sites](https://chatgpt.com/sites), then choose **More actions → Settings** to configure hosted secrets. The site root now provides a private service/auth status page; it does not contain a token-entry form.

## EM-003 local synthetic workspace

The isolated Worker project is `sites/easy-mail-tms/`. It shares a D1-backed synthetic timesheet between the Site MCP contract and Workspace routes. ChatGPT MCP captures drafts; the Workspace supports manual add/edit/copy, field-reviewed individual or batch approval, polling, history/date navigation, date norm settings, and bounded export/restore. Export follows a synthetic structural recreation of the local TMS 0.5 reference, and the MCP export call returns the bounded XLSX itself as a resource. Legacy settings v1 import has strict validation, dry-run and explicit conflict choices.

EM-003-R2 adds exact project/GT/INC resolution, explicit Workspace mapping corrections, evidence counts, bounded XLSX/ODS history import, and independent openpyxl validation of exported XLSX. Historical observations and imported favorites remain unconfirmed until a user reviews a mapping. Finalization/export reject unresolved mandatory project codes; nullable GT remains supported. The actual private staging Site, D1, billing/quota ownership and hosted ChatGPT behavior are still unverified and require separate authorization. The original HTML and corporate workbook are not in Git. ZIP/XML parsing dependencies are pinned and audited; no remote resources were created.

Run the local workerd/D1 tests on Node 22, including the deterministic Lex fixture:

```powershell
cd sites/easy-mail-tms
npm ci
npm test
npm audit
npm run db:migrate:local
npm run db:seed:local
```

The seed resets only `lex-synthetic-owner`; every project, task and row is synthetic. The test harness injects a synthetic Sites identity; direct local Worker requests without that identity fail closed. No local or cloud Site is provisioned by these commands. Cloud staging, Sites identity behavior, MCP availability, D1 billing/account mapping and a real ChatGPT tool call remain unverified and require separate approval before deployment.

## Checks and limitations

```powershell
python scripts/check.py
```

CI runs synthetic pytest, Ruff and MyPy on Ubuntu with Python 3.12 and 3.13 and on Windows with Python 3.13. It does not use real credentials or send mail. Independent ChatGPT live acceptance confirmed Inbox/Sent listing, search, read, metadata, XLSX retrieval and content inspection; its SHA-256 matched the original. The connected mailbox contains corporate correspondence; employer authorization for further processing or disclosure is unverified. Full schemas and anonymized response shapes are recorded under `docs/research/`. SMTP authorization remains unverified. EM-003 local implementation uses synthetic data only; Sites-to-D1 billing/account mapping is unverified and remote deployment has not been approved. See [EM-002 — Secure Outbound Mail](docs/specs/EM-002-secure-outbound-mail.md), [EM-003 design](docs/superpowers/specs/2026-12-10-em-003-tms-design.md), [ADR-0001](docs/adr/0001-tms-persistence.md), and [EM-003 plan](docs/superpowers/plans/2026-12-10-em-003-d1-workspace.md).
