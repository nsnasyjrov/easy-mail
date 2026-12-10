# SUPERSEDED — EM-003 Local SQLite Implementation Plan

> **Do not execute.** Superseded on 2026-12-10 after the user selected option A (separate private staging Site + D1) in the architecture amendment. This plan targets local SQLite and conflicts with the current proposed design. A replacement plan requires approval of the amended design.

# EM-003 TMS Intelligence Implementation Plan (archived)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local TMS import, reference, resolution, reporting and analytics workflow that never invents task codes and keeps each proposed workbook reviewable before export.

**Architecture:** Add an isolated `easy_mail.tms` package using SQLite, Pydantic and bounded XLSX/ODS parsers. Keep source files transient, store normalized rows/provenance locally, use local CLI for import and reference mutations, and add local MCP read/prepare/export tools only after the local workflow is proven. ChatGPT transport is a synthetic-data feasibility gate; do not extend Sites or move corporate history to cloud.

**Tech Stack:** Python 3.12+, `sqlite3`, Pydantic v2, `openpyxl` for XLSX, `odfpy` for read-only ODS parsing, existing MCP Python SDK, pytest, Ruff, MyPy; existing Node Site Worker checks remain unchanged.

**Spec:** `docs/superpowers/specs/2026-12-10-em-003-tms-design.md`

## Global Constraints

- No live corporate import or mailbox-wide scan until employer authorization is established; implementation fixtures and CI data are synthetic.
- Store normalized rows only in user-private SQLite; don't persist source files, message bodies, full addresses, signed URLs, or attachment bytes.
- Require a user-private data location on an encrypted device before live corporate data is committed; SQLite itself is plaintext in this design.
- Report dates come from workbook content; filename and mail dates are provenance/comparison only.
- Preserve conflicting revisions separately; never auto-select a final version or include unresolved revisions in default totals.
- Project code, GT, INC, client task name and work description are separate typed values; no generated identifier may be fabricated.
- Import commit and mapping confirmation are local CLI operations; MCP tools do not mutate the knowledge base.
- The existing Site remains unchanged and read-only; no SMTP, Easy Finance changes, public service, cloud history store, or merge.
- Use integer hundredths of an hour; reject values with finer precision instead of rounding.
- Keep report preview and user validation ahead of XLSX output; do not send mail.

## Review Focus

- Corporate data could leak through logs, temp files, report previews, fixtures or MCP output; tests assert no source bytes/body/address are persisted or logged.
- XLSX/ODS archives can exhaust memory or CPU; tests cover oversized members, compression ratios, entry/cell counts and parse deadline handling.
- Different report revisions can double-count work; tests ensure unresolved revisions are excluded and selection is independent per date.
- Project/GT/INC namespaces and alias collisions can cross-resolve; tests cover same GT across projects, multiple GT per project and identical aliases.
- Workbook formulas and hostile text can be executed or alter structure; tests cover formulas, external links, formula-injection prefixes, controls and template formula preservation.

---

### Task 1: TMS data contracts and SQLite repository (Phase A/B foundation)

**Files:**
- Create: `src/easy_mail/tms/__init__.py`
- Create: `src/easy_mail/tms/models.py`
- Create: `src/easy_mail/tms/repository.py`
- Test: `tests/test_tms_repository.py`

**Interfaces:**
- `TmsSource(kind: SourceKind, sha256: str, filename: str, message_id: str | None, source_date: date | None)`; never stores an email address or body.
- `ParsedTimeEntry(work_date, project_code, gt_code, inc_code, client_task_name, description, hours_hundredths, sheet_name, row_number)`; codes are nullable and distinct.
- `ImportPreview(sha256, template_id, entries, dates, issues, warnings)` and `ImportCommitResult(import_run_id, document_hash, added_entries, duplicate, revisions)`.
- `default_tms_db_path() -> Path` returns `default_data_dir() / "tms" / "tms.sqlite3"`, outside the repository. `TmsRepository(db_path: Path)` has `migrate()`, `commit_import(preview: ImportPreview, source: TmsSource) -> ImportCommitResult`, `select_revision(work_date: date, sha256: str) -> None`, and `close() -> None`.

- [ ] **Step 1: Write failing schema and repository tests** named `test_migrates_schema_and_enforces_code_namespaces`, `test_default_db_path_is_outside_repository`, `test_same_hash_is_idempotent_and_adds_source_provenance`, `test_conflicting_hashes_create_unresolved_revisions`, `test_revision_selection_is_independent_per_date`, and `test_unresolved_revisions_are_not_selected_by_default`.
- [ ] **Step 2: Run** `python -m pytest tests/test_tms_repository.py -q` and confirm failures are about missing TMS contracts/schema.
- [ ] **Step 3: Implement versioned SQLite schema** with foreign keys, import runs, report documents/sources/revisions, project/task/client-task references, aliases, mappings and time entries. Enforce one selected revision per date and preserve source row coordinates.
- [ ] **Step 4: Run** `python -m pytest tests/test_tms_repository.py -q`; verify duplicate commits add provenance without duplicate entries, and failed transactions leave no partial import.
- [ ] **Step 5: Run** `python -m mypy --strict src/easy_mail` and `python -m ruff check src tests`.
- [ ] **Step 6: Commit** `feat: add local TMS repository`.

### Task 2: Bounded XLSX/ODS readers and template registry (Phase A)

**Files:**
- Create: `src/easy_mail/tms/importers.py`
- Create: `src/easy_mail/tms/templates.py`
- Create: `tests/tms_fixtures.py`
- Test: `tests/test_tms_importers.py`
- Modify: `pyproject.toml`, `requirements.lock.txt` only for the selected pinned ODS reader and runtime XLSX dependency.

**Interfaces:**
- `TemplateSpec(template_id, fingerprint, sheet_name, header_row, first_data_row, columns, required_columns, formulas)`.
- `WorkbookImporter(registry: TemplateRegistry, limits: ImportLimits)` with `parse(path: Path, source: TmsSource) -> ImportPreview`.
- XLSX uses the existing pinned `openpyxl==3.1.5`; ODS uses `odfpy` pinned in both dependency files after compatibility/security check against generated fixtures. Neither reader evaluates formulas or follows external links.

- [ ] **Step 1: Write failing synthetic tests** named `test_reads_xlsx_rows_and_provenance`, `test_reads_ods_rows_and_provenance`, `test_unknown_template_fails_closed`, `test_work_date_comes_from_cells_not_filename`, `test_multi_date_requires_template_support`, and `test_rejects_archive_resource_limits`.
- [ ] **Step 2: Run** `python -m pytest tests/test_tms_importers.py -q` and confirm parser/registry behavior fails.
- [ ] **Step 3: Implement synthetic template fixtures** and parsers with limits for file bytes, ZIP entries, expanded bytes, compression ratio, sheets, cells and elapsed parsing time; reject macros and external links.
- [ ] **Step 4: Run** `python -m pytest tests/test_tms_importers.py -q`; inspect that source content is not written to any temp path.
- [ ] **Step 5: Run** `python -m mypy --strict src/easy_mail` and `python -m ruff check src tests`.
- [ ] **Step 6: Commit** `feat: parse bounded TMS workbooks`.

### Task 3: Dry-run, idempotent import service and explicit sources (Phase A)

**Files:**
- Create: `src/easy_mail/tms/service.py`
- Create: `src/easy_mail/tms/mail_source.py`
- Modify: `src/easy_mail/cli.py`
- Modify: `src/easy_mail/attachments.py` (extract the already-tested safe Yandex HTTPS download/filename handling from `gateway.py` for reuse; keep existing gateway behavior unchanged).
- Test: `tests/test_tms_import_service.py`, `tests/test_tms_cli.py`, `tests/test_tms_mail_source.py`, `tests/test_attachments.py`

**Interfaces:**
- `ImportService.preview_file(path: Path, source: TmsSource) -> ImportPreview`.
- `ImportService.commit_file(path: Path, expected_sha256: str, source: TmsSource) -> ImportCommitResult`; re-read and re-hash before commit to prevent changed-file approval.
- `ImportService.preview_message(message_id: str, attachment_id: str) -> ImportPreview`; call the existing read-only Yandex adapter using only explicit IDs and fetch bytes in memory through the bounded Yandex attachment helper.
- CLI import defaults to preview; only a separate local `--commit <sha256>` after displaying preview can persist. No mailbox listing/search/all-import command is added.

- [ ] **Step 1: Write tests** named `test_preview_does_not_write_database`, `test_commit_requires_matching_preview_hash`, `test_reimport_same_file_adds_provenance_only`, `test_message_import_uses_only_supplied_ids`, `test_mail_source_never_logs_attachment_content_or_url`, and `test_import_commit_requires_explicit_cli_confirmation`.
- [ ] **Step 2: Run** `python -m pytest tests/test_tms_import_service.py tests/test_tms_cli.py tests/test_tms_mail_source.py -q` and confirm failures.
- [ ] **Step 3: Implement** preview/commit with transaction boundaries and CLI prompts. Exact-message retrieval uses a fake Yandex client in tests; no live mailbox call is run.
- [ ] **Step 4: Run** the focused tests and `python -m pytest tests/test_attachments.py -q`; preserve host allowlist, HTTPS-only, redirect rejection and size caps.
- [ ] **Step 5: Run** type/lint checks and `python scripts/check.py`.
- [ ] **Step 6: Commit** `feat: add dry-run TMS import`.

### Task 4: Reference registry, evidence and deterministic code resolution (Phase B)

**Files:**
- Create: `src/easy_mail/tms/resolver.py`
- Modify: `src/easy_mail/tms/repository.py`, `src/easy_mail/tms/models.py`
- Modify: `src/easy_mail/cli.py` for local mapping review/confirmation.
- Test: `tests/test_tms_resolver.py`, `tests/test_tms_mapping_review.py`

**Interfaces:**
- `resolve_codes(text: str, repository: TmsRepository) -> ResolutionResult` with per-field values, confidence, rationale, candidates and evidence.
- `confirm_mapping(project_code: str, gt_code: str, decision: MappingDecision, note: str) -> None` is called only by local CLI and records actor/time/evidence.

- [ ] **Step 1: Write failing tests** named `test_project_gt_inc_are_never_cross_assigned`, `test_multiple_gt_for_project_returns_evidence`, `test_same_gt_across_projects_is_ambiguous_without_context`, `test_alias_collision_is_ambiguous`, `test_confirmed_mapping_overrides_candidate`, `test_high_requires_three_distinct_dates_and_threshold`, and `test_unknown_code_is_never_fabricated`.
- [ ] **Step 2: Run** `python -m pytest tests/test_tms_resolver.py tests/test_tms_mapping_review.py -q` and confirm failures.
- [ ] **Step 3: Implement** exact-code/alias matching, Unicode normalization, distinct-date evidence aggregation and the approved `confirmed/high/ambiguous/unknown` rules. Fuzzy overlap may rank display candidates but must never increase confidence.
- [ ] **Step 4: Run** focused tests and verify mapping edits are audited and available only through CLI.
- [ ] **Step 5: Run** type/lint checks.
- [ ] **Step 6: Commit** `feat: resolve TMS codes with evidence`.

### Task 5: Conservative natural-language daily report parser (Phase B)

**Files:**
- Create: `src/easy_mail/tms/parser.py`
- Modify: `src/easy_mail/tms/models.py`, `src/easy_mail/tms/resolver.py`
- Test: `tests/test_tms_parser.py`

**Interfaces:**
- `parse_daily_text(text: str, work_date: date, repository: TmsRepository) -> PreparedReport`.
- Each draft line contains optional identifiers, description, `hours_hundredths`, resolution evidence and unresolved fields; this function has no database write.

- [ ] **Step 1: Write failing tests** named `test_parses_two_synthetic_russian_work_items`, `test_parses_english_hours_and_minutes`, `test_rejects_ambiguous_duration_without_rounding`, `test_missing_project_or_gt_stays_unresolved`, `test_inc_is_not_used_as_gt`, and `test_control_text_is_preserved_as_untrusted_data_not_executed`.
- [ ] **Step 2: Run** `python -m pytest tests/test_tms_parser.py -q` and confirm failures.
- [ ] **Step 3: Implement** explicit line/segment and duration grammar using Decimal parsing; reject unsupported syntax/precision and pass identifiers/task cues to the resolver. Seed the example expectation only in synthetic fixtures.
- [ ] **Step 4: Run** focused tests; verify 6.00 + 2.00 totals 8.00 and an unsupported Kifato GT remains empty.
- [ ] **Step 5: Run** type/lint checks.
- [ ] **Step 6: Commit** `feat: parse reviewed daily TMS descriptions`.

### Task 6: Validation and safe versioned XLSX generation (Phase C)

**Files:**
- Create: `src/easy_mail/tms/validation.py`
- Create: `src/easy_mail/tms/xlsx.py`
- Create: `tests/fixtures/tms/` synthetic template builder or generated fixture source only.
- Test: `tests/test_tms_validation.py`, `tests/test_tms_xlsx.py`
- Modify: `pyproject.toml`, `requirements.lock.txt` only if XLSX runtime promotion was not completed in Task 2.

**Interfaces:**
- `validate_report(report: PreparedReport, template: TemplateSpec, repository: TmsRepository) -> ValidationResult`.
- `generate_xlsx(report: PreparedReport, template_path: Path, output_path: Path, template: TemplateSpec) -> GeneratedReport`; reject existing output unless caller chooses a new path.

- [ ] **Step 1: Write failing tests** named `test_rejects_missing_required_fields_and_nonpositive_hours`, `test_warns_but_preserves_nonstandard_daily_total`, `test_rejects_duplicate_rows_and_unresolved_revision`, `test_template_fingerprint_mismatch_fails`, `test_xlsx_round_trip_preserves_styles_formulas_and_formats`, `test_formula_injection_is_written_as_text`, `test_external_links_and_macros_are_rejected`, and `test_output_collision_does_not_overwrite`.
- [ ] **Step 2: Run** `python -m pytest tests/test_tms_validation.py tests/test_tms_xlsx.py -q` and confirm failures.
- [ ] **Step 3: Implement** template-version maps with explicit semantic columns; copy styles/widths/date formats and retain template formulas. Escape untrusted text, set safe calculation flags, and never rely on recalculated formula values.
- [ ] **Step 4: Run** focused tests against synthetic template only. Record that real template structure and employee code remain unverified until an authorized template is supplied.
- [ ] **Step 5: Run** type/lint checks.
- [ ] **Step 6: Commit** `feat: generate validated TMS workbooks`.

### Task 7: Local TMS MCP read/prepare/export surface (Phase D)

**Files:**
- Create: `src/easy_mail/tms/gateway.py`
- Modify: `src/easy_mail/cli.py` to add isolated `easy-mail tms serve`.
- Test: `tests/test_tms_gateway.py`, `tests/test_tms_mcp_protocol.py`

**Interfaces:**
- `create_tms_server(repository: TmsRepository, *, output_dir: Path) -> FastMCP`.
- Register exactly the designed read/prepare/export tools: `tms_list_projects`, `tms_get_project`, `tms_search_tasks`, `tms_resolve_codes`, `tms_get_history`, `tms_get_daily_summary`, `tms_get_project_statistics`, `tms_prepare_report`, `tms_validate_report`, and `tms_generate_xlsx`. Import commit and mapping confirmation remain absent. Export returns an MCP resource only if the SDK/client supports a bounded local binary resource; otherwise return local output metadata/path for CLI use.
- Tool inputs are bounded: identifiers and dates are explicit; list/search tools accept a `limit` capped at 100; `tms_prepare_report` accepts text up to 100,000 characters and an ISO work date; `tms_validate_report` accepts the prepared rows and template ID; `tms_generate_xlsx` revalidates the same rows and writes only under `output_dir`.

- [ ] **Step 1: Write protocol tests** named `test_tms_tool_list_has_only_read_prepare_export_tools`, `test_resolve_and_prepare_do_not_write`, `test_import_and_mapping_mutation_are_not_exposed`, `test_history_queries_exclude_unresolved_revisions`, and `test_xlsx_resource_is_bounded_and_matches_local_hash`.
- [ ] **Step 2: Run** `python -m pytest tests/test_tms_gateway.py tests/test_tms_mcp_protocol.py -q` and confirm failures.
- [ ] **Step 3: Implement** separate TMS stdio MCP server and local CLI entry point; do not add TMS tools to the hosted Site or SMTP gateway.
- [ ] **Step 4: Run** focused tests and `python -m pytest tests/test_gateway.py tests/test_tms_gateway.py tests/test_tms_mcp_protocol.py -q`.
- [ ] **Step 5: Run** type/lint checks.
- [ ] **Step 6: Commit** `feat: expose local TMS MCP tools`.

### Task 8: Synthetic ChatGPT transport and XLSX handoff feasibility gate (Phase D)

**Files:**
- Modify only if supported without publishing a server: `docs/specs/EM-003-acceptance.md`, `STATUS.md`, `HANDOFF.md`.
- No Site deployment or cloud service is in scope.

- [ ] **Step 1: Verify whether an authenticated local-MCP route is available to ChatGPT without a public listener or hosted data copy; document the concrete route and its trust boundary before configuring anything.**
- [ ] **Step 2: If such a route exists, use only a synthetic DB to call one read tool and generate/download a synthetic XLSX; independently compare the returned file's hash and read a cell.**
- [ ] **Step 3: If the platform requires a hosted route or cannot return the binary resource, record the limitation and retain the local CLI/MCP workflow; do not deploy, expose data or claim ChatGPT availability.**
- [ ] **Step 4: Update the acceptance matrix with observed tool invocation, transport authentication and binary transfer evidence or the exact external blocker.**
- [ ] **Step 5: Commit** `docs: record EM-003 ChatGPT transport gate`.

### Task 9: TMS history and work analytics (Phase E)

**Files:**
- Create: `src/easy_mail/tms/analytics.py`
- Modify: `src/easy_mail/tms/repository.py`
- Test: `tests/test_tms_analytics.py`

**Interfaces:**
- `daily_summary(day: date) -> DailySummary`.
- `time_totals(start: date, end: date, group_by: Grouping) -> list[TimeTotal]`.
- `search_history(query: str, start: date | None, end: date | None, limit: int) -> list[HistoryMatch]`.
- `project_statistics(project_code: str, start: date, end: date) -> ProjectStatistics`.
- `task_history(identifier: str, start: date | None, end: date | None, limit: int) -> list[HistoryMatch]` and `missing_report_dates(start: date, end: date) -> list[date]`.
- `find_similar_work(description: str, limit: int) -> list[HistoryMatch]` uses transparent normalized token overlap for retrieval only; it does not resolve or assign codes.

- [ ] **Step 1: Write failing tests** named `test_totals_include_selected_revision_only`, `test_unresolved_date_is_reported_as_missing_not_zero_work`, `test_date_windows_and_grouping_use_work_date`, `test_project_statistics_group_by_project_gt_and_inc`, `test_task_history_is_bounded`, `test_similar_work_search_only_ranks_candidates`, `test_duplicate_rows_are_flagged_without_deletion`, and `test_outputs_label_hours_as_submitted_records`.
- [ ] **Step 2: Run** `python -m pytest tests/test_tms_analytics.py -q` and confirm failures.
- [ ] **Step 3: Implement** bounded aggregate/history queries with deterministic sort and selected-revision filtering.
- [ ] **Step 4: Run** focused tests for day/week/month/quarter boundaries and multiple revisions.
- [ ] **Step 5: Run** type/lint checks.
- [ ] **Step 6: Commit** `feat: add local TMS analytics`.

### Task 10: Integrated acceptance, CI and handoff (Phase E)

**Files:**
- Modify: `README.md`, `STATUS.md`, `HANDOFF.md`, `docs/specs/EM-003-acceptance.md`, `docs/security.md`.
- Modify: `.github/workflows/ci.yml` only if new synthetic checks or dependency audit requirements are absent.

- [ ] **Step 1: Write/complete integration tests** covering import→resolve→parse→validate→generate→re-read with synthetic inputs and selected report revisions.
- [ ] **Step 2: Run** `python scripts/check.py`; expected pytest, Ruff and strict MyPy pass. Run `node --test tests/worker.test.mjs` and `node scripts/build.mjs` from `sites/easy-mail-readonly-mcp` to guard the existing Site.
- [ ] **Step 3: Review repository and generated artifacts** to confirm no real reports, mailbox values, task descriptions, secret values or template were staged; confirm current Site deployment is untouched.
- [ ] **Step 4: Update** acceptance evidence with only synthetic checks and any explicitly authorized live gates. Mark EM-003 incomplete if the actual ChatGPT artifact path or required template gate is not proven.
- [ ] **Step 5: Verify** `git diff --check`, clean test output, branch/SHA and GitHub Actions matrix on Ubuntu 3.12/3.13 and Windows 3.13.
- [ ] **Step 6: Commit** `docs: close EM-003 acceptance` only when all required release gates have evidence; otherwise hand off the specific remaining blocker without claiming completion.

---

## Plan self-review

- **Coverage:** Tasks 1–3 cover import/model/provenance/dry-run and selected message source; Tasks 4–5 cover knowledge base, mapping audit, resolver and natural-language report; Task 6 covers validated XLSX output; Tasks 7–8 cover MCP/artifact/ChatGPT feasibility; Task 9 covers analytics; Task 10 covers CI and handoff.
- **Review focus tests:** corporate data leakage is covered by Tasks 3 and 8; archive resource abuse by Task 2; duplicate revisions by Tasks 1 and 7; code namespace collisions by Task 4; formula injection and template integrity by Task 6.
- **Types and boundaries:** importer returns `ImportPreview` consumed by repository commit; resolver/parser return typed proposals consumed by validator and generator; gateway exposes read/prepare/export only. CLI alone imports/commits and confirms mappings.
- **Limitations:** no real employer template, authorization, encrypted-volume evidence, or ChatGPT local transport is supplied. These are explicit gates, not assumptions for synthetic implementation.
