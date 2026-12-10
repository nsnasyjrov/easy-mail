import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { after, before, test } from "node:test";
import { createTestHarness } from "wrangler";

const server = createTestHarness({ workers: [{ configPath: "./wrangler.toml" }] });
const worker = server.getWorker();
const ownerId = "lex-synthetic-owner";

before(async () => {
  await server.listen();
  await worker.applyD1Migrations("DB");
  const { DB } = await worker.getEnv();
  const fixture = await readFile(new URL("../fixtures/synthetic.sql", import.meta.url), "utf8");
  for (const statement of fixture.split(";").map((item) => item.trim()).filter(Boolean)) await DB.prepare(statement).run();
});

after(async () => server.close());

async function rpc(method, params = {}) {
  const response = await server.fetch("https://tms.example.test/mcp", {
    method: "POST",
    headers: { "content-type": "application/json", "oai-authenticated-user-id": ownerId },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
  });
  assert.equal(response.status, 200);
  return response.json();
}

test("Lex synthetic acceptance: cross-chat capture, review, export and draft-only restore", async () => {
  const firstView = await rpc("tools/call", { name: "tms_get_by_date", arguments: { work_date: "2026-12-10" } });
  assert.equal(firstView.result.structuredContent.timesheet.version, 3);
  assert.equal(firstView.result.structuredContent.daily_summary.added_hours, 2);

  const write = await rpc("tools/call", {
    name: "tms_add_draft_entry",
    arguments: {
      work_date: "2026-12-10",
      project_code: "DEMO-ALPHA",
      activity_task_code: "GT-SYN-101",
      client_task_code: "INC-SYN-901",
      task_name: "Synthetic cross-chat acceptance",
      work_description: "Added by the primary ChatGPT MCP capture surface",
      duration_hundredths: 125,
      idempotency_key: "lex-acceptance-cross-chat-01",
      expected_timesheet_version: 3,
    },
  });
  const summary = write.result.structuredContent.daily_summary;
  assert.equal(summary.added_hours, 3.25);
  assert.equal(summary.confirmed_hours, 1.5);
  assert.equal(summary.draft_hours, 1.75);
  assert.equal(summary.remaining_to_norm_hours, 4.75);
  assert.match(summary.timesheet_url, /\/workspace\?date=2026-12-10$/);

  const secondChat = await rpc("tools/call", { name: "tms_get_by_date", arguments: { work_date: "2026-12-10" } });
  assert.equal(secondChat.result.structuredContent.timesheet.entries.length, 3);
  assert.equal(secondChat.result.structuredContent.daily_summary.added_hours, 3.25);

  const workspaceState = await server.fetch("https://tms.example.test/api/timesheets?date=2026-12-10", {
    headers: { "oai-authenticated-user-id": ownerId },
  });
  const state = await workspaceState.json();
  const target = state.timesheet.entries.find((entry) => entry.taskName === "Synthetic cross-chat acceptance");
  assert.ok(target.payloadDigest);
  const headers = {
    "content-type": "application/json",
    "oai-authenticated-user-id": ownerId,
    origin: "https://tms.example.test",
    "x-easy-mail-workspace": "1",
  };
  const challenge = await server.fetch("https://tms.example.test/api/approval-challenges", {
    method: "POST", headers,
    body: JSON.stringify({ work_date: "2026-12-10", expected_timesheet_version: state.timesheet.version,
      selections: [{ entryId: target.id, version: target.version, digest: target.payloadDigest }] }),
  });
  const approvalChallenge = await challenge.json();
  const approved = await server.fetch("https://tms.example.test/api/approvals", {
    method: "POST", headers, body: JSON.stringify({ token: approvalChallenge.token }),
  });
  const approvalResult = await approved.json();
  assert.equal(approved.status, 200, JSON.stringify(approvalResult));
  assert.equal(approvalResult.approved_count, 1);

  const exported = await server.fetch("https://tms.example.test/api/export?date=2026-12-10", {
    headers: { "oai-authenticated-user-id": ownerId },
  });
  assert.equal(exported.status, 200);
  assert.equal(exported.headers.get("x-confirmed-entry-count"), "2");
  assert.match(exported.headers.get("x-timesheet-sha256"), /^[a-f0-9]{64}$/);

  const backupResponse = await server.fetch("https://tms.example.test/api/backup?date=2026-12-10", {
    headers: { "oai-authenticated-user-id": ownerId },
  });
  const backup = await backupResponse.json();
  assert.equal(backup.entries.length, 3);
  const restored = await server.fetch("https://tms.example.test/api/restore", {
    method: "POST", headers,
    body: JSON.stringify({ backup }),
  });
  const restoreResult = await restored.json();
  assert.equal(restored.status, 201);
  assert.equal(restoreResult.restored_count, 3);
  const finalRows = await server.getWorker().getEnv();
  const states = await finalRows.DB.prepare("SELECT state, COUNT(*) AS count FROM timesheet_entries WHERE owner_id = ? GROUP BY state ORDER BY state").bind(ownerId).all();
  assert.deepEqual(states.results, [{ state: "confirmed", count: 2 }, { state: "draft", count: 4 }]);
});
