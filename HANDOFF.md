# Easy Mail — Handoff

## Current state

- Current branch: `codex/em-003-tms-intelligence`, based on EM-001 accepted commit `fbbc2b250f6a60c3729656b9b650a677c9a74197`.
- EM-001 remains accepted. Its live test used a synthetic message in the connected mailbox; the user has clarified that mailbox also contains corporate correspondence. This is not a personal test mailbox and does not establish employer permission for further processing or disclosure.
- EM-003 D1 architecture and product requirements are approved; the user authorized local implementation on synthetic data. The current implementation plan is ready. No code has been implemented yet. Cloud Site creation, D1 provisioning and deployment require separate cost/billing review and approval. The previous local-SQLite plan is superseded and must not be executed. Only synthetic records are allowed pending separate employer/cloud-processing permission.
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

Implement the local D1-compatible Worker against the current plan using synthetic fixtures only. Then commit/push the branch for independent review. Before D1 provisioning or Site deployment, verify Sites billing/account mapping and obtain separate approval. Employer authorization and a verified/sanitized template remain separate gates before real data import. Do not start EM-002, SMTP, merge, or alter the existing Mail Site.
