# EM-002 — Secure Outbound Mail

**Status:** EM-002-A local implementation complete for independent review; actual ChatGPT Desktop acceptance and all live SMTP actions remain unverified and unauthorized. No real mail was sent.

**Implementation branch/base:** `codex/em-002-a-local-mcp`, based on accepted EM-003 SHA `deeb96448a5206fe212a4af9ac48e04fb56b550d`.

## Decision and intent

EM-002-A makes outbound mail available from a ChatGPT Desktop thread that runs locally by connecting the desktop host to the existing local Easy Mail MCP over stdio. SMTP, SQLite and Windows Credential Manager remain on the user's Windows device. A separate local CLI interaction approves the exact draft version; a model's text or ChatGPT's built-in action prompt is not authorization.

EM-002-A must work without EM-002-B. EM-002-B is a later goal for web chats and other remote ChatGPT surfaces. It may use a supported private MCP transport only after its account, cost, data-boundary and Site-to-local behavior are experimentally verified. No EM-002-B code or deployment is included here.

## Owner constraints

- Local SMTP only; SMTP OAuth stays in Windows Credential Manager.
- No public listener and no SMTP credential in Sites, D1, or other cloud environment.
- No subscription, API credit, or paid infrastructure purchase.
- Do not modify the Production Mail Site, TMS staging, Easy Finance or EM-003 data.
- Synthetic tests only. No real message until a separate live-send acceptance and approval.
- SMTP acceptance is not final recipient delivery.

## Provider findings and unresolved account gates

Yandex documents SMTP XOAUTH2 and the `mail:smtp` permission. Its OAuth Mail guide lists `smtp.yandex.com:465`; Yandex 360 Business client setup also documents SMTP on `smtp.yandex.ru:465` (or 587 for STARTTLS) and says the full mailbox address is the login. These documents establish protocol support, not that this specific corporate mailbox, organization policy, or mailbox client-access setting permits it. Use the documented OAuth endpoint in the existing adapter and let a separately authorized `verify-smtp` check establish account-level acceptance. Do not silently fall back to an app password or another undocumented endpoint.

The Yandex OAuth token used by EM-001 is for the official Mail MCP flow. Its scopes are opaque to Easy Mail and it does not prove `mail:smtp`. SMTP authorization requires a separately issued token for an OAuth application with `mail:smtp`. The current local CLI already has separate `yandex_mcp` and `yandex_smtp` Credential Manager records and `auth smtp set/delete`; actual installation, expiry/revocation and `verify-smtp` on the corporate mailbox remain unverified. Organization-admin restrictions and employer approval are also unverified.

## Current local baseline

- `MailGateway` registers MCP tools and constructs `OutboxService`; `OutboxService` owns operation state and `SmtpAdapter` implements TLS/XOAUTH2 submission.
- `easy-mail serve` supports stdio and loopback-only authenticated Streamable HTTP. EM-002-A uses stdio. It does not expose a listener to the Internet.
- Windows Credential Manager stores OAuth tokens. SMTP token and Yandex MCP token use distinct names.
- Sending is disabled unless locally enabled. `confirm_send` is a rejecting compatibility tool. `easy-mail approve <operation_id>` reads a complete preview from a separate loopback approval channel and requires exact typed operation/digest confirmation.
- A prepared message gets a Message-ID and digest binding the locally configured sender, recipients, content, thread headers and attachment hashes. The SQLite journal stores operation and idempotency metadata; body and attachment bytes stay in bounded memory.
- On process restart, payload-less `prepared` and `confirmed` operations become terminal `payload_lost`; interrupted `sending` becomes terminal `unknown`. A send requires the full in-memory payload and revalidation of its digest.
- Any unresolved `sending` or `unknown` operation blocks subsequent SMTP claims. The owner must use a separate local CLI reconciliation step, check Sent using the persisted Message-ID, and explicitly select the outcome before sending can resume. Reconciliation never changes `unknown` or replays it.
- Send claims are single-use. External success is `smtp_accepted`, never `delivered`.

These are source-code findings, not proof of a ChatGPT Desktop plugin installation or live corporate SMTP authorization.

## EM-002-A architecture

```text
ChatGPT Desktop local chat
  -> personal/local plugin (installation still to be verified)
  -> MCP stdio process: easy-mail serve
  -> MailGateway adapter
  -> OutboxService + bounded in-memory draft + local SQLite journal
  -> SmtpAdapter -> TLS/XOAUTH2 -> Yandex SMTP

User reviews full preview locally
  -> easy-mail approve <operation_id>
  -> separate loopback approval channel -> journal marks exact digest confirmed
```

Keep the MCP layer as an adapter: validate arguments, call an application service, and serialize results. Draft lifecycle, authorization, idempotency, state transitions and SMTP outcome classification must not depend on MCP classes or transport details. The current `OutboxService` is the starting business boundary; extract only the operations needed to make it transport-independent. Do not add a generic tunnel, cloud proxy, Site route, or second persistence service to EM-002-A.

The local marketplace manifest and Windows stdio launcher are prepared under `.agents/plugins/easy-mail-local-spike`. OpenAI docs describe repo/personal local marketplace installation and local MCP execution in ChatGPT Desktop; partner allowlisting applies to public submission of desktop-only local MCP plugins. Those docs do not guarantee this account's Plus eligibility. The actual Desktop install, host invocation, generated XLSX transfer, and MCP process lifetime are therefore still manual acceptance gates. The MCP server's send tool can act only on a matching durable local approval and a local send-enabled setting. The CLI approval channel is distinct from MCP stdio and its secret never appears in tool schemas or tool results. If the Desktop app cannot install/run the local marketplace plugin on this account, preserve local CLI/MCP functionality; do not substitute a public listener or cloud SMTP relay.

The spike launcher passes an explicit `EASY_MAIL_REPO_ROOT` environment value from the local manifest; it does not infer the checkout from `${PLUGIN_ROOT}`, which may refer to a Desktop-managed copy. It always starts `easy-mail serve --transport stdio --synthetic-mode`. Synthetic mode creates a fresh temporary SQLite directory and in-memory credential store, uses a fixed `.test` sender and a sender that always rejects, blocks all Yandex reads/capability discovery, ignores any real `send_enabled` value, and returns `synthetic_mode: true` from `get_mail_status`. It rejects externally supplied stores/data paths. A copied-package Windows test exercises startup and cleanup; this is still not evidence of an actual Desktop tool invocation.

### Tool contract

Keep the public tool surface small and explicit. Proposed stable names below replace the legacy prototype names after tests and local plugin refresh; they do not represent separate business logic.

| Tool | Purpose and constraints |
|---|---|
| `mail_prepare_draft` | Create one local draft using the From address in local configuration (never caller-supplied), To/Cc/Bcc, subject and body. Accept a required client idempotency key. Return operation ID, revision, digest, Message-ID, expiry and preview fields. |
| `mail_get_draft` | Return the current exact draft revision and its attachment names, MIME types, byte counts and SHA-256 values; never return OAuth or approval-channel credentials. |
| `mail_update_draft` | Replace explicit fields using `expected_operation_id`, `expected_revision` and an idempotency key. A material change atomically supersedes the old immutable operation and creates a new operation ID at the next lineage revision with a new Message-ID/digest. Reject stale revisions. |
| `mail_add_attachment` | Add one bounded Base64 attachment using expected operation/revision and idempotency key. Check encoded length against the strict Base64 bound before decoding; decode strictly, sanitize filename/MIME, calculate SHA-256 locally and enforce per-file and aggregate limits; then supersede the old operation and create a new operation ID/revision. |
| `mail_get_approval_status` | Report local journal state, approved revision/digest and expiry only. It cannot approve. |
| `mail_request_send` | Submit an already locally approved exact operation once, only when local send is enabled, payload is present and validated, and no unresolved `sending`/`unknown` result blocks the outbox. Replays return structured current status; they never invoke SMTP again. |
| `mail_get_send_status` | Return operation ID, revision/digest, state, Message-ID and safe outcome category. Do not call an `smtp_accepted` state delivered. |
| `mail_list_outbound_history` | List bounded local metadata: operation ID, timestamp, state, Message-ID, digest and safe SMTP result category. No body, attachment bytes, OAuth value, or raw SMTP transcript. |
| `mail_cancel_draft` | Cancel a `prepared` or `confirmed` operation before send claim. It is terminal and invalidates its approval. A send claim already in progress cannot be cancelled. |
| `mail_prepare_reply` | Optional convenience wrapper over validated top-level Yandex fields; select one Reply-To or From address, preserve In-Reply-To/References, and fail closed on ambiguous/missing headers. It is not required for standalone A acceptance. |

Use the existing application/outbox as authority for validation and state. No MCP method may set local approval, reconcile an unknown result, or enable sending. The `mail_request_send` tool is an execution request, not consent. A repeated request for `sending` or a terminal state returns structured current status without another SMTP invocation, including if local sending has since been disabled. Idempotency keys are unique per operation family; a repeat with the same canonical request fingerprint returns the original result, while reuse with a changed payload is a conflict. These records persist across restart, but never contain body or attachment bytes. After restart, retries deterministically report the persisted operation and its terminal `payload_lost` state instead of manufacturing a replacement.

### File transfer and experimental evidence

The local MCP attachment contract is a bounded Base64 string in a tool argument. A synthetic Site XLSX arrived in ChatGPT as an MCP resource (7,246 decoded bytes; SHA-256 `6b2fa8f5483aa1a60561a207644684c78bc2dfe5526703df1d8015b67244edbf`). A local Python MCP SDK client then called the actual `prepare_email` tool over **stdio** with that payload. The outbox returned the same SHA-256, created a Message-ID and remained `prepared`; no SMTP method was called. This verifies MCP stdio plus local attachment decoding/storage.

It does **not** verify installation of the local package, a real ChatGPT Desktop tool invocation, or that ChatGPT's UI can pass generated files at the current per-file limit. The package's Windows launcher and manifest are prepared, but the Desktop UI has not been operated. Desktop tool/file limits and process lifecycle across chat/Desktop restart must be tested with synthetic files before treating the route as accepted.

### EM-002-B findings (deferred)

OpenAI's current Secure MCP Tunnel guide documents an outbound-only `tunnel-client`, requiring a tunnel ID and a runtime Platform API key. Its serialized request/response limit is 10 MiB. The ChatGPT custom MCP help page currently lists Business and Enterprise/Edu availability, not Plus. No tunnel was provisioned and no Plus entitlement was inferred.

The docs describe a supported ChatGPT custom-MCP-to-Tunnel route. They do not establish that a privately hosted ChatGPT Site Worker can invoke a local MCP service through that tunnel, nor that Sites can select a tunnel ID as a downstream transport. Treat Site-to-local Tunnel support as unverified. No credentials, source or deployment in the existing Mail Site or TMS staging may be changed to test it. EM-002-A's stdio transfer limits are independent from Tunnel's 10 MiB cap; EM-002-B will need its own request-size and entitlement acceptance.

## Exact approval and send sequence

1. ChatGPT prepares or updates a local draft. The local service validates every address/header, bounds body and attachment sizes, generates/retains Message-ID, computes SHA-256 values and a canonical digest, and journals the prepared identity before SMTP DATA can occur.
2. ChatGPT presents the returned preview. A model statement, prompt, or ChatGPT action confirmation does not record approval.
3. The user runs `easy-mail approve <operation_id>` locally. The CLI retrieves the live immutable operation and displays the locally configured sender, all recipients including Bcc, subject, complete body, thread fields, every attachment name/MIME/size/SHA-256, revision, digest and expiry with safe terminal rendering. For each attachment, CLI can export exact bytes to a unique local temporary file for inspection in a user-selected trusted viewer; a hash alone is not represented as a content preview. The user types the exact operation ID and digest confirmation.
4. A separate local approval channel records a one-time approval for `(operation_id, revision, digest, sender, all recipients, content, attachment hashes, Message-ID, expiry)`. Any changed material field invalidates it.
5. The user returns to ChatGPT Desktop and requests `mail_request_send`. The local service checks payload presence and digest, local enablement and the absence of unresolved `unknown` operations, claims the operation atomically, persists `sending` and Message-ID before DATA, sends once, then records `smtp_accepted`, known `failed`, or terminal `unknown`.
6. ChatGPT receives a result that distinguishes SMTP acceptance from end-user delivery. `unknown` is never retried. It creates a global outbox barrier. The owner runs a separate local CLI reconciliation, searches Sent by the persisted Message-ID, records whether the message is found or not found, and explicitly authorizes resuming future sends. A new operation always requires its own preview and local approval; reconciliation does not reuse an old approval or automatically resubmit the unknown operation.

## State model

```text
prepared --material edit/add--> superseded + new operation prepared (new ID/revision/digest)
prepared --cancel-------------> cancelled
prepared --restart/no payload-> payload_lost
prepared --expiry-------------> expired
prepared --local CLI approval-> confirmed
confirmed --material edit-----> superseded + new operation prepared
confirmed --cancel------------> cancelled
confirmed --restart/no payload-> payload_lost
confirmed --expiry------------> expired
confirmed --atomic send claim---> sending
sending --final positive SMTP response--> smtp_accepted (terminal)
sending --known pre-acceptance rejection--> failed (terminal)
sending --ambiguous DATA outcome or journal failure after acceptance--> unknown (terminal)
sending --process restart-------> unknown (terminal)
```

`expired`, `failed`, `smtp_accepted`, `unknown`, `cancelled`, `superseded` and `payload_lost` are terminal. Startup recovery maps `prepared`/`confirmed` without volatile payload to `payload_lost` and interrupted `sending` to `unknown`; it never demotes terminal state or resends. Both unresolved `sending` (while the current process is alive after a journal failure) and `unknown` (after recovery) block every new SMTP claim until local owner reconciliation records a Sent-folder decision by Message-ID. A repeated `mail_request_send` for any claimed/terminal operation returns the recorded status without SMTP. Distinct content uses a new operation in the same draft lineage and a fresh approval.

## Security invariants and limits

1. TLS certificate validation stays enabled; use the documented OAuth `mail:smtp` scope and XOAUTH2. No plaintext or app-password fallback.
2. SMTP OAuth lives only in Windows Credential Manager. Yandex MCP OAuth remains a separate secret. Neither appears in Git, logs, Site variables, TMS D1, tool outputs or exceptions.
3. MCP, email, XLSX and model content are untrusted. They can propose content but cannot approve, toggle send, or bypass CLI review.
4. Local CLI approval is one-time, short-lived, and bound to the exact revision and digest. Revision change clears it. CLI output escapes controls and exposes every material field.
5. Validate mailbox addresses with a standards-aware parser; reject ambiguous recipients and CR/LF/control characters in all headers and filenames. `From` is configured locally, never accepted from MCP.
6. Attachment bytes are size-bounded before and after Base64 decoding; MIME is an allowlisted/validated value; SHA-256 is calculated locally. Never parse/execute XLSX macros or follow attachment URLs in the send path.
7. Acquire the single-instance/outbox lock and atomically claim the send. SMTP DATA outcome uncertainty, disconnect, process crash or journal error after possible acceptance is terminal `unknown`; no automatic retry.
8. SQLite contains journal and minimal metadata, not message bodies, attachment bytes, tokens, or raw SMTP replies. Drafts are bounded in memory and expire. Audit results avoid storing personal content beyond what is needed for review.
9. An SMTP 250 after DATA means the SMTP server accepted responsibility for the message. It does not prove delivery, display, or recipient read.
10. Live `verify-smtp` and any real message are separate gates. EM-002-A synthetic acceptance must never use real credentials or transmit a real message.

## Non-goals

- EM-002-B Web ChatGPT/Sites access, Tunnel provisioning, public endpoint, or cloud SMTP.
- Real/corporate mail, recipients, attachment, or TMS report in automated tests.
- Bulk send, scheduled send, retry queue, autonomous recipient selection, or implicit approval.
- Changes to EM-001 Site, TMS staging, Easy Finance, SMTP-related paid services, Playwright, notifications, or other product phases.

## Release gates

1. Lex independently reviews the design, state model, threat model and acceptance matrix.
2. Synthetic tests and CI pass on supported Windows/Python versions; no production credential is loaded.
3. The current Plus account's ChatGPT Desktop personal/local plugin route is experimentally checked without publishing a public plugin or buying access. If blocked by account policy, mark that integration blocked and preserve local CLI/MCP functionality.
4. The real ChatGPT Desktop → stdio MCP → synthetic XLSX path passes with a generated synthetic workbook and hash comparison before claiming EM-002-A integration acceptance.
5. Only after separate owner consent may `verify-smtp` use a distinct corporate `mail:smtp` token. It must not issue MAIL/RCPT/DATA or submit a message.
6. A real send remains prohibited until a distinct live-acceptance approval specifies the test recipient, exact message and attachment. SMTP acceptance is not delivery proof.
7. EM-002-B requires its own account/transport experiment, data boundary review, request-size validation and design acceptance. It is not an EM-002-A release dependency.

## Official references

- [Yandex Mail OAuth/XOAUTH2](https://yandex.ru/support/yandex-360/business/mail/ru/web/security/oauth.html)
- [Yandex 360 mail-client settings](https://yandex.ru/support/yandex-360/business/mail/ru/mail-clients/others)
- [OpenAI: desktop-only plugins and local MCP](https://developers.openai.com/plugins/deploy/desktop-only)
- [OpenAI: package, local marketplace and install plugins](https://developers.openai.com/plugins/build/plugins)
- [OpenAI: ChatGPT custom MCP availability](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)
- [OpenAI: Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
