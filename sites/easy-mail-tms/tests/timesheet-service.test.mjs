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

after(async () => {
  await server.close();
});

function makeService() {
  return new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
}

function newOwner() {
  return `synthetic-${crypto.randomUUID()}`;
}

function addInput(ownerId, overrides = {}) {
  return {
    ownerId,
    employeeId: "SYN-001",
    workDate: "2026-12-10",
    entry: {
      projectCode: "DEMO-ALPHA",
      activityTaskCode: "GT-SYN-101",
      clientTaskCode: "INC-SYN-901",
      taskName: "Synthetic API work",
      workDescription: "Implemented a sample endpoint",
      durationHundredths: 225,
    },
    idempotencyKey: crypto.randomUUID(),
    expectedTimesheetVersion: 1,
    ...overrides,
  };
}

test("a daily sheet is lazily created once and a draft persists across service instances", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const first = await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-10");
  const second = await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-10");
  assert.equal(first.id, second.id);

  await db.prepare(
    "INSERT INTO work_calendars(owner_id, employee_id, weekday, planned_hundredths) VALUES (?, ?, 4, 800)",
  ).bind(ownerId, "SYN-001").run();

  const result = await service.addDraftEntry(addInput(ownerId));
  const reloaded = await makeService().getTimesheet(ownerId, "SYN-001", "2026-12-10");

  assert.equal(reloaded.entries.length, 1);
  assert.equal(reloaded.entries[0].id, result.entry.id);
  assert.equal(result.dailySummary.added_hours, 2.25);
  assert.equal(result.dailySummary.confirmed_hours, 0);
  assert.equal(result.dailySummary.draft_hours, 2.25);
  assert.equal(result.dailySummary.daily_norm_hours, 8);
  assert.equal(result.dailySummary.remaining_to_norm_hours, 5.75);
  assert.equal(result.dailySummary.timesheet_url, "https://tms.example.test/workspace?date=2026-12-10");
});

test("mutation response returns the committed payload even if a later concurrent write changes the row", async () => {
  const service = makeService();
  const ownerId = newOwner();
  await db.prepare(
    `CREATE TRIGGER synthetic_after_insert_race AFTER INSERT ON timesheet_entries
     WHEN NEW.task_name = 'race-trigger'
     BEGIN UPDATE timesheet_entries SET work_description = 'later concurrent value', version = version + 1 WHERE id = NEW.id; END`,
  ).run();
  try {
    const result = await service.addDraftEntry(addInput(ownerId, {
      entry: { ...addInput(ownerId).entry, taskName: "race-trigger", workDescription: "committed payload" },
    }));
    assert.equal(result.entry.workDescription, "committed payload");
    const current = await db.prepare("SELECT work_description, version FROM timesheet_entries WHERE id = ?").bind(result.entry.id).first();
    assert.equal(current.work_description, "later concurrent value");
    assert.equal(current.version, 2);
  } finally {
    await db.prepare("DROP TRIGGER synthetic_after_insert_race").run();
  }
});

test("daily summary counts active states separately and leaves an unconfigured norm unknown", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const sheet = await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-11");
  const rows = [
    ["draft-a", 125, "draft"],
    ["confirmed-a", 200, "confirmed"],
    ["voided-a", 700, "voided"],
  ];
  for (const [id, hours, state] of rows) {
    await db.prepare(
      "INSERT INTO timesheet_entries(id, owner_id, timesheet_id, task_name, work_description, duration_hundredths, state, created_at, updated_at) VALUES (?, ?, ?, 'Synthetic task', 'Synthetic description', ?, ?, 'now', 'now')",
    ).bind(id, ownerId, sheet.id, hours, state).run();
  }

  const summary = await service.getDailySummary(ownerId, "SYN-001", "2026-12-11");
  assert.equal(summary.added_hours, 3.25);
  assert.equal(summary.confirmed_hours, 2);
  assert.equal(summary.draft_hours, 1.25);
  assert.equal(summary.daily_norm_hours, null);
  assert.equal(summary.remaining_to_norm_hours, null);
  assert.equal(summary.norm_status, "not_configured");
});

test("daily summary retains a negative remaining value when entries exceed the configured norm", async () => {
  const ownerId = `over-norm-${crypto.randomUUID()}`;
  const service = new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
  await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-10");
  await db.prepare("INSERT INTO work_calendars(owner_id, employee_id, weekday, planned_hundredths) VALUES (?, 'SYN-001', 4, 800)").bind(ownerId).run();
  const result = await service.addDraftEntry(addInput(ownerId, {
    entry: { ...addInput(ownerId).entry, durationHundredths: 1000 },
  }));
  assert.equal(result.dailySummary.added_hours, 10);
  assert.equal(result.dailySummary.remaining_to_norm_hours, -2);
});

test("same idempotency key replays the original mutation and changed payload conflicts", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const input = addInput(ownerId);
  const first = await service.addDraftEntry(input);
  const replay = await service.addDraftEntry(input);
  assert.equal(replay.entry.id, first.entry.id);
  assert.equal(replay.idempotentReplay, true);

  const changed = {
    ...input,
    entry: { ...input.entry, durationHundredths: 250 },
  };
  await assert.rejects(service.addDraftEntry(changed), { code: "idempotency_conflict" });

  const count = await db.prepare(
    "SELECT COUNT(*) AS count FROM timesheet_entries WHERE owner_id = ?",
  ).bind(ownerId).first();
  assert.equal(count.count, 1);
});

test("stale concurrent sheet version is rejected without adding an entry", async () => {
  const service = makeService();
  const ownerId = newOwner();
  await service.addDraftEntry(addInput(ownerId));

  await assert.rejects(
    service.addDraftEntry(addInput(ownerId, { expectedTimesheetVersion: 1 })),
    { code: "version_conflict" },
  );

  const sheet = await service.getTimesheet(ownerId, "SYN-001", "2026-12-10");
  assert.equal(sheet.version, 2);
  assert.equal(sheet.entries.length, 1);
});

test("one synthetic owner cannot read another owner's timesheet", async () => {
  const service = makeService();
  const ownerId = newOwner();
  await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-10");

  assert.equal(await service.getTimesheet(newOwner(), "SYN-001", "2026-12-10"), null);
});

test("calendar-invalid dates are rejected rather than normalized by JavaScript", async () => {
  await assert.rejects(
    makeService().ensureTimesheet(newOwner(), "SYN-001", "2026-02-31"),
    { code: "invalid_work_date" },
  );
});

test("editing a confirmed draft source clears approval and increments both versions", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const sheet = await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-10");
  await db.prepare(
    "INSERT INTO timesheet_entries(id, owner_id, timesheet_id, task_name, work_description, duration_hundredths, state, version, confirmation_digest, created_at, updated_at) VALUES ('confirmed-entry', ?, ?, 'Old task', 'Old description', 125, 'confirmed', 1, 'old-digest', 'now', 'now')",
  ).bind(ownerId, sheet.id).run();

  const result = await service.updateDraftEntry({
    ownerId,
    employeeId: "SYN-001",
    workDate: "2026-12-10",
    entryId: "confirmed-entry",
    expectedEntryVersion: 1,
    expectedTimesheetVersion: 1,
    idempotencyKey: crypto.randomUUID(),
    entry: {
      projectCode: "DEMO-ALPHA",
      activityTaskCode: "GT-SYN-102",
      clientTaskCode: null,
      taskName: "Updated task",
      workDescription: "Updated synthetic description",
      durationHundredths: 175,
    },
  });

  assert.equal(result.entry.state, "draft");
  assert.equal(result.entry.version, 2);
  assert.equal(result.entry.confirmationDigest, null);
  assert.equal(result.dailySummary.timesheet_version, 2);
  assert.equal(result.dailySummary.draft_hours, 1.75);
});

test("simultaneous writes with one expected version cannot lose an update", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const first = addInput(ownerId);
  const second = addInput(ownerId, { entry: { ...first.entry, taskName: "Another synthetic task" } });
  const results = await Promise.allSettled([
    service.addDraftEntry(first),
    service.addDraftEntry(second),
  ]);

  assert.equal(results.filter((result) => result.status === "fulfilled").length, 1);
  assert.equal(results.filter((result) => result.status === "rejected" && result.reason.code === "version_conflict").length, 1);
  const sheet = await service.getTimesheet(ownerId, "SYN-001", "2026-12-10");
  assert.equal(sheet.version, 2);
  assert.equal(sheet.entries.length, 1);
});

test("stale entry version with current sheet version rejects without changing content, sheet, or audit", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const created = await service.addDraftEntry(addInput(ownerId));
  await db.prepare("UPDATE timesheet_entries SET version = 2 WHERE id = ?").bind(created.entry.id).run();
  await db.prepare("UPDATE daily_timesheets SET version = 3 WHERE id = ?").bind(created.entry.timesheetId).run();
  const auditBefore = await db.prepare("SELECT COUNT(*) AS count FROM audit_events WHERE owner_id = ?").bind(ownerId).first();

  const conflict = await service.updateDraftEntry({
    ownerId,
    employeeId: "SYN-001",
    workDate: "2026-12-10",
    entryId: created.entry.id,
    expectedEntryVersion: 1,
    expectedTimesheetVersion: 3,
    idempotencyKey: `stale-entry-${crypto.randomUUID()}`,
    entry: { ...created.entry, taskName: "Must not be written" },
  }).then(() => assert.fail("stale entry version should conflict"), (error) => error);
  assert.equal(conflict.code, "version_conflict");
  assert.equal(conflict.details.currentEntry.version, 2);
  assert.equal(conflict.details.currentEntry.taskName, "Synthetic API work");

  const saved = await db.prepare("SELECT task_name, version FROM timesheet_entries WHERE id = ?").bind(created.entry.id).first();
  const sheet = await db.prepare("SELECT version FROM daily_timesheets WHERE id = ?").bind(created.entry.timesheetId).first();
  const auditAfter = await db.prepare("SELECT COUNT(*) AS count FROM audit_events WHERE owner_id = ?").bind(ownerId).first();
  assert.deepEqual(saved, { task_name: "Synthetic API work", version: 2 });
  assert.equal(sheet.version, 3);
  assert.equal(auditAfter.count, auditBefore.count);
});

test("stale aggregate version with current entry version rejects without an audit or version increment", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const created = await service.addDraftEntry(addInput(ownerId));
  const auditBefore = await db.prepare("SELECT COUNT(*) AS count FROM audit_events WHERE owner_id = ?").bind(ownerId).first();
  await assert.rejects(service.updateDraftEntry({
    ownerId,
    employeeId: "SYN-001",
    workDate: "2026-12-10",
    entryId: created.entry.id,
    expectedEntryVersion: 1,
    expectedTimesheetVersion: 1,
    idempotencyKey: `stale-sheet-${crypto.randomUUID()}`,
    entry: { ...created.entry, taskName: "Must not be written" },
  }), { code: "version_conflict" });
  const saved = await db.prepare("SELECT task_name, version FROM timesheet_entries WHERE id = ?").bind(created.entry.id).first();
  const sheet = await db.prepare("SELECT version FROM daily_timesheets WHERE id = ?").bind(created.entry.timesheetId).first();
  const auditAfter = await db.prepare("SELECT COUNT(*) AS count FROM audit_events WHERE owner_id = ?").bind(ownerId).first();
  assert.equal(saved.task_name, "Synthetic API work");
  assert.equal(saved.version, 1);
  assert.equal(sheet.version, 2);
  assert.equal(auditAfter.count, auditBefore.count);
});

test("simultaneous updates of one entry produce one consistent persisted result and one audit", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const created = await service.addDraftEntry(addInput(ownerId));
  const update = (taskName, key) => service.updateDraftEntry({
    ownerId,
    employeeId: "SYN-001",
    workDate: "2026-12-10",
    entryId: created.entry.id,
    expectedEntryVersion: 1,
    expectedTimesheetVersion: 2,
    idempotencyKey: key,
    entry: { ...created.entry, taskName },
  });
  const results = await Promise.allSettled([
    update("Concurrent update A", `update-a-${crypto.randomUUID()}`),
    update("Concurrent update B", `update-b-${crypto.randomUUID()}`),
  ]);
  assert.equal(results.filter((item) => item.status === "fulfilled").length, 1);
  assert.equal(results.filter((item) => item.status === "rejected" && item.reason.code === "version_conflict").length, 1);
  const returned = results.find((item) => item.status === "fulfilled").value.entry;
  const saved = await db.prepare("SELECT task_name, version FROM timesheet_entries WHERE id = ?").bind(created.entry.id).first();
  const sheet = await db.prepare("SELECT version FROM daily_timesheets WHERE id = ?").bind(created.entry.timesheetId).first();
  const audit = await db.prepare("SELECT COUNT(*) AS count FROM audit_events WHERE owner_id = ? AND action = 'entry_updated'").bind(ownerId).first();
  assert.equal(returned.taskName, saved.task_name);
  assert.equal(returned.version, saved.version);
  assert.equal(saved.version, 2);
  assert.equal(sheet.version, 3);
  assert.equal(audit.count, 1);
});

test("concurrent identical idempotency keys replay once; changed-payload reuse conflicts", async () => {
  const service = makeService();
  const ownerId = newOwner();
  const identical = addInput(ownerId, { idempotencyKey: `same-key-${crypto.randomUUID()}` });
  const duplicateResults = await Promise.all([
    service.addDraftEntry(identical),
    service.addDraftEntry(identical),
  ]);
  assert.equal(duplicateResults[0].entry.id, duplicateResults[1].entry.id);
  assert.equal(duplicateResults.filter((item) => item.idempotentReplay).length, 1);

  const changedOwner = newOwner();
  const changed = addInput(changedOwner, { idempotencyKey: `changed-key-${crypto.randomUUID()}` });
  const changedResults = await Promise.allSettled([
    service.addDraftEntry(changed),
    service.addDraftEntry({ ...changed, entry: { ...changed.entry, workDescription: "Different content" } }),
  ]);
  assert.equal(changedResults.filter((item) => item.status === "fulfilled").length, 1);
  assert.equal(changedResults.filter((item) => item.status === "rejected" && item.reason.code === "idempotency_conflict").length, 1);
});
