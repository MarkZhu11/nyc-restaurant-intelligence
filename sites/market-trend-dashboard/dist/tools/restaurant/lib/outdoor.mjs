import { toCsv } from "./csv.mjs";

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

// Per-restaurant "before you apply" list: what the public data already answers (ok or
// warn) and what still has to be checked on site (check). Every line says why.
export function complianceChecklist(candidate) {
  const items = [];
  items.push(
    candidate.stale_record
      ? { id: "open", status: "warn", label: "Still open?", note: "No inspection in over two years. Confirm it is open." }
      : { id: "open", status: "ok", label: "Open and inspected", note: "Inspected in the last two years." },
  );
  items.push(
    candidate.possible_same_site
      ? { id: "license", status: "warn", label: "Maybe licensed already", note: "An outdoor restaurant is within 10 m or in the same building." }
      : { id: "license", status: "ok", label: "No outdoor license", note: "No Dining Out NYC license found for this place." },
  );
  const sharing = Number(candidate.restaurants_at_address ?? 1);
  items.push(
    candidate.shared_address_venue
      ? { id: "frontage", status: "warn", label: "Shared building", note: `${sharing} restaurants share this address, so it may have no street frontage.` }
      : { id: "frontage", status: "ok", label: "Own address", note: "No other restaurant at this address." },
  );
  items.push({
    id: "site",
    status: "check",
    label: "Sidewalk, street and zoning",
    note: "Not in public data yet. Check on site; the list below says what to measure.",
  });
  return items;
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
  const has250 = candidate.nearby_outdoor_count_250m !== undefined && candidate.nearby_outdoor_count_250m !== null;
  const nearby = Number((has250 ? candidate.nearby_outdoor_count_250m : candidate.nearby_outdoor_count_100m) ?? 0);
  const radius = has250 ? 250 : 100;
  if (nearby > 0) {
    notes.push(`${nearby} outdoor ${nearby === 1 ? "restaurant" : "restaurants"} within ${radius} m`);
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

export function candidatesCsv(candidates, nta, dataVersion = null) {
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
  const specs = [{ key: "nta_code", value: () => nta?.nta_code }, ...columns];
  if (dataVersion) {
    specs.push({ key: "snapshot_id", value: () => dataVersion.snapshot_id });
    specs.push({ key: "data_as_of_date", value: () => dataVersion.data_as_of_date });
  }
  return toCsv(candidates, specs);
}

// Adoption score (outdoor_adoption_v1). Components and points come from the view.
const adoptionBandLabels = {
  very_high: "Very high",
  high: "High",
  moderate: "Moderate",
  low: "Low",
  unavailable: "Unavailable",
};

export const scoreComponentInfo = {
  street_cluster: {
    label: "Street cluster",
    description: "Outdoor restaurants within 250 m; five or more earns full points.",
  },
  cuisine_fit: {
    label: "Cuisine fit",
    description: "How often this cuisine has outdoor seating citywide, against the city rate; 3× earns full points.",
  },
  neighborhood_cuisine_fit: {
    label: "Same cuisine here",
    description: "Outdoor share of the same cuisine in this neighborhood, against the city rate; 3× earns full points.",
  },
  neighborhood_rate: {
    label: "Neighborhood rate",
    description: "Outdoor share of all restaurants in this neighborhood, against the city rate; 3× earns full points.",
  },
};

export function formatAdoptionBand(value) {
  return adoptionBandLabels[value] ?? "Unavailable";
}

export function adoptionTone(value) {
  if (value === "very_high" || value === "high") return "positive";
  if (value === "moderate") return "warning";
  return "neutral";
}

export function formatScore(value) {
  const numeric = Number(value);
  if (value === null || value === undefined || !Number.isFinite(numeric)) return "—";
  return String(Math.round(numeric));
}

export function scoreComponents(candidate) {
  const components = Array.isArray(candidate.score_components) ? candidate.score_components : [];
  return components.map((component) => ({
    ...component,
    label: scoreComponentInfo[component.id]?.label ?? component.id,
    description: scoreComponentInfo[component.id]?.description ?? "",
  }));
}

// Data-quality and gate flags shown next to the score.
export function candidateFlags(candidate) {
  const flags = [];
  if (candidate.shared_address_venue) {
    flags.push({
      id: "shared_address",
      label: `Shared address (${candidate.restaurants_at_address} restaurants): score halved`,
    });
  }
  if (candidate.possible_same_site) {
    flags.push({
      id: "same_site",
      label: "Outdoor restaurant within 10 m or in the same building: check for a missed license match",
    });
  }
  if (candidate.stale_record) {
    flags.push({ id: "stale", label: "No inspection in over two years: may have closed" });
  }
  return flags;
}
