# Easy Mail — Handoff

## EM-003-R2.1 focused domain fix

- The mapping cardinality fix and synthetic regression tests are complete on `codex/em-003-tms-intelligence`; code SHA `63ddc90b1b83fcb5bceb5506d5c8f346eafab8d1`, based on `e6645a13647c5fb10f76e31d10e04361018e00fb`. GitHub Actions [48614656999](https://github.com/nsnasyjrov/easy-mail/actions/runs/48614656999) passed all five jobs. Local checks passed: 55 EM-003 tests, 71 Python tests, Ruff and MyPy.
- Mapping conflicts are now scoped to the same explicit INC. Project/GT defaults (`client_task_code=''`) remain separate; one project/GT may serve many INCs and GT may map to multiple projects. Project-only resolution omits INC; a supplied new INC gets a GT suggestion only from a single confirmed project default.
- Migration 0007 enforces one active mapping per non-empty INC, preventing races from leaving inconsistent active corrections. Regression tests cover multiple GTs per project, one GT across projects, independent INCs, default proposal, no project-only INC inference and simultaneous corrections.
- Sites tooling currently shows the Plus plan and the existing private Easy Mail health probe only. It exposes no actual Sites/D1 quota, billing owner, hosting spend or provisioning-warning endpoint. No staging resource was created. With no evidence that provisioning is charge-free, the no-additional-charges condition is unresolved; request explicit go-ahead only after the user reviews this limitation.
- Next milestone: real cross-chat staging acceptance. Stop feature work here. No staging Site/D1 was created: Sites/account tooling exposes Plus and Codex limits, but not actual Sites/D1 quota, billing owner, hosting spend or provisioning warnings. Proceed only after the user separately confirms the no-additional-charge constraint is satisfied and authorizes provisioning.

## EM-003-R2.2 targeted corrections

- Code hardening: map replacements now carry an expected digest of the currently active INC mapping; the D1 update is constrained to the exact reviewed row and guarded atomically. Concurrent stale replacements return 409 with current mappings/digest; they cannot silently overwrite the winning correction.
- Resolver hardening: confirmed mappings for a known INC in a different project are returned as ambiguous candidates; project default GT is used only for a newly supplied INC when no GT was provided.
- Targeted tests demonstrated both defects before the fix and now pass. Full local suite: 55 EM-003 tests, 71 Python tests, Ruff/MyPy passed. CI pending for the follow-up commit.
- No Site or D1 changes have been made yet in this phase.

## EM-003-R2 active handoff

- Branch: `codex/em-003-tms-intelligence`, based on published `2b8e1fdb1c66a7164c77a6e83e57920548006a72`. Implementation commit `bf36464f6e561bd8aac928a1933386d805032904`, CI fix `c173e422d7404f69dbf8d12bff334bb8c45237da`; pushed. GitHub Actions [48608865068](https://github.com/nsnasyjrov/easy-mail/actions/runs/48608865068) passed all five jobs on the code tree; this follow-up records the result.
- Implemented in the working tree: exact owner-scoped project/GT/INC resolver, aliases and explicit mapping corrections; favorites/history remain suggestions until confirmed; nullable GT; MCP resolver tool; finalization/export guard for unresolved projects; consistent read snapshots and committed mutation responses; independent openpyxl XLSX verification; bounded XLSX/ODS preview/apply with SHA-256 dedupe, revision decisions, provenance and expiry.
- Local checks: EM-003 Node/D1 51/51; root 71 pytest with Ruff and MyPy passed; npm audit 0 vulnerabilities; Workspace inline script syntax passed; local Wrangler dry-run bundled without upload; migrations 0001–0006 applied and the documented synthetic seed ran locally. openpyxl verified generated XLSX formula cache, styles, hidden dimensions, nickname and empty-report handling. Synthetic XLSX/ODS import, hash dedupe, revision decisions, stale/expired preview tests passed.
- Staging readiness is blocked: Sites inventory contains no TMS staging Site. Available Sites controls expose neither billing owner nor D1 free-tier/quota evidence. Hosting/Wrangler templates are prepared with explicit unresolved Site/D1 placeholders. No cloud resource was created or deployed.
- Local EM-003-R2 implementation and release checks are complete. Remaining gates are external: staging Site/D1 IDs, account/billing/free-tier evidence and separate provisioning/deployment authorization. No merge or deployment was performed.
- Production Mail Site, secrets, Easy Finance, EM-002, SMTP and corporate files remain untouched. No real data was used.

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
