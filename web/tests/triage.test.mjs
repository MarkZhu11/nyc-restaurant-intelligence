import test from "node:test";
import assert from "node:assert/strict";

import {
  complaintCountLabel,
  describeTriageLift,
  isNtaCode,
  neighborhoodOptionLabel,
  sortNeighborhoodsByName,
  summarizeComplaints,
} from "../lib/triage.mjs";

test("NTA codes are validated before a request", () => {
  assert.equal(isNtaCode("MN0303"), true);
  assert.equal(isNtaCode("mn0303"), true);
  assert.equal(isNtaCode("MN03031"), false);
  assert.equal(isNtaCode("drop table"), false);
});

test("neighborhood labels show rank only when ranked", () => {
  assert.equal(
    neighborhoodOptionLabel({ nta_name: "Elmhurst", rated_restaurants: 292, nta_risk_rank: 9 }),
    "Elmhurst · #9 · 292 rated restaurants",
  );
  assert.equal(
    neighborhoodOptionLabel({ nta_code: "BX9901", rated_restaurants: 1, nta_risk_rank: null }),
    "BX9901 · 1 rated restaurant · unranked",
  );
  assert.deepEqual(
    sortNeighborhoodsByName([{ nta_name: "Woodside" }, { nta_name: "Astoria" }]).map((n) => n.nta_name),
    ["Astoria", "Woodside"],
  );
});

test("triage lift compares the ranked list with a random pick", () => {
  const sentence = describeTriageLift(
    { rated_restaurants: 549, expected_c_range_in_top_25: 8.8, expected_c_range_rate: 0.1815 },
  );
  assert.match(sentence, /top 25 should find about 8\.8 C-range inspections, versus 4\.5/);
  assert.match(
    describeTriageLift({ rated_restaurants: 12, expected_c_range_in_top_25: 3, expected_c_range_rate: 0.25 }),
    /All 12 rated restaurants fit/,
  );
});

test("complaint labels separate hygiene, illness and shared addresses", () => {
  assert.equal(complaintCountLabel({ complaints_365d: 0 }), "None in 12 months");
  assert.equal(
    complaintCountLabel({ complaints_365d: 3, hygiene_365d: 2, illness_365d: 1 }),
    "3 complaints (2 hygiene, 1 illness)",
  );
  assert.equal(
    complaintCountLabel({ complaints_365d: 1, complaints_shared_address: true }),
    "1 complaint · shared address",
  );
});

test("complaint summary distinguishes unavailable, none, and recent", () => {
  assert.equal(summarizeComplaints(null).state, "unavailable");
  assert.equal(summarizeComplaints({ available: true, summary: null }).state, "none");
  const recent = summarizeComplaints({
    available: true,
    summary: {
      complaints_as_of: "2026-11-25",
      complaints_90d: 1,
      complaints_365d: 2,
      hygiene_365d: 1,
      illness_365d: 1,
      other_365d: 0,
      complaints_total: 4,
      last_complaint_date: "2026-10-01",
      shared_address: false,
      recent_complaints: [{ date: "2026-10-01", descriptor: "Rodents/Insects/Garbage" }],
    },
  });
  assert.equal(recent.state, "recent");
  assert.equal(recent.headline, "311: 2 food complaints in the 12 months before 2026-11-25.");
  assert.equal(recent.recent.length, 1);
});

test("the triage list names the part that added the most points", async () => {
  const { triageTopDriver } = await import("../lib/triage.mjs");
  assert.deepEqual(
    triageTopDriver({ routine_average_points: 30.04, latest_scored_points: 25, non_a_share_points: 8, recent_repeat_points: null }),
    { label: "Recent routine inspection average", points: 30, maxPoints: 45 },
  );
  assert.equal(triageTopDriver({ routine_average_points: 0, latest_scored_points: null }), null);
});
