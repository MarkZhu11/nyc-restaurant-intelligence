import { toCsv } from "./csv.mjs";

// Product language for the neighborhood triage list and the 311 complaint layer.
// 311 complaints are unverified resident reports: they are shown next to the score,
// never added to it (reports/risk_backtest_311.json: CV AUC gain +0.001, CI includes 0).

const NTA_CODE = /^[A-Z]{2}\d{2,4}$/;

export function isNtaCode(value) {
  return typeof value === "string" && NTA_CODE.test(value.trim().toUpperCase());
}

function count(value) {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : 0;
}

function plural(value, singular, pluralForm = `${singular}s`) {
  return `${value} ${value === 1 ? singular : pluralForm}`;
}

export function neighborhoodOptionLabel(neighborhood) {
  const name = neighborhood.nta_name || neighborhood.nta_code;
  const rated = count(neighborhood.rated_restaurants);
  const rank = neighborhood.nta_risk_rank;
  return rank === null || rank === undefined
    ? `${name} · ${plural(rated, "rated restaurant")} · unranked`
    : `${name} · #${rank} · ${plural(rated, "rated restaurant")}`;
}

export function sortNeighborhoodsByName(neighborhoods) {
  return [...neighborhoods].sort((a, b) =>
    String(a.nta_name || a.nta_code).localeCompare(String(b.nta_name || b.nta_code), "en-US"),
  );
}

// "Visiting the top N" sentence, using the back-test band outcome rates. The server's
// expected_c_range_in_top_25 always covers the top 25 (or every rated restaurant).
export function describeTriageLift(neighborhood) {
  const rated = count(neighborhood.rated_restaurants);
  const top = Math.min(rated, 25);
  const expectedTop = Number(neighborhood.expected_c_range_in_top_25);
  const rate = Number(neighborhood.expected_c_range_rate);
  if (!top || !Number.isFinite(expectedTop) || !Number.isFinite(rate)) {
    return "Expected outcomes are unavailable for this neighborhood.";
  }
  const random = rate * top;
  if (top >= rated) {
    return `All ${rated} rated restaurants fit in one visit list, so ranking changes the order, not the coverage.`;
  }
  return `Based on the back-test, visiting the top ${top} should find about ${expectedTop.toFixed(1)} C-range inspections, versus ${random.toFixed(1)} for ${top} restaurants picked at random.`;
}

export function complaintCountLabel(row) {
  const total = count(row.complaints_365d);
  if (total === 0) return "None in 12 months";
  const parts = [];
  if (count(row.hygiene_365d)) parts.push(`${row.hygiene_365d} hygiene`);
  if (count(row.illness_365d)) parts.push(`${row.illness_365d} illness`);
  const detail = parts.length ? ` (${parts.join(", ")})` : "";
  const shared = row.complaints_shared_address || row.shared_address ? " · shared address" : "";
  return `${plural(total, "complaint")}${detail}${shared}`;
}

// complaints311 is the Edge Function field: null when the layer is not deployed,
// { available: true, summary: null } when no complaint is matched.
export function summarizeComplaints(complaints311) {
  if (!complaints311 || !complaints311.available) {
    return {
      state: "unavailable",
      headline: "311 complaint layer is not loaded yet.",
      rows: [],
      recent: [],
    };
  }
  const summary = complaints311.summary;
  if (!summary) {
    return {
      state: "none",
      headline: "No 311 food complaints matched to this address.",
      rows: [],
      recent: [],
    };
  }
  const last12 = count(summary.complaints_365d);
  const headline = last12 === 0
    ? `311: no food complaints in the 12 months before ${summary.complaints_as_of}; ${plural(count(summary.complaints_total), "older complaint")} on record.`
    : `311: ${plural(last12, "food complaint")} in the 12 months before ${summary.complaints_as_of}.`;
  return {
    state: last12 > 0 ? "recent" : "older",
    headline,
    rows: [
      ["Last 90 days", String(count(summary.complaints_90d))],
      ["Last 12 months", String(last12)],
      ["Hygiene (pests, food handling, temperature…)", String(count(summary.hygiene_365d))],
      ["Food poisoning reports", String(count(summary.illness_365d))],
      ["Other (permits, grade posting…)", String(count(summary.other_365d))],
      ["Most recent complaint", summary.last_complaint_date || "—"],
      [
        "Address match",
        summary.shared_address
          ? "Shared with other restaurants at this address; complaints may belong to a neighbor"
          : "Unique to this restaurant",
      ],
    ],
    recent: Array.isArray(summary.recent_complaints) ? summary.recent_complaints : [],
  };
}

export function triageCsv(restaurants, neighborhood, dataVersion) {
  return toCsv(restaurants, [
    "nta_rank",
    "camis",
    { key: "dba", header: "restaurant" },
    "cuisine_description",
    "address",
    "boro",
    "risk_score",
    "risk_band",
    "evidence_confidence",
    "complaints_365d",
    "hygiene_365d",
    "illness_365d",
    "complaints_shared_address",
    { key: "nta_code", value: () => neighborhood?.nta_code },
    { key: "nta_name", value: () => neighborhood?.nta_name },
    { key: "snapshot_id", value: () => dataVersion?.snapshot_id },
    { key: "data_as_of_date", value: () => dataVersion?.data_as_of_date },
  ]);
}

// The four scored parts of risk rules v2, as the triage list returns them.
const TRIAGE_PARTS = [
  ["routine_average_points", "Recent routine inspection average", 45],
  ["latest_scored_points", "Latest scored inspection", 25],
  ["non_a_share_points", "Historical non-A grades", 20],
  ["recent_repeat_points", "Recently repeated violations", 10],
];

/** The part that added the most points to a ranked restaurant's score, or null. */
export function triageTopDriver(row) {
  let best = null;
  for (const [field, label, maxPoints] of TRIAGE_PARTS) {
    const points = Number(row?.[field]);
    if (!Number.isFinite(points) || points <= 0) continue;
    if (!best || points > best.points) best = { label, points: Math.round(points * 10) / 10, maxPoints };
  }
  return best;
}
