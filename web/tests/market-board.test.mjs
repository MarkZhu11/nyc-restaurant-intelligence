import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const board = await import(new URL("../../sites/market-trend-dashboard/trend/lib/board.mjs", import.meta.url));

test("changeLabel turns a ratio into a signed percent", () => {
  assert.equal(board.changeLabel(1.42), "+42%");
  assert.equal(board.changeLabel(0.8), "-20%");
  assert.equal(board.changeLabel(1), "0%");
  assert.equal(board.changeLabel(null), "—");
});

test("readableDate never shifts the day", () => {
  assert.equal(board.readableDate("2026-11-30"), "Nov 30, 2026");
  assert.equal(board.readableDate("2026-11-30T23:30:00-05:00"), "Nov 30, 2026");
  assert.equal(board.readableDate("2026-03"), "Mar 2026");
  assert.equal(board.readableDate(null), "");
});

test("money and percent formatting", () => {
  assert.equal(board.compactMoney(6_123_000_000), "$6.12B");
  assert.equal(board.compactMoney(4_500_000), "$4.5M");
  assert.equal(board.signedPercent(0.0345), "+3.5%");
  assert.equal(board.signedPercent(null), "—");
});

const topics = [
  { id: "a", kind: "cuisine", verdict: "rising", signals: { supply: { status: "up", value: 1.3 }, news: null, interest: { status: "flat", value: 1.02 } } },
  { id: "b", kind: "concept", verdict: "cooling", signals: { supply: { status: "down", value: 0.7 }, news: null, interest: null } },
  { id: "c", kind: "concept", verdict: "steady", signals: { supply: { status: null }, news: { status: "flat", value: 1 }, interest: null } },
];

test("filterTopics combines verdict and kind", () => {
  assert.deepEqual(board.filterTopics(topics, { verdict: "all", kind: "concept" }).map((t) => t.id), ["b", "c"]);
  assert.deepEqual(board.filterTopics(topics, { verdict: "rising", kind: "all" }).map((t) => t.id), ["a"]);
  assert.deepEqual(board.filterTopics(topics, { verdict: "rising", kind: "concept" }), []);
});

test("verdictReason lists only measured signals with their change", () => {
  assert.equal(board.verdictReason(topics[0]), "new openings up (+30%), public interest flat (+2%)");
  assert.equal(board.verdictReason(topics[2]), "news coverage flat (0%)");
});

test("verdictCounts counts every verdict", () => {
  assert.deepEqual(board.verdictCounts(topics), { rising: 1, steady: 1, cooling: 1 });
});

test("barGeometry scales to the maximum and keeps zero bars flat", () => {
  const bars = board.barGeometry([0, 5, 10, null], { width: 40, height: 20, gap: 0 });
  assert.equal(bars[2].height, 20);
  assert.equal(bars[1].height, 10);
  assert.equal(bars[0].height, 0);
  assert.equal(bars[3].height, 0);
  assert.equal(bars[3].x, 30);
});

test("safeLink only allows web links", () => {
  assert.equal(board.safeLink("javascript:alert(1)"), null);
  assert.equal(board.safeLink("https://example.com/a"), "https://example.com/a");
});

test("the Market Trends page carries none of the removed review labels", () => {
  const html = readFileSync(new URL("../../sites/market-trend-dashboard/trend/index.html", import.meta.url), "utf8");
  const script = readFileSync(new URL("../../sites/market-trend-dashboard/trend/app.js", import.meta.url), "utf8");
  for (const banned of ["Human review", "Insufficient evidence", "Discovery score", "Decision readiness", "needs_review"]) {
    assert.ok(!html.includes(banned), `index.html still contains ${banned}`);
    assert.ok(!script.includes(banned), `app.js still contains ${banned}`);
  }
});

test("signalDetail shows the real-time window and this week's count", () => {
  assert.equal(
    board.signalDetail("news", { recent_count: 21, prior_count: 10, capped: false, window_days: 14, week_count: 12 }),
    "21 articles vs 10 in the 2 weeks before; 12 this week",
  );
  assert.equal(board.signalDetail("supply", { recent_count: 3, prior_count: 4 }), "3 new places vs 4 a year before");
  assert.equal(board.signalDetail("interest", null), "Not tracked for this topic");
});

test("verdictNote shows which way a steady topic leans", () => {
  assert.equal(board.verdictNote({ verdict: "steady", signals_up: 1, signals_down: 0 }), "1 up · 0 down · leaning up");
  assert.equal(board.verdictNote({ verdict: "steady", signals_up: 1, signals_down: 1 }), "1 up · 1 down");
  assert.equal(board.verdictNote({ verdict: "rising", signals_up: 2, signals_down: 0 }), "2 up · 0 down");
});

test("discovery labels say what changed in plain words", () => {
  const row = { articles_2w: 5, articles_week: 3, articles_baseline: 2, growth: 2.2, publishers: ["Eater NY", "Gothamist"], status: "growing" };
  assert.equal(board.discoveryCounts(row), "5 articles in 2 weeks · 3 this week · 2 publishers");
  assert.equal(board.discoveryChange(row), "+120% share of headlines vs the 4 weeks before");
  assert.equal(board.discoveryChange({ ...row, articles_baseline: 0, growth: null }), "Not in the 4 weeks before");
  assert.deepEqual(board.filterDiscovery([row, { status: "new" }], "new"), [{ status: "new" }]);
});
