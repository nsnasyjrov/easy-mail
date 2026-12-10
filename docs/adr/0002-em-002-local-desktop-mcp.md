# ADR-0002: EM-002-A local ChatGPT Desktop and SMTP boundary

- **Status:** accepted for EM-002-A implementation; Desktop account acceptance pending
- **Date:** 2026-12-11
- **Decision owner:** Наиль
- **Scope:** EM-002-A only
- **Base:** `deeb96448a5206fe212a4af9ac48e04fb56b550d`

## Context

The local Easy Mail code already has a Yandex SMTP XOAUTH2 adapter, an outbox journal, a local CLI approval channel and an MCP server with stdio transport. The remaining design problem is connecting ChatGPT Desktop to that local process without putting SMTP credentials in a Site or opening a public listener. A separate local approval step must remain authoritative because a model/tool call is not proof of user consent.

## Options

| Option | Benefits | Costs and constraints |
|---|---|---|
| **A. ChatGPT Desktop local marketplace plugin using MCP stdio (selected for EM-002-A)** | SMTP, secrets, process, SQLite and approval stay on the PC; no inbound network listener or extra cloud service; reuses the tested local server and Credential Manager. Official docs describe repo/personal local marketplace installation and local MCP execution in ChatGPT Desktop. | Account UI and plan entitlement still need direct verification. Public directory submission of desktop-only local MCP plugins separately requires partner approval. Real Desktop-to-stdio invocation is unverified. |
| **B. ChatGPT custom MCP through Secure MCP Tunnel (deferred EM-002-B)** | Outbound-only client keeps local server private and supports remote ChatGPT custom MCP clients. | Requires Platform tunnel ID/runtime API key and permissions; current Help Center lists Business/Enterprise/Edu, not Plus; 10 MiB serialized request/response cap; Sites-to-tunnel downstream behavior is not documented or proven. No Tunnel or credit will be provisioned during A. |
| C. SMTP in a hosted Site/Worker | Remote chats could call a stable hosted tool endpoint. | Moves SMTP secret and send authority into cloud. Conflicts with explicit local-secret constraint; rejected. |

## Decision

Proceed with option A as the independently deployable EM-002-A target. Use MCP stdio launched by an eligible local ChatGPT Desktop plugin. Keep the existing OutboxService/SQLite/Windows Credential Manager/SMTP adapter local. Separate the MCP adapter from application operations. Keep local CLI approval as the only approval writer; MCP may request sending only after the journal confirms the exact operation, revision and digest, volatile payload is present and valid, local send is enabled, and no unresolved `unknown` blocks the outbox.

Recovery is fail-closed: restart maps prepared/confirmed operations to terminal `payload_lost`, interrupted sending to terminal `unknown`. Any unknown blocks future SMTP claims until a CLI-only owner reconciliation checks the Sent folder by persisted Message-ID and explicitly records an outcome. This does not retry or reopen the unknown operation. Cancellation is terminal from prepared/confirmed only; it cannot race past the atomic sending claim.

EM-002-A does not depend on EM-002-B. If the current account cannot install or invoke a personal local plugin, do not replace A with a public HTTP server, Site relay, or paid Tunnel. Report that specific ChatGPT integration blocker while retaining the local CLI workflow.

## Implementation result

- The MCP adapter now exposes prepare/read/update/attachment/approval-status/send/status/history/cancel operations through `OutboxService`. Sender identity is local configuration; there is no caller-supplied From field.
- Mutations are immutable, revision-checked and idempotent. The journal stores operation identity and audit metadata only; message body and attachment bytes remain bounded volatile memory.
- Startup maps payload-less `prepared`/`confirmed` to terminal `payload_lost` and interrupted `sending` to `unknown`. A global send barrier remains until the owner reconciles unknown by Message-ID through the local CLI.
- The local CLI displays the whole draft and can export exact attachment bytes for user inspection. Only it can approve or reconcile; MCP cannot enable sending.
- The Desktop spike forces `--synthetic-mode`: fresh temporary SQLite, in-memory credential store, no Yandex calls, and an SMTP sender that always rejects, independent of `send_enabled`. It reports `synthetic_mode: true`.
- Synthetic verification: 107 tests, Ruff and strict MyPy passed on Windows using `scripts/check.py`. The copied-package Windows test starts the launcher from a cache-like location, verifies diagnostic state and confirms temporary data cleanup. No live SMTP AUTH or message was attempted.
- The local ChatGPT Desktop marketplace package at `.agents/plugins/easy-mail-local-spike` has not been installed or invoked in the Desktop UI; that acceptance criterion remains open.

## Consequences

- Current official docs establish the local marketplace mechanism and Desktop-only execution, but do not make a plan-specific Plus guarantee. This account's install and invocation remain unverified until tested in the Desktop UI.
- A local stdio smoke test confirms MCP transport and attachment decoding, but not the ChatGPT Desktop host path.
- No live SMTP AUTH or send is authorized by this ADR.
- The existing Production Mail Site and TMS staging remain untouched.
- Future EM-002-B must be a separate ADR/review. OpenAI's current Tunnel docs establish ChatGPT custom-MCP-to-Tunnel, not that a hosted Site can use the Tunnel as an outbound downstream MCP client.

## Evidence

- Local SDK stdio experiment: synthetic XLSX, 7,246 bytes; MCP `prepare_email` accepted it as a bounded attachment, generated Message-ID, recorded a matching SHA-256, returned `prepared`; no SMTP calls.
- Official provider protocol and candidate delivery path are cited in [EM-002 specification](../specs/EM-002-secure-outbound-mail.md).
- OpenAI describes local repo/personal marketplace sources and Desktop installation in [package plugins](https://developers.openai.com/plugins/build/plugins), and local stdio MCP/plugin requirements in [desktop-only plugins](https://developers.openai.com/plugins/deploy/desktop-only). Public submission allowlisting is a separate requirement.
- The actual ChatGPT Desktop installation/tool invocation and current Plus eligibility remain **unverified**.
