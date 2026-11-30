import test from "node:test";
import assert from "node:assert/strict";

import {
  buildCompetitorSummary,
  buildHealthSummary,
  buildNeighborhoodSummary,
  buildOpportunityLines,
  buildOutdoorLines,
  concentrationLabel,
  opportunityContext,
  outdoorContext,
  outdoorTierText,
  defaultReportSectionIds,
  normalizeReportText,
  reportFilename,
  reportSections,
  reportTypeConfig,
} from "../lib/report.mjs";

const restaurant = {
  camis: "50043922",
  dba: "JOE & JOHN'S PIZZERIA",
  latest_grade: "A",
  latest_score: 10,
  inspection_count: 4,
  critical_inspection_count: 4,
  critical_inspection_rate: 1,
  repeated_violation_code_count: 2,
  grade_a_share: 1,
  nta_name: "Ridgewood",
  population: 66747,
  nta_restaurant_count: 280,
  restaurants_per_1000_population: 4.2,
  cuisine_hhi: 0.1,
  nta_critical_inspection_rate: 0.801,
  outdoor_dining_penetration: 0.025,
  poverty_rate: 0.135,
  renter_share: 0.794,
  public_transit_share: 0.521,
};

test("report type contracts enforce the intended restaurant counts", () => {
  assert.deepEqual(
    [reportTypeConfig("health").min, reportTypeConfig("health").max],
    [1, 1],
  );
  assert.deepEqual(
    [reportTypeConfig("competitor").min, reportTypeConfig("competitor").max],
    [2, 4],
  );
  assert.deepEqual(
    [reportTypeConfig("neighborhood").min, reportTypeConfig("neighborhood").max],
    [1, 1],
  );
});

test("report section contracts are type-specific and default to all sections", () => {
  assert.deepEqual(
    defaultReportSectionIds("health"),
    ["summary", "snapshot", "location", "drivers", "history", "patterns", "context"],
  );
  assert.deepEqual(
    reportSections("competitor").map((section) => section.id),
    ["summary", "location", "inspection", "neighborhood", "patterns"],
  );
  assert.deepEqual(
    defaultReportSectionIds("neighborhood"),
    ["summary", "market", "location", "demographics", "anchor", "outdoor", "opportunity", "boundaries"],
  );
});

test("report customization text is normalized and bounded", () => {
  assert.equal(normalizeReportText("  Northstar\t Hospitality  ", 80), "Northstar Hospitality");
  assert.equal(
    normalizeReportText("First line  \r\n\r\n\r\n Second\tline", 600, { multiline: true }),
    "First line\n\nSecond line",
  );
  assert.equal(normalizeReportText("１２３", 2), "12");
  assert.equal(normalizeReportText("safe\u0000 note", 80), "safe note");
});

test("health summary reports transparent current-state evidence", () => {
  const summary = buildHealthSummary(restaurant, {
    risk_score: 40,
    risk_band: "watch",
    evidence_confidence: "high",
    peer_restaurant_count: 23,
    peer_critical_inspection_rate: 0.8082,
  });

  assert.match(summary.join(" "), /Grade A/);
  assert.match(summary.join(" "), /40 out of 100/);
  assert.match(summary.join(" "), /4 of 4 inspection events/);
  assert.match(summary.join(" "), /23 other same-cuisine restaurants/);
});

test("competitor summary finds descriptive leaders without forecasting", () => {
  const summary = buildCompetitorSummary([
    restaurant,
    {
      ...restaurant,
      camis: "50061281",
      dba: "JOE & PAT'S",
      latest_score: 13,
      critical_inspection_rate: 0.6,
      grade_a_share: 0.5,
    },
  ]).join(" ");

  assert.match(summary, /JOE & JOHN'S PIZZERIA has the lowest latest inspection score/);
  assert.match(summary, /JOE & PAT'S has the lowest historical critical-inspection rate/);
});

test("neighborhood summary labels HHI and preserves interpretation limits", () => {
  assert.equal(concentrationLabel(0.149), "relatively diversified");
  assert.equal(concentrationLabel(0.15), "moderately concentrated");
  assert.equal(concentrationLabel(0.25), "highly concentrated");
  assert.equal(concentrationLabel(null), "unavailable");

  const summary = buildNeighborhoodSummary(restaurant).join(" ");
  assert.match(summary, /Ridgewood has 66,747 residents/);
  assert.match(summary, /not proof of a market gap/);
});

test("report filenames are stable and filesystem-friendly", () => {
  assert.equal(
    reportFilename("health", [restaurant], { data_as_of_date: "2026-10-30" }),
    "health-joe-john-s-pizzeria-2026-10-30",
  );
});

test("outdoor chapter places the NTA against the city and ranks it", () => {
  const ntas = [
    { nta_code: "A", nta_name: "Alpha", restaurant_count: 100, outdoor_count: 20, penetration: 0.2, city_penetration: 0.066, borough_penetration: 0.07, penetration_lower_95: 0.13, penetration_upper_95: 0.29, penetration_tier: "high", candidate_count: 12 },
    { nta_code: "B", nta_name: "Beta", restaurant_count: 50, outdoor_count: 2, penetration: 0.04, city_penetration: 0.066, penetration_tier: "typical", candidate_count: 0 },
    { nta_code: "C", nta_name: "Tiny", restaurant_count: 10, outdoor_count: 5, penetration: 0.5, penetration_tier: "insufficient_sample" },
  ];
  const alpha = outdoorContext(ntas, "A");
  assert.equal(alpha.rank, 1);
  assert.equal(alpha.rankedCount, 2);
  const lines = buildOutdoorLines(alpha, { dba: "Joe", outdoor_dining_status: "no_match" });
  assert.match(lines[0], /20 of 100 restaurants \(20\.0%\).*clearly above the city rate of 6\.6%/);
  assert.match(lines[1], /13\.0% to 29\.0%/);
  assert.match(lines.at(-1), /12 restaurants here have no license yet/);
  assert.match(buildOutdoorLines(alpha, { dba: "Joe", outdoor_dining_status: "confirmed" }).at(-1), /already has an accepted/);
  assert.equal(outdoorContext(ntas, "C").rank, null);
  assert.equal(outdoorContext(ntas, "Z"), null);
  assert.equal(outdoorTierText("unknown"), "not classified");
});

test("opportunity chapter reads rank, cuisine supply and the back-test caution", () => {
  const artifact = {
    factors: [{ id: "population", label: "Resident population", default_weight: 30 }],
    nta_order: ["A", "B"],
    neighborhoods: [
      { nta_code: "A", nta_name: "Alpha", default_rank: 2, default_score: 61.25, percentiles: { population: 0.4 }, top_gaps: [{ cuisine: "Thai", observed: 0, expected: 3.44 }] },
      { nta_code: "B", nta_name: "Beta", default_rank: 1, default_score: 80, percentiles: { population: 0.9 }, top_gaps: [] },
    ],
    cuisine_matrix: { Pizza: { observed: [3, 9], expected: [8.2, 4], headroom: [0.4, -0.5], is_gap: [true, false] }, Rare: { observed: [0, 0], expected: [0, 0], headroom: [null, null], is_gap: [false, false] } },
    excluded: [{ nta_code: "P", nta_name: "Central Park", reason: "non_residential_nta" }],
    backtest: { status: "ok", gap_lift: 0.4, oversupplied_lift: 1.59 },
  };
  const alpha = opportunityContext(artifact, "A", "Pizza");
  assert.equal(alpha.rank, 2);
  assert.equal(alpha.total, 2);
  assert.equal(alpha.factors[0].percentile, 0.4);
  const lines = buildOpportunityLines(alpha);
  assert.match(lines[0], /Alpha ranks 2 of 2 residential neighborhoods on the default location score \(61\.3 \/ 100\)/);
  assert.match(lines[1], /Pizza: 3 here versus about 8\.2.*a flagged supply gap/);
  assert.match(lines[2], /Thai \(0 vs 3\.4\)/);
  assert.match(lines[3], /0\.4× the expected rate.*1\.59×/);
  assert.match(buildOpportunityLines(opportunityContext(artifact, "B", "Pizza"))[1], /more than its peers/);
  assert.match(buildOpportunityLines(opportunityContext(artifact, "A", "Rare"))[1], /no comparable peer rate/);
  assert.match(buildOpportunityLines(opportunityContext(artifact, "P"))[0], /Central Park is not ranked \(non residential nta\)/);
  assert.equal(opportunityContext(null, "A"), null);
  assert.deepEqual(buildOpportunityLines(null), []);
});
