# Easy Mail — Handoff

## EM-002-C outbound automation

- The local owner policy permits bounded sends without per-message CLI approval. It is inactive until the owner reviews and activates it locally. All SMTP routes use the same policy and durable claim.
- The Windows shortcut launches the existing tunnel profile through the checkout's virtual environment. Local MCP and synthetic tunnel routing were checked. Hosted availability remains unverified because the runtime tunnel key is missing on this machine.
- The full synthetic Python checks, read-only Worker tests and EM-003 tests passed locally. No real mail was sent, OAuth scopes changed, or Site deployed.
- See [setup and limits](docs/specs/EM-002C-outbound-automation.md). Independent review and separate authorization of a specific live test message remain pending.

## EM-003 closure preparation

- **Acceptance:** Lex independently accepted the private staging implementation for synthetic data. Eleven MCP tools were confirmed. Cross-chat capture/readback, resolver use, a separate 3-hour draft and idempotent retry succeeded.
- **Live summary:** 2026-12-10, timesheet version 5, 3 entries, 5.00 h total, 1.25 h confirmed and 3.75 h in drafts. All observed records and codes were synthetic.
- **XLSX:** Lex received the actual MCP binary resource, independently validated it with `openpyxl`, confirmed TMS structure and draft exclusion, and reported a SHA-256 match with the source export.
- **Site:** [Private Easy Mail TMS Staging](https://easy-mail-tms-staging.adored-yak-7208.chatgpt.site), deployment `015b9952676809274a776f8f6b433d096f8cc742`. D1 binding `DB`; migrations 0001–0007 applied. No redeployment was made in this task.
- **Repository:** branch `codex/em-003-tms-intelligence`, synchronized commit `39cd222f1ff35c91893e4ec8bffeefe618bed29f`. GitHub Actions [48630596915](https://github.com/nsnasyjrov/easy-mail/actions/runs/48630596915) passed all five jobs, including Windows and both EM-003 D1 runners. The working tree was clean after push.
- **Boundaries:** no corporate records imported; no Production Mail Site, SMTP, EM-002, Easy Finance, or other project changed. No merge performed.

## Remaining gates

1. Corporate data must remain out of staging until the user separately authorizes its processing and specifies an approved/sanitized source.
2. The independent acceptance establishes the synthetic workflow, not authorization for real business records or employer approval.
3. Merge is not part of this handoff.

## EM-002-A implementation handoff

- **Branch/base:** `codex/em-002-a-local-mcp`, based on accepted EM-003 SHA `deeb96448a5206fe212a4af9ac48e04fb56b550d`; no merge performed.
- **Implementation:** outbound MCP tools route through OutboxService. From is local configuration. Draft updates and attachment additions create immutable revisions with fresh Message-ID/digest, expected revision checks and durable idempotency. SMTP sends require exact local CLI approval and local enablement.
- **Synthetic Desktop isolation:** the plugin forces `--synthetic-mode`, uses a fresh temporary SQLite and in-memory credential store, blocks Yandex reads, and uses an SMTP sender that always rejects even if `send_enabled` is set elsewhere. `get_mail_status` reports `synthetic_mode: true`. A Windows test copies the plugin to a cache-like directory and verifies launch and cleanup; actual ChatGPT Desktop remains untested.
- **Recovery and duplicates:** volatile payload is not persisted. Restart makes prepared/confirmed operations terminal `payload_lost`; interrupted send is terminal `unknown`. Both an unresolved `sending` operation after failed journal completion and recovered `unknown` block new claims. Local owner reconciliation by Message-ID releases the barrier; the old operation is never retried. Repeated `mail_request_send` returns the current structured state without SMTP. Cancellation is available before send claim only.
- **Approval review:** CLI shows all material fields and can export the exact attachment bytes for inspection. History is bounded and metadata-only; SMTP positive outcome is named `smtp_accepted`.
- **Verification:** Windows `scripts/check.py` passed: 107 pytest tests, Ruff and strict MyPy. GitHub Actions [48653818231](https://github.com/nsnasyjrov/easy-mail/actions/runs/48653818231) passed all five jobs on `6542604754575d78aecc0e8ffa20efb0ba16796d` (Python 3.12/3.13, Windows, D1 Ubuntu/Windows). No live SMTP AUTH or SMTP submission occurred.
- **Desktop package:** `.agents/plugins/easy-mail-local-spike` contains a local marketplace manifest and Windows stdio launcher. Follow [EM-002 Desktop spike instructions](docs/specs/EM-002-desktop-spike.md): in a new local chat, verify `synthetic_mode: true`, prepare a synthetic draft with a generated XLSX attachment, compare size/SHA-256, and confirm state is `prepared`. Do not approve or call send tools.
- **Desktop status (2026-12-11):** the registered repo marketplace's synthetic Spike was installed into the local Codex plugin cache using `codex plugin add easy-mail-local-spike@easy-mail-local-testing`. This is not evidence of ChatGPT Desktop UI installation or invocation. Work/Codex Desktop UI, XLSX transfer, and process lifecycle across chat/Desktop restart remain **unverified**; the user requested no computer UI takeover, so the owner must run the manual host acceptance. Python SDK/launcher tests do not count as Desktop evidence.
- **Remaining live gates:** distinct `mail:smtp` authorization and `verify-smtp` require separate owner approval; real mail requires separate live acceptance. EM-002-B Tunnel/Site routing is deferred and unverified.
- **Safety boundary:** no real mail, live SMTP AUTH, corporate attachment, paid resource, Site edit, SMTP token transfer or Easy Finance change. No merge.

## Next step

EM-003 is ready to close for synthetic staging. Keep the corporate-data gate explicitly open; no merge or real-data import is authorized by this acceptance.
