import test from "node:test";
import assert from "node:assert/strict";

import {
  componentPercent,
  formatEvidenceConfidence,
  formatRiskBand,
  formatRiskObserved,
  riskTone,
} from "../lib/risk.mjs";

test("risk bands and confidence labels are stable product language", () => {
  assert.equal(formatRiskBand("low"), "Low");
  assert.equal(formatRiskBand("watch"), "Watch");
  assert.equal(formatRiskBand("elevated"), "Elevated");
  assert.equal(formatRiskBand("high"), "High");
  assert.equal(riskTone("watch"), "watch");
  assert.equal(formatEvidenceConfidence("moderate"), "Moderate");
});

test("component progress is bounded and unavailable evidence has no fill", () => {
  assert.equal(componentPercent(10, 20), 50);
  assert.equal(componentPercent(30, 20), 100);
  assert.equal(componentPercent(-5, 20), 0);
  assert.equal(componentPercent(null, 20, false), 0);
});

test("observed evidence explains comparable and unavailable trend signals", () => {
  assert.equal(
    formatRiskObserved("score_trend", {
      score_trend_comparable: true,
      recent_score_change: -18,
    }),
    "Latest comparable score improved by 18 points",
  );
  assert.equal(
    formatRiskObserved("score_trend", {
      score_trend_comparable: false,
      previous_scored_score: 13,
    }),
    "Latest scored inspections use different programs",
  );
});

test("missing non-A evidence stays unavailable instead of becoming zero", () => {
  assert.equal(
    formatRiskObserved("non_a_history", { historical_non_a_rate: null }),
    "unavailable of valid grades were B or C",
  );
});
