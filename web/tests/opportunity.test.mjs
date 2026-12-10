import test from "node:test";
import assert from "node:assert/strict";

import {
  CUISINE_FACTOR_ID,
  readableIdDate,
  readableIsoDate,
  demandProvenance,
  demandSummary,
  formatFactorValue,
  openingsAlignmentNote,
  cuisinePercentiles,
  defaultWeights,
  formatMoney,
  gapPhrase,
  percentileRanks,
  rankNeighborhoods,
  rankingCsv,
  weightShares,
} from "../../sites/market-trend-dashboard/neighborhood/lib/opportunity.mjs";

const report = {
  factors: [
    { id: "population", default_weight: 50 },
    { id: "restaurants_per_1000", default_weight: 50 },
  ],
  nta_order: ["A", "B", "C"],
  neighborhoods: [
    { nta_code: "A", borough: "Queens", percentiles: { population: 1, restaurants_per_1000: 0 } },
    { nta_code: "B", borough: "Bronx", percentiles: { population: 0.5, restaurants_per_1000: 1 } },
    { nta_code: "C", borough: "Queens", percentiles: { population: 0, restaurants_per_1000: 0.5 } },
  ],
  cuisine_matrix: {
    Thai: {
      observed: [0, 5, 1],
      expected: [4, 4, 1.5],
      headroom: [1, -0.25, null],
      is_gap: [true, false, false],
    },
  },
};

test("percentile ranks share ties and keep nulls", () => {
  assert.deepEqual(percentileRanks([3, 1, 2]), [1, 0, 0.5]);
  assert.deepEqual(percentileRanks([1, 1, 2]), [0.25, 0.25, 1]);
  assert.deepEqual(percentileRanks([null, 5]), [null, 1]);
});

test("weights normalize and refuse all-zero", () => {
  assert.deepEqual(weightShares({ a: 1, b: 3 }), { a: 0.25, b: 0.75 });
  assert.equal(weightShares({ a: 0, b: 0 }), null);
});

test("default weights rank like the Python artifact", () => {
  const ranked = rankNeighborhoods(report, defaultWeights(report));
  assert.deepEqual(
    ranked.map((row) => [row.nta_code, row.score]),
    [
      ["B", 75],
      ["A", 50],
      ["C", 25],
    ],
  );
  assert.deepEqual(
    ranked.map((row) => row.rank),
    [1, 2, 3],
  );
});

test("a target cuisine adds headroom and peers-lack-it scores zero", () => {
  assert.deepEqual(cuisinePercentiles(report, "Thai"), [1, 0, 0]);
  const ranked = rankNeighborhoods(report, defaultWeights(report), {
    cuisine: "Thai",
    cuisineWeight: 100,
  });
  assert.equal(ranked[0].nta_code, "A");
  assert.equal(ranked[0].percentiles[CUISINE_FACTOR_ID], 1);
  assert.equal(ranked[0].cell.isGap, true);
});

test("borough filter keeps city-wide ranks", () => {
  const ranked = rankNeighborhoods(report, defaultWeights(report), { borough: "Queens" });
  assert.deepEqual(
    ranked.map((row) => [row.nta_code, row.rank]),
    [
      ["A", 2],
      ["C", 3],
    ],
  );
});

test("formatting is stable product language", () => {
  assert.equal(formatMoney(105451), "$105k");
  assert.equal(formatMoney(null), "—");
  assert.equal(
    gapPhrase({ observed: 1, expected: 3.9, headroom: 0.7 }),
    "1 here vs 3.9 at peer rate",
  );
  assert.equal(gapPhrase({ observed: 1, expected: 0.2, headroom: null }), "1 here · peers rarely have it");
});

test("provenance dates are readable", () => {
  assert.equal(readableIdDate("20261104T160158Z"), "Nov 4, 2026");
  assert.equal(readableIsoDate("2026-11-29T04:20:07+00:00"), "Nov 29, 2026");
  assert.equal(readableIdDate(undefined), "—");
});

test("demand signals are summarized with sources and no-station wording", () => {
  assert.deepEqual(
    demandProvenance({
      lodes_year: 2024,
      ridership_window_start: "2025-11-01",
      ridership_window_end: "2026-10-31",
    }),
    [
      ["Workers", "LODES 2024"],
      ["Subway", "2025-11-01 to 2026-10-31"],
    ],
  );
  assert.deepEqual(demandProvenance(undefined), []);
  const row = {
    daytime_workers: 157116,
    subway_riders_daily: 118303.4,
    subway_stations_nearby: 3,
    restaurants_per_1000_daytime: 4.567,
  };
  assert.equal(
    demandSummary(row),
    " · 157,116 daytime workers · 118,303 subway entries a day at 3 nearby stations · " +
      "4.57 restaurants per 1,000 residents + workers",
  );
  assert.match(
    demandSummary({ ...row, subway_stations_nearby: 0, subway_riders_daily: 0 }),
    /no subway station within 400 m/,
  );
  assert.equal(demandSummary({}), "");
  assert.equal(formatFactorValue("daytime_workers", row), "157,116");
  assert.equal(formatFactorValue("subway_riders_daily", row), "118,303");
});

test("openings alignment note states direction and sign", () => {
  assert.match(
    openingsAlignmentNote({ score_vs_recent_openings_count_spearman: 0.298 }),
    /saw more openings last year \(Spearman \+0\.30\)/,
  );
  assert.match(
    openingsAlignmentNote({ score_vs_recent_openings_count_spearman: -0.255 }),
    /fewer openings .*-0\.26/,
  );
  assert.equal(openingsAlignmentNote({}), "");
});

test("ranking export keeps rank, weights and data versions", () => {
  const withMeta = {
    ...report,
    restaurant_snapshot_id: "20261104T160158Z",
    enrichment_id: "20261110T031004Z",
    acs_vintage: 2024,
    neighborhoods: report.neighborhoods.map((row) => ({ ...row, nta_name: `NTA ${row.nta_code}`, top_gaps: [{ cuisine: "Thai", observed: 0, expected: 4 }] })),
  };
  const weights = { population: 50, restaurants_per_1000: 50 };
  const rows = rankNeighborhoods(withMeta, weights, { cuisine: "Thai", cuisineWeight: 40 });
  const csv = rankingCsv(rows, withMeta, { weights, cuisine: "Thai", cuisineWeight: 40 });
  const lines = csv.trim().split("\n");
  assert.equal(lines.length, 4);
  assert.ok(lines[0].startsWith("rank,nta_code,nta_name,borough,score,"));
  assert.ok(lines[0].includes(",daytime_workers,subway_riders_daily,restaurants_per_1000_daytime,"));
  assert.ok(lines[0].includes(",target_cuisine,target_cuisine_observed,target_cuisine_expected,target_cuisine_is_gap,"));
  assert.ok(lines[1].startsWith("1,"));
  assert.ok(lines[1].includes(",Thai 0/4,Thai,"));
  assert.ok(lines[1].endsWith(`,population=50; restaurants_per_1000=50; ${CUISINE_FACTOR_ID}=40,20261104T160158Z,20261110T031004Z,2024`));
});

test("topDrivers lists the factors that added the most points", async () => {
  const { topDrivers } = await import("../../sites/market-trend-dashboard/neighborhood/lib/opportunity.mjs");
  assert.deepEqual(
    topDrivers({ contributions: { population: 12.34, daytime_workers: 20, subway_riders_daily: 0 } }),
    [{ id: "daytime_workers", points: 20 }, { id: "population", points: 12.3 }],
  );
  assert.deepEqual(topDrivers({ contributions: {} }), []);
});
