const configs = {
  health: {
    label: "Restaurant Health and Risk Profile",
    min: 1,
    max: 1,
    placeholder: "Select one restaurant for the Health & Risk Profile.",
    limitation: "The risk score is an explainable current-state triage measure, not a prediction, compliance decision, or statement of food safety.",
    sections: [
      { id: "summary", label: "Executive summary" },
      { id: "snapshot", label: "Current snapshot" },
      { id: "location", label: "Location map" },
      { id: "drivers", label: "Explainable risk drivers" },
      { id: "history", label: "Recent inspection history" },
      { id: "patterns", label: "Repeated violation evidence" },
      { id: "context", label: "Neighborhood context" },
    ],
  },
  competitor: {
    label: "Competitor Comparison Report",
    min: 2,
    max: 4,
    placeholder: "Select two to four restaurants for a competitor comparison.",
    limitation: "Comparisons are descriptive. Different inspection programs and inspection dates can limit direct interpretation.",
    sections: [
      { id: "summary", label: "Executive summary" },
      { id: "location", label: "Location map" },
      { id: "inspection", label: "Inspection comparison" },
      { id: "neighborhood", label: "Neighborhood market comparison" },
      { id: "patterns", label: "Repeated violation evidence" },
    ],
  },
  neighborhood: {
    label: "Neighborhood Market Profile",
    min: 1,
    max: 1,
    placeholder: "Select one restaurant to anchor its Neighborhood Market Profile.",
    limitation: "Neighborhood metrics describe the matched NTA and do not establish demand, causality, site eligibility, or future performance.",
    sections: [
      { id: "summary", label: "Executive summary" },
      { id: "market", label: "Market snapshot" },
      { id: "location", label: "Neighborhood map" },
      { id: "demographics", label: "Population and commute context" },
      { id: "anchor", label: "Anchor restaurant context" },
      { id: "outdoor", label: "Outdoor dining market" },
      { id: "opportunity", label: "Location opportunity and cuisine supply" },
      { id: "boundaries", label: "Interpretation boundaries" },
    ],
  },
};

export function reportTypeConfig(type) {
  return configs[type] ?? configs.health;
}

export function reportSections(type) {
  return reportTypeConfig(type).sections.map((section) => ({ ...section }));
}

export function defaultReportSectionIds(type) {
  return reportSections(type).map((section) => section.id);
}

export function normalizeReportText(value, maxLength, { multiline = false } = {}) {
  let normalized = String(value ?? "")
    .normalize("NFKC")
    .replace(/\r\n?/g, "\n")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "");

  if (multiline) {
    normalized = normalized
      .split("\n")
      .map((line) => line.replace(/[\t ]+/g, " ").trim())
      .join("\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  } else {
    normalized = normalized.replace(/\s+/g, " ").trim();
  }

  return normalized.slice(0, maxLength);
}

function hasNumber(value) {
  return value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
}

function percent(value) {
  return hasNumber(value) ? `${(Number(value) * 100).toFixed(1)}%` : "unavailable";
}

function number(value, digits = 0) {
  return hasNumber(value)
    ? Number(value).toLocaleString("en-US", { maximumFractionDigits: digits })
    : "unavailable";
}

function restaurantName(restaurant) {
  return restaurant?.dba || restaurant?.camis || "The restaurant";
}

export function concentrationLabel(value) {
  if (!hasNumber(value)) return "unavailable";
  const hhi = Number(value);
  if (hhi < 0.15) return "relatively diversified";
  if (hhi < 0.25) return "moderately concentrated";
  return "highly concentrated";
}

function latestScored(restaurant) {
  return hasNumber(restaurant?.latest_scored_score) ? restaurant.latest_scored_score : restaurant?.latest_score;
}

export function buildHealthSummary(restaurant, riskProfile) {
  const name = restaurantName(restaurant);
  const summary = [];
  const gradeValue = restaurant.latest_scored_grade ?? restaurant.latest_grade;
  const grade = gradeValue ? `Grade ${gradeValue}` : "no current grade";
  const latest = latestScored(restaurant);
  const score = hasNumber(latest) ? `score ${number(latest)}` : "score unavailable";
  summary.push(`${name} has ${grade} with a latest scored inspection ${score}.`);
  if (hasNumber(restaurant.recent_routine_mean_score)) {
    summary.push(
      `Its last ${number(restaurant.recent_routine_count)} routine inspection${Number(restaurant.recent_routine_count) === 1 ? "" : "s"} averaged ${number(restaurant.recent_routine_mean_score, 1)} points (28 or more is the C range).`,
    );
  }

  if (hasNumber(riskProfile?.risk_score) && riskProfile.risk_band === "insufficient_evidence") {
    summary.push(
      `The triage score is ${number(riskProfile.risk_score)} out of 100, but the inspection history is too thin to assign a band.`,
    );
  } else if (hasNumber(riskProfile?.risk_score)) {
    summary.push(
      `The back-tested triage score is ${number(riskProfile.risk_score)} out of 100 (${String(riskProfile.risk_band || "unavailable").replace("_", " ")} band) with ${riskProfile.evidence_confidence || "limited"} evidence confidence.`,
    );
  } else {
    summary.push("The current-state risk profile is unavailable because the required evidence is incomplete.");
  }

  summary.push(
    `${number(restaurant.critical_inspection_count)} of ${number(restaurant.inspection_count)} inspection events contained a critical violation; ${number(restaurant.repeated_violation_code_count)} violation codes repeated across inspections.`,
  );

  if (
    hasNumber(riskProfile?.peer_restaurant_count)
    && Number(riskProfile.peer_restaurant_count) >= 5
    && hasNumber(riskProfile.peer_routine_mean_score)
  ) {
    summary.push(
      `Among ${number(riskProfile.peer_restaurant_count)} other same-cuisine restaurants in the neighborhood, the routine-inspection average is ${number(riskProfile.peer_routine_mean_score, 1)}; ${percent(riskProfile.peer_share_with_better_average)} of them have a better average.`,
    );
  } else if (hasNumber(riskProfile?.peer_restaurant_count) && Number(riskProfile.peer_restaurant_count) >= 5) {
    summary.push(
      `Its critical-inspection rate is ${percent(restaurant.critical_inspection_rate)}, compared with ${percent(riskProfile.peer_critical_inspection_rate)} across ${number(riskProfile.peer_restaurant_count)} other same-cuisine restaurants in the NTA.`,
    );
  }
  return summary;
}

function extrema(restaurants, key, direction) {
  const usable = restaurants.filter((restaurant) => hasNumber(restaurant[key]));
  if (usable.length === 0) return null;
  return usable.reduce((best, restaurant) => {
    const value = Number(restaurant[key]);
    const bestValue = Number(best[key]);
    return direction === "min" ? (value < bestValue ? restaurant : best) : (value > bestValue ? restaurant : best);
  });
}

export function buildCompetitorSummary(restaurants) {
  if (!restaurants.length) return [];
  const summary = [`This report compares ${restaurants.length} restaurants from the current NYC inspection snapshot.`];
  const lowestRoutine = extrema(restaurants, "recent_routine_mean_score", "min");
  const lowestScore = lowestRoutine ? null : extrema(restaurants, "latest_score", "min");
  const lowestCriticalRate = extrema(restaurants, "critical_inspection_rate", "min");
  const highestGradeShare = extrema(restaurants, "grade_a_share", "max");

  if (lowestRoutine) {
    summary.push(`${restaurantName(lowestRoutine)} has the lowest recent routine-inspection average in the selected set at ${number(lowestRoutine.recent_routine_mean_score, 1)}; lower scores are better and averages compare like-for-like inspection types.`);
  }
  if (lowestScore) {
    summary.push(`${restaurantName(lowestScore)} has the lowest latest inspection score in the selected set at ${number(lowestScore.latest_score)}; lower scores are better.`);
  }
  if (lowestCriticalRate) {
    summary.push(`${restaurantName(lowestCriticalRate)} has the lowest historical critical-inspection rate in the selected set at ${percent(lowestCriticalRate.critical_inspection_rate)}.`);
  }
  if (highestGradeShare) {
    summary.push(`${restaurantName(highestGradeShare)} has the highest Grade A share among valid A/B/C grades at ${percent(highestGradeShare.grade_a_share)}.`);
  }
  return summary;
}

export function buildNeighborhoodSummary(restaurant) {
  const nta = restaurant.nta_name || "The matched neighborhood";
  return [
    `${nta} has ${number(restaurant.population)} residents and ${number(restaurant.restaurants_per_1000_population, 1)} active restaurants per 1,000 residents in the current snapshot.`,
    `Cuisine concentration is ${concentrationLabel(restaurant.cuisine_hhi)} (HHI ${number(restaurant.cuisine_hhi, 3)}); this is a diversity indicator, not proof of a market gap.`,
    `The NTA critical-inspection rate is ${percent(restaurant.nta_critical_inspection_rate)}, while accepted outdoor-dining matches cover ${percent(restaurant.outdoor_dining_penetration)} of active restaurants.`,
    `Context indicators include a ${percent(restaurant.poverty_rate)} poverty rate, ${percent(restaurant.renter_share)} renter share, and ${percent(restaurant.public_transit_share)} public-transit commute share.`,
  ];
}

export function reportFilename(type, restaurants, dataVersion) {
  const slug = restaurantName(restaurants[0])
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 48) || "restaurant";
  const date = String(dataVersion?.data_as_of_date || "current").replace(/[^0-9-]/g, "");
  return `${type}-${slug}-${date}`;
}

// ---- Optional chapters for the Neighborhood Market Profile -------------------------

// Tiers come from api_outdoor_dining_nta (Wilson 95% interval against the city rate).
const tierText = {
  high: "clearly above the city rate",
  typical: "not clearly different from the city rate",
  low: "clearly below the city rate",
  insufficient_sample: "too few restaurants to compare with the city rate",
};

export function outdoorTierText(tier) {
  return tierText[tier] ?? "not classified";
}

// One NTA row from action=outdoor, plus its rank by penetration among classified NTAs.
export function outdoorContext(ntas, ntaCode) {
  if (!Array.isArray(ntas) || !ntaCode) return null;
  const row = ntas.find((nta) => nta.nta_code === ntaCode);
  if (!row) return null;
  const ranked = ntas
    .filter((nta) => hasNumber(nta.penetration) && Number(nta.restaurant_count) >= 30)
    .sort((a, b) => Number(b.penetration) - Number(a.penetration));
  const index = ranked.findIndex((nta) => nta.nta_code === ntaCode);
  return { ...row, rank: index >= 0 ? index + 1 : null, rankedCount: ranked.length };
}

export function buildOutdoorLines(context, restaurant) {
  if (!context) return [];
  const nta = context.nta_name || "The matched neighborhood";
  const lines = [
    `${nta}: ${number(context.outdoor_count)} of ${number(context.restaurant_count)} restaurants (${percent(context.penetration)}) hold a Dining Out NYC license, ${outdoorTierText(context.penetration_tier)} of ${percent(context.city_penetration)}.`,
  ];
  if (hasNumber(context.penetration_lower_95) && hasNumber(context.penetration_upper_95)) {
    lines.push(`The 95% interval for this rate is ${percent(context.penetration_lower_95)} to ${percent(context.penetration_upper_95)}; the borough rate is ${percent(context.borough_penetration)}.`);
  }
  if (context.rank) {
    lines.push(`It ranks ${number(context.rank)} of ${number(context.rankedCount)} neighborhoods with at least 30 restaurants by outdoor-dining share.`);
  }
  const status = restaurant?.outdoor_dining_status;
  if (status === "confirmed") {
    lines.push(`${restaurantName(restaurant)} already has an accepted Dining Out match.`);
  } else if (status === "needs_review") {
    lines.push(`${restaurantName(restaurant)} has a possible Dining Out match that is still under review.`);
  } else if (Number(context.candidate_count) > 0) {
    lines.push(`${number(context.candidate_count)} restaurants here have no license yet and appear on the outdoor-dining candidate list.`);
  }
  return lines;
}

// Location ranking and cuisine supply for one NTA from the Neighborhood Opportunity artifact.
export function opportunityContext(report, ntaCode, cuisine = null) {
  if (!report || !Array.isArray(report.neighborhoods) || !ntaCode) return null;
  const excluded = (report.excluded ?? []).find((row) => row.nta_code === ntaCode);
  if (excluded) return { status: "excluded", reason: excluded.reason, nta_name: excluded.nta_name };
  const row = report.neighborhoods.find((nta) => nta.nta_code === ntaCode);
  if (!row) return null;
  const factors = (report.factors ?? [])
    .filter((factor) => row.percentiles?.[factor.id] !== undefined && row.percentiles?.[factor.id] !== null)
    .map((factor) => ({
      id: factor.id,
      label: factor.label,
      direction: factor.direction,
      weight: factor.default_weight,
      percentile: Number(row.percentiles[factor.id]),
    }));
  let cuisineCell = null;
  const matrix = cuisine ? report.cuisine_matrix?.[cuisine] : null;
  const index = (report.nta_order ?? []).indexOf(ntaCode);
  if (matrix && index >= 0) {
    cuisineCell = {
      cuisine,
      observed: matrix.observed[index],
      expected: matrix.expected[index],
      comparable: matrix.headroom[index] !== null && matrix.headroom[index] !== undefined,
      isGap: Boolean(matrix.is_gap[index]),
    };
  }
  return {
    status: "ranked",
    nta_name: row.nta_name,
    rank: row.default_rank,
    total: report.neighborhoods.length,
    score: row.default_score,
    factors,
    topGaps: (row.top_gaps ?? []).slice(0, 3),
    cuisineCell,
    backtest: report.backtest?.status === "ok" ? report.backtest : null,
    snapshot: report.restaurant_snapshot_id,
  };
}

export function buildOpportunityLines(context) {
  if (!context) return [];
  if (context.status === "excluded") {
    return [`${context.nta_name || "This NTA"} is not ranked (${String(context.reason || "excluded").replaceAll("_", " ")}): parks, airports and mostly non-residential areas are left out.`];
  }
  const lines = [
    `${context.nta_name} ranks ${number(context.rank)} of ${number(context.total)} residential neighborhoods on the default location score (${number(context.score, 1)} / 100).`,
  ];
  const cell = context.cuisineCell;
  if (cell) {
    if (!cell.comparable) {
      lines.push(`${cell.cuisine} is rare in similar neighborhoods too, so there is no comparable peer rate for it here.`);
    } else {
      const relation = cell.isGap
        ? "a flagged supply gap"
        : Number(cell.observed) > Number(cell.expected)
          ? "more than its peers"
          : "close to its peers";
      lines.push(`${cell.cuisine}: ${number(cell.observed)} here versus about ${number(cell.expected, 1)} at the rate of 15 demographically similar neighborhoods, ${relation}.`);
    }
  }
  if (context.topGaps.length) {
    lines.push(`Largest cuisine shortfalls against peers: ${context.topGaps.map((gap) => `${gap.cuisine} (${number(gap.observed)} vs ${number(gap.expected, 1)})`).join(", ")}.`);
  }
  if (context.backtest && hasNumber(context.backtest.gap_lift)) {
    lines.push(`Caution: in the back-test, new restaurants opened in flagged gaps at ${number(context.backtest.gap_lift, 2)}× the expected rate and in crowded cells at ${number(context.backtest.oversupplied_lift, 2)}×. A gap is supply-side evidence, not proven demand.`);
  }
  return lines;
}
