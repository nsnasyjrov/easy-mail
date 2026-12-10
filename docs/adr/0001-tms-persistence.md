# ADR-0001: EM-003 persistence and Site boundary

- **Status:** accepted for local synthetic implementation; cloud provisioning separately gated
- **Date:** 2026-12-10
- **Decision owner:** Наиль
- **Scope:** EM-003 synthetic staging only

## Context

EM-003 needs one daily timesheet available across ChatGPT chats and a Web Workspace, including when the user's computer is off. The current Easy Mail production Site is read-only and has no D1 binding. Its deployment and secrets must remain untouched. The connected mailbox contains corporate correspondence; no employer permission for cloud processing has been established.

## Options

| Option | Benefits | Costs and constraints |
|---|---|---|
| **A. Separate private staging Site + D1 (selected)** | One durable source shared by MCP and web; available while the user's PC is off; aligns with Sites' documented D1 path for structured data. | Cloud data boundary and billing must be verified before provisioning; owner identity is Site-scoped; account/billing mapping for Sites-provisioned resources is not verified. Synthetic data only until separate employer approval. |
| B. Local SQLite + local MCP/API | Reuses the existing Python/SQLite environment and keeps records on the user's device. | Computer must stay on and reachable; does not satisfy cross-chat/web availability when offline; remote access adds an operational boundary. |

The user selected and approved option A. Local synthetic implementation is authorized; the selection does not authorize cloud resource provisioning, processing corporate data, or deployment.

## Decision

After local implementation review and separate approval of cloud cost/billing and deployment, create a **separate private staging Site** with a single D1 database. A Worker `TmsService` owns validation, authorization, idempotency, version checks, persistence and audit behavior. Both Site MCP tools and Workspace routes call that service. ChatGPT MCP is the primary interaction surface for draft capture from any connected chat; Workspace is the shared control panel for review, approval, export and recovery. The existing Mail Site remains independent and unchanged; staging receives no mail OAuth secret or mailbox integration. Until employer authorization is obtained, use synthetic records only.

MCP may read and create/update drafts. Confirmation, voiding, reopening and finalization require an authenticated Workspace action bound to the exact record version and digest. MCP tool annotations or a client-side approval prompt are not treated as server-verifiable consent. No MCP mutation may self-approve.

The Workspace action must use Sites-provided server-verifiable identity and request protection. If the Sites runtime cannot support that boundary, confirmation/finalization stay blocked; no alternate interface is presumed. Real-record import into D1 may be considered only after separate documented employer/data-processing permission and explicit approval of the import.

Each MCP write returns a consistent date summary (recorded, confirmed, draft, norm/remaining and Workspace link). Workspace polls while visible. Individual and batch approvals display all fields and bind to exact versions; batch approval is all-or-nothing. Date export includes confirmed entries only. Portable date backup is downloaded by the user; restore validates its digest and creates drafts requiring fresh approval. Full D1 recovery is a separate privileged Time Travel operation.

## Consequences and gates

- D1 identity is Site-scoped. Server-side queries must scope every row to the authenticated Site user; caller-supplied identity is ignored.
- Database creation and any deployment wait until Sites billing/account mapping and free-plan sufficiency are confirmed. No paid upgrade or paid resource is authorized.
- Cloudflare's published D1 limits currently list Free caps of 500 MB per database, 5 GB aggregate storage, 5 million rows read/day, 100,000 rows written/day, and 7-day point-in-time recovery. Daily limit overages may cause requests to fail until reset; recheck current terms before provisioning.
- D1 Time Travel restores in place; it is not an independent long-retention backup. No R2 or paid backup service is in scope.
- Real corporate history, task descriptions, mail content, attachments and templates remain outside staging until separate employer/data-processing permission. Technical mailbox access is not permission.
- A later move to a local-only deployment would be an explicit architecture decision, not a second source of truth.

## Evidence

- [OpenAI Sites: data and connections](https://learn.chatgpt.com/docs/sites/data-and-connections) documents D1 as a durable structured-data option and describes Site-scoped authenticated identity.
- [Cloudflare D1 limits](https://developers.cloudflare.com/d1/platform/limits/) and [pricing](https://developers.cloudflare.com/d1/platform/pricing/) describe quotas and usage-based limits. The Sites-to-billing-account mapping remains unverified.
- [Cloudflare D1 Time Travel](https://developers.cloudflare.com/d1/reference/time-travel/) documents retention and in-place restoration behavior.
- [Cloudflare D1 local development](https://developers.cloudflare.com/d1/best-practices/local-development/) describes local D1 emulation and test harness support; [D1 import/export](https://developers.cloudflare.com/d1/best-practices/import-export-data/) documents SQL backups and restore commands.
- [OpenAI plugin tool guidelines](https://developers.openai.com/plugins/plugin-guidelines) describe tool annotations as hints; they are not an authorization boundary.
- [EM-003 architecture design](../superpowers/specs/2026-12-10-em-003-tms-design.md) defines lifecycle, data model, contracts and acceptance scenarios.
