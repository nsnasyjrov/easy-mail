# EM-003-R2 Knowledge Base and Staging Readiness Plan

> **For agentic workers:** Execute this plan task-by-task with `superpowers:executing-plans`; keep each change synthetic and independently verifiable.

**Goal:** Complete the EM-003 knowledge base, consistency safeguards, interoperable historical import/export, and prepare—but do not provision or deploy—the private staging configuration.

**Architecture:** Keep D1 as the sole source of truth. Add a small resolver and owner-scoped mapping corrections, with imported observations and legacy favorites remaining unconfirmed evidence. Use the same repository/service boundary for MCP and Workspace; fail closed on unresolved mandatory project identifiers. Keep Site/D1 provisioning gated separately.

**Tech Stack:** Cloudflare Worker ES modules, D1 migrations, Wrangler, native `node:test`, bounded ZIP/XML parsing, synthetic fixtures, GitHub Actions.

**Spec:** EM-003-R2 review requirements; design in `docs/superpowers/specs/2026-12-10-em-003-tms-design.md`; acceptance in `docs/specs/EM-003-acceptance.md`.

## Global Constraints

- Synthetic data only; never commit corporate records, HTML, templates, secrets, or real task history.
- D1 remains the sole persistent source; no local SQLite architecture.
- Do not provision, migrate, publish, or deploy a Site/D1 resource without separate authorization.
- Do not modify the production Mail Site, SMTP, EM-002, or Easy Finance.
- MCP drafts never imply approval; unresolved or ambiguous identifiers are not guessed.
- Keep imports bounded, preview-only until explicit apply, owner-scoped, deduplicated by SHA-256, and provenance-aware.

## Review Focus

- Ambiguous aliases/relationships never resolve to an arbitrary project or GT.
- Historical observations and imported favorites never become confirmed mappings implicitly.
- Finalization, approval, and export reject missing/unresolved required project codes while allowing null GT.
- Read and mutation responses do not combine stale entries, totals, versions, or summaries from separate snapshots.
- Malformed ZIP/XML, XML control characters, empty sheets, formula caches, and unsupported revisions fail clearly without partial writes.

## File Map

- `migrations/0005_knowledge_base.sql`, `0006_historical_import.sql`: aliases, relationships, evidence, mapping decisions, import provenance and revision claims.
- `src/knowledge-base.mjs`: exact identifier search, resolution outcomes, evidence counts, user corrections, and favorites as suggestions.
- `src/historical-import.mjs` plus a narrowly scoped ZIP/XML dependency if required: bounded XLSX/ODS preview/apply, source hash, revisions, and provenance.
- `src/repository.mjs`, `service.mjs`, `mcp.mjs`, `workspace.mjs`: consistent snapshots, `tms_resolve_codes`, correction UI/API, and fail-closed required-field checks.
- `src/export.mjs` and export tests: OOXML correctness, cached formula value, empty exports, XML validity, configured nickname and filename.
- Tests/fixtures: synthetic resolver graph, ambiguous/unknown identifiers, historical revisions, independent XLSX reader, and regression cases.
- `.openai/hosting.json`, `wrangler.toml`, `fixtures/synthetic.sql`: deployment manifest/bindings/seed definition only; retain inert local IDs and no secrets.
- `docs/specs/EM-003-acceptance.md`, `STATUS.md`, `HANDOFF.md`, `docs/security.md`: truthful local/remote gates and non-contradictory status.

## Tasks

### 1. Knowledge base and resolver

- [x] Add failing D1 tests for exact identifiers, aliases, project/GT/INC links, ambiguous and unknown results, nullable GT, evidence/observation counts, and confirmed mapping precedence.
- [x] Add owner-scoped D1 schema and resolver/service; verify tests fail before implementation.
- [x] Add Workspace correction route/UI that writes explicit confirmed mappings and audit evidence.
- [x] Add `tms_resolve_codes` schema and MCP tests; legacy favorites produce suggestions only.
- [x] Run the complete EM-003 test suite.

### 2. Required fields and snapshot consistency

- [x] Add regression tests proving finalization, approval, and export reject unresolved project codes but permit nullable GT.
- [x] Make `tms_get_current` and `tms_get_by_date` return entries, totals, and sheet version from one D1 batch snapshot.
- [x] Bind mutation response entry and summary/version to the committed result; add concurrent mutation tests.
- [x] Run targeted MCP, Workspace, and service tests.

### 3. XLSX correctness and historical import

- [x] Add failing tests for standards-level workbook parsing, relationships/order, H10 cached total, empty report, illegal XML characters, header styles, nickname/file naming.
- [x] Correct the OOXML writer and validate exported files with an independent reader.
- [x] Add bounded XLSX/ODS dry-run import with SHA-256 dedupe, revision conflicts, explicit choices, source provenance, and observation-only resolver integration.
- [x] Add malformed/oversized archive and rollback tests; audit any new dependency license and advisories.
- [x] Run the full export/import tests and `npm audit`.

### 4. Staging readiness and release evidence

- [ ] Prepare a deployable Sites hosting manifest and D1 binding after actual Site/D1 IDs exist; current templates intentionally retain placeholders.
- [x] Inspect available authenticated Sites ownership/access read-only; record that billing/free-tier evidence is unavailable. No resource creation or deployment.
- [x] Make the local synthetic seed reproducible; document the future staging migration/persistence/approval/MCP binary acceptance procedure.
- [x] Reconcile finalization and other acceptance statuses; update STATUS and HANDOFF.
- [x] Run final local checks: 51 Node/D1, 71 Python, Ruff, MyPy, npm audit, migrations/seed and Wrangler dry-run.
- [x] Run GitHub Actions: [48608865068](https://github.com/nsnasyjrov/easy-mail/actions/runs/48608865068) passed all five jobs on the implementation tree; publish the branch without merge or deployment.
