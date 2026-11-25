import { cp, mkdir, rm } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const source = join(root, "web");
const destination = join(root, "dist");

await rm(destination, { force: true, recursive: true });
await mkdir(join(destination, "lib"), { recursive: true });

for (const file of ["app.js", "report.js", "outdoor.js", "triage.js", "search.js", "config.js", "favicon.svg", "index.html", "styles.css"]) {
  await cp(join(source, file), join(destination, file));
}
await cp(join(source, "lib"), join(destination, "lib"), { recursive: true });

console.log(`Built static frontend at ${destination}`);
