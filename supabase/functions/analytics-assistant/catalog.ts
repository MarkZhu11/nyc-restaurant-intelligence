// Whitelisted, read-only query surface for the analytics assistant.
//
// The model never writes SQL. It asks for one of these datasets with filters, a sort and a
// row limit; buildQuery() validates every part against this catalog and turns it into
// PostgREST parameters for a service-role-only view. Anything not listed here is refused.
//
// Kept free of Deno APIs and TypeScript-only runtime syntax so Node's type stripping can run
// the unit tests in web/tests/assistant.test.mjs.

export type ColumnKind = "text" | "number" | "date" | "boolean" | "json";

export interface DatasetSpec {
  view: string;
  description: string;
  columns: Record<string, ColumnKind>;
  // Returned when the model does not ask for specific columns (keeps wide views cheap).
  defaultColumns?: string[];
  filterable: string[];
  orderable: string[];
  defaultOrder?: { column: string; direction: "asc" | "desc" };
  // A filter on one of these columns is required (keeps per-restaurant views small).
  requiredFilter?: string[];
  maxRows: number;
}

export const DATASETS: Record<string, DatasetSpec> = {
  restaurants: {
    view: "api_restaurant_search",
    description:
      "Find restaurants by name, borough, ZIP or cuisine to get their CAMIS id. Name search: " +
      "filter dba_search with op contains and a lowercase fragment.",
    columns: {
      camis: "text",
      dba: "text",
      boro: "text",
      address: "text",
      zipcode: "text",
      cuisine_description: "text",
    },
    filterable: ["camis", "dba_search", "boro", "zipcode", "cuisine_description"],
    orderable: ["dba"],
    defaultOrder: { column: "dba", direction: "asc" },
    maxRows: 15,
  },
  restaurant_risk: {
    view: "api_restaurant_risk_profile",
    description:
      "One row per restaurant: latest grade and score, inspection history rates, NTA, and " +
      "the rules v2 triage risk score (0-100), band (low/watch/elevated/high, or " +
      "insufficient_evidence when confidence is limited), evidence " +
      "confidence and the four component points (routine average max 45, latest scored max " +
      "25, non-A share max 20, recent repeats max 10).",
    columns: {
      camis: "text",
      dba: "text",
      boro: "text",
      address: "text",
      zipcode: "text",
      cuisine_description: "text",
      nta_code: "text",
      nta_name: "text",
      not_yet_inspected: "boolean",
      latest_inspection_date: "date",
      latest_grade: "text",
      latest_scored_score: "number",
      latest_scored_grade: "text",
      latest_scored_inspection_date: "date",
      days_since_last_inspection: "number",
      recent_routine_mean_score: "number",
      inspection_count: "number",
      critical_inspection_rate: "number",
      historical_non_a_rate: "number",
      recent_repeated_code_count: "number",
      risk_score: "number",
      risk_band: "text",
      evidence_confidence: "text",
      routine_average_points: "number",
      latest_scored_points: "number",
      non_a_share_points: "number",
      recent_repeat_points: "number",
      data_as_of_date: "date",
    },
    defaultColumns: [
      "camis",
      "dba",
      "boro",
      "cuisine_description",
      "nta_name",
      "latest_scored_score",
      "latest_scored_grade",
      "latest_scored_inspection_date",
      "recent_routine_mean_score",
      "risk_score",
      "risk_band",
      "evidence_confidence",
    ],
    filterable: [
      "camis",
      "nta_code",
      "boro",
      "zipcode",
      "cuisine_description",
      "risk_band",
      "evidence_confidence",
      "latest_scored_grade",
      "risk_score",
      "recent_routine_mean_score",
      "latest_scored_score",
    ],
    orderable: [
      "risk_score",
      "recent_routine_mean_score",
      "latest_scored_score",
      "critical_inspection_rate",
      "historical_non_a_rate",
      "latest_scored_inspection_date",
      "dba",
    ],
    defaultOrder: { column: "risk_score", direction: "desc" },
    maxRows: 15,
  },
  inspection_history: {
    view: "api_restaurant_inspection_history",
    description: "Up to six latest inspections of one restaurant (filter camis).",
    columns: {
      camis: "text",
      inspection_date: "date",
      inspection_type: "text",
      action: "text",
      score: "number",
      grade: "text",
      inspection_status: "text",
      violation_count: "number",
      critical_violation_count: "number",
    },
    filterable: ["camis"],
    orderable: ["inspection_date"],
    defaultOrder: { column: "inspection_date", direction: "desc" },
    requiredFilter: ["camis"],
    maxRows: 6,
  },
  violation_patterns: {
    view: "api_restaurant_violation_patterns",
    description: "Violation codes one restaurant was cited for, with how often (filter camis).",
    columns: {
      camis: "text",
      violation_code: "text",
      violation_description: "text",
      inspection_occurrences: "number",
      critical_inspection_occurrences: "number",
      last_seen_date: "date",
    },
    filterable: ["camis", "violation_code"],
    orderable: ["inspection_occurrences", "last_seen_date"],
    defaultOrder: { column: "inspection_occurrences", direction: "desc" },
    requiredFilter: ["camis"],
    maxRows: 8,
  },
  neighborhood_risk: {
    view: "api_nta_risk_summary",
    description:
      "One row per 2020 NTA (neighborhood): rated restaurants, count per risk band, share " +
      "high or elevated, median risk score, expected share whose next routine inspection " +
      "lands in the C range, 311 food complaints in 365 days, and a rank (only NTAs with 20+ " +
      "rated restaurants). Use it to compare locations.",
    columns: {
      nta_code: "text",
      nta_name: "text",
      rated_restaurants: "number",
      high: "number",
      elevated: "number",
      watch: "number",
      low: "number",
      high_or_elevated_share: "number",
      median_risk_score: "number",
      expected_c_range_rate: "number",
      complaints_311_365d: "number",
      complaints_311_per_100_restaurants: "number",
      nta_risk_rank: "number",
    },
    filterable: ["nta_code", "nta_name", "rated_restaurants", "high_or_elevated_share"],
    orderable: [
      "nta_risk_rank",
      "high_or_elevated_share",
      "median_risk_score",
      "expected_c_range_rate",
      "complaints_311_per_100_restaurants",
      "rated_restaurants",
    ],
    defaultOrder: { column: "nta_risk_rank", direction: "asc" },
    maxRows: 15,
  },
  neighborhood_triage: {
    view: "api_nta_risk_triage",
    description: "Restaurants inside one NTA ranked by risk score (filter nta_code).",
    columns: {
      nta_code: "text",
      nta_name: "text",
      nta_rank: "number",
      camis: "text",
      dba: "text",
      cuisine_description: "text",
      risk_score: "number",
      risk_band: "text",
      evidence_confidence: "text",
      latest_scored_grade: "text",
      complaints_365d: "number",
      illness_365d: "number",
    },
    filterable: ["nta_code", "risk_band", "cuisine_description"],
    orderable: ["nta_rank", "risk_score", "complaints_365d"],
    defaultOrder: { column: "nta_rank", direction: "asc" },
    requiredFilter: ["nta_code"],
    maxRows: 15,
  },
  neighborhood_outdoor: {
    view: "api_outdoor_dining_nta",
    description:
      "Outdoor dining (Dining Out NYC) per NTA: restaurant count, outdoor count, share, city " +
      "share, index vs city and a tier (high/typical/low/insufficient_sample).",
    columns: {
      nta_code: "text",
      nta_name: "text",
      borough: "text",
      restaurant_count: "number",
      outdoor_count: "number",
      penetration: "number",
      city_penetration: "number",
      penetration_index: "number",
      penetration_tier: "text",
    },
    filterable: ["nta_code", "nta_name", "borough", "penetration_tier", "restaurant_count"],
    orderable: ["penetration", "penetration_index", "outdoor_count", "restaurant_count"],
    defaultOrder: { column: "penetration", direction: "desc" },
    maxRows: 15,
  },
  neighborhood_opportunity: {
    view: "neighborhood_opportunity_ranking_api",
    description:
      "Neighborhood opportunity ranking for a new restaurant (residential NTAs): default " +
      "rank and score, population, restaurants, restaurants per 1,000 residents, approximate " +
      "median income, walk/transit commute share, number of cuisine gaps and the top gaps.",
    columns: {
      default_rank: "number",
      nta_code: "text",
      nta_name: "text",
      borough: "text",
      population: "number",
      restaurant_count: "number",
      restaurants_per_1000: "number",
      median_income_approx: "number",
      walk_transit_share: "number",
      default_score: "number",
      gap_count: "number",
      top_gaps: "json",
    },
    filterable: ["nta_code", "nta_name", "borough", "population", "median_income_approx"],
    orderable: [
      "default_rank",
      "default_score",
      "population",
      "restaurants_per_1000",
      "median_income_approx",
    ],
    defaultOrder: { column: "default_rank", direction: "asc" },
    maxRows: 15,
  },
  cuisine_gaps: {
    view: "nta_cuisine_gap_api",
    description:
      "Cuisines an NTA has fewer of than demographically similar NTAs: observed, expected " +
      "and shortfall (expected - observed).",
    columns: {
      nta_code: "text",
      nta_name: "text",
      borough: "text",
      cuisine: "text",
      observed: "number",
      expected: "number",
      shortfall: "number",
    },
    filterable: ["nta_code", "nta_name", "borough", "cuisine"],
    orderable: ["shortfall", "expected"],
    defaultOrder: { column: "shortfall", direction: "desc" },
    maxRows: 15,
  },
  data_version: {
    view: "api_data_version",
    description: "Which inspection snapshot and enrichment the data comes from, and its date.",
    columns: {
      snapshot_id: "text",
      enrichment_id: "text",
      acs_vintage: "text",
      data_as_of_date: "date",
    },
    filterable: [],
    orderable: [],
    maxRows: 1,
  },
};

export const FILTER_OPS = ["eq", "neq", "gt", "gte", "lt", "lte", "contains", "in"] as const;
export type FilterOp = (typeof FILTER_OPS)[number];

export interface FilterSpec {
  column: string;
  op: FilterOp;
  value: string | number | boolean | Array<string | number>;
}

export interface QuerySpec {
  dataset: string;
  filters?: FilterSpec[];
  order_by?: string;
  direction?: "asc" | "desc";
  limit?: number;
  columns?: string[];
}

export interface BuiltQuery {
  dataset: string;
  view: string;
  params: URLSearchParams;
  columns: string[];
  filters: FilterSpec[];
  order: { column: string; direction: "asc" | "desc" } | null;
  limit: number;
}

export class QueryError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "QueryError";
  }
}

const NUMERIC_OPS = new Set(["gt", "gte", "lt", "lte"]);

// Values may carry letters (any script), digits, spaces and a few name characters. PostgREST
// syntax characters (commas, parentheses, double quotes, asterisks, backslashes) are refused
// rather than escaped, because no legitimate filter value here needs them.
const SAFE_TEXT = /^[\p{L}\p{N} .'&\-#/]+$/u;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

function filterColumnKind(spec: DatasetSpec, column: string): ColumnKind {
  if (column === "dba_search") return "text";
  return spec.columns[column] ?? "text";
}

function cleanScalar(value: unknown, kind: ColumnKind, column: string): string {
  if (kind === "number") {
    const parsed = typeof value === "number" ? value : Number(String(value).trim());
    if (!Number.isFinite(parsed)) throw new QueryError(`${column} needs a number.`);
    return String(parsed);
  }
  if (kind === "boolean") {
    if (value === true || value === "true") return "true";
    if (value === false || value === "false") return "false";
    throw new QueryError(`${column} needs true or false.`);
  }
  const text = String(value ?? "")
    .normalize("NFKC")
    .trim();
  if (kind === "date") {
    if (!DATE.test(text)) throw new QueryError(`${column} needs a YYYY-MM-DD date.`);
    return text;
  }
  if (!text || text.length > 80 || !SAFE_TEXT.test(text)) {
    throw new QueryError(`Filter value for ${column} is empty, too long or has unsupported characters.`);
  }
  return text;
}

// Codes are stored upper-case (MN0302); the name search column is lower-case.
function normalizeFilter(filter: FilterSpec): FilterSpec {
  const fix = (value: string | number | boolean) => {
    if (typeof value !== "string") return value;
    if (filter.column === "nta_code") return value.trim().toUpperCase();
    if (filter.column === "dba_search") return value.trim().toLowerCase();
    return value.trim();
  };
  const value = Array.isArray(filter.value)
    ? filter.value.map((item) => fix(item) as string | number)
    : fix(filter.value);
  return { column: filter.column, op: filter.op, value };
}

function encodeFilter(spec: DatasetSpec, filter: FilterSpec): string {
  const kind = filterColumnKind(spec, filter.column);
  if (filter.op === "in") {
    const values = Array.isArray(filter.value) ? filter.value : [filter.value];
    if (values.length === 0 || values.length > 10) {
      throw new QueryError("An in filter needs between 1 and 10 values.");
    }
    return `in.(${values.map((item) => `"${cleanScalar(item, kind, filter.column)}"`).join(",")})`;
  }
  if (Array.isArray(filter.value)) throw new QueryError(`${filter.op} takes a single value.`);
  if (filter.op === "contains") {
    if (kind !== "text") throw new QueryError("contains only works on text columns.");
    return `ilike.*${cleanScalar(filter.value, kind, filter.column)}*`;
  }
  if (NUMERIC_OPS.has(filter.op) && kind !== "number" && kind !== "date") {
    throw new QueryError(`${filter.op} only works on number or date columns.`);
  }
  return `${filter.op}.${cleanScalar(filter.value, kind, filter.column)}`;
}

export function buildQuery(input: QuerySpec): BuiltQuery {
  const spec = DATASETS[input?.dataset];
  if (!spec) {
    throw new QueryError(`Unknown dataset. Use one of: ${Object.keys(DATASETS).join(", ")}.`);
  }
  const filters = (Array.isArray(input.filters) ? input.filters.slice(0, 6) : [])
    .filter(Boolean)
    .map(normalizeFilter);
  const params = new URLSearchParams();

  const requested = Array.isArray(input.columns)
    ? input.columns.filter((column) => column in spec.columns)
    : [];
  const columns = requested.length
    ? [...new Set(requested)]
    : (spec.defaultColumns ?? Object.keys(spec.columns));
  params.set("select", columns.join(","));

  for (const filter of filters) {
    if (!spec.filterable.includes(filter.column)) {
      throw new QueryError(
        `Cannot filter ${input.dataset} on ${filter.column}. Filterable: ${spec.filterable.join(", ") || "none"}.`,
      );
    }
    if (!FILTER_OPS.includes(filter.op)) {
      throw new QueryError(`Unknown filter op ${filter.op}. Use one of: ${FILTER_OPS.join(", ")}.`);
    }
    params.append(filter.column, encodeFilter(spec, filter));
  }

  for (const required of spec.requiredFilter ?? []) {
    if (!filters.some((filter) => filter.column === required)) {
      throw new QueryError(`${input.dataset} needs a filter on ${required}.`);
    }
  }

  let order = spec.defaultOrder ?? null;
  if (input.order_by) {
    if (!spec.orderable.includes(input.order_by)) {
      throw new QueryError(
        `Cannot sort ${input.dataset} by ${input.order_by}. Sortable: ${spec.orderable.join(", ") || "none"}.`,
      );
    }
    order = { column: input.order_by, direction: input.direction === "asc" ? "asc" : "desc" };
  }
  if (order) params.set("order", `${order.column}.${order.direction}.nullslast`);

  const requestedLimit = Number(input.limit ?? spec.maxRows);
  const limit = Math.min(
    Math.max(Number.isFinite(requestedLimit) ? Math.trunc(requestedLimit) : spec.maxRows, 1),
    spec.maxRows,
  );
  params.set("limit", String(limit));

  return { dataset: input.dataset, view: spec.view, params, columns, filters, order, limit };
}

// Plain-language one-liner for the source list ("restaurant_risk where nta_code = MN0302,
// sorted by risk_score desc, up to 10 rows").
export function describeQuery(query: Pick<BuiltQuery, "dataset" | "filters" | "order" | "limit">): string {
  const parts = [query.dataset];
  if (query.filters.length) {
    const opText: Record<string, string> = {
      eq: "=",
      neq: "≠",
      gt: ">",
      gte: "≥",
      lt: "<",
      lte: "≤",
      contains: "contains",
      in: "in",
    };
    parts.push(
      "where " +
        query.filters
          .map((filter) => {
            const value = Array.isArray(filter.value) ? filter.value.join(" / ") : String(filter.value);
            return `${filter.column} ${opText[filter.op] ?? filter.op} ${value}`;
          })
          .join(" and "),
    );
  }
  if (query.order) parts.push(`sorted by ${query.order.column} ${query.order.direction}`);
  parts.push(`up to ${query.limit} rows`);
  return parts.join(", ");
}

// Compact catalog text for the system prompt.
export function catalogPrompt(): string {
  return Object.entries(DATASETS)
    .map(([name, spec]) => {
      const lines = [`- ${name}: ${spec.description}`];
      lines.push(`  columns: ${Object.keys(spec.columns).join(", ")}`);
      if (spec.defaultColumns) lines.push(`  default columns: ${spec.defaultColumns.join(", ")}`);
      if (spec.filterable.length) lines.push(`  filter on: ${spec.filterable.join(", ")}`);
      if (spec.orderable.length) lines.push(`  sort by: ${spec.orderable.join(", ")}`);
      if (spec.requiredFilter) lines.push(`  requires filter: ${spec.requiredFilter.join(", ")}`);
      return lines.join("\n");
    })
    .join("\n");
}

// Rounds numbers and truncates long text so a tool result stays a few hundred tokens.
export function compactRows(rows: Array<Record<string, unknown>>, maxChars = 2500): {
  rows: Array<Record<string, unknown>>;
  truncated: boolean;
} {
  const out: Array<Record<string, unknown>> = [];
  let size = 2;
  for (const row of rows) {
    const compact: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(row)) {
      if (value === null || value === undefined) continue;
      if (typeof value === "number") compact[key] = Math.round(value * 1000) / 1000;
      else if (typeof value === "string") compact[key] = value.length > 140 ? `${value.slice(0, 140)}…` : value;
      else {
        const text = JSON.stringify(value);
        compact[key] = text.length > 240 ? `${text.slice(0, 240)}…` : value;
      }
    }
    const length = JSON.stringify(compact).length + 1;
    if (size + length > maxChars && out.length) return { rows: out, truncated: true };
    out.push(compact);
    size += length;
  }
  return { rows: out, truncated: false };
}
