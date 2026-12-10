// Plain-language result summaries for the restaurant tools.
//
// Every function here is pure so the wording can be unit-tested. The goal is that
// each tool opens with one clear answer, followed by the caveats that limit it.

const BAND_OUTCOMES = {
  // reports/risk_backtest_v2.json: share of restaurants whose next routine initial
  // inspection scored 28+ (C range), by v2 band. City-wide base rate: 18.6%.
  risk_rules_v2_2026_11: {
    baseRate: 0.186,
    bands: { low: 0.063, watch: 0.126, elevated: 0.241, high: 0.353 },
  },
};

const BAND_SENTENCES = {
  low: "Recent inspections look clean relative to the city.",
  watch: "Mostly routine findings, with a few signals worth watching.",
  elevated: "Inspection results have been weaker than typical.",
  high: "Recent inspections point to persistent problems.",
  insufficient_evidence: "Fewer than two scored inspections, so no band yet.",
  unavailable: "No scored inspection is available yet.",
};

function isNumber(value) {
  return value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
}

function pct(value) {
  return `${Math.round(Number(value) * 100)}%`;
}

function nameOf(restaurant) {
  return restaurant?.dba || restaurant?.camis || "This restaurant";
}

export function bandOutcome(methodologyVersion, band) {
  const table = BAND_OUTCOMES[methodologyVersion];
  if (!table || !(band in table.bands)) return null;
  return { rate: table.bands[band], baseRate: table.baseRate };
}

export function riskBandSentence(band) {
  return BAND_SENTENCES[band] ?? BAND_SENTENCES.unavailable;
}

/** Components sorted by contribution, with each one's share of the earned points. */
export function rankRiskDrivers(components) {
  const available = (components ?? []).filter(
    (component) => component.available && isNumber(component.points),
  );
  const earned = available.reduce((sum, component) => sum + Number(component.points), 0);
  return available
    .map((component) => ({
      ...component,
      points: Number(component.points),
      fill: Number(component.points) / Number(component.maxPoints || 1),
      share: earned > 0 ? Number(component.points) / earned : 0,
    }))
    .sort((left, right) => right.points - left.points || left.label.localeCompare(right.label));
}

/** A driver supplies at least 30% of the earned points and a quarter of its own maximum. */
export function isMainDriver(driver) {
  return driver.share >= 0.3 && driver.fill >= 0.25;
}

export function buildRiskVerdict(profile, components) {
  const band = profile?.risk_band ?? "unavailable";
  const drivers = rankRiskDrivers(components).filter(isMainDriver);
  const outcome = bandOutcome(profile?.methodology_version, band);
  const lines = [riskBandSentence(band)];

  if (outcome) {
    lines.push(
      `In the back-test, ${pct(outcome.rate)} of restaurants in this band scored 28 or more `
        + `at their next routine inspection, against ${pct(outcome.baseRate)} city-wide.`,
    );
  }
  if (drivers.length > 0) {
    lines.push(`Main driver${drivers.length > 1 ? "s" : ""}: ${drivers
      .slice(0, 2)
      .map((driver) => driver.label.toLowerCase())
      .join(" and ")}.`);
  } else if (band !== "unavailable" && band !== "insufficient_evidence") {
    lines.push("No single component dominates the score.");
  }
  return { band, lines, drivers };
}

/**
 * The short "why" box next to the score: the parts that added points, largest first, plus the
 * method name. Zero-point and missing parts are left out; the full breakdown lists them.
 */
export function riskWhy(components, profile, limit = 3) {
  const drivers = rankRiskDrivers(components)
    .filter((driver) => driver.points > 0)
    .slice(0, limit)
    .map((driver) => ({ label: driver.label, points: driver.points, maxPoints: Number(driver.maxPoints) }));
  const method = String(profile?.methodology_version ?? "");
  return {
    drivers,
    method: method.startsWith("risk_rules_v2") ? "Rules v2, back-tested on 14,717 restaurants" : method || "—",
  };
}

/** Index of the best value(s) in a row; empty when fewer than two values or all tied. */
export function bestIndexes(values, direction = "min") {
  const numeric = values
    .map((value, index) => ({ value: isNumber(value) ? Number(value) : null, index }))
    .filter((entry) => entry.value !== null);
  if (numeric.length < 2) return [];
  const target = direction === "min"
    ? Math.min(...numeric.map((entry) => entry.value))
    : Math.max(...numeric.map((entry) => entry.value));
  const best = numeric.filter((entry) => entry.value === target).map((entry) => entry.index);
  return best.length === numeric.length ? [] : best;
}

function daysBetween(left, right) {
  return Math.abs(new Date(`${left}T00:00:00Z`) - new Date(`${right}T00:00:00Z`)) / 86_400_000;
}

export function buildComparisonTakeaways(restaurants) {
  const takeaways = [];
  const cautions = [];
  if (!restaurants?.length) return { takeaways, cautions };

  const routine = restaurants.filter((restaurant) => isNumber(restaurant.recent_routine_mean_score));
  if (routine.length >= 2) {
    const sorted = [...routine].sort(
      (left, right) => Number(left.recent_routine_mean_score) - Number(right.recent_routine_mean_score),
    );
    const best = sorted[0];
    const worst = sorted[sorted.length - 1];
    const low = Number(best.recent_routine_mean_score);
    const high = Number(worst.recent_routine_mean_score);
    if (high - low < 3) {
      takeaways.push(
        `Recent routine averages are within ${(high - low).toFixed(1)} points of each other (${low.toFixed(1)}–${high.toFixed(1)}), so there is no clear leader on inspections.`,
      );
    } else if (low !== high) {
      takeaways.push(
        `${nameOf(best)} has the cleanest recent routine inspections (average ${Number(best.recent_routine_mean_score).toFixed(1)}), `
          + `${nameOf(worst)} the weakest (${Number(worst.recent_routine_mean_score).toFixed(1)}). Lower is better.`,
      );
    }
  }

  const graded = restaurants.filter((restaurant) => isNumber(restaurant.grade_a_share));
  if (graded.length >= 2) {
    const best = [...graded].sort((left, right) => Number(right.grade_a_share) - Number(left.grade_a_share))[0];
    takeaways.push(`${nameOf(best)} earned an A most consistently (${pct(best.grade_a_share)} of graded inspections).`);
  }

  const atC = restaurants.filter(
    (restaurant) => isNumber(restaurant.latest_scored_score) && Number(restaurant.latest_scored_score) >= 28,
  );
  if (atC.length > 0) {
    takeaways.push(`${atC.map(nameOf).join(", ")} scored in the C range (28+) at the latest scored inspection.`);
  }

  const dates = restaurants
    .map((restaurant) => restaurant.latest_scored_inspection_date)
    .filter(Boolean)
    .sort();
  if (dates.length >= 2 && daysBetween(dates[0], dates[dates.length - 1]) > 365) {
    cautions.push("Latest scored inspections are more than a year apart, so the most recent scores describe different periods.");
  }
  const thin = restaurants.filter((restaurant) => Number(restaurant.recent_routine_count ?? 0) < 2);
  if (thin.length > 0) {
    cautions.push(`${thin.map(nameOf).join(", ")} ${thin.length === 1 ? "has" : "have"} fewer than two routine inspections, so averages rest on little evidence.`);
  }
  const unscoredLatest = restaurants.filter(
    (restaurant) => restaurant.latest_inspection_date
      && restaurant.latest_scored_inspection_date
      && restaurant.latest_inspection_date !== restaurant.latest_scored_inspection_date,
  );
  if (unscoredLatest.length > 0) {
    cautions.push(`${unscoredLatest.map(nameOf).join(", ")} had a more recent unscored inspection (for example administrative); scores below use the latest scored one.`);
  }
  return { takeaways, cautions };
}
