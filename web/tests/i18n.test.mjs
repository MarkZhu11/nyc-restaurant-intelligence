import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { createTranslator, DICTIONARY_LANGUAGES, LANGUAGES, normalize, pickLanguage } from "../lib/i18n.mjs";
import { extractFragments } from "../lib/i18n-extract.mjs";
import { MESSAGES } from "../i18n/messages.mjs";

const CODES = LANGUAGES.map((l) => l.code);
const DICTIONARY_CODES = DICTIONARY_LANGUAGES.map((l) => l.code);

test("language choice: URL, then saved, then browser, then English", () => {
  assert.equal(pickLanguage({ search: "?lang=zh", stored: "en", preferred: ["en"] }), "zh");
  assert.equal(pickLanguage({ search: "?lang=xx", stored: "zh", preferred: ["en"] }), "zh");
  assert.equal(pickLanguage({ stored: "fr", preferred: ["zh-TW", "en"] }), "zh");
  // Languages that are not offered yet fall back to English, even when saved earlier.
  assert.equal(pickLanguage({ search: "?lang=ja", stored: "es", preferred: ["bn-BD"] }), "en");
  assert.equal(pickLanguage({ preferred: ["fr-FR"] }), "en");
  assert.equal(pickLanguage(), "en");
});

test("the menu offers English and Chinese; the dictionary keeps columns for five more", () => {
  assert.deepEqual(CODES, ["en", "zh"]);
  assert.deepEqual(DICTIONARY_CODES, ["en", "zh", "es", "ja", "ko", "it", "bn"]);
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
      assert.ok(DICTIONARY_CODES.includes(code), `${code} in ${source}`);
      assert.ok(normalize(text).length > 0, `${code} empty for ${source}`);
    }
  }
});

const PAGES = [
  "../../sites/market-trend-dashboard/portal/index.html",
  "../../sites/market-trend-dashboard/portal/about.html",
  "../../sites/market-trend-dashboard/portal/login.html",
  "../index.html",
  "../../sites/market-trend-dashboard/trend/index.html",
  "../../sites/market-trend-dashboard/trend/method.html",
  "../../sites/market-trend-dashboard/neighborhood/index.html",
  "../../sites/market-trend-dashboard/changes/index.html",
  "../../sites/market-trend-dashboard/assistant/index.html",
  "../../sites/market-trend-dashboard/portal/design.html",
];
// Names, codes and dataset titles that stay as written in every language.
const KEEP = new Set([
  "Restaurant Intelligence", "RI", "NYC", "A", "B", "C", "S",
  // Borough badges (M B Q X S) and subway-line badges (R I T N A) are symbols, not words.
  "M", "Q", "X", "R", "I", "T", "N", "n", "AI", "AUC", "CAMIS", "DOHMH", "NTA", "ACS",
  "2020 NTA", "Rules v2", "JSON", "CSV (Excel)", "Dining Out NYC", "DOHMH Restaurant Inspection Results",
  "2020 Neighborhood Tabulation Areas", "2020 Census tract → NTA crosswalk", "ACS 2024 5-year estimates",
]);

for (const page of PAGES) {
  test(`${page.split("/").slice(-2).join("/")} is fully translated into every offered language`, () => {
    const html = readFileSync(new URL(page, import.meta.url), "utf8");
    const translate = createTranslator(MESSAGES);
    const fragments = extractFragments(html).filter((text) => !KEEP.has(text));
    for (const code of CODES) {
      const missing = fragments.filter((text) => {
        const sourceIsZh = /[一-鿿]/.test(text);
        if ((code === "zh" && sourceIsZh) || (code === "en" && !sourceIsZh)) return false;
        return translate(text, code) == null;
      });
      assert.deepEqual(missing, [], `${code} is missing translations`);
    }
  });
}
