import { cp, mkdir, readFile, readdir, rm, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { build } from "esbuild";

const root = process.cwd();
const output = resolve(root, "dist");
const hostingPath = await (async () => {
  try {
    await readFile(resolve(root, ".openai/hosting.json"), "utf8");
    return resolve(root, ".openai/hosting.json");
  } catch {
    return resolve(root, ".openai/hosting.json.example");
  }
})();

await rm(output, { recursive: true, force: true });
await mkdir(resolve(output, "server"), { recursive: true });
const hostedMigrationDirectory = resolve(output, ".openai/drizzle");
await mkdir(resolve(hostedMigrationDirectory, "meta"), { recursive: true });
await build({
  entryPoints: [resolve(root, "src/worker.mjs")],
  bundle: true,
  platform: "browser",
  format: "esm",
  target: "es2022",
  outfile: resolve(output, "server/index.js"),
  loader: { ".html": "text" },
});
await cp(hostingPath, resolve(output, ".openai/hosting.json"));

const migrationFiles = (await readdir(resolve(root, "migrations")))
  .filter((name) => /^\d{4}_.+\.sql$/.test(name))
  .sort();
if (migrationFiles.length !== 7) throw new Error("Expected all seven reviewed migrations");

const journalEntries = [];
for (const [idx, name] of migrationFiles.entries()) {
  const sql = await readFile(resolve(root, "migrations", name), "utf8");
  const statements = sql.trim().split(/;\s*(?=(?:CREATE|ALTER|DROP|INSERT|UPDATE|DELETE)\b)/i);
  await writeFile(resolve(hostedMigrationDirectory, name), `${statements.join(";\n--> statement-breakpoint\n")}\n`, "utf8");
  journalEntries.push({ idx, version: "6", when: Date.UTC(2026, 11, 10, 0, idx), tag: name.slice(0, -4), breakpoints: true });
}
await writeFile(resolve(hostedMigrationDirectory, "meta/_journal.json"), `${JSON.stringify({ version: "7", dialect: "sqlite", entries: journalEntries }, null, 2)}\n`, "utf8");
