import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createTestHarness } from "wrangler";
import { applyLegacySettings, previewLegacySettings } from "../src/legacy-settings.mjs";

const server = createTestHarness({ workers: [{ configPath: "./wrangler.toml" }] });
const worker = server.getWorker();
let db;

before(async () => {
  await server.listen();
  await worker.applyD1Migrations("DB");
  db = (await worker.getEnv()).DB;
});

after(async () => server.close());

function settings(overrides = {}) {
  return {
    type: "TMS_settings_export",
    version: 1,
    exportedAt: "2026-12-10T12:00:00.000Z",
    nickname: "Synthetic",
    theme: "dark",
    favorites: [{ code: "SYN-PROJECT", comment: "synthetic favorite" }],
    tasks: [{ number: "GT-SYN-1", project: "SYN-PROJECT", comment: "synthetic task" }],
    ...overrides,
  };
}

test("legacy settings import preview is read-only and flags explicit conflicts", async () => {
  const ownerId = `settings-${crypto.randomUUID()}`;
  await db.prepare("INSERT INTO tms_user_settings(owner_id, nickname, theme, updated_at) VALUES (?, 'Existing', 'light', 'now')").bind(ownerId).run();
  await db.prepare("INSERT INTO tms_favorite_projects(owner_id, project_code, comment) VALUES (?, 'SYN-PROJECT', 'old comment')").bind(ownerId).run();
  const preview = await previewLegacySettings(db, ownerId, settings());
  assert.equal(preview.counts.conflicts, 2);
  assert.equal(preview.projects[0].status, "conflict");
  assert.equal(preview.tasks[0].status, "new");
  const projects = await db.prepare("SELECT comment FROM tms_favorite_projects WHERE owner_id = ?").bind(ownerId).first();
  assert.equal(projects.comment, "old comment");
});

test("legacy settings import requires explicit conflict choices and never replaces on omission", async () => {
  const ownerId = `settings-keep-${crypto.randomUUID()}`;
  await db.prepare("INSERT INTO tms_user_settings(owner_id, nickname, theme, updated_at) VALUES (?, 'Existing', 'light', 'now')").bind(ownerId).run();
  await db.prepare("INSERT INTO tms_favorite_projects(owner_id, project_code, comment) VALUES (?, 'SYN-PROJECT', 'old comment')").bind(ownerId).run();
  await assert.rejects(applyLegacySettings(db, ownerId, settings(), {}), { code: "settings_import_invalid" });
  const unchanged = await db.prepare("SELECT comment FROM tms_favorite_projects WHERE owner_id = ?").bind(ownerId).first();
  assert.equal(unchanged.comment, "old comment");
  await applyLegacySettings(db, ownerId, settings(), {
    settings: "keep",
    favorite_project: { "SYN-PROJECT": "keep" },
  });
  const after = await db.prepare("SELECT comment FROM tms_favorite_projects WHERE owner_id = ?").bind(ownerId).first();
  const importedTask = await db.prepare("SELECT comment FROM tms_favorite_tasks WHERE owner_id = ?").bind(ownerId).first();
  const savedSettings = await db.prepare("SELECT nickname, theme FROM tms_user_settings WHERE owner_id = ?").bind(ownerId).first();
  assert.equal(after.comment, "old comment");
  assert.equal(importedTask.comment, "synthetic task");
  assert.deepEqual(savedSettings, { nickname: "Existing", theme: "light" });
});

test("legacy settings conflict replacement is explicit and duplicate keys are rejected", async () => {
  const ownerId = `settings-replace-${crypto.randomUUID()}`;
  await db.prepare("INSERT INTO tms_favorite_projects(owner_id, project_code, comment) VALUES (?, 'SYN-PROJECT', 'old comment')").bind(ownerId).run();
  await applyLegacySettings(db, ownerId, settings(), { favorite_project: { "SYN-PROJECT": "replace" } });
  const updated = await db.prepare("SELECT comment FROM tms_favorite_projects WHERE owner_id = ?").bind(ownerId).first();
  assert.equal(updated.comment, "synthetic favorite");
  await assert.rejects(previewLegacySettings(db, ownerId, settings({ favorites: [
    { code: "DUP", comment: "a" }, { code: "DUP", comment: "b" },
  ] })), { code: "settings_import_invalid" });
});
