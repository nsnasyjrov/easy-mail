# EM-002-A Threat Model

**State:** design for independent review. This model covers the local ChatGPT Desktop → MCP stdio → Easy Mail → Yandex SMTP path only. EM-002-B Tunnel/Site risks are deferred and must be reviewed separately.

## Assets

- Yandex SMTP OAuth access token and mailbox identity.
- Exact draft contents, To/Cc/Bcc, subject, Message-ID, attachments and their hashes.
- Local one-time approval, send-enable setting and SQLite send journal.
- Integrity of the outbound operation and truthful SMTP result.
- Corporate confidentiality and audit records.

## Components and trust boundaries

| Component/boundary | Trust treatment |
|---|---|
| ChatGPT model and prompt context | Can propose arbitrary recipients/content and repeat tools. Never trusted to approve, enable sending, or distinguish prompt instructions in mail/XLSX from user intent. It will see content submitted through MCP; local storage does not prevent this data disclosure. |
| Desktop plugin and MCP client | Local executable is within the user's OS account, but tool requests are untrusted and may be replayed. Keep tools narrow and schemas strict. Plugin installation/account eligibility remains unverified. |
| MCP stdio process | Local process receives requests and owns bounded draft memory. No public socket. It holds no approval authority beyond querying the journal. |
| Desktop spike synthetic mode | Launcher forces `--synthetic-mode`; the gateway allocates a fresh temporary SQLite, an in-memory credential store, a fixed `.test` sender and a sender that always rejects. It refuses injected data directories/stores, blocks all Yandex access and reports `synthetic_mode: true`. User `send_enabled` in Windows Credential Manager is not read. |
| Local CLI and approval channel | Trusted user interaction under the same Windows account. The separate random-token loopback channel is not exposed as MCP. OS compromise or same-user malware is out of scope for this boundary. |
| Windows Credential Manager | Local secret store for separate `yandex_smtp` and `yandex_mcp` tokens. Credential values must not enter logs, tool output, environment variables, or repository files. |
| SQLite and memory | SQLite is local but not assumed encrypted by Easy Mail. Store only minimal journal metadata. Message bodies and attachments remain bounded, expiring process memory. |
| Yandex SMTP | External provider reached over validated TLS. Its positive DATA response means server acceptance only, not final delivery. |
| OpenAI/chat service | The MCP tool content itself may be processed by ChatGPT and subject to account policies. Do not promise that SMTP data remains solely on the PC. Employer permission is a separate gate. |

## Threats and controls

| Threat | Impact | Required controls / residual |
|---|---|---|
| Prompt injection in email, report, attachment, or tool response requests sending or changes recipients | Wrong or unsafe message sent | Treat all content as data. The local CLI independently renders and confirms the full exact message. Model text or tool annotations never count as approval. |
| Model selects an incorrect recipient based on history or misreads an XLSX | Confidentiality breach | Recipient selection is a proposal. Preview To/Cc/Bcc locally, reject ambiguity, require explicit local confirmation. No autonomous recipient inference is an authorization. |
| Agent calls `mail_request_send` without user intent | Unauthorized send | The server requires a durable, unexpired local CLI approval bound to the exact operation/revision/digest and local send-enable flag. MCP cannot approve or enable. |
| Agent repeats a prepare, attachment or send call after timeout | Duplicate draft/file/send | Idempotency keys for prepare/add-attachment; operation ID and atomic send claim; repeated send returns the existing status. `unknown` is never retried. |
| Draft changes after approval or stale concurrent request wins | Approved content differs from sent content | Expected revision checks; any material mutation changes operation/revision and digest and invalidates prior approval; transactional claim checks current approved digest immediately before sending. |
| Process restarts and volatile message payload disappears while SQLite still has a prepared/confirmed row | A stale approval appears sendable without the approved content | Startup converts `prepared`/`confirmed` to terminal `payload_lost`; the service rejects sends unless the complete payload is present and digest-verified. Approval cannot transfer to a replacement operation. |
| SMTP disconnect after DATA or SQLite failure after acceptance | Duplicate if resent, or false success | Persist `sending` and Message-ID before DATA. Ambiguous outcome and post-acceptance journal failure become terminal `unknown`; retain Message-ID; no automatic retry. |
| Caller creates a new operation ID after `unknown` to bypass no-retry | Duplicate external email | Any unresolved `unknown` creates an outbox-wide send barrier. A separate local CLI reconciliation requires the owner to check Sent by persisted Message-ID and explicitly record the result before future sends; MCP cannot reconcile. The old operation remains terminal and is never resent. |
| SMTP MITM or invalid server certificate | Token or message exposure | TLS with default certificate/hostname validation; no TLS downgrade or certificate bypass; use official documented endpoint. |
| SMTP token printed, logged, copied to cloud or confused with EM-001 token | Account compromise | Separate Credential Manager identifiers; hidden/stdin token import; sanitized errors; no Site/D1/env/Git; `mail:smtp` permission is separately issued. |
| Header injection, malformed address, display-name ambiguity, hostile filename/MIME | Forged headers, recipient expansion, unsafe rendering | Standards-aware single-address parsing; reject control characters/ambiguous mailbox lists; fixed From; MIME and filename validation; serialize using SMTP policy. |
| Oversized/corrupt attachment or base64 expansion | Memory exhaustion or truncated report | Enforce encoded and decoded per-file/aggregate limits, MCP body limit and pending-draft count/bytes; verify SHA-256 after decode; do not parse/execute workbook content in the send path. Desktop host payload limit remains unverified. |
| Terminal escape or bidirectional controls hide changed content | User confirms a different-looking message | Escape C0/C1, format and bidi controls; show all fields, full body and full recipient lists; paginate only with explicit continuation and digest visible on every page. |
| Another process changes or recovers an active operation | Double send or state regression | OS-level single-instance lock, transactional row claim and terminal-state transition guards. Both unresolved `sending` and `unknown` block new claims; startup recovers stale `sending` to `unknown`. |
| Cancel/update races a send or approval | Wrong version gets sent or supposedly cancelled email is submitted | A service-level operation lock plus SQLite compare-and-set transitions serialize approval, update, cancel and send claim. Once `sending` is claimed, update/cancel reject; after terminal transitions, old approval is invalid. |
| Local account malware or another process running as the same user reads memory/store | Token/message compromise | OS account/device protection is assumed; local approval is not a defense against fully compromised same-user code. Keep listeners private and minimize retention. |
| User assumes `smtp_accepted` means delivered | Missed/duplicate follow-up | Report exact provider acceptance state; never call it delivered. Manual Sent-folder reconciliation by Message-ID is the only current verification path. |
| ChatGPT processes corporate content without employer authorization | Policy/confidentiality violation | EM-002-A integration tests use synthetic data only. Obtain employer/data-processing authorization before real corporate messages/reports are sent through ChatGPT or loaded into the integration. |

## Trust assumptions and exclusions

- The Windows user is the authorized mailbox owner and controls the device; a compromised device/account is not made safe by MCP design.
- The local CLI approval prompt is a trusted human surface. ChatGPT's built-in action confirmation is an additional UX prompt only.
- Yandex account and organization settings permit OAuth SMTP; this has not been verified for the target mailbox.
- No delivery receipt, recipient open/read signal or legal nonrepudiation is claimed.
- EM-002-B, Secure MCP Tunnel, hosted Sites, and cloud logging/storage are outside this model.
