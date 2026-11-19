import test from "node:test";
import assert from "node:assert/strict";

import {
  bandOutcome,
  bestIndexes,
  buildComparisonTakeaways,
  buildRiskVerdict,
  rankRiskDrivers,
} from "../lib/insights.mjs";

const components = [
  { id: "routine_average", label: "Recent routine inspection average", points: 36.2, maxPoints: 45, available: true },
  { id: "latest_scored", label: "Latest scored inspection", points: 8.9, maxPoints: 25, available: true },
  { id: "non_a_share", label: "Historical non-A grades", points: 0, maxPoints: 20, available: true },
  { id: "recent_repeats", label: "Recently repeated violations", points: null, maxPoints: 10, available: false },
];

test("drivers are ranked by contribution and unavailable evidence is excluded", () => {
  const ranked = rankRiskDrivers(components);
  assert.deepEqual(ranked.map((driver) => driver.id), ["routine_average", "latest_scored", "non_a_share"]);
  assert.ok(Math.abs(ranked[0].share - 36.2 / 45.1) < 1e-9);
});

test("risk verdict states the back-tested band outcome and the main driver", () => {
  const verdict = buildRiskVerdict(
    { risk_band: "watch", methodology_version: "risk_rules_v2_2026_11" },
    components,
  );
  assert.equal(verdict.lines[0], "Mostly routine findings, with a few signals worth watching.");
  assert.match(verdict.lines[1], /13% of restaurants in this band scored 28 or more .* 19% city-wide/);
  assert.equal(verdict.lines[2], "Main driver: recent routine inspection average.");
});

test("insufficient evidence never claims a calibrated outcome", () => {
  const verdict = buildRiskVerdict(
    { risk_band: "insufficient_evidence", methodology_version: "risk_rules_v2_2026_11" },
    components,
  );
  assert.equal(bandOutcome("risk_rules_v2_2026_11", "insufficient_evidence"), null);
  assert.ok(verdict.lines.every((line) => !line.includes("back-test")));
  assert.equal(bandOutcome("risk_rules_v1_2026_11", "watch"), null);
});

test("small differences in routine averages are not called a winner", () => {
  const { takeaways } = buildComparisonTakeaways([
    { dba: "A", recent_routine_mean_score: 22, recent_routine_count: 3 },
    { dba: "B", recent_routine_mean_score: 23, recent_routine_count: 3 },
  ]);
  assert.match(takeaways[0], /within 1\.0 points of each other \(22\.0–23\.0\), so there is no clear leader/);
});

test("best-value highlighting ignores ties and missing values", () => {
  assert.deepEqual(bestIndexes([22.5, 23, null], "min"), [0]);
  assert.deepEqual(bestIndexes([0.5, 1], "max"), [1]);
  assert.deepEqual(bestIndexes([10, 10], "min"), []);
  assert.deepEqual(bestIndexes([10, null], "min"), []);
});

test("comparison takeaways lead with like-for-like averages and flag thin or stale evidence", () => {
  const { takeaways, cautions } = buildComparisonTakeaways([
    {
      dba: "A",
      recent_routine_mean_score: 12,
      recent_routine_count: 3,
      grade_a_share: 1,
      latest_scored_score: 10,
      latest_inspection_date: "2026-10-01",
      latest_scored_inspection_date: "2026-09-01",
    },
    {
      dba: "B",
      recent_routine_mean_score: 30,
      recent_routine_count: 1,
      grade_a_share: 0.5,
      latest_scored_score: 31,
      latest_inspection_date: "2024-05-01",
      latest_scored_inspection_date: "2024-05-01",
    },
  ]);
  assert.match(takeaways[0], /^A has the cleanest recent routine inspections \(average 12\.0\), B the weakest \(30\.0\)/);
  assert.ok(takeaways.some((line) => line.startsWith("B scored in the C range")));
  assert.ok(cautions.some((line) => line.includes("more than a year apart")));
  assert.ok(cautions.some((line) => line.startsWith("B has fewer than two routine inspections")));
  assert.ok(cautions.some((line) => line.startsWith("A had a more recent unscored inspection")));
});
