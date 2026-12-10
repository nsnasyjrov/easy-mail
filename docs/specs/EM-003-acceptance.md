# EM-003 Acceptance Matrix

**State:** local synthetic implementation is present and tested; cloud Site creation, D1 provisioning and deployment still require separate approval after cost/billing review. Actual Sites identity and ChatGPT live calls are unverified. Use synthetic data until separate employer/cloud-processing permission is confirmed.

Architecture and rationale: [EM-003 design](../superpowers/specs/2026-12-10-em-003-tms-design.md), [ADR-0001](../adr/0001-tms-persistence.md). The previous local-SQLite implementation plan is superseded and must not be executed.

| # | Acceptance scenario | Required evidence | Status |
|---:|---|---|---|
| 1 | Chat A creates a confirmed 2-hour entry | Draft created, exact version confirmed in Workspace | Not started |
| 2 | Chat B reads the same daily timesheet and adds a separately confirmed 3-hour entry | Shared persisted rows; distinct approval evidence | Not started |
| 3 | Chat C sees both entries and a 5-hour total | Same owner/date; totals exclude drafts and voided entries | Not started |
| 4 | Workspace refresh shows the same rows and totals | D1-backed result after browser refresh | Not started |
| 5 | Editing a confirmed entry resets approval | Version increments; old digest/approval rejected | Passed: local D1 service test |
| 6 | All clients see updated state; stale write cannot overwrite | Conflict response includes authorized current state | Passed: local concurrency test |
| 7 | Idempotent retry and changed-payload reuse | Same key+digest creates no duplicate; same key+different digest conflicts | Passed: local D1 tests |
| 8 | Concurrent edits | Optimistic concurrency detects conflict; no lost update | Passed: local D1 test |
| 9 | Worker restart and Site redeploy | D1 records and applied migrations persist | Partial: service instance persistence passed; Site redeploy unverified |
| 10 | Next work date | Separate empty sheet; no carry-over | Not started |
| 11 | XLSX export | Confirmed rows for the selected date only; snapshot version/digest evidence matches; export does not imply finalization | Passed: local Worker/workerd ZIP/OOXML, digest, date and confirmed-only checks |
| 12 | Draft/unconfirmed entries block finalization | No silent confirmation or inclusion as confirmed | Passed: drafts excluded from XLSX; no MCP finalization tool |
| 13 | Identity isolation | Unauthenticated and different Site user cannot read/change owner data | Passed locally: missing identity is rejected and owner-scoped queries are tested; Sites identity unverified |
| 14 | Worker version update | D1 rows persist; migration state remains valid | Not started |
| 15 | MCP cannot approve its own mutation | No confirm/void/finalize MCP tool; Workspace confirmation bound to version/digest | Passed locally: MCP approval call rejected; Workspace challenge binds owner/date/fields/version/digest and expiry |
| 16 | Synthetic data boundary | No real mail, company history, attachments, task descriptions, templates or production secret in staging/CI/Git | Passed for local fixtures/tests; cloud staging not created |
| 17 | Resource and billing gate | Sites-created D1 account/billing mapping verified; free plan sufficient before provisioning | Blocked pending verification |
| 18 | Corporate-data permission gate | Separate employer/data-processing permission documented before any real record enters cloud | Blocked pending permission |
| 19 | Template-specific export | Authorized/sanitized equivalent template and structural comparison available | Blocked pending template |
| 20 | Independent private staging acceptance | Actual Site MCP and Workspace calls, D1 persistence, isolation and binary transfer demonstrated | Blocked pending separate cloud cost/deployment approval |
| 21 | ChatGPT is primary capture surface | Add/update draft from two distinct chats; both use the same owner/date sheet with no chat/session key | Passed locally: distinct simulated MCP clients share owner/date data; actual ChatGPT calls unverified |
| 22 | MCP mutation summary | Every successful write returns changed-entry hours, date totals, confirmed/draft hours, configured norm, remaining/overage and current Workspace URL | Passed: MCP D1 integration and summary tests |
| 23 | Workspace live updates | MCP changes appear via polling while page is open; no manual refresh; hidden page pauses polling | Implemented and statically tested at 10-second cadence; real browser/Sites behavior unverified |
| 24 | Individual approval | Workspace shows every field for one exact entry version; stale digest/version cannot be approved | Passed: local D1 integration tests |
| 25 | Batch approval | Every selected row and aggregate is visible; one user action confirms exact selected versions atomically | Passed: local stale/all-or-nothing tests; unselected rows remain drafts |
| 26 | Date export | XLSX contains only confirmed entries from the selected date and records its version/digest | Passed: local Worker/workerd tests |
| 27 | Date backup restore | Portable backup corruption/oversize/wrong employee is rejected; valid restore creates drafts, not confirmed entries | Passed locally: digest, size, owner scope, duplicate restore and draft-only tests |
| 28 | Synthetic Lex acceptance fixture | Demo project/task and pre-seeded daily entries are deterministic, explicitly synthetic, and resettable locally | Passed: `fixtures/synthetic.sql`, `db:seed:local`, end-to-end harness test |

No cloud integration, Site access, remote D1 behavior, or live ChatGPT call is claimed by this design document.
