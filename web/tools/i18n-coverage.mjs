// Lists visible page text that has no translation yet, per language.
// Usage: node web/tools/i18n-coverage.mjs [lang]
import { readFileSync } from "node:fs";

import { LANGUAGES, normalize } from "../lib/i18n.mjs";
import { MESSAGES } from "../i18n/messages.mjs";
import { extractFragments } from "../lib/i18n-extract.mjs";

const PAGES = [
  "web/index.html",
  "sites/market-trend-dashboard/portal/index.html",
  "sites/market-trend-dashboard/portal/login.html",
  "sites/market-trend-dashboard/neighborhood/index.html",
  "sites/market-trend-dashboard/trend/index.html",
  "sites/market-trend-dashboard/trend/method.html",
  "sites/market-trend-dashboard/portal/about.html",
  "sites/market-trend-dashboard/changes/index.html",
  "sites/market-trend-dashboard/assistant/index.html",
];
const only = process.argv[2];
const table = new Map(Object.entries(MESSAGES).map(([k, v]) => [normalize(k), v]));
for (const page of PAGES) {
  const fragments = extractFragments(readFileSync(page, "utf8"));
  for (const { code } of LANGUAGES) {
    if (only && code !== only) continue;
    const missing = fragments.filter((text) => {
      const row = table.get(text);
      const sourceIsZh = /[一-鿿]/.test(text);
      if ((code === "zh" && sourceIsZh) || (code === "en" && !sourceIsZh)) return false;
      return !row?.[code];
    });
    console.log(`${page} ${code}: ${fragments.length - missing.length}/${fragments.length}`);
    if (only) for (const text of missing) console.log(`  - ${text}`);
  }
}
