# Easy Mail Status

## EM-001 — ChatGPT Read-only Mail Integration

**State: accepted and closed.** Independent live acceptance in ChatGPT confirmed `get_auth_status`, `list_inbox`, `list_sent`, `search_messages`, `read_message`, `get_message_metadata`, and `get_attachment`. The test XLSX SHA-256 matched the original and cells A1:C2 were read. No mail was sent, modified, or deleted. The token remains a redacted Sites Secret. The existing private Site deployment was not changed during closure.

**Published code commit:** `ea3989ee2402a5dc14aa0a5f5fd3e3a61a57027a` on `codex/em-001-read-only-integration`.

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

EM-001 is closed. EM-002 remains a specification only; implementation and live SMTP acceptance have not started. EM-003's D1 architecture and product requirements are approved. Local implementation is authorized on synthetic data; the implementation plan is prepared. No code has been implemented yet. Cloud Site creation, D1 provisioning and deployment require separate approval after cost/billing review. The previous local-SQLite plan is superseded. Only synthetic records are allowed until separate employer/cloud-processing permission. See [EM-003 design](docs/superpowers/specs/2026-12-10-em-003-tms-design.md), [ADR-0001](docs/adr/0001-tms-persistence.md), [current plan](docs/superpowers/plans/2026-12-10-em-003-d1-workspace.md), [superseded plan](docs/superpowers/plans/2026-12-10-em-003-tms-intelligence.md), and [acceptance matrix](docs/specs/EM-003-acceptance.md).
