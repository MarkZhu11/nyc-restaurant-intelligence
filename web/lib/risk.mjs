const riskBandLabels = {
  low: "Low",
  watch: "Watch",
  elevated: "Elevated",
  high: "High",
  insufficient_evidence: "Insufficient evidence",
  unavailable: "Unavailable",
};

export function formatRiskBand(value) {
  return riskBandLabels[value] ?? "Unavailable";
}

export function riskTone(value) {
  if (value === "low") return "positive";
  if (value === "watch") return "watch";
  if (value === "elevated") return "warning";
  if (value === "high") return "negative";
  return "neutral";
}

export function componentPercent(points, maxPoints, available = true) {
  const numericPoints = Number(points);
  const numericMax = Number(maxPoints);
  if (!available || !Number.isFinite(numericPoints) || !Number.isFinite(numericMax) || numericMax <= 0) {
    return 0;
  }
  return Math.max(0, Math.min(100, (numericPoints / numericMax) * 100));
}

function percent(value) {
  if (value === null || value === undefined || value === "") return "unavailable";
  const numeric = Number(value);
  return Number.isFinite(numeric) ? `${(numeric * 100).toFixed(1)}%` : "unavailable";
}

export function formatEvidenceConfidence(value) {
  if (value === "high") return "High";
  if (value === "moderate") return "Moderate";
  return "Limited";
}

function score(value) {
  return Number(value).toLocaleString("en-US", { maximumFractionDigits: 1 });
}

export function formatRiskObserved(componentId, profile) {
  switch (componentId) {
    case "routine_average":
      return Number(profile.recent_routine_count) > 0
        ? `Average ${score(profile.recent_routine_mean_score)} across ${profile.recent_routine_count} routine inspection${Number(profile.recent_routine_count) === 1 ? "" : "s"}`
        : "No routine initial inspection on record";
    case "latest_scored":
      return profile.latest_scored_score === null || profile.latest_scored_score === undefined
        ? "No scored inspection available"
        : `Score ${profile.latest_scored_score}${profile.latest_scored_grade ? ` · Grade ${profile.latest_scored_grade}` : ""} · ${profile.latest_scored_inspection_type || "type unavailable"}`;
    case "non_a_share":
      return `${percent(profile.historical_non_a_rate)} of valid grades were B or C`;
    case "recent_repeats":
      return `${profile.recent_repeated_code_count ?? 0} code${Number(profile.recent_repeated_code_count) === 1 ? "" : "s"} repeated in the last three scored inspections`;
    case "latest_score":
      return profile.latest_score === null || profile.latest_score === undefined
        ? "No scored inspection available"
        : `Score ${profile.latest_score}${profile.latest_grade ? ` · Grade ${profile.latest_grade}` : ""}`;
    case "score_trend": {
      if (!profile.score_trend_comparable) {
        return profile.previous_scored_score === null || profile.previous_scored_score === undefined
          ? "Fewer than two scored inspections"
          : "Latest scored inspections use different programs";
      }
      const change = Number(profile.recent_score_change);
      if (!Number.isFinite(change) || change === 0) return "Latest comparable score was unchanged";
      return change > 0
        ? `Latest comparable score worsened by ${change} points`
        : `Latest comparable score improved by ${Math.abs(change)} points`;
    }
    case "critical_history":
      return `${profile.critical_inspection_count ?? 0} of ${profile.inspection_count ?? 0} events · ${percent(profile.critical_inspection_rate)}`;
    case "repeated_violations":
      return `${profile.repeated_violation_code_count ?? 0} repeated code${Number(profile.repeated_violation_code_count) === 1 ? "" : "s"}`;
    case "non_a_history":
      return `${percent(profile.historical_non_a_rate)} of valid grades were B or C`;
    case "inspection_recency":
      return profile.days_since_last_inspection === null || profile.days_since_last_inspection === undefined
        ? "Latest inspection date unavailable"
        : `${profile.days_since_last_inspection} days since the latest inspection`;
    case "peer_benchmark":
      return Number(profile.peer_restaurant_count) < 5
        ? "Fewer than five other cuisine + NTA peers"
        : `${percent(profile.critical_inspection_rate)} restaurant vs ${percent(profile.peer_critical_inspection_rate)} peers · ${profile.peer_restaurant_count} restaurants`;
    default:
      return "Evidence unavailable";
  }
}
