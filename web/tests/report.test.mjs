import test from "node:test";
import assert from "node:assert/strict";

import {
  buildCompetitorSummary,
  buildHealthSummary,
  buildNeighborhoodSummary,
  concentrationLabel,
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
    ["summary", "market", "location", "demographics", "anchor", "boundaries"],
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
