import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { createTranslator, LANGUAGES, normalize, pickLanguage } from "../lib/i18n.mjs";
import { extractFragments } from "../lib/i18n-extract.mjs";
import { MESSAGES } from "../i18n/messages.mjs";

const CODES = LANGUAGES.map((l) => l.code);

test("language choice: URL, then saved, then browser, then English", () => {
  assert.equal(pickLanguage({ search: "?lang=ja", stored: "es", preferred: ["ko"] }), "ja");
  assert.equal(pickLanguage({ search: "?lang=xx", stored: "es", preferred: ["ko"] }), "es");
  assert.equal(pickLanguage({ stored: "fr", preferred: ["zh-TW", "en"] }), "zh");
  assert.equal(pickLanguage({ preferred: ["bn-BD"] }), "bn");
  assert.equal(pickLanguage({ preferred: ["fr-FR"] }), "en");
  assert.equal(pickLanguage(), "en");
});

test("seven languages including the two added for restaurant owners", () => {
  assert.deepEqual(CODES, ["en", "zh", "es", "ja", "ko", "it", "bn"]);
});

test("translator looks up normalized source text and falls back to null", () => {
  const translate = createTranslator(
    { "Market  trends": { zh: "市场趋势" }, "工具": { en: "Tools" } },
    [{ re: /^(\d+) of (\d+) selected$/, zh: (a, b) => `已选 ${a}/${b}` }],
  );
  assert.equal(translate("  Market\n trends ", "zh"), "市场趋势");
  assert.equal(translate("工具", "en"), "Tools");
  assert.equal(translate("工具", "ja"), null);
  assert.equal(translate("2 of 4 selected", "zh"), "已选 2/4");
  assert.equal(translate("", "zh"), null);
});

test("every dictionary row uses known languages and non-empty text", () => {
  for (const [source, row] of Object.entries(MESSAGES)) {
    assert.equal(normalize(source), source, `source must be normalized: ${source}`);
    for (const [code, text] of Object.entries(row)) {
      assert.ok(CODES.includes(code), `${code} in ${source}`);
      assert.ok(normalize(text).length > 0, `${code} empty for ${source}`);
    }
  }
});

test("the portal home is fully translated into every language", () => {
  const html = readFileSync(
    new URL("../../sites/market-trend-dashboard/portal/index.html", import.meta.url),
    "utf8",
  );
  const translate = createTranslator(MESSAGES);
  const keep = new Set(["Restaurant Intelligence", "RI", "NYC", "A", "B", "AI", "DOHMH Restaurant Inspection Results", "2020 Neighborhood Tabulation Areas", "2020 Census tract → NTA crosswalk", "ACS 2024 5-year estimates", "Dining Out NYC"]);
  const fragments = extractFragments(html).filter((text) => !keep.has(text));
  for (const code of CODES) {
    const missing = fragments.filter((text) => {
      const sourceIsZh = /[一-鿿]/.test(text);
      if ((code === "zh" && sourceIsZh) || (code === "en" && !sourceIsZh)) return false;
      return translate(text, code) == null;
    });
    assert.deepEqual(missing, [], `${code} is missing translations`);
  }
});
