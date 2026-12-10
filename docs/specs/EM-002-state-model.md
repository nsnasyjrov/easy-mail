# EM-002-A Outbound State Model

This document defines local per-operation state. The operation journal is authoritative across processes and restarts; in-memory draft bytes are not a durable copy.

## States

| State | Meaning | Terminal |
|---|---|---:|
| `prepared` | A validated exact draft revision exists in bounded local memory; its Message-ID/digest/expiry are journaled. No approval is recorded. | No |
| `confirmed` | The trusted local CLI approved the exact operation, revision and digest before expiry. | No |
| `sending` | The process atomically claimed the confirmed operation and persisted Message-ID before SMTP DATA. Exactly one process owns this attempt. | No; recovery maps interrupted sends to `unknown` |
| `smtp_accepted` | SMTP returned its final positive response after DATA. Recipient delivery is not established. | Yes |
| `failed` | A known rejection occurred before an ambiguous acceptance outcome. No automatic retry is performed; a new operation is required. | Yes |
| `unknown` | The server may have accepted the DATA, but the client cannot prove the result. Message-ID is retained and automatic retry is forbidden. | Yes |
| `expired` | Draft/approval validity elapsed before send was claimed. | Yes |
| `cancelled` | User locally cancelled before send claim. | Yes |
| `superseded` | A material edit created a replacement operation. This operation can never be sent. | Yes |
| `payload_lost` | Process restarted and this prepared/confirmed operation's volatile body/attachment payload no longer exists. It can never be sent. | Yes |

## Allowed transitions

```text
prepared --CLI approval--> confirmed --atomic claim--> sending
   |                           |                          | \
   | edit                      | edit                     |  \ ambiguous result,
   v                           v                          |   \ crash or journal error
superseded                 superseded                     |    v
   |                           |                          |  unknown (terminal)
   +-- creates new operation  +-- creates new operation  |
       in same lineage            in same lineage         +-- known rejection --> failed
                                                               (terminal)
                                                          +-- positive reply --> smtp_accepted
                                                                                (terminal)

prepared --cancel---------------> cancelled (terminal)
prepared/confirmed --restart----> payload_lost (terminal)
prepared --expiry---------------> expired (terminal)
confirmed --expiry--------------> expired (terminal)
```

Each operation is immutable. A material edit, recipient change, subject/body/header change or attachment change atomically marks the old operation `superseded` and creates a new `operation_id` at the next revision in the same draft lineage, with a new Message-ID and digest. Any old approval remains bound to the old operation and is unusable. Updates must provide the expected current operation ID and revision; stale updates are rejected. A retry with the same idempotency key returns the already-created replacement and does not create another one. Reusing the key with a different canonical request is a conflict.

## Invariants

- The canonical digest includes sender, every recipient including Bcc, all user-visible headers/body, Message-ID, thread headers, attachment name/content type/SHA-256, operation ID and revision.
- The SQLite journal stores only state/digest/expiry/Message-ID/timestamps, lineage/revision, idempotency fingerprints and bounded audit metadata; bodies and file bytes stay in bounded memory.
- The local CLI is the only writer of `confirmed`; a tool call can query approval status but cannot create it.
- Send claim is transactional and single-use. A repeat call returns current state and never re-enters SMTP.
- Only a process that owns the outbox lock performs startup recovery. It converts stale `sending` to `unknown`, and all `prepared`/`confirmed` operations to `payload_lost`, never `failed` or sendable.
- Any unresolved `unknown` or `sending` operation blocks all subsequent send claims. This closes the in-process gap when SMTP accepted but SQLite could not record `smtp_accepted`; after process recovery, stale `sending` becomes `unknown`. A local CLI-only owner reconciliation records a Sent-folder check against the retained Message-ID. `unknown` remains terminal; reconciliation cannot retry it.
- SMTP is never called unless the complete volatile payload is available and its digest matches the durable journal.
- Cancellation is allowed only from `prepared` or `confirmed`; it is terminal. A send that has atomically claimed `sending` cannot be cancelled.
- Terminal states never regress. `superseded` is terminal; a content change after any terminal state creates a new operation, not a transition out of a terminal state.
- SMTP acceptance is represented as `smtp_accepted`, never `delivered`.

## Failure classification

| Failure point | Persisted result |
|---|---|
| Invalid draft, address, header or attachment before prepare/update | No operation; the prior operation remains unchanged |
| CLI approval digest/revision mismatch or expiry | No confirmation; state remains prepared or becomes expired |
| SMTP connect/TLS/AUTH/MAIL/RCPT known rejection before DATA | `failed` with safe category; never retry the same operation |
| SMTP DATA receives explicit negative final response | `failed` only when rejection is unambiguous |
| Disconnect/timeout after DATA may have started, no final response, process crash, or SQLite completion error after positive SMTP acceptance | `unknown`, Message-ID retained, no automatic retry |
| Final positive SMTP response and durable journal completion | `smtp_accepted` |

## Repeated send requests

`mail_request_send` is idempotent by operation identity. If the operation is already `sending` or terminal (`smtp_accepted`, `failed`, `unknown`, `expired`, `cancelled`, `superseded`, or `payload_lost`), the service returns the structured current status and does not invoke SMTP. If the operation is still `prepared`/`confirmed`, normal approval, enablement, revision, payload-integrity and unresolved-outcome checks apply. A status replay never clears an unknown barrier.
