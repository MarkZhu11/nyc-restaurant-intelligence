import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { csvCell, csvFilename, toCsv } from "../lib/csv.mjs";
import { triageCsv } from "../lib/triage.mjs";
import { candidatesCsv } from "../lib/outdoor.mjs";

test("cells are quoted, and formula-looking text is neutralized", () => {
  assert.equal(csvCell(null), "");
  assert.equal(csvCell('He said "hi", twice'), '"He said ""hi"", twice"');
  assert.equal(csvCell("=HYPERLINK(1)"), "'=HYPERLINK(1)");
  assert.equal(csvCell("@cmd"), "'@cmd");
  assert.equal(csvCell("-3"), "-3");
  assert.equal(csvCell(-2.5), "-2.5");
  assert.equal(csvCell({ a: 1 }), '"{""a"":1}"');
});

test("columns accept keys, headers and computed values", () => {
  const csv = toCsv([{ a: 1, b: "x" }], ["a", { key: "b", header: "Bee" }, { key: "c", value: () => "z" }]);
  assert.equal(csv, "a,Bee,c\n1,x,z\n");
});

test("filenames are safe slugs", () => {
  assert.equal(csvFilename("risk-triage", "MN0303", "20261104T160158Z"), "risk-triage_MN0303_20261104T160158Z.csv");
  assert.equal(csvFilename("Where to open: Thai", null, ""), "Where-to-open-Thai.csv");
  assert.equal(csvFilename(), "export.csv");
});

test("triage export carries the neighborhood and data version on every row", () => {
  const csv = triageCsv(
    [{ nta_rank: 1, camis: "50072700", dba: "MAMA FINA'S", risk_score: 100, risk_band: "high" }],
    { nta_code: "MN0303", nta_name: "East Village" },
    { snapshot_id: "20261104T160158Z", data_as_of_date: "2026-10-30" },
  );
  const [header, row] = csv.trim().split("\n");
  assert.ok(header.startsWith("nta_rank,camis,restaurant,"));
  assert.ok(header.endsWith(",nta_code,nta_name,snapshot_id,data_as_of_date"));
  assert.ok(row.startsWith("1,50072700,MAMA FINA'S,"));
  assert.ok(row.endsWith(",MN0303,East Village,20261104T160158Z,2026-10-30"));
});

test("outdoor export adds the data version when it is known", () => {
  const csv = candidatesCsv([{ camis: "1" }], { nta_code: "MN0301" }, { snapshot_id: "S", data_as_of_date: "D" });
  assert.ok(csv.split("\n")[0].endsWith(",snapshot_id,data_as_of_date"));
});

test("the Neighborhood Opportunity copy of csv.mjs is identical", () => {
  const web = readFileSync(new URL("../lib/csv.mjs", import.meta.url), "utf8");
  const neighborhood = readFileSync(
    new URL("../../sites/market-trend-dashboard/neighborhood/lib/csv.mjs", import.meta.url),
    "utf8",
  );
  assert.equal(neighborhood, web);
});

test("the Market Trends copy of csv.mjs is identical", () => {
  const web = readFileSync(new URL("../lib/csv.mjs", import.meta.url), "utf8");
  const trend = readFileSync(
    new URL("../../sites/market-trend-dashboard/trend/lib/csv.mjs", import.meta.url),
    "utf8",
  );
  assert.equal(trend, web);
});
