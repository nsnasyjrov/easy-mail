import { copyFileSync, mkdirSync } from "node:fs";

mkdirSync("dist/server", { recursive: true });
copyFileSync("src/worker.mjs", "dist/server/index.js");
