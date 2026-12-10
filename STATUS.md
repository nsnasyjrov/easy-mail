# Easy Mail Status

## EM-001 — ChatGPT Read-only Mail Integration

**State: accepted and closed.** Independent live acceptance in ChatGPT confirmed `get_auth_status`, `list_inbox`, `list_sent`, `search_messages`, `read_message`, `get_message_metadata`, and `get_attachment`. The test XLSX SHA-256 matched the original and cells A1:C2 were read. No mail was sent, modified, or deleted. The token remains a redacted Sites Secret. The existing private Site deployment was not changed during closure.

**Published code commit:** `ea3989ee2402a5dc14aa0a5f5fd3e3a61a57027a` on `codex/em-001-read-only-integration`.

## EM-003 — Persistent TMS Workspace

**Focused domain fix (EM-003-R2.1):** project/GT cardinality now permits multiple INCs per project/GT and a shared GT across projects. Blank INC identifies a project-level GT default; an explicitly supplied new INC receives only a suggestion from one confirmed default and remains unchanged. Project-only lookup does not return an old INC. Migration 0007's active-INC unique index guards concurrent corrections. Synthetic regression tests cover these cases. Code SHA `63ddc90b1b83fcb5bceb5506d5c8f346eafab8d1`; GitHub Actions [48614656999](https://github.com/nsnasyjrov/easy-mail/actions/runs/48614656999) passed all five jobs. Local checks: 55 EM-003 tests; 71 Python tests, Ruff and MyPy passed.

**EM-003-R2.2 targeted acceptance:** replacement of an existing INC mapping is now optimistic: Workspace receives a digest of the mapping state and must resubmit that exact digest to replace it. A D1 mutation guard rejects a stale concurrent replacement instead of silently choosing the last writer. Project default GT is not proposed when a GT was explicitly supplied or when the INC is already mapped to a different project. Added D1/MCP regression coverage; full local tests passed. CI is running on the current follow-up commit.

**Staging billing gate:** Sites inventory returned the existing private Easy Mail health probe only; no TMS Site exists. The authenticated plan is Plus and Sites documentation says Sites are available to Plus/Pro, with shared usage/storage limits and up to 10 GB per Site database. Neither Sites nor account usage tools expose this account's Sites/D1 quota, hosting spend, billing owner, or a provisioning warning. No Site was created; charges cannot be verified as zero, so staging remains blocked pending user confirmation after review of that limitation. Details: [staging readiness](docs/staging/EM-003-readiness.md).

**State: EM-003-R2 local implementation published; staging remains blocked. No cloud resources created or deployed.** The current changes add exact KB resolution/mapping corrections, bounded XLSX/ODS historical import, fail-closed unresolved project checks and independent XLSX workbook validation. The former local-SQLite architecture remains superseded.

**Implementation commit:** `bf36464f6e561bd8aac928a1933386d805032904`; CI config fix `c173e422d7404f69dbf8d12bff334bb8c45237da`; status/acceptance commit `4580cc8519de824ef5a14f3cbf6ef7fba7992f25`. GitHub Actions [48609472757](https://github.com/nsnasyjrov/easy-mail/actions/runs/48609472757) passed all five jobs on the status/acceptance commit.

- Fixed atomic optimistic concurrency using transaction-local D1 mutation guards across entry writes, approval, lifecycle transitions, audit/idempotency and restore. Read/summary/export/backup now use D1 batch snapshots.
- Legacy TMS reference was inspected without copying its corporate HTML. Added the matching 11-column C:K worksheet layout, formula, hidden columns/rows, dimensions, Russian field labels, number format and header/title styling; export includes configured nickname and is returned by MCP as a bounded XLSX resource with SHA-256.
- Added `TMS_settings_export` v1 dry-run/strict validation and explicit keep/replace conflict controls. Workspace now has manual row add/edit/copy, project/task favorites lookup/filtering, unique GT autofill, mismatch warnings, date/history navigation, daily norm setting and audited void/finalize/reopen.
- Tests at code SHA: EM-003 Node/D1 36/36; root `scripts/check.py` 71 passed with Ruff and MyPy; `npm audit` 0 vulnerabilities; inline Workspace script syntax check and Wrangler deploy dry-run succeeded without upload. Actions passed on the published documentation SHA, including the same code tree.
- EM-003-R2: resolver accepts exact project/GT/INC identifiers and confirmed aliases/mappings; ambiguous and unknown codes remain unresolved. Legacy favorites and imported history are suggestions/evidence only until an explicit Workspace confirmation. Nullable GT is supported. Import accepts bounded XLSX/ODS, stores only exact codes/date/hours/provenance, deduplicates by SHA-256, and requires explicit revision choice.
- Local checks: EM-003 Node/D1 `51 passed`; root `scripts/check.py` `71 passed`, Ruff and MyPy passed; `npm audit` 0 vulnerabilities; inline Workspace JavaScript syntax passed; local Wrangler dry-run bundled successfully without upload; migrations 0001–0006 applied locally and only the documented synthetic fixture was seeded. Openpyxl independently read formula cache/style/hidden dimensions; synthetic XLSX/ODS preview/apply, expiry, dedupe and revision scenarios passed.
- GitHub Actions run [48609472757](https://github.com/nsnasyjrov/easy-mail/actions/runs/48609472757) passed all five jobs on the published status/acceptance commit. The final follow-up changes documentation only; a matching CI run is triggered on push.
- Actual browser polling, Sites MCP binary-resource handling, remote migration/persistence and Workspace boundary remain unverified. Current Sites inventory shows no EM-003 staging Site; Sites data available here does not expose billing owner or free-tier quotas. Staging is blocked pending evidence and separate authorization.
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
