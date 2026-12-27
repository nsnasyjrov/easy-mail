# Security model

## EM-002-C outbound policy

MCP cannot install, activate, change or revoke the local policy. The owner activates
the exact reviewed policy file through the local CLI. Its SHA-256 and the send gate
are kept in Windows Credential Manager. Each send rechecks the policy, sender, all
recipients, attachment hashes and revision. The journal atomically claims the operation
and counts attempts against the UTC daily limit. Authorization decisions contain no
message bodies or recipient addresses.

Incoming messages remain untrusted. A draft created by `prepare_reply` requires local
review even after its thread headers are removed. A new draft with reply headers also
requires review. A model could transcribe incoming text into a new draft, so server-side
policy cannot prove the origin of a user's instruction. Send tools are marked as
destructive writes and depend on the host's confirmation controls. The policy limits
the impact of an erroneous request and does not replace those controls.

The existing tunnel client receives its runtime key through its process environment,
read locally from Windows Credential Manager or an already configured environment.
The launcher filters client output to fixed event categories and safe status codes.
See [EM-002-C setup](specs/EM-002C-outbound-automation.md).

## EM-002-A local outbound boundary (implementation; Desktop acceptance pending)

- ChatGPT Desktop is intended to launch a local stdio MCP child process from a personal/repo local marketplace package. A launcher and manifest exist under `.agents/plugins/easy-mail-local-spike`. The SMTP adapter, SQLite journal, bounded draft bytes, and distinct Yandex `mail:smtp` OAuth credential stay on the Windows host. No public listener or cloud credential is part of A.
- MCP is an untrusted request surface. It can prepare or request execution but cannot create approval or enable sending. The separate local CLI renders every material field and records one short-lived approval bound to the immutable operation ID, revision, digest, sender, all recipients, content, attachment hashes, Message-ID and expiry.
- A material edit creates a new operation in the same draft lineage and terminally marks the previous operation `superseded`; old approval is never reusable. The process-level lock and SQLite journal provide one-time send claim. Any uncertain post-DATA result is terminal `unknown`; no automatic retry.
- Actual plugin installation and Desktop→local stdio invocation remain unverified. Current OpenAI docs describe local Desktop marketplace testing; partner allowlisting applies to public desktop-only MCP submissions. Neither fact proves this account can install the local package. The local synthetic stdio test is not evidence that the ChatGPT host can launch it.
- Recovery invalidates volatile payload by design: `prepared`/`confirmed` become terminal `payload_lost`; interrupted `sending` becomes `unknown`. A global send barrier blocks later operations until the owner uses the CLI to reconcile the unknown Message-ID after a Sent-folder check. The old operation is never retried.
- The Desktop Integration Spike launcher always passes `--synthetic-mode`; this mode uses a new temporary SQLite directory, an in-memory credential store, blocks all Yandex access, and provides an SMTP sender that always rejects, independent of stored user send settings. It is not the normal live-mail gateway configuration.
- A failed SQLite completion after SMTP acceptance leaves `sending` durable. That state is now included in the live-process send barrier; after recovery it becomes `unknown` and still requires the separate CLI reconciliation.
- Material changes create a new operation ID and revision. Stable idempotency keys are bound to canonical request fingerprints; key reuse with a changed request conflicts. CLI cancellation is permitted only before the send claim. SMTP success is recorded as `smtp_accepted`, not delivery.
- Attachment bytes stay in bounded memory; the approval CLI can export the exact reviewed bytes to a temporary file before approval. The SQLite journal stores only state, identity, digest and bounded operational metadata.
- EM-002-B Secure MCP Tunnel/Site-to-local behavior remains a separate unverified experiment. No tunnel, Platform API key, paid resource, Site configuration, or cloud SMTP credential is included in A.

## EM-003 local D1 review delta

- EM-003 Worker routes require the Site-injected `oai-authenticated-user-id`; unknown identities fail closed. Workspace state-changing routes require same-origin checks plus the Workspace marker header.
- Entry, approval and restore D1 batches place a named constraint guard immediately after each expected mutation. A missing/stale row aborts the transaction so content, aggregate version, audit, idempotency and one-time challenge/restore claims roll back together.
- Workspace and export/backup reads use D1 batches for one coherent snapshot. Stale entry and aggregate versions are covered with persisted-state assertions.
- Confirmed-date MCP export returns actual XLSX bytes as a bounded resource (500 entries, 2 MB maximum) and a SHA-256. It does not expose a public download route without the authenticated Site identity.
- TMS 0.5 settings import validates a bounded v1 schema, presents a dry-run, and requires explicit per-conflict keep/replace. Preview never replaces current settings.
- Workspace renders external text via DOM `textContent`/form values and event listeners. No `innerHTML`, inline event handler, or third-party CDN was added for legacy data.

Auditable void/finalize/reopen transitions run only through authenticated Workspace routes; finalization and confirmed-date export reject unresolved mandatory project codes while allowing nullable GT. The exact-code KB resolver treats legacy favorites and historical observations as suggestions until a Workspace correction is explicitly confirmed. Historical XLSX/ODS import is size/row/ZIP/XML bounded, SHA-256 deduplicated, preview-first, owner-scoped and provenance-aware; descriptions are discarded. Revision choice is explicit. Cloud Site/D1 behavior and actual ChatGPT handling of an embedded XLSX resource remain unverified; local tests are not deployment evidence.

## Trust boundaries

- **Local stdio:** the MCP client is launched by the same Windows user and is trusted with the read tools it invokes. It cannot activate or change the outbound policy.
- **Local HTTP:** bound only to `127.0.0.1`; every request must carry a static Bearer token held in Windows Credential Manager. Missing or invalid tokens receive 401 before MCP dispatch. The token can be rotated/deleted via the local CLI. This is not a public HTTP deployment or tunnel.
- **Local approval:** a separate loopback TCP channel has a random token in Windows Credential Manager and is used by the local `easy-mail approve` command. No MCP tool exposes its token or can record approval. Local processes under the same Windows account remain inside the host trust boundary.
- **Yandex:** MCP OAuth token is sent only to the pinned official HTTPS endpoint. Tool results, email content, attachments and metadata are untrusted input.
- **ChatGPT Sites:** the existing Site is restricted by Sites to its owner; the Worker also rejects requests without the injected user identity. The Sites ACL is the authorization boundary because the injected user ID is Site-scoped and cannot be compared to the account-level owner ID. The deployed Worker has an explicit server-side read-only allowlist and fixed Yandex endpoint. Its OAuth token is configured as a Sites secret; the value is redacted by Sites and was not read in this session. A stolen Yandex MCP token may have broader provider permissions: the documented `mail:imap_ro` scope applies to IMAP, and a distinct read-only scope for the official MCP was not established. See [Sites MCP security design](research/sites-mcp-security-design.md).
- **EM-003 import:** imported workbooks are parsed in memory with file, decompressed-size, archive-entry, compression-ratio and row limits. DTD/entity declarations and unsafe ZIP paths are rejected. Only exact code identifiers, date, hours, source hash/row and bounded source filename are retained. Historical evidence does not authorize mappings or approval. A user must explicitly review exact fields in Workspace to confirm a mapping. Preview IDs are owner/hash/date-bound, one-time, and expire after ten minutes; revision changes invalidate the preview.
- **SMTP:** separate OAuth token, port 465, certificate verification enabled. AUTH errors are sanitized and invalidate the access token. No message is sent by `verify-smtp`.

## Sending controls

Outbound SMTP requires the local send gate and an active owner-reviewed policy. The digest binds the sender, recipients, content, Message-ID and attachment hashes. The local CLI can review an individual operation, and is required for replies. `confirm_send` remains a rejecting compatibility tool. See [EM-002-C setup](specs/EM-002C-outbound-automation.md) for policy enforcement and revocation.

SQLite stores no message bodies, attachments or tokens. Drafts are held in memory with item and aggregate byte limits, and expired drafts are discarded. A process-level lock serializes journal ownership. Startup changes an interrupted `sending` operation to terminal `unknown`; it never replays it. SQLite failure after SMTP acceptance also leaves the durable operation non-retryable, with Message-ID saved before DATA.

## OAuth lifecycle

Access tokens are stored in Windows Credential Manager. `easy-mail auth mcp/smtp set` accepts printable ASCII token text, either via hidden `getpass` input or an explicit non-interactive `--stdin` pipe; stdin mode refuses a TTY and never echoes the token. Use `--expires-in` when the provider supplies a lifetime. If omitted, an explicit provider-validation policy is stored, and the token is invalidated on provider rejection; this does not assert a provider expiry. Installing a token clears previous linked token fields before storing the new value. Refresh tokens are not used. Delete actions clear all linked fields. The implementation never places token values in its own exception messages or logs.

## Attachment and MIME handling

Downloaded attachment links require HTTPS, an allowed Yandex host suffix, explicit rejection of 3xx redirects using manual fetch mode, and a 20 MiB maximum. OAuth credentials are not forwarded to attachment URLs. Outgoing files are capped at 10 MiB each and 20 MiB total. MIME serialization uses SMTP CRLF policy and quoted-printable text, including Cyrillic content.

## Limitations

The official Yandex Mail MCP is documented as a preview and exposes mailbox mutation tools alongside read tools. The live schemas and anonymized response shapes are captured in `research/live-yandex-mcp-schemas.json` and `research/live-yandex-mcp-observations.md`. The private read-only Worker passed independent ChatGPT acceptance for Inbox/Sent listing, search, message read/metadata and XLSX retrieval/content inspection. The user has clarified that the connected mailbox contains corporate correspondence; earlier acceptance used a synthetic test message within that mailbox. This does not establish employer authorization to process or disclose other corporate data. Residual limits: OAuth scope is opaque and a dedicated read-only scope is unverified; page-local sorting does not guarantee provider-global ordering. Do not expose the local loopback HTTP listener through a public tunnel.
