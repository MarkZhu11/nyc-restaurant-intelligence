import test from "node:test";
import assert from "node:assert/strict";

import {
  driverWidth,
  formatDuration,
  formatModelValue,
  formatProbability,
  modelEvidenceNote,
  modelFeatureLabel,
  modelHeadline,
  splitDrivers,
} from "../lib/risk-model.mjs";

test("feature values are formatted by kind", () => {
  assert.equal(formatModelValue("pest_ever", true), "Yes");
  assert.equal(formatModelValue("last_closed", false), "No");
  assert.equal(formatModelValue("non_a_share", 0.333), "33%");
  assert.equal(formatModelValue("days_since_first", 1186), "3.2 years");
  assert.equal(formatModelValue("days_since_last", 40), "40 days");
  assert.equal(formatModelValue("routine_avg_3", 17.333), "17.3");
  assert.equal(formatModelValue("cuisine", "Chinese"), "Chinese");
  assert.equal(formatModelValue("last_score", null), "not on record");
  assert.equal(formatDuration(200), "7 months");
});

test("unknown features fall back to their key", () => {
  assert.equal(modelFeatureLabel("cuisine"), "Cuisine");
  assert.equal(modelFeatureLabel("new_feature"), "new_feature");
});

test("drivers split by SHAP sign, strongest first, from JSON or arrays", () => {
  const drivers = JSON.stringify([
    { feature: "a", shap: 0.1 },
    { feature: "b", shap: -0.5 },
    { feature: "c", shap: 0.4 },
    { feature: "d", shap: "bad" },
  ]);
  const { raises, lowers } = splitDrivers(drivers);
  assert.deepEqual(raises.map((driver) => driver.feature), ["c", "a"]);
  assert.deepEqual(lowers.map((driver) => driver.feature), ["b"]);
  assert.deepEqual(splitDrivers("not json"), { raises: [], lowers: [] });
});

test("driver bars are bounded", () => {
  assert.equal(driverWidth(0.5, 0.5), 100);
  assert.equal(driverWidth(0.01, 1), 8);
  assert.equal(driverWidth(0.2, 0), 8);
});

test("headline compares the estimate with the citywide rate", () => {
  assert.equal(formatProbability(0.42), "42%");
  const high = modelHeadline({ probability: 0.55, base_rate: 0.27, percentile: 91.2 });
  assert.match(high, /55% chance/);
  assert.match(high, /2\.0× the citywide rate of 27%/);
  assert.match(high, /Higher than 91% of scored restaurants/);
  assert.match(modelHeadline({ probability: 0.1, base_rate: 0.27 }), /below the citywide rate/);
  assert.match(modelHeadline({ probability: 0.27, base_rate: 0.27 }), /close to the citywide rate/);
  assert.equal(modelHeadline(null), "");
});

test("thin history gets an explicit caution", () => {
  assert.match(modelEvidenceNote({ prior_scored_inspections: 1 }), /extra caution/);
  assert.equal(modelEvidenceNote({ prior_scored_inspections: 4 }), "Based on 4 earlier scored inspections.");
});
