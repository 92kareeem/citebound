// Build ESM and CommonJS outputs with plain tsc; no bundler.
//
//   dist/esm  ES modules + .d.ts   (import)
//   dist/cjs  CommonJS + .d.ts     (require), marked with its own package.json
import { execFileSync } from "node:child_process";
import { chmodSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const tsc = createRequire(import.meta.url).resolve("typescript/bin/tsc");
const common = ["src/index.ts", "src/ai-sdk.ts", "src/bin.ts", "--declaration", "--strict", "--target", "ES2022",
  "--lib", "ES2022", "--types", "node", "--skipLibCheck", "--noUncheckedIndexedAccess"];

rmSync(join(root, "dist"), { recursive: true, force: true });
const run = (args) => execFileSync(process.execPath, [tsc, ...args], { cwd: root, stdio: "inherit" });

run([...common, "--module", "NodeNext", "--moduleResolution", "NodeNext", "--outDir", "dist/esm"]);
run([...common, "--module", "CommonJS", "--moduleResolution", "Node10", "--outDir", "dist/cjs"]);

mkdirSync(join(root, "dist/cjs"), { recursive: true });
writeFileSync(join(root, "dist/cjs/package.json"), '{ "type": "commonjs" }\n');
chmodSync(join(root, "dist/esm/bin.js"), 0o755);
console.log("built dist/esm and dist/cjs");
