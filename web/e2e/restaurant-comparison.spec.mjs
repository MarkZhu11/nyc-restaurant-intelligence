import { expect, test } from "@playwright/test";

const searchResults = [
  {
    camis: "50043922",
    dba: "JOE & JOHN'S PIZZERIA",
    boro: "Queens",
    zipcode: "11385",
    cuisine_description: "Pizza",
  },
  {
    camis: "50061281",
    dba: "JOE & PAT'S",
    boro: "Staten Island",
    zipcode: "10314",
    cuisine_description: "Pizza",
  },
];

const comparison = {
  dataVersion: {
    snapshot_id: "20261104T160158Z",
    enrichment_id: "20261110T031004Z",
    data_as_of_date: "2026-10-30",
  },
  restaurants: [
    {
      ...searchResults[0],
      address: "59-10 MYRTLE AVENUE",
      latest_grade: "A",
      latest_score: 10,
      latest_inspection_date: "2026-10-15",
      latest_inspection_type: "Cycle Inspection / Re-inspection",
      days_since_last_inspection: 15,
      inspection_count: 4,
      critical_inspection_rate: 1,
      repeated_violation_code_count: 2,
      grade_a_share: 1,
      outdoor_dining_status: "no_match",
      peer_group_size: 24,
      nta_name: "Ridgewood",
      population: 66747,
      restaurants_per_1000_population: 4.2,
      cuisine_hhi: 0.1,
      nta_critical_inspection_rate: 0.801,
      outdoor_dining_penetration: 0.025,
      poverty_rate: 0.135,
      renter_share: 0.794,
      public_transit_share: 0.521,
      walk_share: 0.057,
      bachelors_or_higher_share: 0.371,
    },
    {
      ...searchResults[1],
      address: "1758 VICTORY BOULEVARD",
      latest_grade: "A",
      latest_score: 13,
      latest_inspection_date: "2025-11-24",
      latest_inspection_type: "Cycle Inspection / Re-inspection",
      days_since_last_inspection: 340,
      inspection_count: 5,
      critical_inspection_rate: 0.6,
      repeated_violation_code_count: 2,
      grade_a_share: 0.5,
      outdoor_dining_status: "no_match",
      peer_group_size: 13,
      nta_name: "Westerleigh-Castleton Corners",
      population: 31542,
      restaurants_per_1000_population: 3.4,
      cuisine_hhi: 0.1,
      nta_critical_inspection_rate: 0.799,
      outdoor_dining_penetration: 0,
      poverty_rate: 0.074,
      renter_share: 0.256,
      public_transit_share: 0.186,
      walk_share: 0.02,
      bachelors_or_higher_share: 0.383,
    },
  ],
  inspections: [
    { camis: "50043922", inspection_id: "a1", inspection_date: "2026-02-12", inspection_type: "Cycle Inspection / Initial Inspection", score: 28 },
    { camis: "50043922", inspection_id: "a2", inspection_date: "2026-10-15", inspection_type: "Cycle Inspection / Re-inspection", score: 10 },
    { camis: "50061281", inspection_id: "b1", inspection_date: "2025-05-14", inspection_type: "Cycle Inspection / Initial Inspection", score: 21 },
    { camis: "50061281", inspection_id: "b2", inspection_date: "2025-11-24", inspection_type: "Cycle Inspection / Re-inspection", score: 13 },
  ],
  violationPatterns: [
    { camis: "50043922", violation_code: "06C", inspection_occurrences: 3, violation_description: "Food not protected from contamination.", last_seen_date: "2026-10-15" },
    { camis: "50061281", violation_code: "04L", inspection_occurrences: 3, violation_description: "Evidence of mice in the establishment.", last_seen_date: "2025-11-24" },
  ],
};

const riskResponse = {
  dataVersion: comparison.dataVersion,
  profile: {
    ...comparison.restaurants[0],
    latest_action: "Violations were cited in the following area(s).",
    latest_violation_count: 2,
    latest_critical_violation_count: 1,
    scored_inspection_count: 4,
    critical_inspection_count: 4,
    graded_inspection_count: 2,
    non_a_inspection_count: 0,
    historical_non_a_rate: 0,
    recent_scored_score: 10,
    previous_scored_score: 28,
    recent_score_change: -18,
    score_trend_comparable: true,
    peer_restaurant_count: 23,
    peer_inspection_count: 73,
    peer_critical_inspection_count: 59,
    peer_critical_inspection_rate: 0.8082,
    latest_score_points: 0,
    score_trend_points: 0,
    critical_history_points: 20,
    repeated_violation_points: 10,
    non_a_history_points: 0,
    inspection_recency_points: 0,
    peer_benchmark_points: 10,
    raw_risk_points: 40,
    available_weight: 100,
    risk_score: 40,
    risk_band: "watch",
    evidence_confidence: "high",
    methodology_version: "risk_rules_v1_2026_11",
    is_predictive: false,
  },
  components: [
    { id: "latest_score", label: "Latest inspection score", description: "DOHMH A/B/C score thresholds; lower is better.", points: 0, maxPoints: 30, available: true },
    { id: "score_trend", label: "Recent score direction", description: "Two comparable scored events.", points: 0, maxPoints: 10, available: true },
    { id: "critical_history", label: "Critical violation history", description: "Critical inspection events.", points: 20, maxPoints: 20, available: true },
    { id: "repeated_violations", label: "Repeated violation codes", description: "Repeated codes.", points: 10, maxPoints: 15, available: true },
    { id: "non_a_history", label: "Historical non-A share", description: "B or C grade share.", points: 0, maxPoints: 10, available: true },
    { id: "inspection_recency", label: "Inspection recency gap", description: "Monitoring gap.", points: 0, maxPoints: 5, available: true },
    { id: "peer_benchmark", label: "Cuisine + neighborhood benchmark", description: "Peer critical rate.", points: 10, maxPoints: 10, available: true },
  ],
  violationPatterns: comparison.violationPatterns.slice(0, 1),
};

async function installApiMock(page, { failFirstComparison = false } = {}) {
  let comparisonCalls = 0;
  await page.route("**/functions/v1/restaurant-comparison**", async (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get("action") === "search") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ query: "joe", restaurants: searchResults }) });
      return;
    }

    if (url.searchParams.get("action") === "risk") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(riskResponse) });
      return;
    }

    comparisonCalls += 1;
    if (failFirstComparison && comparisonCalls === 1) {
      await route.fulfill({ status: 502, contentType: "application/json", body: JSON.stringify({ error: "The comparison data service is temporarily unavailable." }) });
      return;
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(comparison) });
  });
}

async function selectRestaurants(page) {
  const search = page.getByRole("searchbox", { name: /search by restaurant name/i });
  await search.fill("joe");
  await page.getByRole("option", { name: /JOE & JOHN'S PIZZERIA/i }).click();
  await search.fill("joe");
  await page.getByRole("option", { name: /JOE & PAT'S/i }).click();
}

test("completes the restaurant comparison workflow", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  await selectRestaurants(page);

  await expect(page.getByText("2 of 4 selected")).toBeVisible();
  await page.getByRole("button", { name: "Compare selected restaurants" }).click();

  await expect(page.getByRole("heading", { name: "Comparison", exact: true })).toBeVisible();
  const cards = page.locator("#restaurant-cards");
  await expect(cards.getByRole("heading", { name: "JOE & JOHN'S PIZZERIA" })).toBeVisible();
  await expect(cards.getByRole("heading", { name: "JOE & PAT'S" })).toBeVisible();
  await expect(page.locator("#metrics-table").getByText("Critical inspection rate", { exact: true })).toBeVisible();
  await expect(page.getByText("Ridgewood", { exact: true }).first()).toBeVisible();

  const widths = await page.evaluate(() => ({
    client: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  expect(widths.scroll).toBe(widths.client);
});

test("surfaces a comparison error and succeeds on retry", async ({ page }) => {
  await installApiMock(page, { failFirstComparison: true });
  await page.goto("/");
  await selectRestaurants(page);

  await page.getByRole("button", { name: "Compare selected restaurants" }).click();
  await expect(page.getByRole("alert")).toContainText("temporarily unavailable");
  await page.getByRole("button", { name: "Try again" }).click();

  await expect(page.getByRole("heading", { name: "Comparison", exact: true })).toBeVisible();
  await expect(page.getByText("Comparison loaded for 2 restaurants.")).toBeAttached();
});

test("completes the explainable inspection risk workflow", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Inspection risk analyzer" }).click();

  const search = page.getByRole("searchbox", { name: /search by restaurant name/i });
  await search.fill("joe");
  await page.getByRole("option", { name: /JOE & JOHN'S PIZZERIA/i }).click();
  await page.getByRole("button", { name: "Analyze inspection risk" }).click();

  await expect(page.getByRole("heading", { name: "Inspection risk profile" })).toBeVisible();
  await expect(page.locator("#risk-score-ring")).toHaveAttribute("aria-label", "Risk score 40 out of 100");
  await expect(page.getByText("Watch band", { exact: true })).toBeVisible();
  await expect(page.getByText("High evidence confidence", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Critical violation history" })).toBeVisible();
  await expect(page.locator(".risk-disclaimer")).toContainText("not a prediction of the next inspection");

  const widths = await page.evaluate(() => ({
    client: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  expect(widths.scroll).toBe(widths.client);
});
