import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createTestHarness } from "wrangler";
import { initializeSyntheticFixtures } from "../src/staging-fixtures.mjs";

const server = createTestHarness({ workers: [{ configPath: "./wrangler.toml" }] });
const worker = server.getWorker();
const ownerId = "lex-synthetic-owner";
let db;

before(async () => {
  await server.listen();
  await worker.applyD1Migrations("DB");
  const env = await worker.getEnv();
  db = env.DB;
  await env.DB.prepare(
    "INSERT INTO employee_profiles(owner_id, employee_id, timezone, created_at) VALUES (?, 'SYN-001', 'Europe/Moscow', '2026-12-10T00:00:00Z')",
  ).bind(ownerId).run();
  await env.DB.prepare(
    "INSERT INTO work_calendars(owner_id, employee_id, weekday, planned_hundredths) VALUES (?, 'SYN-001', 4, 800)",
  ).bind(ownerId).run();
});

after(async () => {
  await server.close();
});

async function rpc(method, params = {}, headers = {}) {
  const response = await server.fetch("/mcp", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "oai-authenticated-user-id": ownerId,
      ...headers,
    },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
  });
  assert.equal(response.status, 200);
  return response.json();
}

test("MCP lists only the intended draft/read tools with strict schemas", async () => {
  const response = await rpc("tools/list");
  const tools = response.result.tools;
  const names = tools.map((tool) => tool.name);
  assert.deepEqual(names, [
    "tms_get_current",
    "tms_get_by_date",
    "tms_resolve_codes",
    "tms_add_draft_entry",
    "tms_update_draft_entry",
    "tms_get_pending_entries",
    "tms_get_daily_summary",
    "tms_get_history",
    "tms_search_tasks",
    "tms_export_confirmed_date",
    "tms_download_backup",
  ]);
  assert.equal(names.some((name) => /(^|_)(confirm|approve|finalize|void)(_|$)/i.test(name)), false);
  const add = tools.find((tool) => tool.name === "tms_add_draft_entry");
  assert.deepEqual(add.inputSchema.required, [
    "work_date", "task_name", "work_description", "duration_hundredths", "idempotency_key", "expected_timesheet_version",
  ]);
  assert.equal(add.inputSchema.additionalProperties, false);
});

test("synthetic staging fixtures are owner-scoped and idempotent", async () => {
  const fixtureOwner = "staging-fixture-owner";
  await initializeSyntheticFixtures(db, fixtureOwner, "SYN-001", "2026-12-10");
  await initializeSyntheticFixtures(db, fixtureOwner, "SYN-001", "2026-12-10");
  const project = await db.prepare("SELECT project_name, synthetic FROM projects WHERE owner_id = ? AND project_code = 'DEMO-ALPHA'").bind(fixtureOwner).first();
  const mapping = await db.prepare("SELECT project_code, activity_task_code, client_task_code FROM knowledge_confirmed_mappings WHERE owner_id = ? AND client_task_code = 'INC-SYN-901' AND active = 1").bind(fixtureOwner).first();
  assert.deepEqual(project, { project_name: "Synthetic Alpha Delivery", synthetic: 1 });
  assert.deepEqual(mapping, { project_code: "DEMO-ALPHA", activity_task_code: "GT-SYN-101", client_task_code: "INC-SYN-901" });
  const otherOwner = await db.prepare("SELECT COUNT(*) AS count FROM projects WHERE owner_id = 'another-owner' AND project_code = 'DEMO-ALPHA'").first();
  assert.equal(otherOwner.count, 0);
});

test("two ChatGPT chats append to one owner/date sheet and receive current summaries", async () => {
  const firstChat = await rpc("tools/call", {
    name: "tms_get_by_date",
    arguments: { work_date: "2026-12-10" },
  }, { "x-chatgpt-conversation-id": "chat-a" });
  assert.equal(firstChat.result.structuredContent.timesheet.version, 1);

  const write = await rpc("tools/call", {
    name: "tms_add_draft_entry",
    arguments: {
      work_date: "2026-12-10",
      project_code: "DEMO-ALPHA",
      activity_task_code: "GT-SYN-101",
      client_task_code: "INC-SYN-901",
      task_name: "Synthetic API work",
      work_description: "Added one synthetic acceptance row",
      duration_hundredths: 225,
      idempotency_key: "lex-synthetic-write-01",
      expected_timesheet_version: 1,
    },
  }, { "x-chatgpt-conversation-id": "chat-a" });
  const changed = write.result.structuredContent;
  assert.equal(changed.changed_entry_hours, 2.25);
  assert.equal(changed.daily_summary.added_hours, 2.25);
  assert.equal(changed.daily_summary.confirmed_hours, 0);
  assert.equal(changed.daily_summary.draft_hours, 2.25);
  assert.equal(changed.daily_summary.remaining_to_norm_hours, 5.75);
  assert.match(changed.daily_summary.timesheet_url, /\/workspace\?date=2026-12-10$/);

  const secondChat = await rpc("tools/call", {
    name: "tms_get_daily_summary",
    arguments: { work_date: "2026-12-10" },
  }, { "x-chatgpt-conversation-id": "chat-b" });
  assert.equal(secondChat.result.structuredContent.added_hours, 2.25);
  assert.equal(secondChat.result.structuredContent.timesheet_version, 2);
});

test("an MCP caller cannot select a different owner identity", async () => {
  const key = "lex-owner-spoof-check-01";
  const result = await rpc("tools/call", {
    name: "tms_add_draft_entry",
    arguments: {
      work_date: "2026-12-10",
      task_name: "Spoof test",
      work_description: "Must not be persisted",
      duration_hundredths: 100,
      idempotency_key: key,
      expected_timesheet_version: 2,
      owner_id: "different-owner",
    },
  });
  assert.equal(result.result.structuredContent.error.code, "invalid_arguments");
  assert.equal(result.result.isError, true);
  const record = await db.prepare(
    "SELECT COUNT(*) AS count FROM idempotency_records WHERE idempotency_key = ?",
  ).bind(key).first();
  assert.equal(record.count, 0);
});

test("MCP exposes date-scoped export and backup while rejecting agent approval calls", async () => {
  const backupCall = await rpc("tools/call", {
    name: "tms_download_backup",
    arguments: { work_date: "2026-12-10" },
  });
  const backup = backupCall.result.structuredContent;
  assert.equal(backup.schema, "easy-mail-tms-date-backup/v1");
  assert.equal(backup.owner_id, ownerId);
  assert.equal(backup.work_date, "2026-12-10");
  assert.match(backup.sha256, /^[a-f0-9]{64}$/);

  const exportCall = await rpc("tools/call", {
    name: "tms_export_confirmed_date",
    arguments: { work_date: "2026-12-10" },
  });
  const exportLink = exportCall.result.structuredContent;
  assert.equal(exportLink.confirmed_entry_count, 0);
  assert.equal(exportLink.work_date, "2026-12-10");
  assert.match(exportLink.sha256, /^[a-f0-9]{64}$/);
  assert.equal(exportCall.result.content[0].type, "resource");
  assert.equal(exportCall.result.content[0].resource.mimeType, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  const resourceBytes = Uint8Array.from(atob(exportCall.result.content[0].resource.blob), (char) => char.charCodeAt(0));
  assert.deepEqual([...resourceBytes.slice(0, 4)], [0x50, 0x4b, 0x03, 0x04]);
  const resourceDigest = [...new Uint8Array(await crypto.subtle.digest("SHA-256", resourceBytes))].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  assert.equal(resourceDigest, exportLink.sha256);

  const forbidden = await rpc("tools/call", { name: "tms_approve_entry", arguments: { entry_id: "synthetic" } });
  assert.equal(forbidden.result.structuredContent.error.code, "unknown_tool");
  assert.equal(forbidden.result.isError, true);
});
