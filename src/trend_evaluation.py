"""Sampling-frame-safe discovery ranking and cross-week trend validation."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

THRESHOLDS_PATH = Path("config/trend_thresholds.json")


class TrendEvaluationError(RuntimeError):
    """Raised when weekly metrics are inconsistent or unsafe to compare."""


def load_trend_thresholds(path: Path = THRESHOLDS_PATH) -> dict[str, Any]:
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TrendEvaluationError(f"Cannot read trend thresholds: {path}") from exc
    if config.get("version") != 1:
        raise TrendEvaluationError("Unsupported trend-threshold version")
    return config


def _metric(row: dict[str, Any], singular: str, plural: str | None = None) -> float:
    value = row.get(singular)
    if value is None and plural:
        value = row.get(plural)
    return float(value or 0)


def _week_start(row: dict[str, Any]) -> date:
    return date.fromisoformat(str(row["week_start"])[:10])


def _consecutive_latest_frame(metrics: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    ordered = sorted(metrics, key=_week_start)
    if not ordered:
        return [], False
    latest = ordered[-1]
    frame_id = latest["sampling_frame_id"]
    frame_hash = latest.get("sampling_frame_hash")
    same_frame = [
        row
        for row in ordered
        if row["sampling_frame_id"] == frame_id and row.get("sampling_frame_hash") == frame_hash
    ]
    by_week = {_week_start(row): row for row in same_frame}
    result: list[dict[str, Any]] = []
    cursor = _week_start(latest)
    while cursor in by_week:
        result.append(by_week[cursor])
        cursor -= timedelta(days=7)
    result.reverse()
    frame_changed = any(
        row["sampling_frame_id"] != frame_id or row.get("sampling_frame_hash") != frame_hash
        for row in ordered
    )
    return result, frame_changed


def calculate_discovery_score(
    current: dict[str, Any],
    comparable_history: list[dict[str, Any]],
    thresholds: dict[str, Any],
) -> tuple[float, dict[str, float]]:
    prior = comparable_history[:-1]
    current_events = _metric(current, "unique_event_count", "unique_events")
    if prior:
        baseline = sum(
            _metric(row, "unique_event_count", "unique_events") for row in prior[-8:]
        ) / min(8, len(prior))
        growth = max(0.0, (current_events / baseline - 1) if baseline else 0.0)
        burst = min(1.0, current_events / max(1.0, baseline * 3))
    else:
        baseline = 0.0
        growth = 0.0
        burst = min(1.0, current_events / 3)
    prior_event = _metric(prior[-1], "unique_event_count", "unique_events") if prior else 0.0
    acceleration = min(1.0, max(0.0, (current_events - prior_event) / max(1.0, prior_event)))
    source_diversity = min(1.0, _metric(current, "source_family_count") / 3)
    novelty = 1.0 if len(comparable_history) <= 2 else 0.5 if len(comparable_history) <= 4 else 0.2
    duplicate_penalty = float(current.get("duplicate_concentration") or 0.0)
    sampling_penalty = 1 - float(current.get("sampling_completeness") or 0.0)
    components = {
        "burst": burst,
        "growth": min(1.0, growth / 2),
        "acceleration": acceleration,
        "source_diversity": source_diversity,
        "novelty": novelty,
        "duplicate_penalty": duplicate_penalty,
        "sampling_penalty": sampling_penalty,
        "baseline_events_per_week": baseline,
    }
    weights = thresholds["discovery_score_weights"]
    score = (
        weights["burst"] * components["burst"]
        + weights["growth"] * components["growth"]
        + weights["acceleration"] * components["acceleration"]
        + weights["source_diversity"] * components["source_diversity"]
        + weights["novelty"] * components["novelty"]
        - weights["duplicate_penalty"] * components["duplicate_penalty"]
        - weights["sampling_penalty"] * components["sampling_penalty"]
    )
    return round(max(0.0, min(1.0, score)) * 100, 4), {
        key: round(value, 6) for key, value in components.items()
    }


def evaluate_trend_history(
    metrics: list[dict[str, Any]],
    *,
    thresholds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate one candidate/topic using only consecutive, identical sampling frames."""

    thresholds = thresholds or load_trend_thresholds()
    if not metrics:
        raise TrendEvaluationError("At least one weekly metric is required")
    candidate_ids = {row.get("candidate_id") or row.get("topic_id") for row in metrics}
    if len(candidate_ids) != 1:
        raise TrendEvaluationError("Metrics must belong to one candidate/topic")
    weeks = [_week_start(row) for row in metrics]
    if len(weeks) != len(set(weeks)):
        raise TrendEvaluationError("Duplicate week_start values are not comparable")
    comparable, frame_changed = _consecutive_latest_frame(metrics)
    current = comparable[-1]
    history_config = thresholds["history"]
    lifecycle = thresholds["candidate_lifecycle"]
    current_window = int(history_config["current_window_weeks"])
    baseline_window = int(history_config["baseline_window_weeks"])
    required = int(history_config["minimum_validated_weeks"])
    completeness = sum(float(row.get("sampling_completeness") or 0) for row in comparable) / len(
        comparable
    )
    discovery_score, score_components = calculate_discovery_score(current, comparable, thresholds)
    failure_reasons: list[str] = []
    if frame_changed and len(comparable) < required:
        failure_reasons.append("sampling_frame_changed")
    if len(comparable) < required:
        failure_reasons.append(f"requires_{required}_consecutive_weeks")
    if completeness < float(history_config["minimum_sampling_completeness"]):
        failure_reasons.append("sampling_incomplete")

    current_rows = comparable[-current_window:]
    baseline_rows = comparable[-(current_window + baseline_window) : -current_window]
    current_completeness = min(float(row.get("sampling_completeness") or 0) for row in current_rows)
    if current_completeness < float(history_config["minimum_sampling_completeness"]):
        failure_reasons.append("current_window_sampling_incomplete")
    current_mean = sum(
        _metric(row, "unique_event_count", "unique_events") for row in current_rows
    ) / len(current_rows)
    baseline_mean = (
        sum(_metric(row, "unique_event_count", "unique_events") for row in baseline_rows)
        / len(baseline_rows)
        if baseline_rows
        else None
    )
    growth = (
        current_mean / baseline_mean - 1
        if baseline_mean is not None and baseline_mean > 0
        else None
    )
    recent_two = current_rows[-2:]
    prior_two = current_rows[-4:-2]
    recent_two_mean = sum(
        _metric(row, "unique_event_count", "unique_events") for row in recent_two
    ) / len(recent_two)
    prior_two_mean = (
        sum(_metric(row, "unique_event_count", "unique_events") for row in prior_two)
        / len(prior_two)
        if prior_two
        else None
    )
    acceleration = (
        (recent_two_mean - prior_two_mean) / max(1.0, prior_two_mean)
        if prior_two_mean is not None
        else None
    )
    persistence = (
        sum(
            _metric(row, "unique_event_count", "unique_events") > baseline_mean
            for row in current_rows
        )
        / len(current_rows)
        if baseline_mean is not None
        else None
    )
    total_documents = sum(
        _metric(row, "unique_document_count", "unique_documents") for row in current_rows
    )
    total_events = sum(_metric(row, "unique_event_count", "unique_events") for row in current_rows)
    duplicate_concentration = (
        max(0.0, 1 - total_events / total_documents) if total_documents else 0.0
    )
    source_families = max(int(_metric(row, "source_family_count")) for row in current_rows)
    publishers = max(
        int(_metric(row, "unique_publisher_count", "unique_publishers")) for row in current_rows
    )

    # A ratio such as "+50% growth" is meaningless on one or two events, so validation
    # and evidence coverage both require a minimum number of distinct events in the
    # current window.
    minimum_current_events = int(lifecycle.get("validated_minimum_current_events", 4))
    volume_factor = min(1.0, total_events / max(1, minimum_current_events))

    status = "new_candidate"
    observed_weeks = len(comparable)
    if frame_changed and observed_weeks < required:
        status = "sampling_frame_changed"
    elif observed_weeks >= required:
        gates = (
            total_events >= minimum_current_events
            and growth is not None
            and growth >= lifecycle["validated_minimum_growth"]
            and persistence is not None
            and persistence >= lifecycle["validated_minimum_persistence"]
            and source_families >= lifecycle["validated_minimum_source_families"]
            and duplicate_concentration <= lifecycle["validated_maximum_duplicate_concentration"]
            and completeness >= history_config["minimum_sampling_completeness"]
            and current_completeness >= history_config["minimum_sampling_completeness"]
        )
        status = "validated_attention_trend" if gates else "watching"
        if not gates:
            failure_reasons.append("validated_trend_gates_not_met")
            if total_events < minimum_current_events:
                failure_reasons.append(
                    f"requires_{minimum_current_events}_events_in_current_window"
                )
    elif growth is not None and growth >= lifecycle["validated_minimum_growth"]:
        status = "emerging_candidate"
    elif (
        publishers >= lifecycle["watching_minimum_publishers"]
        or observed_weeks >= lifecycle["watching_minimum_observed_weeks"]
    ):
        status = "watching"

    history_factor = min(1.0, observed_weeks / required)
    completeness_factor = min(1.0, completeness)
    diversity_factor = min(
        1.0, source_families / max(1, lifecycle["validated_minimum_source_families"])
    )
    persistence_factor = persistence if persistence is not None else 0.0
    concentration_factor = max(0.0, 1 - duplicate_concentration)
    # "trend_confidence" is evidence coverage: how much trustworthy evidence exists for
    # judging this topic. It is multiplied by the volume factor so a topic with no
    # events scores 0 instead of inheriting credit from a complete, but empty, history.
    trend_confidence = round(
        volume_factor
        * (
            0.30 * history_factor
            + 0.25 * completeness_factor
            + 0.20 * diversity_factor
            + 0.15 * persistence_factor
            + 0.10 * concentration_factor
        ),
        6,
    )
    return {
        "candidate_id": next(iter(candidate_ids)),
        "evaluated_week_start": str(current["week_start"])[:10],
        "sampling_frame_id": current["sampling_frame_id"],
        "sampling_frame_hash": current.get("sampling_frame_hash"),
        "trend_status": status,
        "comparable_weeks": observed_weeks,
        "current_window_weeks": len(current_rows),
        "baseline_window_weeks": len(baseline_rows),
        "current_events_per_week": round(current_mean, 6),
        "current_window_events": int(total_events),
        "volume_factor": round(volume_factor, 6),
        "baseline_events_per_week": None if baseline_mean is None else round(baseline_mean, 6),
        "growth": None if growth is None else round(growth, 6),
        "acceleration": None if acceleration is None else round(acceleration, 6),
        "persistence": None if persistence is None else round(persistence, 6),
        "source_family_count": source_families,
        "unique_publisher_count": publishers,
        "duplicate_concentration": round(duplicate_concentration, 6),
        "sampling_completeness": round(completeness, 6),
        "current_window_minimum_completeness": round(current_completeness, 6),
        "discovery_score": discovery_score,
        "discovery_score_components": score_components,
        "trend_confidence": trend_confidence,
        "failure_reasons": sorted(set(failure_reasons)),
    }
