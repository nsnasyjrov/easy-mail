# EM-002 — Secure Outbound Mail

**Status: specification prepared; implementation and live SMTP acceptance have not started.** EM-000 already contains the local outbox and guarded SMTP implementation. This phase validates the provider integration and closes any acceptance gaps without replacing those controls or expanding the architecture.

## Goal

Allow a user to send a specifically prepared email through Yandex SMTP only after the user has reviewed and approved the exact message in the local CLI. Keep mailbox reading through the private Site MCP separate from SMTP credentials and authority.

## Scope

- Validate local SMTP OAuth configuration and SMTP AUTH against the user's personal test account using `easy-mail verify-smtp`; this check must not submit message data.
- Validate prepare → preview → local CLI approve → explicitly enabled send → status with synthetic tests and, only after separate user approval, one clearly identified live test message.
- Verify MIME, recipients, attachment boundaries, durable operation state, concurrency and handling of uncertain SMTP acceptance.
- Keep outbound tools unavailable on the hosted Site. Do not route SMTP secrets through ChatGPT or Yandex Mail MCP.

## Existing baseline to preserve

- SMTP uses TLS with certificate verification and XOAUTH2. SMTP and MCP credentials are separate entries in Windows Credential Manager; reconnect is manual and refresh-token exchange is not implemented.
- Sending is disabled by default and enabled/disabled only through local CLI. MCP cannot approve: `confirm_send` rejects. A separate local approval channel binds a one-time approval to operation ID, digest, sender, all recipients, content, threading headers, attachment hashes, Message-ID and expiry.
- A prepared message gets its Message-ID before approval; its identity is persisted in SQLite before SMTP DATA. SQLite does not hold message bodies, attachment bytes or secrets.
- Draft memory is bounded and expired drafts are cleared. A process lock serializes outbox ownership. An interrupted or uncertain submission becomes terminal `unknown`; it must never be automatically retried. SMTP acceptance is not proof of final delivery.
- MIME serialization uses SMTP CRLF policy and quoted-printable text. Per-file and aggregate attachment limits are enforced.

## Security invariants

1. The user must inspect the full sender, To/Cc/Bcc, subject, body, reply headers, attachment names and hashes, operation digest, and expiry locally before approval. Terminal rendering must neutralize control sequences and preserve visibility of all material fields.
2. No model, MCP client, email body, attachment or upstream response can create local approval or enable sending.
3. Approval is exact-message and operation-bound, single-use, expires durably, and cannot be replayed after a terminal state.
4. Address parsing must be standards-aware and reject ambiguous or malformed mailbox selection. Reply preparation must use validated provider fields and block when required sender/thread headers are missing.
5. Before SMTP DATA, known failures may become failed. After DATA begins, disconnect, timeout, or journal-write failure must be treated as potentially accepted and made non-retryable (`unknown`) with the original Message-ID retained for reconciliation.
6. Logs and errors must not contain OAuth values, message bodies, attachment bytes, or authorization headers. SMTP auth verification must never call `sendmail`, `data`, or otherwise submit a message.
7. The private Site deployment remains read-only. This phase does not add SMTP tools to it or expose a public listener.

## Operation flow and state

The flow is the existing local outbox lifecycle:

```text
prepare -> prepared -> (local CLI approval) confirmed -> sending -> sent
                                                          |          \
                                                          |           -> unknown (uncertain result; no retry)
                                                          -> failed (known rejection before uncertain acceptance)
prepared/confirmed -> expired
```

All transitions must be journaled and terminal states must not regress during restart recovery or concurrent process use. A second sender process must fail safely while the OS-level ownership lock is held.

## Acceptance matrix

| Area | Acceptance evidence |
|---|---|
| SMTP account setup | Token can be installed/replaced/deleted through the local secure store; token value never appears in output, exception or log. Expiry/revocation is recognized and the documented recovery is manual reconnect. |
| SMTP verify | On a personal test account, `verify-smtp` completes TLS and XOAUTH2 AUTH without issuing SMTP DATA or sending a message. Record only safe outcome/category and latency. |
| Approval boundary | Real MCP `confirm_send` remains rejected; wrong digest, changed sender/recipient/content/attachment, expired operation, replay, and MCP-originated attempts cannot approve. CLI approval shows a complete safe preview and exact operation/digest confirmation. |
| Message integrity | Message-ID is generated at prepare, included with sender and all content/attachment identity in the digest, and is durable before DATA. Approval expires and is single-use. |
| SMTP protocol | Synthetic protocol tests cover AUTH success/failure/challenge, RCPT refusal, server rejection, Cyrillic MIME serialization, disconnect after DATA, and SQLite failure after server acceptance. |
| Uncertain result | Any potentially accepted DATA outcome returns terminal `unknown`, retains Message-ID, and blocks retry after process restart. Reconciliation is a manual Sent-folder check. |
| Concurrency and recovery | Two local instances cannot claim/send the same operation. Restart recovery preserves terminal states and turns only in-flight `sending` into `unknown`. |
| Resource limits | Tests cover attachment per-file/aggregate caps, bounded pending draft count/bytes, expiry cleanup and release of memory after success and failure. |
| Live test send | Only after a distinct user approval: one synthetic message to a user-controlled test recipient, with no corporate account or unrelated recipient. Record operation state and Message-ID only where appropriate; verify arrival manually. Never retry an unknown result. |
| Deployment isolation | Site source and live deployment remain read-only; no SMTP credentials or outbound operation become available from ChatGPT. |

## Explicit non-goals

- No automatic SMTP send approval, unattended campaigns, bulk mail, scheduling or retry queue.
- No corporate mailbox or production recipient validation.
- No refresh-token implementation unless provider requirements prove it necessary; the current documented manual reconnect is the baseline.
- No changes to Easy Finance, public hosting, notification modules, Playwright, task tracking or report engine.

## Release gates

1. Review the current code against the invariants and close only demonstrated gaps.
2. Pass synthetic regression suite, Ruff and MyPy in CI on supported platforms.
3. Obtain user authorization before using a live account for SMTP AUTH. `verify-smtp` does not send.
4. Obtain a separate explicit authorization before any live message submission. Passing synthetic checks or SMTP AUTH is not that authorization.
5. Close the phase with evidence, residual limits and the resulting commit/CI status. Do not modify the working Site or merge by implication.
