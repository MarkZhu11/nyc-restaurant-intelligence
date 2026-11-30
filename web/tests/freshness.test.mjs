import test from "node:test";
import assert from "node:assert/strict";

import {
  daysOld,
  formatAge,
  formatSnapshotDate,
  freshnessLevel,
  freshnessSummary,
  snapshotIsoDate,
} from "../lib/freshness.mjs";

test("snapshot IDs become readable dates", () => {
  assert.equal(snapshotIsoDate("20261104T160158Z"), "2026-11-04");
  assert.equal(formatSnapshotDate("20261104T160158Z"), "Nov 4, 2026");
  assert.equal(formatSnapshotDate("unpublished"), "—");
  assert.equal(formatSnapshotDate(null), "—");
});

test("age is counted in whole calendar days", () => {
  const today = new Date(2026, 10, 29, 23, 30); // local Nov 29, late evening
  assert.equal(daysOld("2026-11-29", today), 0);
  assert.equal(daysOld("2026-11-28", today), 1);
  assert.equal(daysOld("2026-10-30", today), 30);
  assert.equal(daysOld("2026-12-05", today), 0);
  assert.equal(daysOld("bad", today), null);
});

test("age wording scales from days to years", () => {
  assert.deepEqual(
    [0, 1, 9, 30, 59, 90, 400, 900].map(formatAge),
    [
      "today",
      "yesterday",
      "9 days ago",
      "4 weeks ago",
      "8 weeks ago",
      "3 months ago",
      "13 months ago",
      "2 years ago",
    ],
  );
  assert.equal(formatAge(null), "");
});

test("freshness levels and summary", () => {
  assert.deepEqual([10, 35, 36, 75, 76, null].map(freshnessLevel), [
    "current",
    "current",
    "aging",
    "aging",
    "stale",
    "unknown",
  ]);
  const summary = freshnessSummary(
    {
      snapshot_id: "20261104T160158Z",
      enrichment_id: "20261110T031004Z",
      data_as_of_date: "2026-10-30",
    },
    new Date(2026, 10, 29),
  );
  assert.deepEqual(summary, {
    dataAsOf: "Oct 30, 2026",
    age: "4 weeks ago",
    level: "current",
    dataAsOfText: "Oct 30, 2026 · 4 weeks ago",
    update: "Nov 4, 2026",
    neighborhoodUpdate: "Nov 10, 2026",
  });
  assert.equal(freshnessSummary(null), null);
});
