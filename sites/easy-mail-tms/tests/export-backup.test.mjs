import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createTestHarness } from "wrangler";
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

async function addEntry(ownerId, taskName, state = "draft") {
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
      workDescription: "Синтетическое описание =1+1",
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
  assert.match(contents.get("xl/workbook.xml"), /<sheet name="2026-12-10"/);
  assert.match(worksheet, /<c r="E2" t="inlineStr"><is><t xml:space="preserve">Confirmed synthetic<\/t>/);
  assert.match(worksheet, /<c r="F2" t="inlineStr"><is><t xml:space="preserve">Синтетическое описание =1\+1<\/t>/);
  assert.doesNotMatch(worksheet, /Draft must be excluded/);
  assert.ok(response.headers.get("x-timesheet-sha256"));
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
