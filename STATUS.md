# Easy Mail Status

## EM-001 — ChatGPT Read-only Mail Integration

**State: accepted and closed.** Independent live acceptance in ChatGPT confirmed `get_auth_status`, `list_inbox`, `list_sent`, `search_messages`, `read_message`, `get_message_metadata`, and `get_attachment`. The test XLSX SHA-256 matched the original and cells A1:C2 were read. No mail was sent, modified, or deleted. The token remains a redacted Sites Secret. The existing private Site deployment was not changed during closure.

**Published code commit:** `ea3989ee2402a5dc14aa0a5f5fd3e3a61a57027a` on `codex/em-001-read-only-integration`.

## EM-003 — Persistent TMS Workspace

**State: EM-003-R1 remediation published on `codex/em-003-tms-intelligence`; CI passed. No cloud resources created or deployed.** Code SHA: `2545a2ca4ac1ceaf8d67692eb6f345a6ea759879`; documentation SHA: `3089a5a48dbbe5a9438e0c2e54c8730544b38074`. GitHub Actions [48591745844](https://github.com/nsnasyjrov/easy-mail/actions/runs/48591745844) passed all five jobs. The former local-SQLite architecture remains superseded.

- Fixed atomic optimistic concurrency using transaction-local D1 mutation guards across entry writes, approval, lifecycle transitions, audit/idempotency and restore. Read/summary/export/backup now use D1 batch snapshots.
- Legacy TMS reference was inspected without copying its corporate HTML. Added the matching 11-column C:K worksheet layout, formula, hidden columns/rows, dimensions, Russian field labels, number format and header/title styling; export includes configured nickname and is returned by MCP as a bounded XLSX resource with SHA-256.
- Added `TMS_settings_export` v1 dry-run/strict validation and explicit keep/replace conflict controls. Workspace now has manual row add/edit/copy, project/task favorites lookup/filtering, unique GT autofill, mismatch warnings, date/history navigation, daily norm setting and audited void/finalize/reopen.
- Tests at code SHA: EM-003 Node/D1 36/36; root `scripts/check.py` 71 passed with Ruff and MyPy; `npm audit` 0 vulnerabilities; inline Workspace script syntax check and Wrangler deploy dry-run succeeded without upload. Actions passed on the published documentation SHA, including the same code tree.
- Still missing: EM-003-E aliases/evidence resolver/mapping correction and historical XLSX/ODS import. Actual browser polling, Sites MCP binary-resource handling and remote D1 migrations remain unverified. Deployment/review authorization has not been granted by the legacy-reference request.
- No production Mail Site, secret, Easy Finance, SMTP, corporate content, or original TMS HTML was modified/committed. No deployment, merge or cloud resource operation occurred.

Earlier EM-003 commit `820e764967df78b68c7f71ea529c0f2ee08128bd` is the published baseline; its original 24-test evidence is historical and does not include this remediation.

- Local Worker, SQL migrations, cross-chat MCP drafts, versioned summaries, Workspace individual/batch approval and 10-second visible-page polling are implemented.
- Date-scoped XLSX includes confirmed rows only; a bounded SHA-256 date backup restores rows as drafts. XLSX is emitted by a small OOXML/ZIP writer; `npm audit` has zero vulnerabilities.
- Synthetic fixture: `sites/easy-mail-tms/fixtures/synthetic.sql`, reset by `npm run db:seed:local` after local migration. The end-to-end harness verifies MCP write/read, Workspace approval, export and draft-only restore.
- Regression found during acceptance: approval SQL initially changed unselected draft rows. The update is now restricted to the exact selected IDs; a test asserts neighboring rows remain drafts.
- Verification: `npm test` passed 24/24 on Windows; `npm audit` found 0 vulnerabilities; local Wrangler migration and synthetic seed succeeded. `python .venv/Scripts/python.exe scripts/check.py` passed (71 tests, Ruff, MyPy); existing Mail Worker tests passed 21/21 and its build succeeded. `wrangler deploy --dry-run` bundled successfully and exited without upload. GitHub Actions run [48578970719](https://github.com/nsnasyjrov/easy-mail/actions/runs/48578970719) passed all five jobs, including Node 22 D1 tests on Ubuntu and Windows.
- No Site/D1 cloud resource was created; production Mail Site/deployment/secrets, Easy Finance and EM-002 are untouched. No real data or SMTP was used.

**Published implementation SHA:** `820e764967df78b68c7f71ea529c0f2ee08128bd` on `codex/em-003-tms-intelligence`.

**External gates:** actual ChatGPT calls against the staging Site, Sites identity/CSRF behavior and browser polling, Sites-to-D1 billing/account mapping, separate cloud deployment approval, employer/data-processing permission, and authorized/sanitized corporate template.

## Implementation and verification

- The existing owner-only Site exposes `/` and `/mcp`, with ten read-only tools and a fixed upstream Yandex allowlist. Site deployment `appgdep_6b1aa5e730188191ad3c44ed58f177f1`; Site source commit `d597ff77971b75787862e06d01a993e1eec4e056`; environment revision 2.
- Worker requires the Sites-injected identity. `GET /` reports availability/auth state without rendering secrets. Provider calls and attachment fetches are bounded; redirects are rejected and OAuth is not forwarded to attachment hosts.
- Earlier verification: 21 Worker tests, Worker build/syntax checks, 71 Python tests, Ruff and MyPy passed. GitHub Actions run [48556490593](https://github.com/nsnasyjrov/easy-mail/actions/runs/48556490593) for the published code commit passed Ubuntu Python 3.12/3.13 and Windows Python 3.13.
- User-reported independent ChatGPT live acceptance covered the operations above; no personal message content or addresses are stored in this report.

## Residual risks

1. **OAuth scope:** the scope of the official Yandex MCP token is opaque; a distinct read-only scope is unverified. The Worker allowlist limits calls through Easy Mail but cannot reduce the authority of a stolen token used directly against Yandex.
2. **Global ordering:** inbox and sent results are paginated; sorting is page-local and provider-global ordering is not guaranteed.
3. **Corporate-data boundary:** the connected mailbox contains corporate correspondence; EM-001 live calls used a synthetic test message inside that mailbox. Employer authorization for further processing or disclosure is unverified. No new bulk import was performed or authorized.
4. **Outbound mail:** SMTP OAuth and live submission remain unverified and outside EM-001. No live send was performed.

## Next

EM-001 is closed. EM-002 remains a specification only; implementation and live SMTP acceptance have not started. EM-003 local implementation uses synthetic data and is published for independent review. Cloud Site creation, D1 provisioning and deployment require separate approval after cost/billing review. The previous local-SQLite plan is superseded. Only synthetic records are allowed until separate employer/cloud-processing permission. See [EM-003 design](docs/superpowers/specs/2026-12-10-em-003-tms-design.md), [ADR-0001](docs/adr/0001-tms-persistence.md), [current plan](docs/superpowers/plans/2026-12-10-em-003-d1-workspace.md), [superseded plan](docs/superpowers/plans/2026-12-10-em-003-tms-intelligence.md), and [acceptance matrix](docs/specs/EM-003-acceptance.md).
