# Easy Mail Status

## EM-002-C — Outbound automation

**State: implemented and locally verified with synthetic sends.** Owner-activated policy replaces per-send CLI approval for allowed drafts. The Windows shortcut is installed locally. Hosted tunnel acceptance is blocked by the missing runtime key. Real sending remains inactive and requires separate acceptance. See [setup and limits](docs/specs/EM-002C-outbound-automation.md) and [handoff](HANDOFF.md).

## EM-001 — ChatGPT Read-only Mail Integration

**State: accepted and closed.** Independent live acceptance confirmed the read-only Mail MCP operations and a matching test-attachment SHA-256. No mail was sent, modified, or deleted. The existing private Mail Site and its secret were not changed during EM-003.

## EM-003 — Persistent TMS Workspace

**State: accepted for synthetic staging; prepared for closure.** Lex independently completed cross-chat acceptance against the private Site. The live result was timesheet version 5 with 3 entries and 5.00 hours total: 1.25 confirmed and 3.75 draft. Acceptance covered all 11 MCP tools, existing-record reads, directory search, INC resolution, creation/readback of a separate synthetic 3-hour draft, and idempotent retry. The generated XLSX was received as a binary MCP resource, independently opened with `openpyxl`, and its SHA-256 matched; its TMS structure was valid and drafts were excluded.

The current Site is `https://easy-mail-tms-staging.adored-yak-7208.chatgpt.site`, private to the authenticated owner. Staging deployment version: `015b9952676809274a776f8f6b433d096f8cc742`. Remote D1 binding `DB` has migrations 0001–0007 applied and synthetic fixtures provisioned. The staging fixture initialization and migration packaging fixes are synchronized into this repository in the current branch; they are idempotent and owner-scoped.

**Independent verdict:** ACCEPTED FOR SYNTHETIC STAGING. No real corporate records were imported. Corporate-data processing remains a separate authorization gate. Production Mail Site, SMTP, EM-002 and Easy Finance were not changed. No merge or deployment was performed as part of this closure-preparation work.

**Repository synchronization:** `39cd222f1ff35c91893e4ec8bffeefe618bed29f` on `codex/em-003-tms-intelligence`; GitHub Actions [48630596915](https://github.com/nsnasyjrov/easy-mail/actions/runs/48630596915) passed all five jobs (Python 3.12/3.13, Windows, EM-003 D1 on Ubuntu/Windows). The working tree is clean.

See [acceptance matrix](docs/specs/EM-003-acceptance.md) and [handoff](HANDOFF.md) for evidence and remaining gates.

## EM-002 — Secure Outbound Mail

**State: R2 corrections implemented; Desktop acceptance pending.** Branch `codex/em-002-a-local-mcp` remains based on accepted EM-003 baseline `deeb96448a5206fe212a4af9ac48e04fb56b550d`. The Desktop spike now forces synthetic mode: temporary SQLite, in-memory credentials, blocked Yandex access and an SMTP sender that always rejects, independent of `send_enabled`. Active `sending` and recovered `unknown` both block new claims. Repeated `mail_request_send` returns current state without SMTP replay. Windows `scripts/check.py` passed: 107 tests, Ruff and strict MyPy. GitHub Actions [48653818231](https://github.com/nsnasyjrov/easy-mail/actions/runs/48653818231) passed all five jobs on commit `6542604754575d78aecc0e8ffa20efb0ba16796d` (Python 3.12/3.13, Windows and D1 on Ubuntu/Windows).

**Desktop spike:** a repo-local marketplace and stdio launcher are prepared under `.agents/plugins/easy-mail-local-spike`. On 2026-12-11, `codex plugin add easy-mail-local-spike@easy-mail-local-testing` installed the spike into the local Codex plugin cache. This is not Desktop UI evidence. No ChatGPT Desktop Work/Codex UI installation, actual host invocation, XLSX transfer, or host process lifecycle test has been performed; the user requested that the computer UI not be operated. Current account eligibility remains unverified. See [manual spike procedure](docs/specs/EM-002-desktop-spike.md).

**Safety:** no live SMTP AUTH, real message, corporate attachment, paid resource, Site edit, SMTP token transfer or Easy Finance change occurred. Read the [specification](docs/specs/EM-002-secure-outbound-mail.md), [ADR](docs/adr/0002-em-002-local-desktop-mcp.md), [state model](docs/specs/EM-002-state-model.md), [threat model](docs/security/EM-002-A-threat-model.md), [acceptance matrix](docs/specs/EM-002-acceptance.md) and [implementation plan](docs/superpowers/plans/2026-12-10-em-002-a-local-mcp.md). Live `verify-smtp` and real sending remain separate authorization gates.
