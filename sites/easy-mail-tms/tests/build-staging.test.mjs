import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import { test } from "node:test";

test("Sites artifact packages all ordered D1 migrations under .openai/drizzle", async () => {
  const migrationDirectory = new URL("../dist/.openai/drizzle/", import.meta.url);
  const files = (await readdir(migrationDirectory)).filter((name) => name.endsWith(".sql")).sort();
  assert.deepEqual(files, [
    "0001_core.sql",
    "0002_workspace_challenges.sql",
    "0003_mutation_guards.sql",
    "0004_legacy_tms_settings.sql",
    "0005_knowledge_base.sql",
    "0006_historical_import.sql",
    "0007_inc_mapping_cardinality.sql",
  ]);
  const journal = JSON.parse(await readFile(new URL("../dist/.openai/drizzle/meta/_journal.json", import.meta.url), "utf8"));
  assert.equal(journal.dialect, "sqlite");
  assert.equal(journal.entries.length, 7);
  assert.deepEqual(journal.entries.map((entry) => entry.tag), files.map((name) => name.slice(0, -4)));
  assert.ok(journal.entries.every((entry) => entry.breakpoints === true));
});
