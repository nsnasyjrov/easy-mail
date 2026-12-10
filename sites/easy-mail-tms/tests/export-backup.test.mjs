import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { after, before, test } from "node:test";
import { createTestHarness } from "wrangler";
import { TmsService } from "../src/service.mjs";

const server = createTestHarness({ workers: [{ configPath: "./wrangler.toml" }] });
const worker = server.getWorker();
const localPython = fileURLToPath(new URL("../../../.venv/Scripts/python.exe", import.meta.url));
const pythonExecutable = process.env.PYTHON || (existsSync(localPython) ? localPython : "python");
let db;

before(async () => {
  await server.listen();
  await worker.applyD1Migrations("DB");
  db = (await worker.getEnv()).DB;
});

after(async () => server.close());

async function addEntry(ownerId, taskName, state = "draft", workDescription = "Синтетическое описание =1+1") {
  await db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'DEMO-ALPHA', 'Synthetic Alpha', 1) ON CONFLICT(owner_id, project_code) DO NOTHING").bind(ownerId).run();
  const service = new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
  const sheet = await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-10");
  const result = await service.addDraftEntry({
    ownerId,
    employeeId: "SYN-001",
    workDate: "2026-12-10",
    idempotencyKey: `export-test-${crypto.randomUUID()}`,
    expectedTimesheetVersion: sheet.version,
    entry: {
      projectCode: "DEMO-ALPHA",
      activityTaskCode: "GT-SYN-101",
      clientTaskCode: "INC-SYN-901",
      taskName,
      workDescription,
      durationHundredths: 175,
    },
  });
  if (state === "confirmed") {
    await db.prepare("UPDATE timesheet_entries SET state = 'confirmed', confirmation_digest = 'synthetic-approval' WHERE id = ?").bind(result.entry.id).run();
  }
  return result.entry;
}

function identityHeaders(ownerId, extra = {}) {
  return { "oai-authenticated-user-id": ownerId, ...extra };
}

test("date XLSX contains only confirmed entries and text stays a text cell", async () => {
  const ownerId = `export-${crypto.randomUUID()}`;
  await db.prepare("INSERT INTO tms_user_settings(owner_id, nickname, theme, updated_at) VALUES (?, 'Synthetic Nick', 'light', 'now')").bind(ownerId).run();
  await addEntry(ownerId, "Confirmed synthetic", "confirmed");
  await addEntry(ownerId, "Draft must be excluded");
  const response = await server.fetch("https://tms.example.test/api/export?date=2026-12-10", {
    headers: identityHeaders(ownerId),
  });
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type"), /spreadsheetml\.sheet/);
  const contents = unzipStored(new Uint8Array(await response.arrayBuffer()));
  assert.ok(contents.has("[Content_Types].xml"));
  const worksheet = contents.get("xl/worksheets/sheet1.xml");
  assert.match(contents.get("xl/workbook.xml"), /<sheet name="TMS"/);
  assert.match(contents.get("xl/workbook.xml"), /<calcPr calcMode="auto"\/>/);
  assert.match(worksheet, /<c r="C3"[^>]*>.*РЕГИСТРАЦИЯ ВРЕМЕНИ ПО ПРОЕКТУ/);
  assert.match(worksheet, /<c r="H10" s="2"><f>SUM\(H12:H12\)<\/f><v>1\.75<\/v><\/c>/);
  assert.match(worksheet, /<row r="4"[^>]*hidden="1"/);
  assert.match(worksheet, /<row r="6"[^>]*hidden="1"/);
  assert.match(worksheet, /<row r="7"[^>]*hidden="1"/);
  assert.match(worksheet, /<cols>.*<col min="1" max="1"[^>]*hidden="1".*<col min="2" max="2"[^>]*hidden="1"/);
  assert.match(worksheet, /Код проекта/);
  assert.match(worksheet, /Задача клиента/);
  assert.match(worksheet, /<c r="C12"[^>]*>.*DEMO-ALPHA/);
  assert.match(worksheet, /<c r="D12"[^>]*>.*10\.12\.2026/);
  assert.match(worksheet, /<c r="E12"[^>]*>.*Синтетическое описание =1\+1/);
  assert.match(worksheet, /<c r="F12"[^>]*>.*GT-SYN-101/);
  assert.match(worksheet, /<c r="H12" s="2"><v>1\.75<\/v>/);
  assert.match(worksheet, /<c r="I12"[^>]*>.*Synthetic Nick/);
  assert.doesNotMatch(worksheet, /Draft must be excluded/);
  assert.ok(contents.has("xl/styles.xml"));
  assert.match(contents.get("xl/styles.xml"), /FFCCFFCC/);
  assert.ok(response.headers.get("x-timesheet-sha256"));
  assert.match(decodeURIComponent(response.headers.get("content-disposition")), /TMS Synthetic Nick 10\.12\.2026\.xlsx/);
});

test("date XLSX rejects confirmed entries with unresolved mandatory project codes", async () => {
  const ownerId = `export-unresolved-${crypto.randomUUID()}`;
  const service = new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
  const sheet = await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-10");
  await db.prepare(
    `INSERT INTO timesheet_entries(id, owner_id, timesheet_id, project_code, task_name, work_description, duration_hundredths, state, version, confirmation_digest, created_at, updated_at)
     VALUES ('unresolved-export-row', ?, ?, 'MISSING-PROJECT', 'Synthetic', 'Synthetic description', 100, 'confirmed', 1, 'synthetic', 'now', 'now')`,
  ).bind(ownerId, sheet.id).run();
  const response = await server.fetch("https://tms.example.test/api/export?date=2026-12-10", { headers: identityHeaders(ownerId) });
  assert.equal(response.status, 409);
  assert.equal((await response.json()).error.code, "unresolved_required_field");
});

test("generated XLSX opens in an independent reader with relationships, formula cache, styles and an empty report", async () => {
  const ownerId = `xlsx-reader-${crypto.randomUUID()}`;
  await db.prepare("INSERT INTO tms_user_settings(owner_id, nickname, theme, updated_at) VALUES (?, 'Имя/Ник', 'light', 'now')").bind(ownerId).run();
  await addEntry(ownerId, "Independent reader synthetic", "confirmed");
  await addEntry(ownerId, "Control character sanitization", "confirmed", "A\u0001B with emoji 😀");
  const filled = await server.fetch("https://tms.example.test/api/export?date=2026-12-10", { headers: identityHeaders(ownerId) });
  assert.equal(filled.status, 200);
  assert.match(decodeURIComponent(filled.headers.get("content-disposition")), /TMS ИмяНик 10\.12\.2026\.xlsx/);
  const script = `import json,sys\nfrom io import BytesIO\nfrom openpyxl import load_workbook\nb=BytesIO(sys.stdin.buffer.read())\nw=load_workbook(b,data_only=False)\nd=load_workbook(b,data_only=True)\ns=w['TMS']\nprint(json.dumps({'title':w.sheetnames,'formula':s['H10'].value,'cache':d['TMS']['H10'].value,'header':s['C11'].value,'header_style':s['C11'].style_id,'hidden_a':s.column_dimensions['A'].hidden,'hidden_row4':s.row_dimensions[4].hidden,'nick':s['I12'].value,'description':s['E13'].value}))`;
  const parsed = spawnSync(pythonExecutable, ["-c", script], { input: Buffer.from(await filled.arrayBuffer()), maxBuffer: 2_000_000 });
  assert.equal(parsed.status, 0, parsed.stderr.toString());
  const workbook = JSON.parse(parsed.stdout.toString());
  assert.deepEqual(workbook.title, ["TMS"]);
  assert.equal(workbook.formula, "=SUM(H12:H13)");
  assert.equal(workbook.cache, 3.5);
  assert.equal(workbook.header, "Код проекта");
  assert.ok(workbook.header_style > 0);
  assert.equal(workbook.hidden_a, true);
  assert.equal(workbook.hidden_row4, true);
  assert.equal(workbook.nick, "Имя/Ник");
  assert.equal(workbook.description, "AB with emoji 😀");

  const emptyOwner = `xlsx-empty-${crypto.randomUUID()}`;
  const empty = await server.fetch("https://tms.example.test/api/export?date=2026-12-10", { headers: identityHeaders(emptyOwner) });
  assert.equal(empty.status, 200);
  const emptyWorkbook = spawnSync(pythonExecutable, ["-c", script], { input: Buffer.from(await empty.arrayBuffer()), maxBuffer: 2_000_000 });
  assert.equal(emptyWorkbook.status, 0, emptyWorkbook.stderr.toString());
  const emptyParsed = JSON.parse(emptyWorkbook.stdout.toString());
  assert.equal(emptyParsed.formula, "=SUM(H12:H12)");
  assert.equal(emptyParsed.cache, 0);
});

function unzipStored(bytes) {
  assert.equal(bytes[0], 0x50);
  assert.equal(bytes[1], 0x4b);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const decoder = new TextDecoder();
  const files = new Map();
  let offset = 0;
  while (offset + 4 < bytes.length && view.getUint32(offset, true) === 0x04034b50) {
    const size = view.getUint32(offset + 18, true);
    const nameLength = view.getUint16(offset + 26, true);
    const extraLength = view.getUint16(offset + 28, true);
    const name = decoder.decode(bytes.subarray(offset + 30, offset + 30 + nameLength));
    const start = offset + 30 + nameLength + extraLength;
    files.set(name, decoder.decode(bytes.subarray(start, start + size)));
    offset = start + size;
  }
  assert.equal(view.getUint32(offset, true), 0x02014b50);
  assert.equal(view.getUint32(bytes.length - 22, true), 0x06054b50);
  return files;
}

test("backup restore validates digest and recreates entries as drafts", async () => {
  const ownerId = `backup-${crypto.randomUUID()}`;
  const original = await addEntry(ownerId, "Backup source", "confirmed");
  const backupResponse = await server.fetch("https://tms.example.test/api/backup?date=2026-12-10", {
    headers: identityHeaders(ownerId),
  });
  assert.equal(backupResponse.status, 200);
  const backup = await backupResponse.json();
  assert.equal(backup.entries.length, 1);
  assert.equal(backup.entries[0].state, "confirmed");

  const restoreResponse = await server.fetch("https://tms.example.test/api/restore", {
    method: "POST",
    headers: identityHeaders(ownerId, { "content-type": "application/json", origin: "https://tms.example.test", "x-easy-mail-workspace": "1" }),
    body: JSON.stringify({ backup }),
  });
  assert.equal(restoreResponse.status, 201);
  assert.equal((await restoreResponse.json()).restored_count, 1);
  const rows = await db.prepare("SELECT id, state, confirmation_digest, task_name FROM timesheet_entries WHERE owner_id = ? AND timesheet_id = ? ORDER BY created_at, id")
    .bind(ownerId, original.timesheetId).all();
  assert.deepEqual(rows.results.map((row) => row.state), ["confirmed", "draft"]);
  assert.equal(rows.results[1].confirmation_digest, null);
  assert.equal(rows.results[1].task_name, "Backup source");
  const replay = await server.fetch("https://tms.example.test/api/restore", {
    method: "POST",
    headers: identityHeaders(ownerId, { "content-type": "application/json", origin: "https://tms.example.test", "x-easy-mail-workspace": "1" }),
    body: JSON.stringify({ backup }),
  });
  assert.equal(replay.status, 409);
  const afterReplay = await db.prepare("SELECT COUNT(*) AS count FROM timesheet_entries WHERE owner_id = ? AND timesheet_id = ?").bind(ownerId, original.timesheetId).first();
  assert.equal(afterReplay.count, 2);
});

test("backup rejects changed contents, wrong owner and oversized input before insert", async () => {
  const ownerId = `backup-invalid-${crypto.randomUUID()}`;
  await addEntry(ownerId, "Protected entry", "confirmed");
  const backup = await (await server.fetch("https://tms.example.test/api/backup?date=2026-12-10", { headers: identityHeaders(ownerId) })).json();

  const tampered = structuredClone(backup);
  tampered.entries[0].taskName = "Changed after digest";
  const badDigest = await server.fetch("https://tms.example.test/api/restore", {
    method: "POST", headers: identityHeaders(ownerId, { "content-type": "application/json", origin: "https://tms.example.test", "x-easy-mail-workspace": "1" }), body: JSON.stringify({ backup: tampered }),
  });
  assert.equal(badDigest.status, 400);

  const wrongOwner = await server.fetch("https://tms.example.test/api/restore", {
    method: "POST", headers: identityHeaders(`other-${ownerId}`, { "content-type": "application/json", origin: "https://tms.example.test", "x-easy-mail-workspace": "1" }), body: JSON.stringify({ backup }),
  });
  assert.equal(wrongOwner.status, 403);

  const oversized = await server.fetch("https://tms.example.test/api/restore", {
    method: "POST", headers: identityHeaders(ownerId, { "content-type": "application/json", origin: "https://tms.example.test", "x-easy-mail-workspace": "1" }), body: JSON.stringify({ backup, padding: "x".repeat(700_000) }),
  });
  assert.equal(oversized.status, 413);
  const count = await db.prepare("SELECT COUNT(*) AS count FROM timesheet_entries WHERE owner_id = ?").bind(ownerId).first();
  assert.equal(count.count, 1);
});

test("restore failure after claim and version update leaves no partial restore or consumed claim", async () => {
  const ownerId = `backup-rollback-${crypto.randomUUID()}`;
  const original = await addEntry(ownerId, "Rollback source", "confirmed");
  const backup = await (await server.fetch("https://tms.example.test/api/backup?date=2026-12-10", { headers: identityHeaders(ownerId) })).json();
  await db.prepare(`CREATE TRIGGER synthetic_restore_failure BEFORE INSERT ON audit_events
    WHEN NEW.action = 'entry_restored_as_draft' BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END`).run();
  try {
    const response = await server.fetch("https://tms.example.test/api/restore", {
      method: "POST",
      headers: identityHeaders(ownerId, { "content-type": "application/json", origin: "https://tms.example.test", "x-easy-mail-workspace": "1" }),
      body: JSON.stringify({ backup }),
    });
    assert.equal(response.status, 500);
    const sheet = await db.prepare("SELECT version FROM daily_timesheets WHERE id = ?").bind(original.timesheetId).first();
    const entries = await db.prepare("SELECT COUNT(*) AS count FROM timesheet_entries WHERE owner_id = ? AND timesheet_id = ?").bind(ownerId, original.timesheetId).first();
    const claim = await db.prepare("SELECT COUNT(*) AS count FROM backup_restore_claims WHERE owner_id = ?").bind(ownerId).first();
    assert.equal(sheet.version, 2);
    assert.equal(entries.count, 1);
    assert.equal(claim.count, 0);
  } finally {
    await db.prepare("DROP TRIGGER synthetic_restore_failure").run();
  }
});
