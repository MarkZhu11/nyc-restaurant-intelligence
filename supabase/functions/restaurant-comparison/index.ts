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

  const [profiles, violationPatterns, versions] = await Promise.all([
    fetchView("api_restaurant_risk_profile", profileParams, environment),
    fetchView("api_restaurant_violation_patterns", patternParams, environment),
    fetchView("api_data_version", versionParams, environment),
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
  });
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
    if (action === "profile") {
      return finish(await getRestaurantProfile(requestUrl, environment));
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
