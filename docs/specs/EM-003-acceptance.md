# EM-003 Acceptance Matrix

**State (EM-003-R2 + focused domain fix):** local synthetic acceptance implemented. Focused code SHA `63ddc90b1b83fcb5bceb5506d5c8f346eafab8d1` passed all five jobs in GitHub Actions [48614656999](https://github.com/nsnasyjrov/easy-mail/actions/runs/48614656999). The Sites inventory has one existing private Easy Mail probe and no TMS staging Site. Cloud provisioning/deployment remains blocked pending account billing/quota evidence and separate confirmation that no additional charge will be incurred. See [staging readiness](../staging/EM-003-readiness.md). No deployment is claimed.

Architecture and rationale: [EM-003 design](../superpowers/specs/2026-12-10-em-003-tms-design.md), [ADR-0001](../adr/0001-tms-persistence.md). The previous local-SQLite implementation plan is superseded and must not be executed.

| # | Acceptance scenario | Required evidence | Status |
|---:|---|---|---|
| 1 | Chat A creates a confirmed 2-hour entry | Draft created, exact version confirmed in Workspace | Not started |
| 2 | Chat B reads the same daily timesheet and adds a separately confirmed 3-hour entry | Shared persisted rows; distinct approval evidence | Not started |
| 3 | Chat C sees both entries and a 5-hour total | Same owner/date; totals exclude drafts and voided entries | Not started |
| 4 | Workspace refresh shows the same rows and totals | D1-backed result after browser refresh | Not started |
| 5 | Editing a confirmed entry resets approval | Version increments; old digest/approval rejected | Passed: local D1 service test |
| 6 | All clients see updated state; stale write cannot overwrite | Conflict response includes authorized current version; stale row/sheet versions leave no content, version or audit mutation | Passed: local D1 mutation guard tests |
| 7 | Idempotent retry and changed-payload reuse | Same key+digest creates no duplicate; same key+different digest conflicts | Passed: local D1 tests |
| 8 | Concurrent edits | Optimistic concurrency detects conflict; no lost update | Passed: local D1 test |
| 9 | Worker restart and Site redeploy | D1 records and applied migrations persist | Partial: service instance persistence passed; Site redeploy unverified |
| 10 | Next work date | Separate empty sheet; no carry-over | Not started |
| 11 | XLSX export | Confirmed rows for selected date; exact legacy TMS 0.5 synthetic OOXML shape, formula, hidden rows/columns, dimensions, styles and Russian fields; digest/version evidence | Passed locally: structural OOXML assertions and confirmed-only tests. Corporate workbook remains unverified. |
| 12 | Finalization requires reviewed confirmed rows and resolvable mandatory fields | Finalization transition blocks drafts, incomplete descriptions and missing/unknown project codes; nullable GT is allowed | Passed locally: D1 lifecycle tests, unknown-project rejection and XLSX export rejection; real staging approval boundary unverified |
| 13 | Identity isolation | Unauthenticated and different Site user cannot read/change owner data | Passed locally: missing identity is rejected and owner-scoped queries are tested; Sites identity unverified |
| 14 | Worker version update | D1 rows persist; migration state remains valid | Local migrations 0001–0006 applied in tests; remote Site/D1 upgrade unverified and not authorized |
| 15 | MCP cannot approve its own mutation | No confirm/void/finalize MCP tool; Workspace confirmation bound to version/digest | Passed locally: MCP approval call rejected; Workspace challenge binds owner/date/fields/version/digest and expiry |
| 16 | Synthetic data boundary | No real mail, company history, attachments, task descriptions, templates or production secret in staging/CI/Git | Passed for local fixtures/tests; cloud staging not created |
| 17 | Resource and billing gate | Sites-created D1 account/billing mapping verified; free plan sufficient before provisioning | Blocked pending verification |
| 18 | Corporate-data permission gate | Separate employer/data-processing permission documented before any real record enters cloud | Blocked pending permission |
| 19 | Template-specific export | Authorized/sanitized equivalent template and structural comparison available | Passed against synthetic structure extracted from local reference; original corporate HTML/template excluded from Git. Actual employer workbook needs separate authorization. |
| 20 | Independent private staging acceptance | Actual Site MCP and Workspace calls, D1 persistence, isolation and binary transfer demonstrated | Blocked pending separate cloud cost/deployment approval |
| 21 | ChatGPT is primary capture surface | Add/update draft from two distinct chats; both use the same owner/date sheet with no chat/session key | Passed locally: distinct simulated MCP clients share owner/date data; actual ChatGPT calls unverified |
| 22 | MCP mutation summary | Every successful write returns changed-entry hours, date totals, confirmed/draft hours, configured norm, remaining/overage and current Workspace URL | Passed: MCP D1 integration and summary tests |
| 23 | Workspace live updates | MCP changes appear via polling while page is open; no manual refresh; hidden page pauses polling | Implemented and statically tested at 10-second cadence; real browser/Sites behavior unverified |
| 24 | Individual approval | Workspace shows every field for one exact entry version; stale digest/version cannot be approved | Passed: local D1 integration tests |
| 25 | Batch approval | Every selected row and aggregate is visible; one user action confirms exact selected versions atomically | Passed: local stale/all-or-nothing tests; unselected rows remain drafts |
| 26 | Date export | XLSX contains only confirmed entries from the selected date and records its version/digest | Passed: local Worker/workerd tests |
| 27 | Date backup restore | Portable backup corruption/oversize/wrong employee is rejected; valid restore creates drafts, not confirmed entries | Passed locally: digest, size, owner scope, duplicate restore and draft-only tests |
| 28 | Synthetic Lex acceptance fixture | Demo project/task and pre-seeded daily entries are deterministic, explicitly synthetic, and resettable locally | Passed: `fixtures/synthetic.sql`, `db:seed:local`, end-to-end harness test |
| 29 | D1 mutations are atomic under stale versions and concurrency | Entry, sheet, audit and idempotency state commit together or all roll back | Passed: stale entry/aggregate, same-row concurrency, idempotency replay/reuse tests |
| 30 | Approval batch is atomic on logical conflict | No entry, sheet, audit or challenge changes after a failed batch | Passed: stale selected row leaves all rows draft; D1 guards now run inside the batch |
| 31 | Restore is atomic after a storage failure | Injected SQLite failure leaves no restored row, version increment, audit or restore claim | Passed: synthetic abort trigger test |
| 32 | Reads/export/backup share one D1 snapshot | Sheet version, rows, totals, export hash and backup version are consistent | Passed locally: D1 batch snapshot reads in repository, Workspace, export and backup |
| 33 | MCP XLSX export is an actual bounded resource | MCP returns XLSX bytes, correct MIME and matching SHA-256, not only a browser URL | Passed locally: decoded MCP resource hash and ZIP signature assertions; ChatGPT consumer behavior unverified |
| 34 | Legacy settings import | `TMS_settings_export` v1 strict validation, dry-run, visible conflicts, explicit keep/replace | Passed locally: parser, no-write preview, unresolved conflict refusal, explicit decisions |
| 35 | Workspace editing and TMS reference UX | Manual add/edit/copy, project favorites, project-filtered tasks, unique GT autofill, date/history navigation and polling | Partially passed locally: add/edit/copy, favorites filter, unique auto-fill logic, mismatch notice, date/history, 10s polling; live browser behavior unverified |
| 36 | Workspace norm configuration | User sets date-specific norm and receives refreshed totals | Passed locally: date exception API/UI and summary test |
| 37 | Void/finalize/reopen | Workspace-only, audited transitions; finalization blocked by draft rows; stale state transitions are rejected | Passed locally: lifecycle and audit transition test |
| 38 | KB resolver/mapping corrections | Alias support, project/GT/INC relationships, evidence/counts/confirmed mappings, exact-code and ambiguity behavior, nullable GT, Workspace corrections | Passed locally: exact MCP resolver and Workspace tests; favorites and historical rows remain suggestions until explicit correction |
| 39 | Historical XLSX/ODS import | Bounded dry-run, SHA-256 dedupe, explicit same-date revision handling, source provenance and observation-only integration | Passed locally: synthetic XLSX/ODS, read-only preview, apply, dedupe, revision-choice and expiry tests; hosted upload behavior unverified |
| 40 | Independent XLSX interoperability | Generated report opens in an independent workbook reader and formula cache/style/hidden dimensions are checked | Passed locally with openpyxl: H10 formula/cache, header style, hidden A/row 4, nickname and empty report |
| 41 | Real private staging readiness | Actual Site identity, D1 binding/account ownership/free-tier limits, fixture provisioning, migrations and MCP binary delivery | Blocked: no TMS Site/D1 exists in available Sites inventory; billing/quota evidence unavailable; nothing provisioned |
| 42 | Mapping cardinality and defaults | Multiple INCs per project/GT, one GT across projects, project default GT suggestion for a supplied new INC, no INC inference from project-only lookup, concurrent corrections | Passed locally: synthetic D1/MCP/Workspace regression tests and migration 0007 active-INC uniqueness |
| 43 | Stale mapping replacement and default GT priority | Concurrent replacement of one INC requires the reviewed mapping digest; explicit GT and known INC mapping suppress project-default suggestion | Passed locally: two concurrent replacements with one snapshot yield one commit and one 409; explicit GT remains unresolved rather than replaced; known INC in another project returns ambiguous |

No cloud integration, Site access, remote D1 behavior, or live ChatGPT call is claimed by this acceptance matrix.
