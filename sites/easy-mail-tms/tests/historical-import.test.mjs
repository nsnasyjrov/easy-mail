import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createTestHarness } from "wrangler";
import { zipSync } from "fflate";
import { parseHistoricalWorkbook, previewHistoricalImport, applyHistoricalImport } from "../src/historical-import.mjs";
import { TmsService } from "../src/service.mjs";

const server = createTestHarness({ workers: [{ configPath: "./wrangler.toml" }] });
const worker = server.getWorker();
let db;

before(async () => {
  await server.listen();
  await worker.applyD1Migrations("DB");
  db = (await worker.getEnv()).DB;
});

after(async () => server.close());

test("historical XLSX preview is bounded, read-only and reports source digest plus exact code observations", async () => {
  const ownerId = `history-import-${crypto.randomUUID()}`;
  await db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-HIST-P', 'Synthetic history project', 1)").bind(ownerId).run();
  const service = new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
  const draft = await service.addDraftEntry({
    ownerId, employeeId: "SYN-001", workDate: "2026-12-10", idempotencyKey: `historical-source-${crypto.randomUUID()}`,
    expectedTimesheetVersion: 1,
    entry: { projectCode: "SYN-HIST-P", activityTaskCode: "GT-HIST-1", clientTaskCode: "INC-HIST-1", taskName: "Synthetic import", workDescription: "Synthetic row for import parser", durationHundredths: 175 },
  });
  await db.prepare("UPDATE timesheet_entries SET state = 'confirmed', confirmation_digest = 'synthetic-import-source' WHERE id = ?").bind(draft.entry.id).run();
  const source = await server.fetch("https://tms.example.test/api/export?date=2026-12-10", { headers: { "oai-authenticated-user-id": ownerId } });
  const bytes = Buffer.from(await source.arrayBuffer());
  const preview = await server.fetch("https://tms.example.test/api/history-import/preview", {
    method: "POST",
    headers: { "content-type": "application/json", "oai-authenticated-user-id": ownerId, origin: "https://tms.example.test", "x-easy-mail-workspace": "1" },
    body: JSON.stringify({ source_name: "synthetic-history.xlsx", archive_base64: bytes.toString("base64") }),
  });
  assert.equal(preview.status, 200);
  const result = await preview.json();
  assert.match(result.file_sha256, /^[a-f0-9]{64}$/);
  assert.equal(result.work_date, "2026-12-10");
  assert.equal(result.rows.length, 1);
  assert.deepEqual(result.rows[0], {
    source_row: 12, project_code: "SYN-HIST-P", activity_task_code: "GT-HIST-1",
    client_task_code: "INC-HIST-1", work_date: "2026-12-10", hours_hundredths: 175,
  });
  const imports = await db.prepare("SELECT COUNT(*) AS count FROM historical_imports WHERE owner_id = ?").bind(ownerId).first();
  assert.equal(imports.count, 0);
  const imported = await server.fetch("https://tms.example.test/api/history-import/apply", {
    method: "POST",
    headers: { "content-type": "application/json", "oai-authenticated-user-id": ownerId, origin: "https://tms.example.test", "x-easy-mail-workspace": "1" },
    body: JSON.stringify({ source_name: result.source_name, archive_base64: bytes.toString("base64"), preview_id: result.preview_id, revision_action: "keep_both" }),
  });
  assert.equal(imported.status, 201);
  const importedResult = await imported.json();
  assert.equal(importedResult.observations_added, 1);
  const observations = await db.prepare("SELECT project_code, activity_task_code, client_task_code, provenance FROM knowledge_observations WHERE owner_id = ? AND source_sha256 = ?").bind(ownerId, result.file_sha256).all();
  assert.deepEqual(observations.results, [{ project_code: "SYN-HIST-P", activity_task_code: "GT-HIST-1", client_task_code: "INC-HIST-1", provenance: "synthetic-history.xlsx" }]);
  const duplicate = await previewHistoricalImport(db, ownerId, "same-again.xlsx", bytes.toString("base64"));
  assert.equal(duplicate.duplicate, true);
  assert.equal(duplicate.preview_id, null);
  const second = await service.addDraftEntry({ ownerId, employeeId: "SYN-001", workDate: "2026-12-10", idempotencyKey: `historical-second-${crypto.randomUUID()}`,
    expectedTimesheetVersion: 2,
    entry: { projectCode: "SYN-HIST-P", activityTaskCode: "GT-HIST-2", clientTaskCode: "INC-HIST-2", taskName: "Second synthetic row", workDescription: "Second synthetic source", durationHundredths: 50 } });
  await db.prepare("UPDATE timesheet_entries SET state = 'confirmed', confirmation_digest = 'synthetic-import-source-2' WHERE id = ?").bind(second.entry.id).run();
  const revisedResponse = await server.fetch("https://tms.example.test/api/export?date=2026-12-10", { headers: { "oai-authenticated-user-id": ownerId } });
  const revisedBytes = Buffer.from(await revisedResponse.arrayBuffer()).toString("base64");
  const revisedPreview = await previewHistoricalImport(db, ownerId, "synthetic-history-revision.xlsx", revisedBytes);
  assert.equal(revisedPreview.revision_conflicts.length, 1);
  await assert.rejects(applyHistoricalImport(db, ownerId, "synthetic-history-revision.xlsx", revisedBytes, revisedPreview.preview_id), { code: "history_import_revision_choice_required" });
  const revised = await applyHistoricalImport(db, ownerId, "synthetic-history-revision.xlsx", revisedBytes, revisedPreview.preview_id, "keep_both");
  assert.equal(revised.observations_added, 2);
  const importCount = await db.prepare("SELECT COUNT(*) AS count FROM historical_imports WHERE owner_id = ? AND status = 'current'").bind(ownerId).first();
  assert.equal(importCount.count, 2);
});

test("ODS parsing supports exact legacy headers and ISO date values without persisting descriptions", async () => {
  const cells = Array.from({ length: 11 }, () => "<table:table-cell/>");
  const headers = Array.from({ length: 11 }, () => "");
  headers[2] = "Код проекта"; headers[3] = "Дата"; headers[4] = "Описание работы";
  headers[5] = "Номер задачи (вид деятельности)"; headers[7] = "Часы"; headers[10] = "Задача клиента";
  for (const [index, value] of headers.entries()) if (value) cells[index] = `<table:table-cell office:value-type="string"><text:p>${value}</text:p></table:table-cell>`;
  const data = [...Array(11)].map(() => "<table:table-cell/>");
  data[2] = '<table:table-cell office:value-type="string"><text:p>SYN-ODS-P</text:p></table:table-cell>';
  data[3] = '<table:table-cell office:value-type="date" office:date-value="2026-12-09"/>';
  data[4] = '<table:table-cell office:value-type="string"><text:p>DO NOT STORE THIS DESCRIPTION</text:p></table:table-cell>';
  data[5] = '<table:table-cell office:value-type="string"><text:p>SYN-ODS-GT</text:p></table:table-cell>';
  data[7] = '<table:table-cell office:value-type="float" office:value="1.25"/>';
  data[10] = '<table:table-cell office:value-type="string"><text:p>SYN-ODS-INC</text:p></table:table-cell>';
  const content = `<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet><table:table>${Array.from({ length: 10 }, () => "<table:table-row/>").join("")}<table:table-row>${cells.join("")}</table:table-row><table:table-row>${data.join("")}</table:table-row></table:table></office:spreadsheet></office:body></office:document-content>`;
  const archive = zipSync({ mimetype: new TextEncoder().encode("application/vnd.oasis.opendocument.spreadsheet"), "content.xml": new TextEncoder().encode(content) }, { level: 0 });
  const parsed = await parseHistoricalWorkbook(Buffer.from(archive).toString("base64"));
  assert.equal(parsed.reportDate, "2026-12-09");
  assert.deepEqual(parsed.rows[0], { source_row: 12, project_code: "SYN-ODS-P", activity_task_code: "SYN-ODS-GT", client_task_code: "SYN-ODS-INC", work_date: "2026-12-09", hours_hundredths: 125 });
  assert.equal(JSON.stringify(parsed).includes("DO NOT STORE"), false);
});

test("expired, tampered, and revision-changed previews fail closed without partial writes", async () => {
  const ownerId = `history-expire-${crypto.randomUUID()}`;
  const service = new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
  await db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-EXP-P', 'Synthetic expiry', 1)").bind(ownerId).run();
  const draft = await service.addDraftEntry({ ownerId, employeeId: "SYN-001", workDate: "2026-12-11", idempotencyKey: `expire-${crypto.randomUUID()}`, expectedTimesheetVersion: 1,
    entry: { projectCode: "SYN-EXP-P", taskName: "Synthetic source", workDescription: "Synthetic only", durationHundredths: 100 } });
  await db.prepare("UPDATE timesheet_entries SET state = 'confirmed', confirmation_digest = 'synthetic' WHERE id = ?").bind(draft.entry.id).run();
  const response = await server.fetch("https://tms.example.test/api/export?date=2026-12-11", { headers: { "oai-authenticated-user-id": ownerId } });
  const archive = Buffer.from(await response.arrayBuffer()).toString("base64");
  await assert.rejects(parseHistoricalWorkbook("not-an-archive"), { code: "history_import_invalid_archive" });
  const changedPreview = await previewHistoricalImport(db, ownerId, "revision-check.xlsx", archive);
  await db.prepare("INSERT INTO historical_imports(id, owner_id, file_sha256, report_date, source_name, row_count, status, created_at) VALUES (?, ?, ?, '2026-12-11', 'synthetic-other.xlsx', 1, 'current', 'now')")
    .bind(crypto.randomUUID(), ownerId, "d".repeat(64)).run();
  await assert.rejects(applyHistoricalImport(db, ownerId, "revision-check.xlsx", archive, changedPreview.preview_id, "keep_both"), { code: "history_import_revision_changed" });
  const preview = await previewHistoricalImport(db, ownerId, "expiry.xlsx", archive);
  await db.prepare("UPDATE history_import_previews SET expires_at = '2000-01-01T00:00:00.000Z' WHERE id = ?").bind(preview.preview_id).run();
  await assert.rejects(applyHistoricalImport(db, ownerId, "expiry.xlsx", archive, preview.preview_id, "keep_both"), { code: "history_import_preview_expired" });
  await assert.rejects(applyHistoricalImport(db, ownerId, "expiry.xlsx", archive, crypto.randomUUID(), "keep_both"), { code: "history_import_preview_expired" });
  const count = await db.prepare("SELECT COUNT(*) AS count FROM historical_imports WHERE owner_id = ? AND file_sha256 = ?").bind(ownerId, changedPreview.file_sha256).first();
  assert.equal(count.count, 0);
});
