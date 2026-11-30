import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { GLOSSARY, glossaryEntry } from "../lib/glossary.mjs";

const pages = [
  new URL("../index.html", import.meta.url),
  new URL("../../sites/market-trend-dashboard/neighborhood/index.html", import.meta.url),
];

test("every glossary entry has a term and a plain-language definition", () => {
  for (const [key, entry] of Object.entries(GLOSSARY)) {
    assert.match(key, /^[a-z_]+$/);
    assert.ok(entry.term.length > 0, key);
    assert.ok(entry.definition.length >= 40 && entry.definition.length <= 240, key);
    assert.ok(entry.definition.endsWith("."), key);
  }
  assert.equal(glossaryEntry("missing"), null);
});

test("every term marked up in the pages has a definition", () => {
  for (const page of pages) {
    const html = readFileSync(page, "utf8");
    const keys = [...html.matchAll(/data-term="([^"]+)"/g)].map((m) => m[1]);
    assert.ok(keys.length > 0, page.pathname);
    for (const key of keys) assert.ok(GLOSSARY[key], `${key} in ${page.pathname}`);
  }
});
