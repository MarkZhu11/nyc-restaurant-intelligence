// Presentation helpers for the Inspection Risk Model (XGBoost) second opinion.
// The API returns stable feature keys and raw values; labels and formatting live here so
// the language switcher can translate them later.

export const MODEL_FEATURE_LABELS = Object.freeze({
  n_prior_scored: "Scored inspections on record",
  n_prior_routine: "Routine inspections on record",
  days_since_last: "Time since the last scored inspection",
  days_since_first: "Time since the first inspection on record",
  last_score: "Latest inspection score",
  last_critical: "Critical violations at the latest inspection",
  last_was_reinspection: "Latest inspection was a re-inspection",
  last_closed: "Latest inspection closed the restaurant",
  routine_avg_3: "Average of the last 3 routine scores",
  routine_last: "Latest routine score",
  routine_delta: "Change between the last two routine scores",
  max_score_3: "Highest of the last 3 scores",
  non_a_share: "Share of B or C grades",
  n_closures: "DOHMH closures on record",
  critical_avg_3: "Average critical violations, last 3 inspections",
  critical_max_3: "Most critical violations in one of the last 3 inspections",
  critical_rate_all: "Average critical violations per inspection",
  repeats_3: "Codes repeated in the last 3 inspections",
  pest_ever: "Pest violation on record",
  fam_temperature_3: "Food temperature violations, last 3 inspections",
  fam_contamination_3: "Contamination and pest violations, last 3 inspections",
  fam_facility_critical_3: "Critical facility violations, last 3 inspections",
  fam_hygiene_3: "Hygiene and sanitation violations, last 3 inspections",
  fam_pest_proofing_3: "Pest-proofing and waste violations, last 3 inspections",
  fam_maintenance_3: "Facility maintenance violations, last 3 inspections",
  boro: "Borough",
  cuisine: "Cuisine",
  has_outdoor_license: "Holds a Dining Out NYC license",
  restaurants_per_1000_population: "Restaurants per 1,000 residents nearby",
  poverty_rate: "Neighborhood poverty rate",
  renter_share: "Neighborhood renter share",
  bachelors_or_higher_share: "Neighborhood bachelor's degree share",
  public_transit_share: "Neighborhood transit commute share",
});

const SHARE_FEATURES = new Set([
  "non_a_share",
  "poverty_rate",
  "renter_share",
  "bachelors_or_higher_share",
  "public_transit_share",
]);
const BOOLEAN_FEATURES = new Set(["last_was_reinspection", "last_closed", "pest_ever", "has_outdoor_license"]);
const DAY_FEATURES = new Set(["days_since_last", "days_since_first"]);

export function modelFeatureLabel(feature) {
  return MODEL_FEATURE_LABELS[feature] ?? feature;
}

export function formatDuration(days) {
  const value = Number(days);
  if (!Number.isFinite(value)) return "unavailable";
  if (value < 60) return `${Math.round(value)} days`;
  if (value < 730) return `${Math.round(value / 30.44)} months`;
  return `${(value / 365.25).toFixed(1)} years`;
}

export function formatModelValue(feature, value) {
  if (value === null || value === undefined || value === "") return "not on record";
  if (BOOLEAN_FEATURES.has(feature)) return value === true || value === 1 || value === "1" ? "Yes" : "No";
  if (DAY_FEATURES.has(feature)) return formatDuration(value);
  if (SHARE_FEATURES.has(feature)) {
    const numeric = Number(value);
    return Number.isFinite(numeric) ? `${Math.round(numeric * 100)}%` : String(value);
  }
  const numeric = Number(value);
  if (Number.isFinite(numeric)) {
    return numeric.toLocaleString("en-US", { maximumFractionDigits: Number.isInteger(numeric) ? 0 : 1 });
  }
  return String(value);
}

export function parseDrivers(drivers) {
  if (Array.isArray(drivers)) return drivers;
  if (typeof drivers === "string") {
    try {
      const parsed = JSON.parse(drivers);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }
  return [];
}

// Largest SHAP contributions first, split by direction, at most `limit` each.
export function splitDrivers(drivers, limit = 3) {
  const list = parseDrivers(drivers)
    .filter((driver) => Number.isFinite(Number(driver?.shap)))
    .sort((a, b) => Math.abs(Number(b.shap)) - Math.abs(Number(a.shap)));
  return {
    raises: list.filter((driver) => Number(driver.shap) > 0).slice(0, limit),
    lowers: list.filter((driver) => Number(driver.shap) < 0).slice(0, limit),
  };
}

// Width of a driver bar relative to the strongest driver shown, 8–100%.
export function driverWidth(shap, strongest) {
  const value = Math.abs(Number(shap));
  const max = Math.abs(Number(strongest));
  if (!Number.isFinite(value) || !Number.isFinite(max) || max <= 0) return 8;
  return Math.max(8, Math.min(100, (value / max) * 100));
}

export function formatProbability(probability) {
  const value = Number(probability);
  return Number.isFinite(value) ? `${Math.round(value * 100)}%` : "—";
}

export function modelHeadline(score) {
  if (!score) return "";
  const probability = Number(score.probability);
  const base = Number(score.base_rate);
  const percentile = Number(score.percentile);
  const parts = [`Estimated ${formatProbability(probability)} chance of 3 or more critical violations at the next routine inspection`];
  if (Number.isFinite(base) && base > 0) {
    const ratio = probability / base;
    const relation = ratio >= 1.15
      ? `${ratio.toFixed(1)}× the citywide rate of ${formatProbability(base)}`
      : ratio <= 0.85
        ? `below the citywide rate of ${formatProbability(base)}`
        : `close to the citywide rate of ${formatProbability(base)}`;
    parts.push(relation);
  }
  let sentence = `${parts.join(", ")}.`;
  if (Number.isFinite(percentile)) {
    sentence += ` Higher than ${Math.round(percentile)}% of scored restaurants.`;
  }
  return sentence;
}

export function modelEvidenceNote(score) {
  const count = Number(score?.prior_scored_inspections);
  if (!Number.isFinite(count)) return "";
  if (count < 2) return "Based on one earlier scored inspection, so treat this estimate with extra caution.";
  return `Based on ${count} earlier scored inspections.`;
}
