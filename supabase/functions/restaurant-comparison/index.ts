import { membersOnly, SIGN_IN_REQUIRED, signedInUser } from "../_shared/signed-in-user.ts";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Expose-Headers": "server-timing, x-request-id",
  "Timing-Allow-Origin": "*",
};

const publicCacheHeaders = {
  ...corsHeaders,
  "Cache-Control": "public, max-age=60, s-maxage=300, stale-while-revalidate=600",
  "Content-Type": "application/json; charset=utf-8",
};

const noStoreHeaders = {
  ...corsHeaders,
  "Cache-Control": "no-store",
  "Content-Type": "application/json; charset=utf-8",
};

type JsonRecord = Record<string, unknown>;

class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

function jsonResponse(body: unknown, status = 200, cache = true): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: cache ? publicCacheHeaders : noStoreHeaders,
  });
}

function cleanSearchQuery(value: string | null): string {
  if (!value) return "";

  return value
    .normalize("NFKC")
    .replace(/[^\p{L}\p{N}\s.'&\-#]/gu, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 80);
}

function parseLimit(value: string | null): number {
  const parsed = Number.parseInt(value ?? "12", 10);
  if (!Number.isFinite(parsed)) return 12;
  return Math.min(Math.max(parsed, 1), 20);
}

function parseCamis(value: string | null): string[] {
  if (!value) return [];

  return [...new Set(value.split(",").map((item) => item.trim()).filter(Boolean))];
}

function requireEnvironment(): { projectUrl: string; serviceRoleKey: string } {
  const projectUrl = Deno.env.get("SUPABASE_URL");
  const serviceRoleKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");

  if (!projectUrl || !serviceRoleKey) {
    throw new ApiError(500, "Comparison service is not configured.");
  }

  return { projectUrl, serviceRoleKey };
}

async function fetchView(
  view: string,
  params: URLSearchParams,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<JsonRecord[]> {
  const url = new URL(`/rest/v1/${view}`, environment.projectUrl);
  url.search = params.toString();

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);

  try {
    const response = await fetch(url, {
      headers: {
        apikey: environment.serviceRoleKey,
        Authorization: `Bearer ${environment.serviceRoleKey}`,
        Accept: "application/json",
      },
      signal: controller.signal,
    });

    if (!response.ok) {
      const requestId = response.headers.get("sb-request-id") ?? "unknown";
      console.error(`View ${view} failed with ${response.status}; request ${requestId}`);
      throw new ApiError(502, "The comparison data service is temporarily unavailable.");
    }

    return await response.json() as JsonRecord[];
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError(504, "The comparison data request timed out.");
    }
    console.error(`View ${view} request failed`, error);
    throw new ApiError(502, "The comparison data service is temporarily unavailable.");
  } finally {
    clearTimeout(timeout);
  }
}

async function searchRestaurants(
  requestUrl: URL,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const query = cleanSearchQuery(requestUrl.searchParams.get("q"));
  if (query.length < 2) {
    throw new ApiError(400, "Search requires at least two characters.");
  }

  const limit = parseLimit(requestUrl.searchParams.get("limit"));
  const normalized = query.toLocaleLowerCase("en-US");
  const filters = [`dba_search.like.${normalized}*`];

  if (/^\d{8}$/.test(query)) filters.push(`camis.eq.${query}`);
  if (/^\d{5}$/.test(query)) filters.push(`zipcode.eq.${query}`);

  const params = new URLSearchParams({
    select: [
      "camis",
      "dba",
      "boro",
      "address",
      "zipcode",
      "cuisine_description",
    ].join(","),
    or: `(${filters.join(",")})`,
    order: "dba.asc.nullslast,camis.asc",
    limit: String(limit),
  });

  const restaurants = await fetchView("api_restaurant_search", params, environment);
  return jsonResponse({ query, restaurants });
}

async function compareRestaurants(
  requestUrl: URL,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const camis = parseCamis(requestUrl.searchParams.get("camis"));
  if (camis.length < 2 || camis.length > 4) {
    throw new ApiError(400, "Choose between two and four restaurants.");
  }
  if (camis.some((value) => !/^\d{8}$/.test(value))) {
    throw new ApiError(400, "Every CAMIS must contain exactly eight digits.");
  }

  const inFilter = `in.(${camis.join(",")})`;

  const comparisonParams = new URLSearchParams({
    select: "*",
    camis: inFilter,
  });
  const historyParams = new URLSearchParams({
    select: "*",
    camis: inFilter,
    order: "camis.asc,inspection_date.asc,inspection_id.asc",
  });
  const patternParams = new URLSearchParams({
    select: "*",
    camis: inFilter,
    order: "camis.asc,inspection_occurrences.desc,last_seen_date.desc",
  });
  const versionParams = new URLSearchParams({ select: "*", limit: "1" });

  const [restaurants, inspections, violationPatterns, versions] = await Promise.all([
    fetchView("api_restaurant_comparison", comparisonParams, environment),
    fetchView("api_restaurant_inspection_history", historyParams, environment),
    fetchView("api_restaurant_violation_patterns", patternParams, environment),
    fetchView("api_data_version", versionParams, environment),
  ]);

  const byCamis = new Map(restaurants.map((restaurant) => [String(restaurant.camis), restaurant]));
  const orderedRestaurants = camis.map((id) => byCamis.get(id)).filter(Boolean);

  if (orderedRestaurants.length !== camis.length) {
    throw new ApiError(404, "One or more selected restaurants are no longer in the current snapshot.");
  }

  return jsonResponse({
    dataVersion: versions[0] ?? null,
    restaurants: orderedRestaurants,
    inspections,
    violationPatterns,
  });
}

// Risk rules v2 returns its components from the view (risk_components), so the
// formula has one source of truth. The v1 builder stays as a fallback for a
// database that has not applied the v2 migration yet.
function riskComponents(profile: JsonRecord) {
  if (Array.isArray(profile.risk_components)) {
    return profile.risk_components;
  }
  return buildRiskComponents(profile);
}

function buildRiskComponents(profile: JsonRecord) {
  return [
    {
      id: "latest_score",
      label: "Latest inspection score",
      description: "DOHMH A/B/C score thresholds; lower is better.",
      points: profile.latest_score_points,
      maxPoints: 30,
      available: profile.latest_score_points !== null,
    },
    {
      id: "score_trend",
      label: "Recent score direction",
      description: "Worsening only when the two latest scored events use the same inspection program.",
      points: profile.score_trend_points,
      maxPoints: 10,
      available: profile.score_trend_points !== null,
    },
    {
      id: "critical_history",
      label: "Critical violation history",
      description: "Inspection events containing at least one critical violation.",
      points: profile.critical_history_points,
      maxPoints: 20,
      available: profile.critical_history_points !== null,
    },
    {
      id: "repeated_violations",
      label: "Repeated violation codes",
      description: "Codes cited in two or more distinct inspection events.",
      points: profile.repeated_violation_points,
      maxPoints: 15,
      available: profile.repeated_violation_points !== null,
    },
    {
      id: "non_a_history",
      label: "Historical non-A share",
      description: "B or C grades divided by valid A, B, or C grades.",
      points: profile.non_a_history_points,
      maxPoints: 10,
      available: profile.non_a_history_points !== null,
    },
    {
      id: "inspection_recency",
      label: "Inspection recency gap",
      description: "A monitoring-gap signal measured from the source data date.",
      points: profile.inspection_recency_points,
      maxPoints: 5,
      available: profile.inspection_recency_points !== null,
    },
    {
      id: "peer_benchmark",
      label: "Cuisine + neighborhood benchmark",
      description: "Critical-inspection rate versus other same-cuisine restaurants in the NTA.",
      points: profile.peer_benchmark_points,
      maxPoints: 10,
      available: profile.peer_benchmark_points !== null,
    },
  ];
}

async function analyzeRisk(
  requestUrl: URL,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const camis = parseCamis(requestUrl.searchParams.get("camis"));
  if (camis.length !== 1 || !/^\d{8}$/.test(camis[0])) {
    throw new ApiError(400, "Risk analysis requires one eight-digit CAMIS.");
  }

  const profileParams = new URLSearchParams({
    select: "*",
    camis: `eq.${camis[0]}`,
    limit: "1",
  });
  const patternParams = new URLSearchParams({
    select: "*",
    camis: `eq.${camis[0]}`,
    order: "inspection_occurrences.desc,last_seen_date.desc",
    limit: "5",
  });
  const versionParams = new URLSearchParams({ select: "*", limit: "1" });

  const complaintParams = new URLSearchParams({
    select: "*",
    camis: `eq.${camis[0]}`,
    limit: "1",
  });

  const [profiles, violationPatterns, versions, complaints] = await Promise.all([
    fetchView("api_restaurant_risk_profile", profileParams, environment),
    fetchView("api_restaurant_violation_patterns", patternParams, environment),
    fetchView("api_data_version", versionParams, environment),
    fetchOptionalView("api_restaurant_311_summary", complaintParams, environment),
  ]);

  const profile = profiles[0];
  if (!profile) {
    throw new ApiError(404, "This restaurant is no longer in the current snapshot.");
  }

  return jsonResponse({
    dataVersion: versions[0] ?? null,
    profile,
    components: riskComponents(profile),
    violationPatterns,
    // null when the 311 layer is not deployed; summary is null when the layer is loaded
    // but no complaint is matched to this restaurant.
    complaints311: complaints === null ? null : { available: true, summary: complaints[0] ?? null },
    // The XGBoost model is members-only: the page asks action=risk_model with the user's token.
  });
}

// XGBoost second opinion for one restaurant, for signed-in users only (MEMBERS_ONLY=false opens
// it to everyone). Same optional contract as before: riskModel is null when the model layer is
// not deployed; score is null when the model has no score for this restaurant (no earlier
// scored inspection). Never cached, because the answer depends on who asks.
async function riskModel(
  request: Request,
  requestUrl: URL,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const camis = parseCamis(requestUrl.searchParams.get("camis"));
  if (camis.length !== 1 || !/^\d{8}$/.test(camis[0])) {
    throw new ApiError(400, "The risk model requires one eight-digit CAMIS.");
  }
  if (membersOnly(Deno.env.get("MEMBERS_ONLY"))) {
    const user = await signedInUser(request, {
      projectUrl: environment.projectUrl,
      apiKey: environment.serviceRoleKey,
    });
    if (!user) throw new ApiError(401, SIGN_IN_REQUIRED);
  }
  const modelParams = new URLSearchParams({
    select: "camis,model_version,as_of_date,probability,percentile,prior_scored_inspections,drivers,base_rate,test_auc,v2_test_auc",
    camis: `eq.${camis[0]}`,
    limit: "1",
  });
  const models = await fetchOptionalView("api_restaurant_risk_model", modelParams, environment);
  return jsonResponse(
    { riskModel: models === null ? null : { available: true, score: models[0] ?? null } },
    200,
    false,
  );
}

// The 311 layer is optional context: if its views are not deployed or fail, the risk
// profile still loads and the UI says the complaint layer is unavailable.
async function fetchOptionalView(
  view: string,
  params: URLSearchParams,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<JsonRecord[] | null> {
  try {
    return await fetchView(view, params, environment);
  } catch (error) {
    console.warn(`Optional view ${view} unavailable`, error instanceof Error ? error.message : error);
    return null;
  }
}

const NTA_CODE = /^[A-Z]{2}\d{2,4}$/;

function parseTriageLimit(value: string | null): number {
  const parsed = Number.parseInt(value ?? "25", 10);
  if (!Number.isFinite(parsed)) return 25;
  return Math.min(Math.max(parsed, 1), 100);
}

// Ranked restaurants inside one 2020 NTA (risk score, then evidence, then routine
// average), plus that NTA's summary row and the 311 complaint context.
async function neighborhoodTriage(
  requestUrl: URL,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const nta = (requestUrl.searchParams.get("nta") ?? "").trim().toUpperCase();
  if (!NTA_CODE.test(nta)) {
    throw new ApiError(400, "Neighborhood triage requires a 2020 NTA code such as MN0303.");
  }
  const limit = parseTriageLimit(requestUrl.searchParams.get("limit"));
  const triageParams = new URLSearchParams({
    select: "*",
    nta_code: `eq.${nta}`,
    order: "nta_rank.asc",
    limit: String(limit),
  });
  const summaryParams = new URLSearchParams({ select: "*", nta_code: `eq.${nta}`, limit: "1" });
  const versionParams = new URLSearchParams({ select: "*", limit: "1" });

  const [restaurants, summaries, versions] = await Promise.all([
    fetchView("api_nta_risk_triage", triageParams, environment),
    fetchView("api_nta_risk_summary", summaryParams, environment),
    fetchView("api_data_version", versionParams, environment),
  ]);
  if (!summaries[0]) {
    throw new ApiError(404, "No rated restaurants were found for this neighborhood.");
  }

  return jsonResponse({
    dataVersion: versions[0] ?? null,
    neighborhood: summaries[0],
    restaurants,
    limit,
  });
}

// Every NTA with rated restaurants, ranked by the expected share of C-range next
// routine inspections (NTAs with fewer than 20 rated restaurants are listed unranked).
async function listNeighborhoods(
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const params = new URLSearchParams({
    select:
      "nta_code,nta_name,restaurants,rated_restaurants,high,elevated,watch,low," +
      "high_or_elevated_share,median_risk_score,expected_c_range_rate," +
      "expected_c_range_restaurants," +
      "expected_c_range_in_top_25,restaurants_with_311_365d,complaints_311_365d," +
      "illness_311_365d,complaints_311_per_100_restaurants,nta_risk_rank,methodology_version",
    order: "nta_risk_rank.asc.nullslast,nta_name.asc",
    limit: "400",
  });
  const versionParams = new URLSearchParams({ select: "*", limit: "1" });
  const [neighborhoods, versions] = await Promise.all([
    fetchView("api_nta_risk_summary", params, environment),
    fetchView("api_data_version", versionParams, environment),
  ]);
  return jsonResponse({ dataVersion: versions[0] ?? null, neighborhoods });
}

async function getRestaurantProfile(
  requestUrl: URL,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const camis = parseCamis(requestUrl.searchParams.get("camis"));
  if (camis.length !== 1 || !/^\d{8}$/.test(camis[0])) {
    throw new ApiError(400, "Restaurant profile requires one eight-digit CAMIS.");
  }

  const restaurantParams = new URLSearchParams({
    select: "*",
    camis: `eq.${camis[0]}`,
    limit: "1",
  });
  const riskParams = new URLSearchParams({
    select: "*",
    camis: `eq.${camis[0]}`,
    limit: "1",
  });
  const historyParams = new URLSearchParams({
    select: "*",
    camis: `eq.${camis[0]}`,
    order: "inspection_date.desc,inspection_id.desc",
    limit: "5",
  });
  const patternParams = new URLSearchParams({
    select: "*",
    camis: `eq.${camis[0]}`,
    order: "inspection_occurrences.desc,last_seen_date.desc",
    limit: "5",
  });
  const versionParams = new URLSearchParams({ select: "*", limit: "1" });

  const [restaurants, riskProfiles, inspections, violationPatterns, versions] = await Promise.all([
    fetchView("api_restaurant_comparison", restaurantParams, environment),
    fetchView("api_restaurant_risk_profile", riskParams, environment),
    fetchView("api_restaurant_inspection_history", historyParams, environment),
    fetchView("api_restaurant_violation_patterns", patternParams, environment),
    fetchView("api_data_version", versionParams, environment),
  ]);

  const restaurant = restaurants[0];
  const riskProfile = riskProfiles[0];
  if (!restaurant || !riskProfile) {
    throw new ApiError(404, "This restaurant is no longer in the current snapshot.");
  }

  return jsonResponse({
    dataVersion: versions[0] ?? null,
    restaurant,
    riskProfile,
    components: riskComponents(riskProfile),
    inspections,
    violationPatterns,
  });
}

// Outdoor Dining Opportunity v1. Penetration tiers, candidates and the compliance
// catalogue are all computed by the views in
// 20261124230000_outdoor_dining_opportunity.sql; this layer only validates input.
const NTA_CODE_PATTERN = /^[A-Z]{2}\d{4}$/;
const OUTDOOR_CANDIDATE_LIMIT = 200;

async function getOutdoorOverview(
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const ntaParams = new URLSearchParams({
    select: [
      "nta_code",
      "nta_name",
      "borough",
      "restaurant_count",
      "outdoor_count",
      "pending_review_count",
      "candidate_count",
      "sidewalk_outdoor_count",
      "roadway_outdoor_count",
      "penetration",
      "penetration_lower_95",
      "penetration_upper_95",
      "city_penetration",
      "borough_penetration",
      "penetration_index",
      "penetration_tier",
    ].join(","),
    order: "penetration.desc,restaurant_count.desc,nta_code.asc",
  });
  const checkParams = new URLSearchParams({ select: "*", order: "display_order.asc" });
  const versionParams = new URLSearchParams({ select: "*", limit: "1" });

  const [ntas, complianceChecks, versions] = await Promise.all([
    fetchView("api_outdoor_dining_nta", ntaParams, environment),
    fetchView("ref_outdoor_dining_compliance_checks", checkParams, environment),
    fetchView("api_data_version", versionParams, environment),
  ]);

  return jsonResponse({ dataVersion: versions[0] ?? null, ntas, complianceChecks });
}

const OUTDOOR_CANDIDATE_COLUMNS = [
  "camis",
  "dba",
  "address",
  "zipcode",
  "cuisine_description",
  "not_yet_inspected",
  "latest_inspection_date",
  "latest_action",
  "latest_grade",
  "days_since_last_inspection",
  "nearby_outdoor_count_100m",
  "nearby_outdoor_count_250m",
  "nearest_outdoor_meters",
  "same_cuisine_nta_restaurant_count",
  "same_cuisine_nta_outdoor_count",
  "same_cuisine_nta_outdoor_share",
  "cuisine_city_outdoor_rate",
  "city_penetration",
  "restaurants_at_address",
  "shared_address_venue",
  "possible_same_site",
  "stale_record",
  "adoption_score",
  "adoption_band",
  "score_components",
  "score_version",
  "compliance_status",
  "compliance_checks_assessed",
  "compliance_checks_total",
];
const OUTDOOR_CANDIDATE_ORDER =
  "adoption_score.desc.nullslast,possible_same_site.asc,nearby_outdoor_count_250m.desc,dba.asc";

async function getOutdoorCandidates(
  requestUrl: URL,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const nta = (requestUrl.searchParams.get("nta") ?? "").trim().toUpperCase();
  if (!NTA_CODE_PATTERN.test(nta)) {
    throw new ApiError(400, "Outdoor candidates require one NTA code such as MN0301.");
  }

  const ntaParams = new URLSearchParams({ select: "*", nta_code: `eq.${nta}`, limit: "1" });
  const candidateParams = (extraColumns: string[]) =>
    new URLSearchParams({
      select: [...OUTDOOR_CANDIDATE_COLUMNS, ...extraColumns].join(","),
      nta_code: `eq.${nta}`,
      order: OUTDOOR_CANDIDATE_ORDER,
      limit: String(OUTDOOR_CANDIDATE_LIMIT),
    });
  const versionParams = new URLSearchParams({ select: "*", limit: "1" });

  // The mart is a precomputed copy of api_outdoor_dining_candidates (migration
  // 20261125040000); the live view is too slow for the largest NTAs in production.
  const [ntas, precomputed, versions] = await Promise.all([
    fetchView("api_outdoor_dining_nta", ntaParams, environment),
    // A missing or unreadable mart falls back to the live view below.
    fetchView(
      "mart_outdoor_dining_candidates",
      candidateParams(["snapshot_id", "enrichment_id", "refreshed_at_utc"]),
      environment,
    ).catch(() => null),
    fetchView("api_data_version", versionParams, environment),
  ]);

  const ntaRow = ntas[0];
  if (!ntaRow) {
    throw new ApiError(404, "This neighborhood has no restaurants in the current snapshot.");
  }

  let candidates: JsonRecord[];
  let candidateSource = "precomputed";
  let candidatesRefreshedAt: unknown = precomputed?.[0]?.refreshed_at_utc ?? null;
  if (precomputed === null || !martMatchesNta(ntaRow, precomputed)) {
    candidates = await fetchView(
      "api_outdoor_dining_candidates",
      candidateParams([]),
      environment,
    );
    candidateSource = "live";
    candidatesRefreshedAt = null;
  } else {
    candidates = precomputed.map(
      ({ snapshot_id: _s, enrichment_id: _e, refreshed_at_utc: _r, ...row }) => row,
    );
  }

  return jsonResponse({
    dataVersion: versions[0] ?? null,
    nta: ntaRow,
    candidates,
    candidateLimit: OUTDOOR_CANDIDATE_LIMIT,
    candidateSource,
    candidatesRefreshedAt,
  });
}

// The mart is usable when it was built from the same snapshot and enrichment as the
// live NTA row, and holds rows for this NTA whenever the NTA has candidates.
function martMatchesNta(ntaRow: JsonRecord, rows: JsonRecord[]): boolean {
  if (rows.length === 0) {
    return Number(ntaRow.candidate_count ?? 0) === 0;
  }
  return rows.every((row) =>
    row.snapshot_id === ntaRow.snapshot_id && row.enrichment_id === ntaRow.enrichment_id
  );
}

// Map pins for lists that do not carry coordinates (risk triage, outdoor
// candidates, a single risk profile). Reads the current core snapshot's
// geocoded point; DOHMH's 0/0 placeholders are returned as null.
const LOCATION_LIMIT = 200;

async function getLocations(
  requestUrl: URL,
  environment: { projectUrl: string; serviceRoleKey: string },
): Promise<Response> {
  const camis = parseCamis(requestUrl.searchParams.get("camis"));
  if (camis.length < 1 || camis.length > LOCATION_LIMIT) {
    throw new ApiError(400, `Locations require between 1 and ${LOCATION_LIMIT} CAMIS values.`);
  }
  if (camis.some((value) => !/^\d{8}$/.test(value))) {
    throw new ApiError(400, "Every CAMIS must contain exactly eight digits.");
  }

  const snapshots = await fetchView(
    "loaded_snapshots",
    new URLSearchParams({
      select: "snapshot_id",
      order: "loaded_at_utc.desc,snapshot_id.desc",
      limit: "1",
    }),
    environment,
  );
  const snapshotId = snapshots[0]?.snapshot_id;
  if (!snapshotId) {
    throw new ApiError(503, "No restaurant snapshot is loaded.");
  }

  const rows = await fetchView(
    "restaurants",
    new URLSearchParams({
      select: "camis,latitude,longitude",
      snapshot_id: `eq.${snapshotId}`,
      camis: `in.(${camis.join(",")})`,
    }),
    environment,
  );

  const locations = rows.map((row) => {
    const latitude = Number(row.latitude);
    const longitude = Number(row.longitude);
    const valid = Number.isFinite(latitude) && Number.isFinite(longitude) &&
      latitude !== 0 && longitude !== 0;
    return {
      camis: String(row.camis),
      latitude: valid ? latitude : null,
      longitude: valid ? longitude : null,
    };
  });

  return jsonResponse({ snapshotId, locations });
}

Deno.serve(async (request: Request): Promise<Response> => {
  const startedAt = performance.now();
  const requestId = crypto.randomUUID();
  let action = "unknown";

  const finish = (response: Response): Response => {
    const durationMs = Math.round((performance.now() - startedAt) * 10) / 10;
    response.headers.set("Server-Timing", `app;dur=${durationMs}`);
    response.headers.set("X-Request-ID", requestId);
    console.info(JSON.stringify({
      event: "restaurant_intelligence_request",
      requestId,
      method: request.method,
      action,
      status: response.status,
      durationMs,
    }));
    return response;
  };

  if (request.method === "OPTIONS") {
    action = "preflight";
    return finish(new Response(null, { status: 204, headers: corsHeaders }));
  }

  if (request.method !== "GET") {
    return finish(jsonResponse({ error: "Method not allowed." }, 405, false));
  }

  try {
    const requestUrl = new URL(request.url);
    action = requestUrl.searchParams.get("action") ?? "search";
    const environment = requireEnvironment();

    if (action === "search") {
      return finish(await searchRestaurants(requestUrl, environment));
    }
    if (action === "compare") {
      return finish(await compareRestaurants(requestUrl, environment));
    }
    if (action === "risk") {
      return finish(await analyzeRisk(requestUrl, environment));
    }
    if (action === "risk_model") {
      return finish(await riskModel(request, requestUrl, environment));
    }
    if (action === "profile") {
      return finish(await getRestaurantProfile(requestUrl, environment));
    }
    if (action === "outdoor") {
      return finish(await getOutdoorOverview(environment));
    }
    if (action === "outdoor_candidates") {
      return finish(await getOutdoorCandidates(requestUrl, environment));
    }
    if (action === "triage") {
      return finish(await neighborhoodTriage(requestUrl, environment));
    }
    if (action === "neighborhoods") {
      return finish(await listNeighborhoods(environment));
    }
    if (action === "locations") {
      return finish(await getLocations(requestUrl, environment));
    }
    throw new ApiError(400, "Unknown action.");
  } catch (error) {
    if (error instanceof ApiError) {
      return finish(jsonResponse({ error: error.message }, error.status, false));
    }

    console.error("Unhandled comparison API error", error);
    return finish(jsonResponse({ error: "Unexpected comparison service error." }, 500, false));
  }
});
