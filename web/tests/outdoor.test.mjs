import test from "node:test";
import assert from "node:assert/strict";

import {
  barPercent,
  boroughOptions,
  candidateEvidence,
  candidatesCsv,
  cityPenetration,
  filterNtas,
  complianceChecklist,
  formatCompliance,
  formatTier,
  sortNtas,
  tierCounts,
  tierTone,
} from "../lib/outdoor.mjs";

const ntas = [
  { nta_code: "QN0101", nta_name: "Astoria", borough: "Queens", restaurant_count: 60, outdoor_count: 1, penetration: 0.0167, penetration_tier: "low" },
  { nta_code: "MN0301", nta_name: "East Village", borough: "Manhattan", restaurant_count: 40, outdoor_count: 20, penetration: 0.5, penetration_tier: "high" },
  { nta_code: "BK0101", nta_name: "Tiny", borough: "Brooklyn", restaurant_count: 5, outdoor_count: 3, penetration: 0.6, penetration_tier: "insufficient_sample" },
  { nta_code: "MN0302", nta_name: "Chinatown", borough: "Manhattan", restaurant_count: 80, outdoor_count: 30, penetration: 0.375, penetration_tier: "high" },
];

test("tier labels never call a neighborhood an opportunity", () => {
  assert.equal(formatTier("high"), "Above city rate");
  assert.equal(formatTier("insufficient_sample"), "Too few restaurants");
  assert.equal(formatTier("other"), "Unavailable");
  assert.equal(tierTone("high"), "positive");
  assert.equal(formatCompliance(undefined), "Not assessed");
});

test("ntas sort by tier, then penetration, and filter by borough, tier and text", () => {
  assert.deepEqual(sortNtas(ntas).map((nta) => nta.nta_code), ["MN0301", "MN0302", "QN0101", "BK0101"]);
  assert.equal(filterNtas(ntas, { borough: "Manhattan" }).length, 2);
  assert.equal(filterNtas(ntas, { tier: "low" })[0].nta_code, "QN0101");
  assert.equal(filterNtas(ntas, { query: "china" })[0].nta_code, "MN0302");
  assert.deepEqual(boroughOptions(ntas), ["Brooklyn", "Manhattan", "Queens"]);
  assert.deepEqual(tierCounts(ntas), { high: 2, typical: 0, low: 1, insufficient_sample: 1 });
});

test("city penetration sums counts instead of averaging rates", () => {
  const city = cityPenetration(ntas);
  assert.equal(city.restaurants, 185);
  assert.equal(city.outdoor, 54);
  assert.ok(Math.abs(city.penetration - 54 / 185) < 1e-9);
  assert.equal(barPercent(0.25, 0.5), 50);
  assert.equal(barPercent(null, 0.5), 0);
});

test("candidate evidence is plain language and handles missing coordinates", () => {
  assert.deepEqual(
    candidateEvidence({
      nearby_outdoor_count_100m: 3,
      same_cuisine_nta_restaurant_count: 10,
      same_cuisine_nta_outdoor_count: 4,
      cuisine_description: "Italian",
    }),
    ["3 outdoor restaurants within 100 m", "4 of 10 Italian restaurants here have outdoor seating"],
  );
  assert.equal(candidateEvidence({ nearby_outdoor_count_100m: 1, nearby_outdoor_count_250m: 6 })[0], "6 outdoor restaurants within 250 m");
  assert.deepEqual(candidateEvidence({ nearby_outdoor_count_100m: 0, nearest_outdoor_meters: 240.4 }), [
    "nearest outdoor restaurant about 240 m away",
  ]);
  assert.deepEqual(candidateEvidence({ nearby_outdoor_count_100m: 0, nearest_outdoor_meters: null, not_yet_inspected: true }), [
    "no outdoor restaurant within about 500 m",
    "not yet inspected (new permit)",
  ]);
});

test("candidate csv escapes commas and quotes", () => {
  const csv = candidatesCsv([{ camis: "10000001", dba: 'JOE\'S, "THE" PIZZA', compliance_status: "not_assessed" }], { nta_code: "MN0301" });
  const [header, row] = csv.split("\n");
  assert.ok(header.startsWith("nta_code,camis,dba"));
  assert.ok(row.startsWith('MN0301,10000001,"JOE\'S, ""THE"" PIZZA"'));
  assert.ok(row.endsWith(",not_assessed"));
});

import {
  adoptionTone,
  candidateFlags,
  formatAdoptionBand,
  formatScore,
  scoreComponents,
} from "../lib/outdoor.mjs";

test("adoption score helpers label bands, components and flags", () => {
  assert.equal(formatAdoptionBand("very_high"), "Very high");
  assert.equal(formatAdoptionBand(undefined), "Unavailable");
  assert.equal(adoptionTone("high"), "positive");
  assert.equal(formatScore(72.6), "73");
  assert.equal(formatScore(null), "—");
  const components = scoreComponents({
    score_components: [{ id: "street_cluster", points: 25, maxPoints: 25, available: true }],
  });
  assert.equal(components[0].label, "Street cluster");
  assert.deepEqual(scoreComponents({}), []);
  const flags = candidateFlags({
    shared_address_venue: true,
    restaurants_at_address: 7,
    possible_same_site: true,
    stale_record: false,
  });
  assert.deepEqual(flags.map((flag) => flag.id), ["shared_address", "same_site"]);
  assert.ok(flags[0].label.includes("7 restaurants"));
});

test("complianceChecklist says what public data answers and what to check on site", () => {
  const items = complianceChecklist({ stale_record: false, possible_same_site: true, shared_address_venue: true, restaurants_at_address: 12 });
  assert.deepEqual(items.map((item) => [item.id, item.status]), [
    ["open", "ok"],
    ["license", "warn"],
    ["frontage", "warn"],
    ["site", "check"],
  ]);
  assert.match(items[2].note, /12 restaurants share this address/);
});
