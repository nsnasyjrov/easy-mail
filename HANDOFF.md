# Easy Mail — Handoff

## Current state

- EM-001 ChatGPT read-only integration is accepted and closed. Independent live acceptance confirmed auth status, Inbox/Sent listing, search, message read, metadata and retrieval of the synthetic XLSX; its SHA-256 matched the original and cells A1:C2 were read.
- Published root commit: `ea3989ee2402a5dc14aa0a5f5fd3e3a61a57027a`, branch `codex/em-001-read-only-integration`. GitHub Actions run [48556490593](https://github.com/nsnasyjrov/easy-mail/actions/runs/48556490593) passed Ubuntu Python 3.12/3.13 and Windows Python 3.13.
- The existing private Site deployment was left unchanged. It exposes `/` and `/mcp`, uses Sites identity for access control, and keeps the Yandex OAuth token in a redacted Sites Secret. No token, personal message content, addresses or attachment bytes were recorded.
- No mail was sent, modified or deleted. SMTP OAuth and live sending have not been tested. Easy Finance was not changed.

## Remaining risks

- Official Yandex MCP OAuth scope is opaque; a dedicated read-only scope is unverified. A stolen token may have broader authority when used directly with Yandex.
- Inbox/Sent ordering is page-local; provider-global ordering is not guaranteed.
- No corporate mailbox was connected or tested. Acceptance used a personal synthetic test account.

## Next work

- EM-001 requires no further work. EM-002 spec is at [docs/specs/EM-002-secure-outbound-mail.md](docs/specs/EM-002-secure-outbound-mail.md).
- EM-000 already implements local draft preparation, digest-bound CLI approval, an explicit local sending-enable switch, SMTP OAuth support, durable SQLite state and no automatic retry for uncertain outcomes. EM-002 must treat these as existing baseline and focus on SMTP-provider validation and release acceptance rather than duplicating the controls.
- Do not perform live SMTP authorization or send a real message without the relevant user instruction. Keep the existing deployment and Easy Finance unchanged.

See [STATUS.md](STATUS.md), [EM-001 acceptance matrix](docs/specs/EM-001-read-only-integration.md), and [EM-002 specification](docs/specs/EM-002-secure-outbound-mail.md).
