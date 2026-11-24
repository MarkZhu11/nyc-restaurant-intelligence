// Pure helpers for the Outdoor Dining Opportunity tool. Tiers and counts come from
// the api_outdoor_dining_* views; nothing here recomputes them.

const tierLabels = {
  high: "Above city rate",
  typical: "Near city rate",
  low: "Below city rate",
  insufficient_sample: "Too few restaurants",
};

const tierOrder = { high: 0, typical: 1, low: 2, insufficient_sample: 3 };

const complianceLabels = {
  not_assessed: "Not assessed",
  partially_assessed: "Partially assessed",
  likely_eligible: "Likely eligible",
  likely_ineligible: "Likely ineligible",
};

export function formatTier(value) {
  return tierLabels[value] ?? "Unavailable";
}

export function tierTone(value) {
  if (value === "high") return "positive";
  if (value === "low") return "negative";
  return "neutral";
}

export function formatCompliance(value) {
  return complianceLabels[value] ?? "Not assessed";
}

export function boroughOptions(ntas) {
  return [...new Set(ntas.map((nta) => nta.borough).filter(Boolean))].sort();
}

export function filterNtas(ntas, { borough = "all", tier = "all", query = "" } = {}) {
  const needle = query.trim().toLocaleLowerCase("en-US");
  return ntas.filter((nta) => {
    if (borough !== "all" && nta.borough !== borough) return false;
    if (tier !== "all" && nta.penetration_tier !== tier) return false;
    if (!needle) return true;
    return (
      String(nta.nta_name ?? "").toLocaleLowerCase("en-US").includes(needle) ||
      String(nta.nta_code ?? "").toLocaleLowerCase("en-US").includes(needle)
    );
  });
}

export function sortNtas(ntas) {
  return [...ntas].sort((left, right) => {
    const tier = (tierOrder[left.penetration_tier] ?? 9) - (tierOrder[right.penetration_tier] ?? 9);
    if (tier !== 0) return tier;
    const penetration = Number(right.penetration ?? -1) - Number(left.penetration ?? -1);
    if (penetration !== 0) return penetration;
    return Number(right.restaurant_count ?? 0) - Number(left.restaurant_count ?? 0);
  });
}

export function tierCounts(ntas) {
  const counts = { high: 0, typical: 0, low: 0, insufficient_sample: 0 };
  for (const nta of ntas) {
    if (nta.penetration_tier in counts) counts[nta.penetration_tier] += 1;
  }
  return counts;
}

export function cityPenetration(ntas) {
  const restaurants = ntas.reduce((sum, nta) => sum + Number(nta.restaurant_count ?? 0), 0);
  const outdoor = ntas.reduce((sum, nta) => sum + Number(nta.outdoor_count ?? 0), 0);
  return {
    restaurants,
    outdoor,
    penetration: restaurants ? outdoor / restaurants : null,
  };
}

// Width (0–100) for a penetration bar on a shared scale.
export function barPercent(value, maxValue) {
  const numeric = Number(value);
  const max = Number(maxValue);
  if (!Number.isFinite(numeric) || !Number.isFinite(max) || max <= 0) return 0;
  return Math.max(0, Math.min(100, (numeric / max) * 100));
}

// Plain-language list of the evidence that puts a candidate near the top.
export function candidateEvidence(candidate) {
  const notes = [];
  const nearby = Number(candidate.nearby_outdoor_count_100m ?? 0);
  if (nearby > 0) {
    notes.push(`${nearby} outdoor ${nearby === 1 ? "restaurant" : "restaurants"} within 100 m`);
  } else if (candidate.nearest_outdoor_meters !== null && candidate.nearest_outdoor_meters !== undefined) {
    notes.push(`nearest outdoor restaurant about ${Math.round(Number(candidate.nearest_outdoor_meters))} m away`);
  } else {
    notes.push("no outdoor restaurant within about 500 m");
  }
  const peers = Number(candidate.same_cuisine_nta_restaurant_count ?? 0);
  const peersOutdoor = Number(candidate.same_cuisine_nta_outdoor_count ?? 0);
  if (peers > 1 && candidate.cuisine_description) {
    notes.push(
      `${peersOutdoor} of ${peers} ${candidate.cuisine_description} restaurants here have outdoor seating`,
    );
  }
  if (candidate.not_yet_inspected) notes.push("not yet inspected (new permit)");
  return notes;
}

export function candidatesCsv(candidates, nta) {
  const columns = [
    "camis",
    "dba",
    "address",
    "zipcode",
    "cuisine_description",
    "latest_grade",
    "latest_inspection_date",
    "nearby_outdoor_count_100m",
    "nearest_outdoor_meters",
    "same_cuisine_nta_outdoor_count",
    "same_cuisine_nta_restaurant_count",
    "compliance_status",
  ];
  const escape = (value) => {
    if (value === null || value === undefined) return "";
    const text = String(value);
    return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const header = ["nta_code", ...columns].join(",");
  const rows = candidates.map((candidate) =>
    [nta?.nta_code, ...columns.map((column) => candidate[column])].map(escape).join(","),
  );
  return [header, ...rows].join("\n");
}
