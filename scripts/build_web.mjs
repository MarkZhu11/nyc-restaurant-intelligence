import { cp, mkdir, rm } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const source = join(root, "web");
const destination = join(root, "dist");

await rm(destination, { force: true, recursive: true });
await mkdir(join(destination, "lib"), { recursive: true });

for (const file of [
  "app.js",
  "report.js",
  "outdoor.js",
  "triage.js",
  "search.js",
  "map.js",
  "charts.js",
  "locations.js",
  "config.js",
  "favicon.svg",
  "index.html",
  "styles.css",
  "viz.css",
]) {
  await cp(join(source, file), join(destination, file));
}
for (const directory of ["lib", "vendor", "data"]) {
  await cp(join(source, directory), join(destination, directory), { recursive: true });
}

console.log(`Built static frontend at ${destination}`);
