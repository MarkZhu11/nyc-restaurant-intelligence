import test from "node:test";
import assert from "node:assert/strict";

import {
  closureStatus,
  filterRows,
  formatDate,
  gradeMatrixRows,
  headline,
  restaurantLink,
  retiredNote,
  signed,
  snapshotDate,
  summaryStats,
} from "../../sites/market-trend-dashboard/changes/lib/changes.mjs";

const report = {
  previous: { snapshot_id: "20261104T160158Z", data_through: "2026-10-29" },
  current: { snapshot_id: "20261129T041553Z", data_through: "2026-11-25" },
  inspections: {
    added: 2295,
    added_after_previous: 2270,
    added_backfilled: 25,
    added_first_date: "2026-10-30",
    added_last_date: "2026-11-25",
    retired: { total: 3, aged_out: 2, restaurant_left: 1, latest_aged_out_date: "2023-12-29" },
  },
  grades: { changed: 211, improved: 117, worsened: 94, matrix: { B: { A: 5 }, A: { C: 2 } } },
  closures: { total: 27, reopened: 15 },
  restaurants: { new_listings: 353, new_not_yet_inspected: 340, removed_listings: 219 },
};

test("dates are human readable and immune to time zones", () => {
  assert.equal(formatDate("2026-11-25"), "Nov 25, 2026");
  assert.equal(formatDate("2026-01-01T03:00:00+00:00"), "Jan 1, 2026");
  assert.equal(formatDate(null), "—");
  assert.equal(formatDate("not a date"), "—");
  assert.equal(snapshotDate("20261129T041553Z"), "Nov 29, 2026");
  assert.equal(snapshotDate(""), "—");
});

test("summary stats and headline read from the artifact", () => {
  assert.equal(headline(report), "Inspections recorded from Oct 29, 2026 to Nov 25, 2026");
  const stats = Object.fromEntries(summaryStats(report).map((s) => [s.id, s]));
  assert.equal(stats.added.value, "2,295");
  assert.equal(
    stats.added.note,
    "2,270 dated Oct 30, 2026 to Nov 25, 2026; 25 earlier records added late",
  );
  assert.equal(stats.grades.note, "117 improved · 94 worsened");
  assert.equal(stats.closures.note, "15 already re-opened");
  assert.equal(stats.new.note, "340 not yet inspected");
  assert.equal(stats.removed.value, "219");
});

test("grade matrix leaves the diagonal empty and fills missing cells with zero", () => {
  assert.deepEqual(gradeMatrixRows(report.grades.matrix), [
    { from: "A", cells: [null, 0, 2] },
    { from: "B", cells: [5, null, 0] },
    { from: "C", cells: [0, 0, null] },
  ]);
});

test("filters, links and status text", () => {
  const rows = [
    { camis: "1", boro: "Queens", direction: "improved" },
    { camis: "2", boro: "Queens", direction: "worsened" },
    { camis: "3", boro: "Bronx", direction: "improved" },
  ];
  assert.deepEqual(
    filterRows(rows, { borough: "Queens", direction: "improved" }).map((r) => r.camis),
    ["1"],
  );
  assert.equal(filterRows(rows).length, 3);
  assert.equal(restaurantLink("50012345"), "../restaurant/index.html?tool=risk&camis=50012345");
  assert.equal(closureStatus({ reopened_on: "2026-11-22" }), "Re-opened Nov 22, 2026");
  assert.equal(closureStatus({ reopened_on: null }), "No re-opening on record");
  assert.equal(signed(-1200), "−1,200");
  assert.equal(signed(0), "0");
  assert.match(retiredNote(report.inspections.retired), /3 older .*2 were removed for restaurants that are still listed.* 1 belonged/);
  assert.equal(retiredNote({ total: 0 }), "");
});
