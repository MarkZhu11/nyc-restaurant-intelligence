import test from "node:test";
import assert from "node:assert/strict";

import {
  buildTrendGeometry,
  formatDate,
  formatDays,
  formatNumber,
  formatPercent,
  gradeTone,
  groupBy,
  scoreTone,
  sharedScoreDomain,
} from "../lib/metrics.mjs";

test("formatters keep missing data visible instead of coercing it to zero", () => {
  assert.equal(formatNumber(null), "—");
  assert.equal(formatPercent(undefined), "—");
  assert.equal(formatDate(""), "—");
  assert.equal(formatDays(null), "—");
});

test("formatters render comparison metrics consistently", () => {
  assert.equal(formatNumber(1234.45), "1,234.5");
  assert.equal(formatNumber(1234.45, { integer: true }), "1,234");
  assert.equal(formatPercent(0.4375), "43.8%");
  assert.equal(formatDate("2026-10-30"), "Oct 30, 2026");
  assert.equal(formatDays(41), "41 days");
});

test("grade and score tones preserve the lower-is-better inspection convention", () => {
  assert.equal(gradeTone("A"), "positive");
  assert.equal(gradeTone("B"), "warning");
  assert.equal(gradeTone("C"), "negative");
  assert.equal(scoreTone(13), "positive");
  assert.equal(scoreTone(14), "warning");
  assert.equal(scoreTone(28), "negative");
});

test("trend geometry ignores missing scores and keeps chronological order", () => {
  const rows = [
    { inspection_date: "2026-01-01", score: 12 },
    { inspection_date: "2026-03-01", score: null },
    { inspection_date: "2026-06-01", score: 20 },
  ];
  const geometry = buildTrendGeometry(rows, 300, 160, 30);

  assert.equal(geometry.points.length, 2);
  assert.ok(geometry.points[0].x < geometry.points[1].x);
  assert.equal(geometry.points[0].row.score, 12);
  assert.equal(geometry.points[1].row.score, 20);
});

test("groupBy returns stable restaurant event groups", () => {
  const grouped = groupBy([
    { camis: "1", score: 10 },
    { camis: "2", score: 20 },
    { camis: "1", score: 12 },
  ], "camis");

  assert.equal(grouped.get("1").length, 2);
  assert.equal(grouped.get("2").length, 1);
});

test("shared score domain keeps grade bands visible and charts comparable", () => {
  const rows = [{ score: 12 }, { score: null }, { score: 41 }];
  assert.deepEqual(sharedScoreDomain(rows), { min: 0, max: 50 });
  assert.deepEqual(sharedScoreDomain([{ score: 4 }]), { min: 0, max: 35 });

  const domain = { min: 0, max: 40 };
  const low = buildTrendGeometry([{ score: 10 }], 300, 160, 30, domain);
  const high = buildTrendGeometry([{ score: 30 }], 300, 160, 30, domain);
  assert.equal(low.max, 40);
  assert.ok(high.points[0].y < low.points[0].y);
});
