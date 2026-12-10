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

async function addDraft(ownerId, date, version, taskName) {
  await db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'DEMO-ALPHA', 'Synthetic Alpha', 1) ON CONFLICT(owner_id, project_code) DO NOTHING").bind(ownerId).run();
  const service = new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
  return service.addDraftEntry({
    ownerId,
    employeeId: "SYN-001",
    workDate: date,
    idempotencyKey: `workspace-${crypto.randomUUID()}`,
    expectedTimesheetVersion: version,
    entry: {
      projectCode: "DEMO-ALPHA",
      activityTaskCode: "GT-SYN-101",
      clientTaskCode: "INC-SYN-901",
      taskName,
      workDescription: `${taskName} synthetic work detail`,
      durationHundredths: 125,
    },
  });
}

function identityHeaders(ownerId, extra = {}) {
  return {
    "oai-authenticated-user-id": ownerId,
    "content-type": "application/json",
    ...extra,
  };
}

async function challenge(ownerId, date, expectedTimesheetVersion, selections) {
  const response = await server.fetch(`https://tms.example.test/api/approval-challenges`, {
    method: "POST",
    headers: identityHeaders(ownerId, {
      origin: "https://tms.example.test",
      "x-easy-mail-workspace": "1",
    }),
    body: JSON.stringify({ work_date: date, expected_timesheet_version: expectedTimesheetVersion, selections }),
  });
  return { response, body: await response.json() };
}

async function approve(ownerId, token) {
  const response = await server.fetch("https://tms.example.test/api/approvals", {
    method: "POST",
    headers: identityHeaders(ownerId, {
      origin: "https://tms.example.test",
      "x-easy-mail-workspace": "1",
    }),
    body: JSON.stringify({ token }),
  });
  return { response, body: await response.json() };
}

test("Workspace returns every review field and applies an individual approval once", async () => {
  const ownerId = `workspace-owner-${crypto.randomUUID()}`;
  await addDraft(ownerId, "2026-12-10", 1, "One-row review");
  await addDraft(ownerId, "2026-12-10", 2, "Unselected row remains draft");
  const stateResponse = await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", {
    headers: { "oai-authenticated-user-id": ownerId },
  });
  assert.equal(stateResponse.status, 200);
  const state = await stateResponse.json();
  const entry = state.timesheet.entries[0];
  assert.equal(entry.taskName, "One-row review");
  assert.equal(entry.workDescription, "One-row review synthetic work detail");
  assert.equal(entry.durationHundredths, 125);
  assert.equal(entry.projectCode, "DEMO-ALPHA");
  assert.equal(entry.activityTaskCode, "GT-SYN-101");
  assert.equal(entry.clientTaskCode, "INC-SYN-901");
  assert.equal(typeof entry.payloadDigest, "string");

  const action = await challenge(ownerId, "2026-12-10", state.timesheet.version, [{ entryId: entry.id, version: entry.version, digest: entry.payloadDigest }]);
  assert.equal(action.response.status, 201);
  const result = await approve(ownerId, action.body.token);
  assert.equal(result.response.status, 200);
  assert.equal(result.body.approved_count, 1);

  const saved = await db.prepare("SELECT state, version, confirmation_digest FROM timesheet_entries WHERE id = ?").bind(entry.id).first();
  assert.equal(saved.state, "confirmed");
  assert.equal(saved.version, 2);
  assert.equal(saved.confirmation_digest, entry.payloadDigest);
  const approvalAudit = await db.prepare("SELECT COUNT(*) AS count FROM audit_events WHERE owner_id = ? AND entry_id = ? AND action = 'entry_confirmed'").bind(ownerId, entry.id).first();
  assert.equal(approvalAudit.count, 1);
  const other = await db.prepare("SELECT state, confirmation_digest FROM timesheet_entries WHERE owner_id = ? AND task_name = ?").bind(ownerId, "Unselected row remains draft").first();
  assert.equal(other.state, "draft");
  assert.equal(other.confirmation_digest, null);

  const replay = await approve(ownerId, action.body.token);
  assert.equal(replay.response.status, 409);
});

test("batch approval is all-or-nothing when one displayed row becomes stale", async () => {
  const ownerId = `workspace-batch-${crypto.randomUUID()}`;
  const first = await addDraft(ownerId, "2026-12-10", 1, "Batch row one");
  const second = await addDraft(ownerId, "2026-12-10", 2, "Batch row two");
  const state = await (await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", {
    headers: { "oai-authenticated-user-id": ownerId },
  })).json();
  const selections = state.timesheet.entries.map((entry) => ({
    entryId: entry.id,
    version: entry.version,
    digest: entry.payloadDigest,
  }));
  const action = await challenge(ownerId, "2026-12-10", state.timesheet.version, selections);
  assert.equal(action.response.status, 201);

  await db.prepare("UPDATE timesheet_entries SET work_description = 'Changed after review', version = version + 1 WHERE id = ?").bind(second.entry.id).run();
  const result = await approve(ownerId, action.body.token);
  assert.equal(result.response.status, 409);
  const rows = await db.prepare("SELECT state FROM timesheet_entries WHERE owner_id = ? ORDER BY id").bind(ownerId).all();
  assert.deepEqual(rows.results.map((row) => row.state), ["draft", "draft"]);
  assert.equal(first.entry.state, "draft");
});

test("Workspace approval challenge rejects cross-origin requests", async () => {
  const ownerId = `workspace-csrf-${crypto.randomUUID()}`;
  const response = await server.fetch("https://tms.example.test/api/approval-challenges", {
    method: "POST",
    headers: identityHeaders(ownerId, {
      origin: "https://attacker.example",
      "x-easy-mail-workspace": "1",
    }),
    body: JSON.stringify({ work_date: "2026-12-10", selections: [] }),
  });
  assert.equal(response.status, 403);
});

test("Workspace page is private, not cacheable, and serves the review panel", async () => {
  const ownerId = `workspace-page-${crypto.randomUUID()}`;
  const response = await server.fetch("https://tms.example.test/workspace?date=2026-12-10", {
    headers: { "oai-authenticated-user-id": ownerId },
  });
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type"), /text\/html/);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.match(response.headers.get("content-security-policy"), /connect-src 'self'/);
  const html = await response.text();
  assert.match(html, /Согласовать выбранные/);
  assert.match(html, /setInterval\(refresh, 10_000\)/);
  assert.match(html, /addEventListener\("submit"/);
  assert.match(html, /dataset\.field/);
  assert.doesNotMatch(html, /\.innerHTML\s*=/);
  assert.doesNotMatch(html, /onclick=/i);
});

test("Workspace can add, edit and copy rows without losing optimistic concurrency", async () => {
  const ownerId = `workspace-manual-${crypto.randomUUID()}`;
  const headers = identityHeaders(ownerId, { origin: "https://tms.example.test", "x-easy-mail-workspace": "1" });
  const added = await server.fetch("https://tms.example.test/api/entries", {
    method: "POST", headers,
    body: JSON.stringify({
      work_date: "2026-12-10", expected_timesheet_version: 1, idempotency_key: crypto.randomUUID(),
      project_code: "DEMO-ALPHA", activity_task_code: "GT-SYN-101", client_task_code: "INC-SYN-901",
      task_name: "Manual row", work_description: "Added in Workspace", duration_hundredths: 125,
    }),
  });
  assert.equal(added.status, 201);
  const initial = await added.json();
  const updated = await server.fetch("https://tms.example.test/api/entries/update", {
    method: "POST", headers,
    body: JSON.stringify({
      work_date: "2026-12-10", entry_id: initial.entry.id, expected_entry_version: 1,
      expected_timesheet_version: 2, idempotency_key: crypto.randomUUID(),
      project_code: "DEMO-ALPHA", activity_task_code: "GT-SYN-101", client_task_code: null,
      task_name: "Edited row", work_description: "Edited in Workspace", duration_hundredths: 175,
    }),
  });
  assert.equal(updated.status, 201);
  const edited = await updated.json();
  assert.equal(edited.entry.version, 2);
  assert.equal(edited.entry.state, "draft");
  assert.equal(edited.daily_summary.draft_hours, 1.75);
  const stale = await server.fetch("https://tms.example.test/api/entries/update", {
    method: "POST", headers,
    body: JSON.stringify({
      work_date: "2026-12-10", entry_id: initial.entry.id, expected_entry_version: 1,
      expected_timesheet_version: 3, idempotency_key: crypto.randomUUID(),
      task_name: "Stale", work_description: "Must not be saved", duration_hundredths: 100,
    }),
  });
  assert.equal(stale.status, 409);
  const copy = await server.fetch("https://tms.example.test/api/entries", {
    method: "POST", headers,
    body: JSON.stringify({
      work_date: "2026-12-10", expected_timesheet_version: 3, idempotency_key: crypto.randomUUID(),
      project_code: edited.entry.projectCode, activity_task_code: edited.entry.activityTaskCode,
      client_task_code: edited.entry.clientTaskCode, task_name: edited.entry.taskName,
      work_description: edited.entry.workDescription, duration_hundredths: edited.entry.durationHundredths,
    }),
  });
  assert.equal(copy.status, 201);
  const state = await (await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", { headers })).json();
  assert.equal(state.timesheet.entries.length, 2);
});

test("favorite task list filters by project and provides the unambiguous mapping set", async () => {
  const ownerId = `workspace-favorites-${crypto.randomUUID()}`;
  await db.prepare("INSERT INTO tms_favorite_projects(owner_id, project_code, comment) VALUES (?, 'DEMO-A', 'Alpha')").bind(ownerId).run();
  await db.prepare("INSERT INTO tms_favorite_tasks(owner_id, task_number, project_code, comment) VALUES (?, 'GT-A', 'DEMO-A', 'One')").bind(ownerId).run();
  await db.prepare("INSERT INTO tms_favorite_tasks(owner_id, task_number, project_code, comment) VALUES (?, 'GT-B', 'DEMO-B', 'Other')").bind(ownerId).run();
  const filtered = await server.fetch("https://tms.example.test/api/favorites?project=DEMO-A", { headers: { "oai-authenticated-user-id": ownerId } });
  const result = await filtered.json();
  assert.deepEqual(result.projects.map((item) => item.code), ["DEMO-A"]);
  assert.deepEqual(result.tasks.map((item) => item.number), ["GT-A"]);
});

test("Workspace stores a date-specific work norm and returns it in the daily summary", async () => {
  const ownerId = `workspace-calendar-${crypto.randomUUID()}`;
  const headers = identityHeaders(ownerId, { origin: "https://tms.example.test", "x-easy-mail-workspace": "1" });
  const saved = await server.fetch("https://tms.example.test/api/calendar", {
    method: "POST", headers, body: JSON.stringify({ work_date: "2026-12-10", planned_hundredths: 750 }),
  });
  assert.equal(saved.status, 200);
  const workspace = await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", { headers });
  assert.equal((await workspace.json()).daily_summary.daily_norm_hours, 7.5);
});

test("void, finalize and reopen are audited Workspace-only state transitions", async () => {
  const ownerId = `workspace-lifecycle-${crypto.randomUUID()}`;
  const draft = await addDraft(ownerId, "2026-12-10", 1, "Lifecycle row");
  const headers = identityHeaders(ownerId, { origin: "https://tms.example.test", "x-easy-mail-workspace": "1" });
  const finalize = (version) => server.fetch("https://tms.example.test/api/timesheets/finalize", {
    method: "POST", headers, body: JSON.stringify({ work_date: "2026-12-10", timesheet_id: draft.entry.timesheetId, expected_timesheet_version: version }),
  });
  assert.equal((await finalize(2)).status, 409);
  const state = await (await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", { headers: { "oai-authenticated-user-id": ownerId } })).json();
  const entry = state.timesheet.entries[0];
  const approvalChallenge = await challenge(ownerId, "2026-12-10", state.timesheet.version, [{ entryId: entry.id, version: entry.version, digest: entry.payloadDigest }]);
  assert.equal((await approve(ownerId, approvalChallenge.body.token)).response.status, 200);
  const finalized = await finalize(3);
  assert.equal(finalized.status, 200);
  assert.equal((await finalized.json()).state, "finalized");
  const reopened = await server.fetch("https://tms.example.test/api/timesheets/reopen", {
    method: "POST", headers, body: JSON.stringify({ work_date: "2026-12-10", timesheet_id: draft.entry.timesheetId, expected_timesheet_version: 4 }),
  });
  assert.equal((await reopened.json()).state, "open");
  const voided = await server.fetch("https://tms.example.test/api/entries/void", {
    method: "POST", headers,
    body: JSON.stringify({ work_date: "2026-12-10", timesheet_id: draft.entry.timesheetId, entry_id: draft.entry.id, expected_entry_version: 2, expected_timesheet_version: 5 }),
  });
  assert.equal(voided.status, 200);
  const saved = await db.prepare("SELECT state FROM timesheet_entries WHERE id = ?").bind(draft.entry.id).first();
  const actions = await db.prepare("SELECT action FROM audit_events WHERE owner_id = ? ORDER BY created_at, id").bind(ownerId).all();
  assert.equal(saved.state, "voided");
  assert.ok(actions.results.some((item) => item.action === "timesheet_finalized"));
  assert.ok(actions.results.some((item) => item.action === "timesheet_reopened"));
  assert.ok(actions.results.some((item) => item.action === "entry_voided"));
});

test("finalization refuses a confirmed row with a missing mandatory project code", async () => {
  const ownerId = `workspace-finalize-project-${crypto.randomUUID()}`;
  const service = new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
  const sheet = await service.ensureTimesheet(ownerId, "SYN-001", "2026-12-10");
  await db.prepare(
    `INSERT INTO timesheet_entries(id, owner_id, timesheet_id, project_code, activity_task_code, client_task_code, task_name, work_description, duration_hundredths, state, version, confirmation_digest, created_at, updated_at)
     VALUES ('missing-project-row', ?, ?, NULL, NULL, NULL, 'Synthetic task', 'Synthetic detail', 100, 'confirmed', 1, 'synthetic-digest', 'now', 'now')`,
  ).bind(ownerId, sheet.id).run();
  await db.prepare("UPDATE daily_timesheets SET version = 2 WHERE id = ?").bind(sheet.id).run();
  const response = await server.fetch("https://tms.example.test/api/timesheets/finalize", {
    method: "POST",
    headers: identityHeaders(ownerId, { origin: "https://tms.example.test", "x-easy-mail-workspace": "1" }),
    body: JSON.stringify({ work_date: "2026-12-10", timesheet_id: sheet.id, expected_timesheet_version: 2 }),
  });
  assert.equal(response.status, 409);
  assert.equal((await response.json()).error.code, "version_conflict_or_blocked");
  const persisted = await db.prepare("SELECT state FROM daily_timesheets WHERE id = ?").bind(sheet.id).first();
  assert.equal(persisted.state, "open");
});

test("approval challenge refuses unresolved or unknown project identifiers", async () => {
  const ownerId = `workspace-approve-project-${crypto.randomUUID()}`;
  const service = new TmsService(db, { workspaceBaseUrl: "https://tms.example.test" });
  const draft = await service.addDraftEntry({
    ownerId, employeeId: "SYN-001", workDate: "2026-12-10", idempotencyKey: `unresolved-${crypto.randomUUID()}`,
    expectedTimesheetVersion: 1,
    entry: { projectCode: null, activityTaskCode: null, clientTaskCode: null, taskName: "Synthetic", workDescription: "No project", durationHundredths: 100 },
  });
  const state = await (await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", { headers: { "oai-authenticated-user-id": ownerId } })).json();
  const currentEntry = state.timesheet.entries[0];
  const response = await challenge(ownerId, "2026-12-10", 2, [{ entryId: draft.entry.id, version: currentEntry.version, digest: currentEntry.payloadDigest }]);
  assert.equal(response.response.status, 409);
  assert.match(response.body.error.message, /project/i);
});

test("a valid batch approval confirms every selected row in one timesheet version", async () => {
  const ownerId = `workspace-batch-ok-${crypto.randomUUID()}`;
  const first = await addDraft(ownerId, "2026-12-10", 1, "Batch approved one");
  const second = await addDraft(ownerId, "2026-12-10", 2, "Batch approved two");
  const state = await (await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", {
    headers: { "oai-authenticated-user-id": ownerId },
  })).json();
  const selections = state.timesheet.entries.map((entry) => ({
    entryId: entry.id,
    version: entry.version,
    digest: entry.payloadDigest,
  }));
  const action = await challenge(ownerId, "2026-12-10", state.timesheet.version, selections);
  const result = await approve(ownerId, action.body.token);
  assert.equal(result.response.status, 200);
  assert.equal(result.body.approved_count, 2);
  assert.equal(result.body.timesheet_version, 4);
  const rows = await db.prepare("SELECT id, state, version FROM timesheet_entries WHERE owner_id = ? ORDER BY id").bind(ownerId).all();
  assert.deepEqual(rows.results.map((row) => row.state), ["confirmed", "confirmed"]);
  assert.deepEqual(rows.results.map((row) => row.version), [2, 2]);
  assert.equal(first.entry.state, "draft");
  assert.equal(second.entry.state, "draft");
});

test("expired approval challenges cannot confirm rows", async () => {
  const ownerId = `workspace-expired-${crypto.randomUUID()}`;
  await addDraft(ownerId, "2026-12-10", 1, "Expired approval row");
  const state = await (await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", {
    headers: { "oai-authenticated-user-id": ownerId },
  })).json();
  const entry = state.timesheet.entries[0];
  const action = await challenge(ownerId, "2026-12-10", state.timesheet.version, [{
    entryId: entry.id,
    version: entry.version,
    digest: entry.payloadDigest,
  }]);
  const challengeRow = await db.prepare("SELECT nonce_digest FROM workspace_challenges WHERE owner_id = ?").bind(ownerId).first();
  await db.prepare("UPDATE workspace_challenges SET expires_at = '2000-01-01T00:00:00.000Z' WHERE nonce_digest = ?").bind(challengeRow.nonce_digest).run();

  const result = await approve(ownerId, action.body.token);
  assert.equal(result.response.status, 410);
  const saved = await db.prepare("SELECT state FROM timesheet_entries WHERE id = ?").bind(entry.id).first();
  assert.equal(saved.state, "draft");
});
