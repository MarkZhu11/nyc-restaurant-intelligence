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
      latitude: 40.7004,
      longitude: -73.9036,
      nta_code: "QN0502",
      latest_grade: "A",
      latest_score: 10,
      latest_scored_score: 10,
      latest_scored_grade: "A",
      latest_scored_inspection_date: "2026-10-15",
      latest_scored_inspection_type: "Cycle Inspection / Re-inspection",
      recent_routine_mean_score: 22.5,
      recent_routine_count: 2,
      latest_inspection_date: "2026-10-15",
      latest_inspection_type: "Cycle Inspection / Re-inspection",
      days_since_last_inspection: 15,
      inspection_count: 4,
      critical_inspection_count: 4,
      critical_inspection_rate: 1,
      repeated_violation_code_count: 2,
      grade_a_share: 1,
      outdoor_dining_status: "no_match",
      peer_group_size: 24,
      nta_name: "Ridgewood",
      population: 66747,
      nta_restaurant_count: 280,
      restaurants_per_1000_population: 4.2,
      cuisine_hhi: 0.1,
      nta_critical_inspection_rate: 0.801,
      outdoor_dining_penetration: 0.025,
      poverty_rate: 0.135,
      renter_share: 0.794,
      unemployment_rate: 0.053,
      public_transit_share: 0.521,
      walk_share: 0.057,
      bachelors_or_higher_share: 0.371,
    },
    {
      ...searchResults[1],
      address: "1758 VICTORY BOULEVARD",
      latitude: 40.6131,
      longitude: -74.1235,
      latest_grade: "A",
      latest_score: 13,
      latest_scored_score: 13,
      latest_scored_grade: "A",
      latest_scored_inspection_date: "2025-11-24",
      latest_scored_inspection_type: "Cycle Inspection / Re-inspection",
      recent_routine_mean_score: 23,
      recent_routine_count: 1,
      latest_inspection_date: "2025-11-24",
      latest_inspection_type: "Cycle Inspection / Re-inspection",
      days_since_last_inspection: 340,
      inspection_count: 5,
      critical_inspection_count: 3,
      critical_inspection_rate: 0.6,
      repeated_violation_code_count: 2,
      grade_a_share: 0.5,
      outdoor_dining_status: "no_match",
      peer_group_size: 13,
      nta_name: "Westerleigh-Castleton Corners",
      population: 31542,
      nta_restaurant_count: 107,
      restaurants_per_1000_population: 3.4,
      cuisine_hhi: 0.1,
      nta_critical_inspection_rate: 0.799,
      outdoor_dining_penetration: 0,
      poverty_rate: 0.074,
      renter_share: 0.256,
      unemployment_rate: 0.047,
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
    recent_repeated_code_count: 1,
    latest_routine_score: 28,
    previous_routine_score: 17,
    routine_score_change: 11,
    peer_restaurant_count: 23,
    peer_routine_mean_score: 18.17,
    peer_share_with_better_average: 0.6957,
    routine_average_points: 36.2,
    latest_scored_points: 8.9,
    non_a_share_points: 0,
    recent_repeat_points: 3.3,
    raw_risk_points: 48.4,
    available_weight: 100,
    risk_score: 48,
    risk_band: "watch",
    evidence_confidence: "high",
    methodology_version: "risk_rules_v2_2026_11",
    is_predictive: false,
  },
  components: [
    { id: "routine_average", label: "Recent routine inspection average", description: "Average of up to three routine initial inspections.", points: 36.2, maxPoints: 45, available: true },
    { id: "latest_scored", label: "Latest scored inspection", description: "Most recent scored inspection.", points: 8.9, maxPoints: 25, available: true },
    { id: "non_a_share", label: "Historical non-A grades", description: "B or C grade share.", points: 0, maxPoints: 20, available: true },
    { id: "recent_repeats", label: "Recently repeated violations", description: "Codes in two of the last three scored inspections.", points: 3.3, maxPoints: 10, available: true },
  ],
  violationPatterns: comparison.violationPatterns.slice(0, 1),
};

const profileResponse = {
  dataVersion: comparison.dataVersion,
  restaurant: comparison.restaurants[0],
  riskProfile: riskResponse.profile,
  components: riskResponse.components,
  inspections: comparison.inspections
    .filter((inspection) => inspection.camis === "50043922")
    .map((inspection, index) => ({
      ...inspection,
      grade: index === 0 ? "B" : "A",
      critical_violation_count: index === 0 ? 2 : 1,
    })),
  violationPatterns: riskResponse.violationPatterns,
};

const neighborhoodSummary = {
  nta_code: "MN0303",
  nta_name: "East Village",
  restaurants: 786,
  rated_restaurants: 549,
  high: 81,
  elevated: 140,
  watch: 263,
  low: 65,
  expected_c_range_rate: 0.1815,
  expected_c_range_in_top_25: 8.8,
  restaurants_with_311_365d: 170,
  complaints_311_365d: 340,
  complaints_311_per_100_restaurants: 43.26,
  nta_risk_rank: 120,
};

const triageResponse = {
  dataVersion: riskResponse.dataVersion,
  neighborhood: neighborhoodSummary,
  limit: 25,
  restaurants: [
    {
      nta_rank: 1,
      camis: "50147088",
      dba: "UTSHOB",
      boro: "Manhattan",
      address: "130 1 AVENUE",
      cuisine_description: "Bangladeshi",
      risk_score: 100,
      risk_band: "high",
      evidence_confidence: "high",
      complaints_365d: 2,
      hygiene_365d: 2,
      illness_365d: 0,
      complaints_shared_address: false,
    },
    {
      nta_rank: 2,
      camis: "50072700",
      dba: "MAMA FINA'S",
      boro: "Manhattan",
      address: "167 AVENUE A",
      cuisine_description: "Filipino",
      risk_score: 100,
      risk_band: "high",
      evidence_confidence: "high",
      complaints_365d: 0,
      hygiene_365d: 0,
      illness_365d: 0,
      complaints_shared_address: false,
    },
  ],
};

const opportunityArtifact = {
  restaurant_snapshot_id: "20261104T160158Z",
  factors: [
    { id: "population", label: "Resident population", direction: "higher_is_better", default_weight: 30 },
    { id: "restaurants_per_1000", label: "Restaurant density", direction: "lower_is_better", default_weight: 40 },
    { id: "walk_transit_share", label: "Walk + transit commuters", direction: "higher_is_better", default_weight: 0 },
  ],
  nta_order: ["QN0502"],
  neighborhoods: [
    {
      nta_code: "QN0502",
      nta_name: "Ridgewood",
      default_rank: 12,
      default_score: 71.3,
      percentiles: { population: 0.81, restaurants_per_1000: 0.62, walk_transit_share: 0.7 },
      top_gaps: [{ cuisine: "Thai", observed: 0, expected: 3.4 }],
    },
    ...Array.from({ length: 196 }, (_, index) => ({ nta_code: `XX${index}`, nta_name: `Other ${index}`, default_rank: index + 13, percentiles: {}, top_gaps: [] })),
  ],
  cuisine_matrix: { Pizza: { observed: [9], expected: [14.5], headroom: [0.3], is_gap: [true] } },
  excluded: [],
  backtest: { status: "ok", gap_lift: 0.4, oversupplied_lift: 1.59 },
};

const riskModelResponse = {
  available: true,
  score: {
    camis: "50043922",
    model_version: "risk_model_xgb_v1_2026_11",
    as_of_date: "2026-10-30",
    probability: 0.54,
    percentile: 90.4,
    prior_scored_inspections: 4,
    base_rate: 0.27,
    test_auc: 0.7043,
    v2_test_auc: 0.6839,
    drivers: [
      { feature: "critical_rate_all", value: 3.25, shap: 0.41, direction: "raises" },
      { feature: "pest_ever", value: true, shap: 0.22, direction: "raises" },
      { feature: "days_since_first", value: 1186, shap: -0.3, direction: "lowers" },
    ],
  },
};

// Members-only features need a signed-in session. Tests swap in a test key and put a session
// in localStorage, so no test calls the real Supabase Auth.
const MEMBER_TOKEN = "e2e.member.token";

async function signInAsMember(page) {
  await page.route("**/lib/auth-config.mjs", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: 'export const SUPABASE_URL = "https://imxisobtuataudxfpuyf.supabase.co";\nexport const SUPABASE_PUBLISHABLE_KEY = "sb_publishable_e2e";\n',
    }),
  );
  await page.addInitScript((token) => {
    localStorage.setItem("ri-auth-session", JSON.stringify({
      access_token: token,
      refresh_token: "e2e-refresh",
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      user: { id: "u1", email: "owner@example.com" },
    }));
  }, MEMBER_TOKEN);
}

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

    if (url.searchParams.get("action") === "risk_model") {
      const signedIn = route.request().headers().authorization === `Bearer ${MEMBER_TOKEN}`;
      await route.fulfill(signedIn
        ? { status: 200, contentType: "application/json", body: JSON.stringify({ riskModel: riskModelResponse }) }
        : { status: 401, contentType: "application/json", body: JSON.stringify({ error: "Sign in to use this feature. An account is free." }) });
      return;
    }

    if (url.searchParams.get("action") === "neighborhoods") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ dataVersion: riskResponse.dataVersion, neighborhoods: [neighborhoodSummary] }) });
      return;
    }

    if (url.searchParams.get("action") === "triage") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(triageResponse) });
      return;
    }

    if (url.searchParams.get("action") === "locations") {
      const known = { 50043922: [40.7004, -73.9036], 50061281: [40.6131, -74.1235] };
      const locations = url.searchParams.get("camis").split(",").map((camis) => ({
        camis,
        latitude: known[camis]?.[0] ?? null,
        longitude: known[camis]?.[1] ?? null,
      }));
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ snapshotId: "20261104T160158Z", locations }) });
      return;
    }

    if (url.searchParams.get("action") === "profile") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(profileResponse) });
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
  await expect(page.getByRole("heading", { name: "At a glance" })).toBeVisible();
  await expect(page.locator("#comparison-takeaways")).toContainText("no clear leader on inspections");
  await expect(page.locator("#comparison-takeaways")).toContainText("fewer than two routine inspections");
  await expect(page.locator("#metrics-table td.is-best").first()).toBeVisible();
  await expect(page.getByText("Ridgewood", { exact: true }).first()).toBeVisible();

  // Map: one numbered pin per restaurant, plus the straight-line distance between them.
  await expect(page.locator("#comparison-map .map-pin")).toHaveCount(2);
  await expect(page.locator("#comparison-map .map-pin").first()).toHaveText("1");
  await expect(page.locator("#comparison-map-side")).toContainText("Straight-line distance");
  await expect(page.locator("#comparison-map-side")).toContainText("1 ↔ 2");
  await expect(page.locator("#comparison-charts .viz-panel")).toHaveCount(6);
  await expect(page.locator("#comparison-charts .viz-panel").first()).toContainText("10 · lowest");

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
  await signInAsMember(page);
  await installApiMock(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Inspection risk", exact: true }).click();

  const search = page.getByRole("searchbox", { name: /search by restaurant name/i });
  await search.fill("joe");
  await page.getByRole("option", { name: /JOE & JOHN'S PIZZERIA/i }).click();
  await page.getByRole("button", { name: "Analyze inspection risk" }).click();

  await expect(page.getByRole("heading", { name: "Inspection risk profile" })).toBeVisible();
  await expect(page.locator("#risk-score-ring")).toHaveAttribute("aria-label", "Risk score 48 out of 100");
  await expect(page.getByText("Watch band", { exact: true })).toBeVisible();
  await expect(page.getByText("High evidence confidence", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Recent routine inspection average" })).toBeVisible();
  await expect(page.locator("#risk-verdict")).toContainText("of restaurants in this band scored 28 or more");
  await expect(page.getByText("Main driver", { exact: true }).first()).toBeVisible();
  const why = page.locator("#risk-why");
  await expect(why).toBeVisible();
  await expect(why.locator("li").first()).toContainText("Recent routine inspection average");
  await expect(why).toContainText("NYC Health Department (DOHMH) restaurant inspections");
  await expect(why.locator("#risk-why-date")).toHaveText("Oct 30, 2026");
  await expect(page.locator(".risk-disclaimer")).toContainText("does not predict a specific inspection");
  const howToRead = page.locator("#how-to-read-risk");
  await expect(howToRead.locator("summary")).toHaveText("How to read this score");
  await howToRead.locator("summary").click();
  await expect(howToRead.locator(".how-to-read-table tbody tr")).toHaveCount(4);
  await expect(howToRead).toContainText("Most High-band restaurants still avoid a C.");
  await expect(page.locator("#risk-map .map-pin")).toHaveText("48");
  await expect(page.locator("#risk-map-note")).toContainText("59-10 MYRTLE AVENUE");

  // Model second opinion: probability, SHAP drivers in both directions, out-of-time AUC.
  const model = page.locator("#risk-model-section");
  await expect(model).toBeVisible();
  await expect(page.locator("#risk-model-probability")).toHaveText("54%");
  await expect(page.locator("#risk-model-headline")).toContainText("2.0× the citywide rate of 27%");
  await expect(page.locator("#risk-model-raises .risk-model-driver")).toHaveCount(2);
  await expect(page.locator("#risk-model-raises")).toContainText("Pest violation on record");
  await expect(page.locator("#risk-model-lowers")).toContainText("3.2 years");
  await expect(page.locator("#risk-model-validation")).toContainText("AUC 0.70, against 0.68");
  await expect(page.locator("#risk-model-lock")).toBeHidden();

  const widths = await page.evaluate(() => ({
    client: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  expect(widths.scroll).toBe(widths.client);
});

async function openReportGenerator(page) {
  await page.getByRole("button", { name: "Client report", exact: true }).click();
  return page.locator("#report-tool");
}

async function selectReportRestaurant(report, name) {
  const search = report.getByRole("searchbox", { name: /search by restaurant name/i });
  await search.fill("joe");
  await report.getByRole("option", { name }).click();
}

test("signed-out visitors get the rules score and a sign-in card instead of the second model", async ({ page }) => {
  await installApiMock(page);
  const asked = [];
  page.on("request", (request) => {
    const action = new URL(request.url()).searchParams.get("action");
    if (action) asked.push(action);
  });
  await page.goto("/?tool=risk&camis=50043922");
  await expect(page.locator("#risk-score-value")).toHaveText("48");
  const lock = page.locator("#risk-model-lock");
  await expect(lock).toBeVisible();
  await expect(lock).toContainText("Sign in to compare with the XGBoost model");
  await expect(lock.getByRole("link", { name: "Sign in or create an account" })).toHaveAttribute("href", /login\.html\?next=/);
  await expect(page.locator("#risk-model-section")).toBeHidden();
  expect(asked).not.toContain("risk_model");
});

test("printing a report is for signed-in users", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  const report = await openReportGenerator(page);
  await selectReportRestaurant(report, /JOE & JOHN'S PIZZERIA/i);
  await report.getByRole("button", { name: "Generate customer report" }).click();
  await expect(report.locator("#generated-report-title")).toHaveText("JOE & JOHN'S PIZZERIA");
  await expect(report.getByRole("button", { name: "Print / Save as PDF" })).toBeHidden();
  await expect(report.getByRole("link", { name: "Sign in to print or save as PDF" })).toHaveAttribute("href", /login\.html\?next=/);
  await page.emulateMedia({ media: "print" });
  await expect(page.locator("#report-document")).toBeHidden();
  await expect(page.locator(".members-print-note")).toBeVisible();
});

test("generates a restaurant health and risk profile", async ({ page }) => {
  await signInAsMember(page);
  await installApiMock(page);
  await page.goto("/");
  const report = await openReportGenerator(page);

  await selectReportRestaurant(report, /JOE & JOHN'S PIZZERIA/i);
  await report.getByRole("button", { name: "Generate customer report" }).click();

  await expect(report.getByText("Restaurant Health and Risk Profile", { exact: true })).toBeVisible();
  await expect(report.locator("#generated-report-title")).toHaveText("JOE & JOHN'S PIZZERIA");
  await expect(report.getByText("48 / 100", { exact: true })).toBeVisible();
  await expect(report.getByRole("heading", { name: "Recent inspection history" })).toBeVisible();
  await expect(report.getByRole("button", { name: "Print / Save as PDF" })).toBeVisible();

  const widths = await page.evaluate(() => ({
    client: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  expect(widths.scroll).toBe(widths.client);
});

test("customizes the client report and omits disabled sections", async ({ page }) => {
  await signInAsMember(page);
  await installApiMock(page);
  await page.goto("/");
  const report = await openReportGenerator(page);

  await report.getByLabel("Client name Optional").fill("Northstar Hospitality");
  await report.getByLabel("Analyst note Optional").fill(
    "Review recurring violations with the operator before the next routine inspection.",
  );
  await selectReportRestaurant(report, /JOE & JOHN'S PIZZERIA/i);
  for (const checkbox of await report.getByRole("checkbox").all()) await checkbox.uncheck();
  await expect(report.getByRole("button", { name: "Generate customer report" })).toBeDisabled();
  await expect(report.locator("#report-picker-message")).toHaveText(
    "Select at least one report section before generating.",
  );
  await report.getByRole("button", { name: "Restore all sections" }).click();
  await report.getByRole("checkbox", { name: "Recent inspection history" }).uncheck();
  await report.getByRole("button", { name: "Generate customer report" }).click();

  const output = report.locator("#report-output");
  await expect(output.getByText("Prepared for Northstar Hospitality", { exact: true })).toBeVisible();
  await expect(output.getByRole("heading", { name: "Analyst note" })).toBeVisible();
  await expect(output).toContainText("Review recurring violations with the operator");
  await expect(output.getByRole("heading", { name: "Current snapshot" })).toBeVisible();
  await expect(output.getByRole("heading", { name: "Recent inspection history" })).toHaveCount(0);
  await expect(report.locator("#report-client-count")).toHaveText("21");
  await expect(report.getByRole("button", { name: "Print / Save as PDF" })).toBeVisible();
});

test("reuses comparison data for a competitor report", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  const report = await openReportGenerator(page);
  await report.getByRole("radio", { name: /Competitor Comparison/i }).click();

  await selectReportRestaurant(report, /JOE & JOHN'S PIZZERIA/i);
  await selectReportRestaurant(report, /JOE & PAT'S/i);
  await report.getByRole("button", { name: "Generate customer report" }).click();

  await expect(report.getByText("Competitor Comparison Report", { exact: true })).toBeVisible();
  await expect(report.locator("#generated-report-title")).toHaveText("Selected Restaurant Competitor Set");
  await expect(report.getByRole("heading", { name: "Inspection comparison" })).toBeVisible();
  await expect(report.locator(".report-table").first()).toContainText("Critical-inspection rate");
});

test("reuses profile data for a neighborhood market report", async ({ page }) => {
  await installApiMock(page);
  await page.route((url) => url.pathname.endsWith("/restaurant-comparison") && url.searchParams.get("action") === "outdoor", async (route) => {
    const nta = (code, name, restaurants, outdoor) => ({
      nta_code: code, nta_name: name, borough: "Queens", restaurant_count: restaurants, outdoor_count: outdoor,
      candidate_count: 4, penetration: outdoor / restaurants, penetration_lower_95: 0.039, penetration_upper_95: 0.137,
      city_penetration: 0.066, borough_penetration: 0.055, penetration_tier: "typical",
    });
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ntas: [nta("QN0101", "Astoria", 200, 40), nta("QN0502", "Ridgewood", 120, 9)], complianceChecks: [] }) });
  });
  await page.route("**/neighborhood_opportunity.json", async (route) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(opportunityArtifact) });
  });
  await page.goto("/");
  const report = await openReportGenerator(page);
  await report.getByRole("radio", { name: /Neighborhood Market Profile/i }).click();

  await selectReportRestaurant(report, /JOE & JOHN'S PIZZERIA/i);
  await report.getByRole("button", { name: "Generate customer report" }).click();

  await expect(report.locator("#report-kind-label")).toHaveText("Neighborhood Market Profile");
  await expect(report.locator("#generated-report-title")).toHaveText("Ridgewood");
  await expect(report.getByText("66,747", { exact: true })).toBeVisible();
  await expect(report.getByText("4.2", { exact: true }).first()).toBeVisible();
  await expect(report.getByRole("heading", { name: "Interpretation boundaries" })).toBeVisible();

  // Optional chapters: outdoor dining market and location opportunity.
  const outdoor = report.locator(".report-section", { has: page.getByRole("heading", { name: "Outdoor dining market" }) });
  await expect(outdoor).toContainText("9 of 120 restaurants (7.5%) hold a Dining Out NYC license");
  await expect(outdoor).toContainText("ranks 2 of 2 neighborhoods");
  const opportunity = report.locator(".report-section", { has: page.getByRole("heading", { name: "Location opportunity and cuisine supply" }) });
  await expect(opportunity).toContainText("Ridgewood ranks 12 of 197 residential neighborhoods");
  await expect(opportunity).toContainText("Pizza: 9 here versus about 14.5");
  await expect(opportunity).toContainText("a flagged supply gap");
  await expect(opportunity).toContainText("0.4×");

  // Turning a chapter off removes it from the generated report.
  await report.getByRole("checkbox", { name: "Outdoor dining market" }).uncheck();
  await report.getByRole("button", { name: "Generate customer report" }).click();
  await expect(report.getByRole("heading", { name: "Location opportunity and cuisine supply" })).toBeVisible();
  await expect(report.locator("#report-body").getByRole("heading", { name: "Outdoor dining market" })).toHaveCount(0);
});

test("ranks one neighborhood and opens a restaurant from the list", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Inspection risk", exact: true }).click();

  const select = page.getByLabel(/Neighborhood \(ranked/);
  await expect(select).toBeEnabled();
  await select.selectOption("MN0303");
  await page.getByRole("button", { name: "Show ranked list" }).click();

  await expect(page.getByRole("heading", { name: "Where to look first in this neighborhood" })).toBeVisible();
  await expect(page.locator("#triage-summary")).toContainText("about 8.8 C-range inspections, versus 4.5");
  await expect(page.locator("#triage-rows tr")).toHaveCount(2);
  await expect(page.locator("#triage-rows")).toContainText("2 complaints (2 hygiene)");
  await expect(page.locator("#triage-bands .viz-stack-bar")).toBeVisible();
  await expect(page.locator("#triage-map-note")).not.toHaveText("Locating ranked restaurants…");

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download CSV" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("risk-triage_MN0303_20261104T160158Z.csv");
  const csv = await (await download.createReadStream()).toArray().then((chunks) => Buffer.concat(chunks).toString("utf8"));
  const lines = csv.replace(/^\uFEFF/, "").trim().split("\n");
  expect(lines).toHaveLength(3);
  expect(lines[0]).toContain("nta_rank,camis,restaurant");
  expect(lines[1]).toContain("UTSHOB");

  await page.getByRole("button", { name: "Open risk profile for UTSHOB" }).click();
  await expect(page.getByRole("heading", { name: "Inspection risk profile" })).toBeVisible();
  await expect(page.locator("#risk-311-headline")).toContainText("311 complaint layer is not loaded yet.");

  const widths = await page.evaluate(() => ({
    client: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  expect(widths.scroll).toBe(widths.client);
});

test("switches language and remembers the choice", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/?lang=zh");
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  await expect(page.locator('[data-tool="risk"]')).toContainText("检查风险");
  const menu = page.getByRole("combobox", { name: /Language/ });
  // Only languages that cover the whole site are offered.
  await expect(menu.locator("option")).toHaveText(["English", "中文"]);
  await menu.selectOption("en");
  await menu.selectOption("zh");
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  await menu.selectOption("en");
  await expect(page.locator('[data-tool="risk"]')).toContainText("Inspection risk");
  await page.goto("/?lang=es");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
});

test("first-visit examples link to working deep links", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/?tool=risk");
  const example = page.getByRole("link", { name: /Where to look first in a neighborhood/ });
  await expect(example).toHaveAttribute("href", "?tool=risk&nta=MN0302");

  await page.goto("/?tool=risk&nta=MN0303");
  await expect(page.getByRole("heading", { name: "Where to look first in this neighborhood" })).toBeVisible();
  await expect(page.getByLabel(/Neighborhood \(ranked/)).toHaveValue("MN0303");
  await expect(page.locator("#triage-rows tr")).toHaveCount(2);
});

test("glossary terms explain themselves on focus", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  const term = page.locator('dfn.term[data-term="nta"]').first();
  const tip = term.locator('[role="tooltip"]');
  await expect(tip).toBeHidden();
  await term.focus();
  await expect(tip).toBeVisible();
  await expect(tip).toContainText("Neighborhood Tabulation Area");
  await expect(term).toHaveAttribute("aria-describedby", /term-tip-/);
  await term.press("Escape");
  await expect(tip).toBeHidden();
});

test("picks restaurants with the keyboard and highlights the match", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  const search = page.getByRole("searchbox", { name: /search by restaurant name/i });
  await search.fill("joe");
  await expect(page.locator("#search-results mark").first()).toHaveText("JOE");
  await search.press("ArrowDown");
  await expect(search).toHaveAttribute("aria-activedescendant", "search-results-option-0");
  await search.press("Enter");
  await expect(page.getByText("1 of 4 selected")).toBeVisible();
  await expect(page.locator("#picker-message")).toHaveText("Add one more restaurant to compare.");

  await search.fill("joe");
  await expect(page.getByRole("option", { name: /JOE & PAT'S/i })).toBeVisible();
  await search.press("Enter");
  await expect(page.getByText("2 of 4 selected")).toBeVisible();
  await expect(page.getByRole("button", { name: "Compare selected restaurants" })).toBeEnabled();

  await search.fill("joe");
  await expect(page.locator("#search-results")).toBeVisible();
  await search.press("Escape");
  await expect(page.locator("#search-results")).toBeHidden();
});

test("flags results as stale and keeps a shareable link", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  await selectRestaurants(page);
  await page.getByRole("button", { name: "Compare selected restaurants" }).click();
  await expect(page.getByRole("heading", { name: "Comparison", exact: true })).toBeVisible();
  await expect(page).toHaveURL(/tool=comparison&camis=50043922%2C50061281/);
  await expect(page.locator("#comparison-stale")).toBeHidden();

  await page.getByRole("button", { name: "Remove JOE & PAT'S" }).click();
  await expect(page.locator("#comparison-stale")).toContainText("Your selection changed");
  await expect(page.getByRole("button", { name: "Update comparison" })).toBeHidden();

  const search = page.getByRole("searchbox", { name: /search by restaurant name/i });
  await search.fill("joe");
  await page.getByRole("option", { name: /JOE & PAT'S/i }).click();
  await expect(page.locator("#comparison-stale")).toBeHidden();
});

test("reopens a comparison and a risk profile from a shared link", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/?tool=comparison&camis=50043922,50061281");
  await expect(page.getByRole("heading", { name: "Comparison", exact: true })).toBeVisible();
  await expect(page.locator("#restaurant-cards").getByRole("heading", { name: "JOE & PAT'S" })).toBeVisible();
  await expect(page.locator("#selected-restaurants")).toContainText("JOE & JOHN'S PIZZERIA");

  await page.goto("/?tool=risk&camis=50043922");
  await expect(page.locator("#risk-score-ring")).toHaveAttribute("aria-label", "Risk score 48 out of 100");
  await expect(page.locator("#risk-selected")).toContainText("JOE & JOHN'S PIZZERIA");
});

test("offers recently viewed restaurants across tools", async ({ page }) => {
  await installApiMock(page);
  await page.goto("/");
  const search = page.getByRole("searchbox", { name: /search by restaurant name/i });
  await search.fill("joe");
  await page.getByRole("option", { name: /JOE & JOHN'S PIZZERIA/i }).click();

  await page.getByRole("button", { name: "Inspection risk", exact: true }).click();
  const riskSearch = page.locator("#risk-search");
  await page.locator("body").click({ position: { x: 5, y: 300 } });
  await riskSearch.focus();
  await expect(page.locator("#risk-search-results")).toContainText("Recently viewed on this device");
  await page.getByRole("option", { name: /JOE & JOHN'S PIZZERIA/i }).click();
  await expect(page.getByRole("button", { name: "Analyze inspection risk" })).toBeEnabled();
});
