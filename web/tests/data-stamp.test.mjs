import test from "node:test";
import assert from "node:assert/strict";

import { isoDay, loadInspectionVersion, stampItems } from "../lib/data-stamp.mjs";

const version = {
  snapshot_id: "20261104T160158Z",
  enrichment_id: "20261110T031004Z",
  data_as_of_date: "2026-10-30",
};
const status = {
  news: { as_of: "2026-12-10", latest_headline: "2026-12-09" },
  opportunity: { inspection_update: "2026-11-04", neighborhood_data: "2026-11-10" },
  changes: { previous_through: "2026-10-29", current_through: "2026-11-25" },
};

test("isoDay reads snapshot IDs and timestamps", () => {
  assert.equal(isoDay("20261104T160158Z"), "2026-11-04");
  assert.equal(isoDay("2026-11-29T04:27:52+00:00"), "2026-11-29");
  assert.equal(isoDay("nope"), null);
});

test("each page gets only the dates it asked for", () => {
  assert.deepEqual(
    stampItems(["inspections"], { version }).map((i) => [i.label, i.value]),
    [["Inspections", "Oct 30, 2026"], ["Neighborhood data", "Nov 10, 2026"]],
  );
  assert.deepEqual(
    stampItems(["news", "changes"], { status }).map((i) => [i.label, i.value]),
    [["News", "Dec 10, 2026"], ["Snapshots compared", "Oct 29, 2026 → Nov 25, 2026"]],
  );
});

test("a source that failed to load is left out, not guessed", () => {
  assert.deepEqual(stampItems(["inspections", "news"], { version: null, status: null }), []);
});

test("the inspection version is cached for the tab", async () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  let calls = 0;
  const fetchImpl = async (url) => {
    calls += 1;
    assert.equal(url.searchParams.get("action"), "neighborhoods");
    return { ok: true, json: async () => ({ dataVersion: version, neighborhoods: [] }) };
  };
  const options = { fetchImpl, storage, supabaseUrl: "https://example.supabase.co", now: 1000 };
  assert.deepEqual(await loadInspectionVersion(options), version);
  assert.deepEqual(await loadInspectionVersion({ ...options, now: 2000 }), version);
  assert.equal(calls, 1);
  await loadInspectionVersion({ ...options, now: 1000 + 31 * 60 * 1000 });
  assert.equal(calls, 2);
});
