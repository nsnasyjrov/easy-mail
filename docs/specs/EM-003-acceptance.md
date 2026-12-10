# EM-003 Acceptance Matrix

**State:** design approved; implementation plan awaits review; implementation has not started. Detailed architecture and contracts are in [EM-003 design](../superpowers/specs/2026-12-10-em-003-tms-design.md) and [implementation plan](../superpowers/plans/2026-12-10-em-003-tms-intelligence.md).

| Workstream | Required evidence | Status / gate |
|---|---|---|
| Historical import | XLSX + ODS synthetic fixtures; dry-run, content date extraction, SHA idempotency, provenance, separate conflicting revisions. | Not started; no corporate scan/import before employer authorization. |
| Knowledge base | Projects, aliases, GT and INC remain separate; mappings show counts/date range/provenance; manual confirmations audited. | Not started |
| Smart resolution | Confirmed/high/ambiguous/unknown rules explain evidence; ambiguity blocks silent selection; missing codes stay empty. | Not started |
| Natural-language report | Synthetic Russian/English examples produce exact durations and complete user-reviewable rows without invented values. | Not started |
| XLSX generation | Verified versioned template; formulas/styles/formatting preserved; injection-safe; warnings preserve user-entered hours. | Not started; template is unverified and not in repository. |
| Work analytics | Uses selected revisions only, calls values submitted records, flags gaps/duplicates without automatic merge. | Not started |
| MCP and file delivery | Local operation classes enforced; actual synthetic ChatGPT call and binary round-trip verified before claiming availability. | Not started; real data stays local. |
| Privacy and security | Synthetic CI, bounded archive parsing, no corporate source files in Git/log/cloud, local protection gate documented. | Not started; employer permission/device encryption required for live data. |
| CI and regression | Existing Python and Site Worker checks remain green; lint/types and synthetic tests pass on supported CI platforms. | Pending implementation |
