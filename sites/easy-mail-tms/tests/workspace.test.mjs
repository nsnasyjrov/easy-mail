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
