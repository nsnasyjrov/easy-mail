# Easy Mail — Handoff

## Current state

- Current branch: `codex/em-003-tms-intelligence`, based on EM-001 accepted commit `fbbc2b250f6a60c3729656b9b650a677c9a74197`.
- EM-001 remains accepted. Its live test used a synthetic message in the connected mailbox; the user has clarified that mailbox also contains corporate correspondence. This is not a personal test mailbox and does not establish employer permission for further processing or disclosure.
- EM-003 architecture/design and acceptance matrix are drafted. Implementation has not started and is gated on user approval of the design. Storage choice A (local SQLite; don't retain source files) was selected by the user.
- No new mailbox search/import was run. No corporate report, message content, address, or attachment was added to the repository. No SMTP operation, Site deployment change, Easy Finance change, or merge was performed.
- Earlier EM-001 code commit `ea3989ee2402a5dc14aa0a5f5fd3e3a61a57027a` passed GitHub Actions run [48556490593](https://github.com/nsnasyjrov/easy-mail/actions/runs/48556490593) on Ubuntu Python 3.12/3.13 and Windows Python 3.13.

## EM-003 design files

- [Architecture and design](docs/superpowers/specs/2026-12-10-em-003-tms-design.md)
- [Acceptance matrix](docs/specs/EM-003-acceptance.md)

Design assumptions requiring explicit gates:

- Preliminary historical counts and project/GT examples remain unverified; no independent mailbox-wide inspection is permitted before employer authorization.
- The SQLite database stores normalized work descriptions and is plaintext in this design. Use a user-private directory and require a device-encrypted volume before authorized corporate imports; revisit if that condition cannot be met.
- The corporate XLSX template is unverified and is not included in Git. Template-specific acceptance requires an authorized template or sanitized equivalent.
- Direct ChatGPT access to local history and binary XLSX delivery remain unverified. The current Sites deployment stays read-only and receives no TMS history.

## Next step

Review the design document. After approval, create the detailed implementation plan and start EM-003-A with synthetic fixtures only. Employer authorization, the local data location/device encryption, and a verified/sanitized template are separate gates before real data import. Do not start EM-002, SMTP, merge, or alter the existing Site.
