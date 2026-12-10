import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createTestHarness } from "wrangler";

const server = createTestHarness({
  workers: [{ configPath: "./wrangler.toml" }],
});
const worker = server.getWorker();

before(async () => {
  await server.listen();
});

after(async () => {
  await server.close();
});

test("local Worker binds a real D1 database and rejects unauthenticated requests", async () => {
  await worker.applyD1Migrations("DB");
  const env = await worker.getEnv();
  const table = await env.DB.prepare(
    "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'daily_timesheets'",
  ).first();

  assert.deepEqual(table, { name: "daily_timesheets" });

  const health = await server.fetch("/health");
  assert.equal(health.status, 200);
  assert.deepEqual(await health.json(), { status: "ok" });

  const workspace = await server.fetch("/workspace?date=2026-12-10");
  assert.equal(workspace.status, 401);
  assert.equal((await server.fetch("/")).status, 401);

  const mcp = await server.fetch("/mcp", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
  });
  assert.equal(mcp.status, 401);
  const landing = await server.fetch("/", { headers: { "oai-authenticated-user-id": "synthetic-owner" }, redirect: "manual" });
  assert.equal(landing.status, 302);
  assert.match(landing.headers.get("location"), /\/workspace$/);
});
