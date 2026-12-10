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
  const conflictDetails = (await conflict.json()).error.details;
  assert.equal(conflictDetails.mappings[0].project_code, "SYN-CORR-P1");
  const replaced = await postMapping({ project_code: "SYN-CORR-P2", client_task_code: "SYN-CORR-INC", replace_existing: true, expected_mapping_digest: conflictDetails.mapping_digest });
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

test("the same project and GT can serve independent INCs without replacing each other", async () => {
  const manyOwner = `kb-many-inc-${crypto.randomUUID()}`;
  await db.batch([
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-MANY-P', 'Project', 1)").bind(manyOwner),
    db.prepare("INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-MANY-GT', 'GT', 1)").bind(manyOwner),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-MANY-I1', 'INC 1', 1), (?, 'SYN-MANY-I2', 'INC 2', 1)").bind(manyOwner, manyOwner),
  ]);
  const headers = { "content-type": "application/json", "oai-authenticated-user-id": manyOwner, origin: "https://tms.example.test", "x-easy-mail-workspace": "1" };
  const add = (client_task_code) => server.fetch("https://tms.example.test/api/knowledge-base/mapping", {
    method: "POST", headers, body: JSON.stringify({ project_code: "SYN-MANY-P", activity_task_code: "SYN-MANY-GT", client_task_code }),
  });
  assert.equal((await add("SYN-MANY-I1")).status, 201);
  assert.equal((await add("SYN-MANY-I2")).status, 201);
  const active = await db.prepare("SELECT client_task_code FROM knowledge_confirmed_mappings WHERE owner_id = ? AND active = 1 ORDER BY client_task_code").bind(manyOwner).all();
  assert.deepEqual(active.results.map((row) => row.client_task_code), ["SYN-MANY-I1", "SYN-MANY-I2"]);
});

test("a project default GT is proposed for a new explicit INC without changing that INC", async () => {
  const defaultOwner = `kb-default-${crypto.randomUUID()}`;
  await db.batch([
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-DEFAULT-P', 'Project', 1), (?, 'SYN-OTHER-P', 'Other project', 1)").bind(defaultOwner, defaultOwner),
    db.prepare("INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-DEFAULT-GT', 'GT', 1), (?, 'SYN-EXPLICIT-GT', 'Explicit GT', 1), (?, 'SYN-OTHER-GT', 'Other GT', 1)").bind(defaultOwner, defaultOwner, defaultOwner),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-BOUND-INC', 'Bound INC', 1)").bind(defaultOwner),
    db.prepare("INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, created_at, updated_at) VALUES (?, 'SYN-DEFAULT-P', 'SYN-DEFAULT-GT', '', 'workspace_correction', 'now', 'now')").bind(defaultOwner),
    db.prepare("INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, created_at, updated_at) VALUES (?, 'SYN-OTHER-P', 'SYN-OTHER-GT', 'SYN-BOUND-INC', 'workspace_correction', 'now', 'now')").bind(defaultOwner),
  ]);
  const result = (await rpc("tms_resolve_codes", { project_code: "SYN-DEFAULT-P", client_task_code: "USER-SUPPLIED-INC-77" }, defaultOwner)).structuredContent;
  assert.equal(result.status, "suggested");
  assert.deepEqual(result.candidates, [{ project_code: "SYN-DEFAULT-P", activity_task_code: "SYN-DEFAULT-GT", client_task_code: "USER-SUPPLIED-INC-77", observation_count: 0 }]);

  const explicitGt = (await rpc("tms_resolve_codes", {
    project_code: "SYN-DEFAULT-P", activity_task_code: "SYN-EXPLICIT-GT", client_task_code: "USER-SUPPLIED-INC-78",
  }, defaultOwner)).structuredContent;
  assert.equal(explicitGt.status, "unknown");
  assert.deepEqual(explicitGt.candidates, []);

  const knownIncElsewhere = (await rpc("tms_resolve_codes", {
    project_code: "SYN-DEFAULT-P", client_task_code: "SYN-BOUND-INC",
  }, defaultOwner)).structuredContent;
  assert.equal(knownIncElsewhere.status, "ambiguous");
  assert.equal(knownIncElsewhere.candidates[0].project_code, "SYN-OTHER-P");
  assert.equal(knownIncElsewhere.candidates[0].activity_task_code, "SYN-OTHER-GT");
});

test("project-only resolution never infers an INC and a GT can belong to multiple projects", async () => {
  const sharedGtOwner = `kb-shared-gt-${crypto.randomUUID()}`;
  await db.batch([
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-SHARED-P1', 'Project 1', 1), (?, 'SYN-SHARED-P2', 'Project 2', 1)").bind(sharedGtOwner, sharedGtOwner),
    db.prepare("INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-SHARED-GT', 'GT', 1), (?, 'SYN-SHARED-GT2', 'GT 2', 1)").bind(sharedGtOwner, sharedGtOwner),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-SHARED-INC', 'INC', 1)").bind(sharedGtOwner),
    db.prepare("INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, created_at, updated_at) VALUES (?, 'SYN-SHARED-P1', 'SYN-SHARED-GT', 'SYN-SHARED-INC', 'workspace_correction', 'now', 'now'), (?, 'SYN-SHARED-P1', 'SYN-SHARED-GT2', '', 'workspace_correction', 'now', 'now'), (?, 'SYN-SHARED-P2', 'SYN-SHARED-GT', '', 'workspace_correction', 'now', 'now')").bind(sharedGtOwner, sharedGtOwner, sharedGtOwner),
  ]);
  const byProject = (await rpc("tms_resolve_codes", { project_code: "SYN-SHARED-P1" }, sharedGtOwner)).structuredContent;
  assert.equal(byProject.status, "ambiguous");
  assert.deepEqual(byProject.candidates.map((row) => row.activity_task_code), ["SYN-SHARED-GT", "SYN-SHARED-GT2"]);
  assert.ok(byProject.candidates.every((row) => row.client_task_code === null));
  const byGt = (await rpc("tms_resolve_codes", { activity_task_code: "SYN-SHARED-GT" }, sharedGtOwner)).structuredContent;
  assert.equal(byGt.status, "ambiguous");
  assert.deepEqual(byGt.candidates.map((row) => row.project_code), ["SYN-SHARED-P1", "SYN-SHARED-P2"]);
});

test("concurrent corrections for one INC reject the stale decision instead of silently overwriting it", async () => {
  const raceOwner = `kb-race-${crypto.randomUUID()}`;
  await db.batch([
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'SYN-RACE-P0', 'Project 0', 1), (?, 'SYN-RACE-P1', 'Project 1', 1), (?, 'SYN-RACE-P2', 'Project 2', 1)").bind(raceOwner, raceOwner, raceOwner),
    db.prepare("INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-RACE-GT0', 'GT 0', 1), (?, 'SYN-RACE-GT1', 'GT 1', 1), (?, 'SYN-RACE-GT2', 'GT 2', 1)").bind(raceOwner, raceOwner, raceOwner),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'SYN-RACE-INC', 'INC', 1)").bind(raceOwner),
    db.prepare("INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, created_at, updated_at) VALUES (?, 'SYN-RACE-P0', 'SYN-RACE-GT0', 'SYN-RACE-INC', 'workspace_correction', 'now', 'now')").bind(raceOwner),
  ]);
  const headers = { "content-type": "application/json", "oai-authenticated-user-id": raceOwner, origin: "https://tms.example.test", "x-easy-mail-workspace": "1" };
  const post = (project_code, activity_task_code, extra = {}) => server.fetch("https://tms.example.test/api/knowledge-base/mapping", {
    method: "POST", headers, body: JSON.stringify({ project_code, activity_task_code, client_task_code: "SYN-RACE-INC", ...extra }),
  });
  const preview = await post("SYN-RACE-P1", "SYN-RACE-GT1");
  assert.equal(preview.status, 409);
  const previewDetails = (await preview.json()).error.details;
  assert.match(previewDetails.mapping_digest, /^[a-f0-9]{64}$/);
  const responses = await Promise.all([
    post("SYN-RACE-P1", "SYN-RACE-GT1", { replace_existing: true, expected_mapping_digest: previewDetails.mapping_digest }),
    post("SYN-RACE-P2", "SYN-RACE-GT2", { replace_existing: true, expected_mapping_digest: previewDetails.mapping_digest }),
  ]);
  const active = await db.prepare("SELECT project_code FROM knowledge_confirmed_mappings WHERE owner_id = ? AND client_task_code = 'SYN-RACE-INC' AND active = 1").bind(raceOwner).all();
  assert.equal(active.results.length, 1);
  assert.deepEqual(responses.map((response) => response.status).sort(), [201, 409]);
  await assert.rejects(db.prepare(
    "INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, created_at, updated_at) VALUES (?, 'SYN-RACE-P1', 'SYN-RACE-GT1', 'SYN-RACE-INC', 'workspace_correction', 'now', 'now')",
  ).bind(raceOwner).run());
});
