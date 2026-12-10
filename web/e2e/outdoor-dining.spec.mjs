import { expect, test } from "@playwright/test";

const dataVersion = {
  snapshot_id: "20261104T160158Z",
  enrichment_id: "20261110T031004Z",
  data_as_of_date: "2026-10-30",
};

const nta = (code, name, borough, restaurants, outdoor, tier) => ({
  nta_code: code,
  nta_name: name,
  borough,
  restaurant_count: restaurants,
  outdoor_count: outdoor,
  pending_review_count: 1,
  candidate_count: restaurants - outdoor - 1,
  sidewalk_outdoor_count: outdoor - 2,
  roadway_outdoor_count: 3,
  penetration: outdoor / restaurants,
  penetration_lower_95: outdoor / restaurants - 0.03,
  penetration_upper_95: outdoor / restaurants + 0.03,
  city_penetration: 0.0661,
  borough_penetration: 0.1049,
  penetration_index: outdoor / restaurants / 0.0661,
  penetration_tier: tier,
});

const ntas = [
  nta("MN0702", "Upper West Side (Central)", "Manhattan", 338, 102, "high"),
  nta("QN0151", "Astoria (Central)", "Queens", 300, 6, "low"),
];

const components = (values) =>
  [
    ["cuisine_fit", 45],
    ["neighborhood_rate", 25],
    ["street_cluster", 25],
    ["neighborhood_cuisine_fit", 5],
  ].map(([id, maxPoints], index) => ({
    id,
    maxPoints,
    value: values[index],
    points: values[index] * maxPoints,
    available: true,
  }));

const candidates = [
  {
    camis: "50000001",
    dba: "GAZALA'S",
    address: "447 AMSTERDAM AVENUE",
    cuisine_description: "Mediterranean",
    nearby_outdoor_count_100m: 17,
    nearby_outdoor_count_250m: 30,
    nearest_outdoor_meters: 9,
    same_cuisine_nta_restaurant_count: 8,
    same_cuisine_nta_outdoor_count: 4,
    adoption_score: 92.5,
    adoption_band: "very_high",
    score_components: components([1, 1, 1, 0.5]),
    shared_address_venue: false,
    restaurants_at_address: 1,
    possible_same_site: true,
    stale_record: false,
    compliance_status: "not_assessed",
  },
  {
    camis: "50000002",
    dba: "FOOD HALL STALL",
    address: "10 COLUMBUS CIRCLE",
    cuisine_description: "Chinese",
    nearby_outdoor_count_100m: 0,
    nearby_outdoor_count_250m: 2,
    nearest_outdoor_meters: 140,
    same_cuisine_nta_restaurant_count: 6,
    same_cuisine_nta_outdoor_count: 0,
    adoption_score: 18,
    adoption_band: "low",
    score_components: components([0.1, 1, 0.4, 0]),
    shared_address_venue: true,
    restaurants_at_address: 12,
    possible_same_site: false,
    stale_record: false,
    compliance_status: "not_assessed",
  },
];

const complianceChecks = [
  {
    check_id: "sidewalk_clear_path",
    label: "Sidewalk width and clear path",
    rule_summary: "Seating must leave the pedestrian clear path.",
    candidate_data_source: "NYC Planimetric sidewalk polygons",
    data_status: "data_not_loaded",
  },
];

test("lists above-rate neighborhoods and scored candidates", async ({ page }) => {
  const requested = [];
  await page.route("**/functions/v1/restaurant-comparison**", async (route) => {
    const url = new URL(route.request().url());
    const action = url.searchParams.get("action");
    requested.push(action);
    const body =
      action === "outdoor"
        ? { dataVersion, ntas, complianceChecks }
        : action === "locations"
          ? {
              locations: url.searchParams.get("camis").split(",").map((camis, index) => ({
                camis,
                latitude: 40.787 + index * 0.002,
                longitude: -73.975,
              })),
            }
          : { dataVersion, nta: ntas[0], candidates, candidateLimit: 200 };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  });

  await page.goto("/?tool=outdoor");
  await expect(page.locator("#outdoor-tool")).toBeVisible();
  await expect(page.locator(".outdoor-nta-row")).toHaveCount(1);
  await expect(page.locator("#outdoor-city-summary")).toContainText("City rate 6.6%");

  await page.selectOption("#outdoor-tier", "all");
  await expect(page.locator(".outdoor-nta-row")).toHaveCount(2);

  await page.locator(".outdoor-nta-row", { hasText: "Upper West Side" }).click();
  await expect(page.locator("#outdoor-results")).toBeVisible();
  await expect(page.locator("#outdoor-results-title")).toContainText("MN0702");
  const rows = page.locator("#outdoor-candidates tbody tr");
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText("93");
  await expect(rows.first()).toContainText("Very high");
  await expect(rows.first()).toContainText("30 outdoor restaurants within 250 m");
  await expect(rows.first()).toContainText("check for a missed license match");
  await expect(rows.nth(1)).toContainText("score halved");
  await expect(page.locator("#outdoor-scoring li")).toHaveCount(5);
  await expect(page.locator("#outdoor-compliance li")).toHaveCount(1);
  await expect(page.locator("#outdoor-map-note")).toContainText("2 of 2 candidates mapped");
  await expect(page.locator("#outdoor-map-legend")).toContainText("Candidate pins: adoption band");
  // The "Data as of" line asks for the data version once (action=neighborhoods); the tool itself
  // requests only what it shows.
  expect(requested.filter((action) => action !== "neighborhoods")).toEqual(["outdoor", "outdoor_candidates", "locations"]);
  expect(requested.filter((action) => action === "neighborhoods").length).toBeLessThanOrEqual(1);
  await expect(page).toHaveURL(/nta=MN0702/);
});
