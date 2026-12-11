# EM-002-A Acceptance Matrix

**Scope:** local ChatGPT Desktop → personal local plugin → Easy Mail MCP stdio → OutboxService → local SMTP. EM-002-B, Sites and Tunnel are not dependencies. All automated checks use synthetic data and SMTP doubles.

| # | Criterion | Evidence / result | Status |
|---:|---|---|---|
| 1 | Separate SMTP OAuth credential and lifecycle | Auth module uses a separate Credential Manager target; no live credential installed or inspected. Live `mail:smtp` permission is not verified. | **Synthetic only** |
| 2 | TLS/XOAUTH2 SMTP without real submission | Protocol tests cover AUTH success/failure, TLS failure, RCPT rejection, uncertain disconnect and MIME serialization. No live SMTP AUTH or message sent. | **Synthetic passed** |
| 3 | Local MCP stdio process and copied package | Windows integration test copies the plugin to a cache-like directory, launches its MCP stdio process from the configured repo root, discovers tools, checks synthetic diagnostics, and confirms temp DB cleanup on process exit. | **Passed on Windows; Desktop host unverified** |
| 4 | Local plugin install on current Plus account | Repo-local marketplace is registered. `codex plugin add easy-mail-local-spike@easy-mail-local-testing` installed the spike into the local Codex plugin cache. ChatGPT Desktop Work/Codex UI installation was not performed in this session. | **CLI install passed; Desktop install unverified** |
| 5 | Actual ChatGPT Desktop tool invocation | No host-level call evidence. SDK tests and Codex CLI installation are not treated as Desktop evidence. Desktop UI was left untouched at the owner's request. | **Open blocker; owner UI action required** |
| 6 | Synthetic XLSX transfer Desktop → stdio | Prior local SDK experiment transferred 7,246 bytes with SHA-256 `6b2fa8f5483aa1a60561a207644684c78bc2dfe5526703df1d8015b67244edbf`; outbox remained `prepared`, no SMTP. | **Local MCP contract passed; Desktop route open** |
| 7 | MCP tool contract | Prepare, read, update, add attachment, approval status, request send, send status, history and cancel are registered through the gateway and OutboxService. No MCP approval/reconciliation/send-enable operation exists. | **Synthetic MCP tests passed** |
| 7a | Synthetic Desktop isolation | Launcher forces `--synthetic-mode`; the gateway uses a fresh temporary SQLite and in-memory credential store, reports `synthetic_mode: true`, blocks Yandex mailbox access, and uses an SMTP sender that always rejects. A stored `send_enabled=true` cannot change those boundaries. | **Passed synthetically and through copied Windows launcher** |
| 8 | Sender and immutable revisions | From is local configuration. Material updates and attachments supersede the immutable operation and create a fresh operation ID/revision, Message-ID and digest. `expected_operation_id`, `expected_revision` and idempotency fingerprint checks are covered. | **Passed** |
| 9 | Idempotency and stale replay | Same key/payload replays original identity; changed payload conflicts. After restart/lost volatile payload, replay reports durable `payload_lost` and cannot manufacture a sendable replacement. | **Passed** |
| 10 | Exact local approval and attachment review | CLI displays sender, all recipients, subject, body, attachment metadata, revision, digest and expiry using safe rendering. It can export the exact attachment bytes to a temporary file for user inspection before approval. | **Passed synthetically** |
| 11 | Approval/update, send/update, send/cancel and concurrent send races | State compare-and-set, service lock, expected revision, terminal transitions and concurrent send tests exercise the race outcomes. | **Passed synthetically** |
| 12 | Volatile payload recovery | Restart maps `prepared`/`confirmed` to terminal `payload_lost`; interrupted `sending` becomes `unknown`. SMTP refuses incomplete or digest-mismatched payloads. | **Passed synthetically** |
| 13 | Unknown result and duplicate-send barrier | Unresolved `sending` blocks later claims immediately after a journal completion failure. Restart maps it to `unknown`; both states block new sends until local CLI owner reconciliation after Sent-folder review. The old operation remains terminal and is never retried. | **Passed synthetically** |
| 14 | Cancellation and terminal status | `prepared`/`confirmed` may be cancelled before claim. `sending` and terminal states cannot be cancelled or regressed. External positive outcome is `smtp_accepted`, never `delivered`. | **Passed synthetically** |
| 15 | Attachment limits and integrity | Base64 encoded size is bounded before decoding; local size/SHA-256 are calculated; invalid MIME/name and per-file/aggregate excess are rejected. | **Passed synthetically** |
| 16 | Durable send journal | Message-ID/state are persisted before SMTP DATA. Post-acceptance SQLite failure and ambiguous DATA outcomes become terminal `unknown`. History is bounded and metadata-only. | **Passed synthetically** |
| 17 | Windows regression and CI | `scripts/check.py` passed locally on Windows: 107 pytest tests, Ruff and strict MyPy. GitHub Actions [48653818231](https://github.com/nsnasyjrov/easy-mail/actions/runs/48653818231) passed all five jobs on `6542604754575d78aecc0e8ffa20efb0ba16796d`. | **Passed** |
| 18 | No production activity | No real messages, live SMTP AUTH, Site changes, Tunnel, corporate attachment, paid service or Easy Finance change. | **Confirmed for this iteration** |
| 19 | Repeated send status | Repeating `mail_request_send` for `sending` or any terminal state returns structured current status without invoking SMTP, including when local send is currently disabled. Terminal-state matrix is covered. | **Passed synthetically** |

## Release status

The local outbound implementation and synthetic regression suite are ready for independent review. **EM-002-A is not accepted end-to-end** until the user installs the local package in ChatGPT Desktop, invokes the prepared/list/attachment tools there with a synthetic XLSX, and verifies the local byte count and SHA-256. Plugin-package presence or an SDK call alone does not close that criterion.

Live `verify-smtp` requires separate authorization and a distinct local `mail:smtp` token. Real sending remains prohibited until a separate live-acceptance request names the exact test recipient and content. SMTP acceptance will not be reported as delivery.
