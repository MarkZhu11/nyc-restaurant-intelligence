import { toCsv } from "./csv.mjs";

// Pure scoring helpers for the Neighborhood Opportunity page.
// The artifact carries per-factor percentiles (0–1) computed in Python; the browser only
// re-weights them, so the ranking stays identical to src/neighborhood_opportunity.py.

export const CUISINE_FACTOR_ID = "cuisine_headroom";

export function defaultWeights(report) {
  return Object.fromEntries(report.factors.map((f) => [f.id, Number(f.default_weight) || 0]));
}

export function weightShares(weights) {
  const total = Object.values(weights).reduce((sum, w) => sum + Math.max(0, w), 0);
  if (total <= 0) return null;
  return Object.fromEntries(
    Object.entries(weights).map(([id, w]) => [id, Math.max(0, w) / total]),
  );
}

// Mid-rank percentile in [0, 1] (ties share a rank). null values get null.
export function percentileRanks(values) {
  const present = values.filter((v) => v != null).sort((a, b) => a - b);
  const n = present.length;
  return values.map((value) => {
    if (value == null || n === 0) return null;
    let below = 0;
    while (below < n && present[below] < value) below += 1;
    let upto = below;
    while (upto < n && present[upto] === value) upto += 1;
    if (n === 1) return 1;
    return (below + (upto - below - 1) / 2) / (n - 1);
  });
}

// Percentile of supply headroom for one cuisine, aligned to report.nta_order.
// NTAs whose peers rarely have the cuisine (headroom null) score 0: similar
// neighborhoods do not support it either, so it is not an opening there.
export function cuisinePercentiles(report, cuisine) {
  const cells = report.cuisine_matrix?.[cuisine];
  if (!cells) return null;
  return percentileRanks(cells.headroom).map((p) => p ?? 0);
}

export function cuisineCell(report, cuisine, index) {
  const cells = report.cuisine_matrix?.[cuisine];
  if (!cells) return null;
  return {
    observed: cells.observed[index],
    expected: cells.expected[index],
    headroom: cells.headroom[index],
    isGap: cells.is_gap[index],
  };
}

/**
 * Rank neighborhoods with the given weights.
 * options.cuisine adds a cuisine-headroom factor with options.cuisineWeight.
 * options.borough filters after scoring, so ranks stay city-wide.
 */
export function rankNeighborhoods(report, weights, options = {}) {
  const { cuisine = null, cuisineWeight = 0, borough = null } = options;
  const allWeights = { ...weights };
  const cuisinePct = cuisine ? cuisinePercentiles(report, cuisine) : null;
  if (cuisinePct) allWeights[CUISINE_FACTOR_ID] = cuisineWeight;
  const shares = weightShares(allWeights);
  if (!shares) return [];
  const total = Object.values(allWeights).reduce((sum, w) => sum + (w > 0 ? w : 0), 0);

  const index = new Map(report.nta_order.map((code, i) => [code, i]));
  const scored = report.neighborhoods.map((row) => {
    const i = index.get(row.nta_code);
    const percentiles = { ...row.percentiles };
    if (cuisinePct) percentiles[CUISINE_FACTOR_ID] = cuisinePct[i];
    const contributions = Object.fromEntries(
      Object.entries(shares).map(([id, share]) => [id, 100 * share * (percentiles[id] ?? 0)]),
    );
    // Same arithmetic and half-up rounding as weighted_score() in Python.
    let raw = 0;
    for (const [id, w] of Object.entries(allWeights)) {
      if (w > 0) raw += (percentiles[id] ?? 0) * w;
    }
    return {
      ...row,
      percentiles,
      contributions,
      score: Math.floor((1000 * raw) / total + 0.5) / 10,
      cell: cuisine ? cuisineCell(report, cuisine, i) : null,
    };
  });
  scored.sort((a, b) => b.score - a.score || a.nta_code.localeCompare(b.nta_code));
  scored.forEach((row, i) => {
    row.rank = i + 1;
  });
  return borough ? scored.filter((row) => row.borough === borough) : scored;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// "2026-11-29" or an ISO timestamp -> "Nov 29, 2026" (no time-zone shift).
export function readableIsoDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value ?? ""));
  return match ? `${MONTHS[Number(match[2]) - 1]} ${Number(match[3])}, ${match[1]}` : "—";
}

// "20261104T160158Z" -> "Nov 4, 2026"
export function readableIdDate(id) {
  const match = /^(\d{4})(\d{2})(\d{2})T/.exec(String(id ?? ""));
  return match ? readableIsoDate(`${match[1]}-${match[2]}-${match[3]}`) : "—";
}

export function formatInteger(value) {
  return value == null ? "—" : Math.round(value).toLocaleString("en-US");
}

export function formatMoney(value) {
  if (value == null) return "—";
  return `$${Math.round(value / 1000).toLocaleString("en-US")}k`;
}

export function formatShare(value) {
  return value == null ? "—" : `${Math.round(value * 100)}%`;
}

export function formatDecimal(value, digits = 1) {
  return value == null ? "—" : Number(value).toFixed(digits);
}

export function formatFactorValue(factorId, row) {
  const value = row[factorId];
  if (factorId === "median_income_approx") return formatMoney(value);
  if (factorId === "population") return formatInteger(value);
  if (factorId === "walk_transit_share") return formatShare(value);
  return formatDecimal(value, 2);
}

export function gapPhrase(cell) {
  if (!cell) return "";
  const expected = formatDecimal(cell.expected, 1);
  if (cell.headroom == null) return `${cell.observed} here · peers rarely have it`;
  return `${cell.observed} here vs ${expected} at peer rate`;
}

// One row per ranked neighborhood, with the weights and data versions that produced it, so
// an exported list can be traced back to the exact view on screen.
export function rankingCsv(rows, report, { weights = {}, cuisine = null, cuisineWeight = 0 } = {}) {
  const weightText = Object.entries({ ...weights, ...(cuisine ? { [CUISINE_FACTOR_ID]: cuisineWeight } : {}) })
    .filter(([, value]) => Number(value) > 0)
    .map(([id, value]) => `${id}=${value}`)
    .join("; ");
  const columns = [
    "rank",
    "nta_code",
    "nta_name",
    "borough",
    "score",
    "population",
    "median_income_approx",
    "restaurants_per_1000",
    "walk_transit_share",
    "recent_openings_per_1000",
    {
      key: "top_supply_gaps",
      value: (row) => row.top_gaps.slice(0, 5).map((gap) => `${gap.cuisine} ${gap.observed}/${Math.round(gap.expected)}`).join("; "),
    },
  ];
  if (cuisine) {
    columns.push({ key: "target_cuisine", value: () => cuisine });
    columns.push({ key: "target_cuisine_observed", value: (row) => row.cell?.observed });
    columns.push({ key: "target_cuisine_expected", value: (row) => (row.cell ? Math.round(row.cell.expected * 10) / 10 : null) });
    columns.push({ key: "target_cuisine_is_gap", value: (row) => (row.cell ? Boolean(row.cell.isGap) : null) });
  }
  columns.push(
    { key: "weights", value: () => weightText },
    { key: "restaurant_snapshot_id", value: () => report.restaurant_snapshot_id },
    { key: "enrichment_id", value: () => report.enrichment_id },
    { key: "acs_vintage", value: () => report.acs_vintage },
  );
  return toCsv(rows, columns);
}
