import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createTestHarness } from "wrangler";

const server = createTestHarness({ workers: [{ configPath: "./wrangler.toml" }] });
const worker = server.getWorker();
const ownerId = `kb-${crypto.randomUUID()}`;
let db;

async function rpc(name, args, identity = ownerId) {
  const response = await server.fetch("/mcp", {
    method: "POST",
    headers: { "content-type": "application/json", "oai-authenticated-user-id": identity },
    body: JSON.stringify({ jsonrpc: "2.0", id: 2, method: "tools/call", params: { name, arguments: args } }),
  });
  return (await response.json()).result;
}

before(async () => {
  await server.listen();
  await worker.applyD1Migrations("DB");
  db = (await worker.getEnv()).DB;
});

after(async () => {
  await server.close();
});

test("MCP exposes the owner-scoped code resolver with strict arguments", async () => {
  const response = await server.fetch("/mcp", {
    method: "POST",
    headers: { "content-type": "application/json", "oai-authenticated-user-id": ownerId },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
  });
  const tools = (await response.json()).result.tools;
  const resolver = tools.find((tool) => tool.name === "tms_resolve_codes");
  assert.ok(resolver);
  assert.equal(resolver.inputSchema.additionalProperties, false);
  assert.deepEqual(resolver.inputSchema.required, []);
  assert.ok(resolver.inputSchema.properties.client_task_code);
});

test("an exact INC resolves only through an explicitly confirmed project and GT mapping", async () => {
  await db.batch([
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-P-1', 'Synthetic project', 1)").bind(ownerId),
    db.prepare("INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-GT-1', 'Synthetic GT', 1)").bind(ownerId),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-INC-1', 'Synthetic INC', 1)").bind(ownerId),
    db.prepare("INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, created_at, updated_at) VALUES (?, 'SYN-P-1', 'SYN-GT-1', 'SYN-INC-1', 'workspace_correction', 'now', 'now')").bind(ownerId),
  ]);
  const result = (await rpc("tms_resolve_codes", { client_task_code: "SYN-INC-1" })).structuredContent;
  assert.equal(result.status, "confirmed");
  assert.deepEqual(result.resolved, { project_code: "SYN-P-1", activity_task_code: "SYN-GT-1", client_task_code: "SYN-INC-1", observation_count: 0 });
});

test("historical observations report counts but do not become confirmed mappings", async () => {
  await db.batch([
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-P-2', 'Synthetic project 2', 1)").bind(ownerId),
    db.prepare("INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-GT-2', 'Synthetic GT 2', 1)").bind(ownerId),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-INC-2', 'Synthetic INC 2', 1)").bind(ownerId),
    db.prepare("INSERT INTO knowledge_observations(owner_id, source_sha256, source_row, work_date, project_code, activity_task_code, client_task_code, provenance, created_at) VALUES (?, ?, 1, '2026-12-01', 'SYN-P-1', 'SYN-GT-1', 'SYN-INC-2', 'synthetic-import', 'now')").bind(ownerId, "a".repeat(64)),
    db.prepare("INSERT INTO knowledge_observations(owner_id, source_sha256, source_row, work_date, project_code, activity_task_code, client_task_code, provenance, created_at) VALUES (?, ?, 1, '2026-12-02', 'SYN-P-2', 'SYN-GT-2', 'SYN-INC-2', 'synthetic-import', 'now')").bind(ownerId, "b".repeat(64)),
    db.prepare("INSERT INTO tms_favorite_tasks(owner_id, task_number, project_code, comment) VALUES (?, 'SYN-INC-2', 'SYN-P-2', 'Legacy favorite suggestion')").bind(ownerId),
  ]);
  const result = (await rpc("tms_resolve_codes", { client_task_code: "SYN-INC-2" })).structuredContent;
  assert.equal(result.status, "ambiguous");
  assert.equal(result.resolved, null);
  assert.deepEqual(result.candidates.map((item) => item.observation_count), [1, 1]);
  assert.equal(result.legacy_favorite_suggestions[0].confirmed, false);
  const count = await db.prepare("SELECT COUNT(*) AS count FROM knowledge_confirmed_mappings WHERE owner_id = ? AND client_task_code = 'SYN-INC-2'").bind(ownerId).first();
  assert.equal(count.count, 0);
});

test("Workspace can confirm exact codes learned from historical observations without inventing identifiers", async () => {
  const historicalOwner = `kb-historical-${crypto.randomUUID()}`;
  await db.prepare(
    "INSERT INTO knowledge_observations(owner_id, source_sha256, source_row, work_date, project_code, activity_task_code, client_task_code, provenance, created_at) VALUES (?, ?, 1, '2026-12-01', 'SEEN-P', 'SEEN-GT', 'SEEN-INC', 'synthetic-history.xlsx', 'now')",
  ).bind(historicalOwner, "c".repeat(64)).run();
  const response = await server.fetch("https://tms.example.test/api/knowledge-base/mapping", {
    method: "POST",
    headers: { "content-type": "application/json", "oai-authenticated-user-id": historicalOwner, origin: "https://tms.example.test", "x-easy-mail-workspace": "1" },
    body: JSON.stringify({ project_code: "SEEN-P", activity_task_code: "SEEN-GT", client_task_code: "SEEN-INC" }),
  });
  assert.equal(response.status, 201);
  const result = (await rpc("tms_resolve_codes", { client_task_code: "SEEN-INC" }, historicalOwner)).structuredContent;
  assert.equal(result.status, "confirmed");
  assert.deepEqual(result.resolved, { project_code: "SEEN-P", activity_task_code: "SEEN-GT", client_task_code: "SEEN-INC", observation_count: 1 });
});

test("a confirmed project alias resolves exactly and an unknown identifier stays unknown", async () => {
  await db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-P-3', 'Synthetic project 3', 1)").bind(ownerId).run();
  await db.prepare(
    "INSERT INTO knowledge_code_aliases(owner_id, identifier_type, alias, canonical_code, source, confirmed, created_at) VALUES (?, 'project', 'ALPHA-SHORT', 'SYN-P-3', 'workspace_correction', 1, 'now')",
  ).bind(ownerId).run();
  const alias = (await rpc("tms_resolve_codes", { project_code: "ALPHA-SHORT" })).structuredContent;
  assert.equal(alias.status, "confirmed");
  assert.equal(alias.resolved.project_code, "SYN-P-3");
  const unknown = (await rpc("tms_resolve_codes", { client_task_code: "SYN-UNKNOWN-404" })).structuredContent;
  assert.equal(unknown.status, "unknown");
  assert.equal(unknown.resolved, null);
});

test("Workspace corrections require known targets and explicit replacement of conflicting mappings", async () => {
  const correctionOwner = `kb-correction-${crypto.randomUUID()}`;
  await db.batch([
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-CORR-P1', 'Project 1', 1), (?, 'SYN-CORR-P2', 'Project 2', 1)").bind(correctionOwner, correctionOwner),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-CORR-INC', 'Incident', 1)").bind(correctionOwner),
  ]);
  const headers = {
    "content-type": "application/json", "oai-authenticated-user-id": correctionOwner,
    origin: "https://tms.example.test", "x-easy-mail-workspace": "1",
  };
  const postMapping = (body) => server.fetch("https://tms.example.test/api/knowledge-base/mapping", { method: "POST", headers, body: JSON.stringify(body) });
  const first = await postMapping({ project_code: "SYN-CORR-P1", client_task_code: "SYN-CORR-INC" });
  assert.equal(first.status, 201);
  const conflict = await postMapping({ project_code: "SYN-CORR-P2", client_task_code: "SYN-CORR-INC" });
  assert.equal(conflict.status, 409);
  assert.equal((await conflict.json()).error.details.mappings[0].project_code, "SYN-CORR-P1");
  const replaced = await postMapping({ project_code: "SYN-CORR-P2", client_task_code: "SYN-CORR-INC", replace_existing: true });
  assert.equal(replaced.status, 201);
  const result = (await rpc("tms_resolve_codes", { client_task_code: "SYN-CORR-INC" }, correctionOwner)).structuredContent;
  assert.equal(result.status, "confirmed");

  const alias = await server.fetch("https://tms.example.test/api/knowledge-base/project-alias", {
    method: "POST", headers, body: JSON.stringify({ alias: "Corr Alias", project_code: "SYN-CORR-P2" }),
  });
  assert.equal(alias.status, 201);
  const resolvedAlias = (await rpc("tms_resolve_codes", { project_code: "CORR ALIAS" }, correctionOwner)).structuredContent;
  assert.equal(resolvedAlias.resolved.project_code, "SYN-CORR-P2");
});
