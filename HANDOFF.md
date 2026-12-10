# Easy Mail — Handoff

## EM-003-R1 active remediation

- Branch: `codex/em-003-tms-intelligence`; remediation code commit `2545a2ca4ac1ceaf8d67692eb6f345a6ea759879`, docs commit `3089a5a48dbbe5a9438e0c2e54c8730544b38074`, based on `8d67bb2dc80dcd7d48d83ed7d18902a8c9c1ede0`. Branch is pushed. GitHub Actions run [48591745844](https://github.com/nsnasyjrov/easy-mail/actions/runs/48591745844) passed all five jobs.
- Implemented in this worktree: D1 in-batch guards for atomic entry/approval/restore/lifecycle writes; snapshot reads; actual bounded XLSX MCP resource; legacy synthetic TMS 0.5 workbook structure; explicit v1 legacy settings dry-run/import; manual Workspace edits/copy, favorites, date/history, work norm and audited void/finalize/reopen.
- New evidence after implementation: regression checks include stale entry/aggregate versions, concurrent same-entry updates/idempotency, actual rollback after injected restore SQL failure, XLSX formula/layout/MIME/digest and settings conflict cases. Full checks: EM-003 36/36; root 71 pytest with Ruff/MyPy; npm audit 0; inline script syntax and Wrangler dry-run passed without upload. Actions passed on the same code tree plus documentation update.
- Remaining local implementation blockers: EM-003-E aliases/relationships/evidence resolver and mapping-correction workflow; bounded historical XLSX/ODS import/dedupe/provenance.
- External gates: actual Site browser behavior, ChatGPT MCP retrieval of binary resource, remote D1 migration/persistence and cost/billing review. No deployment approval is inferred.
- Legacy file `TMS 0.5 (2).html` was inspected from the user’s Desktop only. It is not to be added to Git/Site. No corporate workbook/content, Easy Finance, production Mail Site, SMTP or cloud resources were touched.

## Current state

- Current branch: `codex/em-003-tms-intelligence`, based on EM-001 accepted commit `fbbc2b250f6a60c3729656b9b650a677c9a74197`.
- EM-001 remains accepted. Its live test used a synthetic message in the connected mailbox; the user has clarified that mailbox also contains corporate correspondence. This is not a personal test mailbox and does not establish employer permission for further processing or disclosure.
- EM-003 architecture is private staging Site + D1. The user authorized local synthetic implementation, which now exists under `sites/easy-mail-tms/`: D1 migrations/service, stateless MCP adapter, complete-field Workspace approval, periodic refresh, date XLSX export, bounded backup/restore and deterministic synthetic fixture. The earlier local-SQLite plan is superseded.
- A regression test caught and fixed approval SQL changing unselected draft rows. Local verification: EM-003 `npm test` 24/24; npm audit 0 vulnerabilities; project Python checks 71 passed with Ruff and MyPy; existing Mail Worker tests 21/21 and build passed; local Wrangler migrations and resettable synthetic fixture passed; Worker dry-run bundle passed without upload.
- Published implementation commit: `820e764967df78b68c7f71ea529c0f2ee08128bd`. GitHub Actions run [48578970719](https://github.com/nsnasyjrov/easy-mail/actions/runs/48578970719) passed all five jobs: Python 3.12/3.13 on Ubuntu, Python 3.13 on Windows, and EM-003 Node 22/D1 on Ubuntu and Windows.
- Cloud Site/D1 creation and deployment remain gated on separate cost/billing review and user approval. Actual Sites identity/CSRF and ChatGPT runtime behavior remain unverified. Only synthetic data may be used pending employer/cloud-processing permission.
- No new mailbox search/import was run. No corporate report, message content, address, or attachment was added to the repository. No SMTP operation, Site deployment change, Easy Finance change, or merge was performed.
- Earlier EM-001 code commit `ea3989ee2402a5dc14aa0a5f5fd3e3a61a57027a` passed GitHub Actions run [48556490593](https://github.com/nsnasyjrov/easy-mail/actions/runs/48556490593) on Ubuntu Python 3.12/3.13 and Windows Python 3.13.

## EM-003 design files

- [Architecture and design](docs/superpowers/specs/2026-12-10-em-003-tms-design.md)
- [ADR-0001](docs/adr/0001-tms-persistence.md)
- [Current implementation plan](docs/superpowers/plans/2026-12-10-em-003-d1-workspace.md)
- [Superseded local-SQLite plan](docs/superpowers/plans/2026-12-10-em-003-tms-intelligence.md)
- [Acceptance matrix](docs/specs/EM-003-acceptance.md)

Design assumptions requiring explicit gates:

- Preliminary historical counts and project/GT examples remain unverified; no independent mailbox-wide inspection is permitted before employer authorization.
- Sites-created D1 billing/account mapping is unverified. Confirm it and free-plan sufficiency before provisioning; do not buy/upgrade.
- Cloud processing of corporate work data lacks employer approval. Keep staging, tests and acceptance synthetic until that is separately authorized.
- The corporate XLSX template is unverified and is not included in Git. Template-specific acceptance requires an authorized template or sanitized equivalent.
- Site Workspace identity/CSRF guarantees for confirmation routes, Site MCP integration, D1 persistence and binary XLSX delivery are unverified. Confirmation must fail closed if Sites cannot provide server-verifiable identity and request protection.

## Next step

Review the published EM-003 implementation branch and CI. If local review passes, separately confirm Sites billing/account mapping and approve any cloud resource creation/deployment. Keep all acceptance synthetic until employer authorization is documented. Do not start EM-002, SMTP, merge, or alter the existing Mail Site.
