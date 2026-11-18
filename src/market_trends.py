"""Evidence-backed Market Trend MVP for NYC Dining Out license supply."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import statistics
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb

from src.config import Settings, get_settings
from src.enrichment import validate_enrichment_output
from src.snapshot import sha256_file

MARKET_TREND_VERSION = 1
DINING_OUT_DATASET_ID = "fpeh-f7ci"
DINING_OUT_DATASET_URL = (
    "https://data.cityofnewyork.us/Transportation/Dining-Out-NYC-Locations/fpeh-f7ci"
)
DEFAULT_CONFIG_PATH = Path("config/market_trend_mvp.json")
DEFAULT_BENCHMARK_PATH = Path("tests/fixtures/market_trends/benchmark.json")


class MarketTrendError(RuntimeError):
    """Raised when evidence or trend artifacts fail closed."""


@dataclass(frozen=True)
class UserBusinessProfile:
    profile_id: str
    cuisine: str | None
    business_type: str
    target_neighborhood: str | None
    target_price_range: str | None
    business_stage: str
    liquor_requirement: bool | None
    outdoor_dining_interest: bool
    competition_tolerance: str
    desired_recommendation_type: str


DEFAULT_PROFILE = UserBusinessProfile(
    profile_id="example-planned-cafe-mn0201",
    cuisine="Cafe/Coffee/Tea",
    business_type="cafe",
    target_neighborhood="MN0201",
    target_price_range="mid",
    business_stage="planned_opening",
    liquor_requirement=False,
    outdoor_dining_interest=True,
    competition_tolerance="low",
    desired_recommendation_type="site_selection",
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _stable_id(namespace: str, *values: Any) -> str:
    payload = "|".join([namespace, *("" if value is None else str(value) for value in values)])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MarketTrendError(f"Cannot read valid JSON: {path}") from exc
    if not isinstance(value, dict):
        raise MarketTrendError(f"Expected a JSON object: {path}")
    return value


def load_market_trend_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    config = _read_json(path)
    if config.get("version") != MARKET_TREND_VERSION:
        raise MarketTrendError("Unsupported Market Trend configuration version")
    weights = config.get("momentum_weights", {})
    if not math.isclose(sum(float(value) for value in weights.values()), 1.0):
        raise MarketTrendError("Market Trend momentum weights must sum to 1")
    windows = config.get("windows", {})
    required_positive = (
        "current_days",
        "baseline_days",
        "persistence_bucket_days",
        "minimum_history_days",
        "statistical_bucket_days",
        "minimum_statistical_buckets",
    )
    if any(int(windows.get(name, 0)) <= 0 for name in required_positive):
        raise MarketTrendError("All configured Market Trend windows must be positive")
    return config


def find_latest_enrichment_output(root: Path) -> Path:
    candidates = sorted(
        path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")
    )
    if not candidates:
        raise FileNotFoundError(f"No enrichment output found under {root}")
    return candidates[-1]


def _source_snapshot_path(
    enrichment_dir: Path, manifest: dict[str, Any], enrichment_raw_root: Path
) -> Path:
    recorded = manifest.get("source_snapshot")
    if recorded and Path(recorded).is_dir():
        return Path(recorded)
    enrichment_id = str(manifest["enrichment_id"])
    matches = list(enrichment_raw_root.glob(f"*/{enrichment_id}"))
    if len(matches) != 1:
        raise MarketTrendError(
            f"Cannot resolve source snapshot for {enrichment_dir}; found {len(matches)} candidates"
        )
    return matches[0]


def _epoch_datetime(value: Any) -> str | None:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _query_records(query: str, parameters: list[Any]) -> list[dict[str, Any]]:
    connection = duckdb.connect()
    try:
        result = connection.execute(query, parameters)
        columns = [column[0] for column in result.description]
        return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]
    finally:
        connection.close()


def _date_from_timestamp(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _source_as_of(source_manifest: dict[str, Any]) -> date:
    fetched = source_manifest.get("extracted_at_utc")
    try:
        moment = datetime.fromisoformat(str(fetched).replace("Z", "+00:00"))
    except ValueError as exc:
        raise MarketTrendError("Source manifest has no valid extracted_at_utc") from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(ZoneInfo("America/New_York")).date()


def load_dining_out_evidence(
    enrichment_dir: Path,
    *,
    enrichment_raw_root: Path,
    as_of: date | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, dict[str, Any]], date]:
    """Validate source hashes and normalize official rows into signal observations."""

    enrichment_manifest = validate_enrichment_output(enrichment_dir)
    source_snapshot = _source_snapshot_path(
        enrichment_dir, enrichment_manifest, enrichment_raw_root
    )
    source_manifest_path = source_snapshot / "source_manifest.json"
    expected_manifest_hash = enrichment_manifest.get("source_manifest_sha256")
    if sha256_file(source_manifest_path) != expected_manifest_hash:
        raise MarketTrendError("Enrichment-to-source manifest hash verification failed")
    source_manifest = _read_json(source_manifest_path)
    dining_file_facts = source_manifest.get("files", {}).get("dining_out", {})
    raw_path = source_snapshot / str(dining_file_facts.get("file_name", "dining_out.json"))
    content_hash = sha256_file(raw_path)
    if content_hash != dining_file_facts.get("sha256"):
        raise MarketTrendError("Dining Out raw content hash verification failed")

    resolved_as_of = as_of or _source_as_of(source_manifest)
    metadata = source_manifest.get("sources", {}).get("dining_out", {})
    document_id = _stable_id("source_document", DINING_OUT_DATASET_URL, content_hash)
    document = {
        "document_id": document_id,
        "source_name": "NYC Open Data",
        "source_type": "official_dataset_snapshot",
        "title": str(metadata.get("name") or "Dining Out NYC Locations"),
        "url": DINING_OUT_DATASET_URL,
        "published_at": _epoch_datetime(metadata.get("rows_updated_at")),
        "fetched_at": source_manifest.get("extracted_at_utc"),
        "content_hash": content_hash,
        "summary": (
            f"Immutable official snapshot with {int(dining_file_facts.get('row_count', 0))} "
            "Dining Out license rows; only minimal structured fields are retained in signals."
        ),
        "reliability_tier": "A_official",
        "dataset_id": DINING_OUT_DATASET_ID,
    }

    dining_path = enrichment_dir / "dining_out_locations.parquet"
    matches_path = enrichment_dir / "restaurant_dining_out_matches.parquet"
    rows = _query_records(
        """
        select
            d.location_id,
            d.assumed_name,
            d.business_legal_name,
            d.license_type,
            d.license_status,
            d.license_issue_date,
            d.is_active,
            d.nta_code,
            d.nta_match_status,
            m.restaurant_snapshot_id,
            m.camis as restaurant_camis,
            m.match_score as restaurant_match_score,
            m.review_status
        from read_parquet(?) d
        left join read_parquet(?) m
          on m.enrichment_id = d.enrichment_id
         and m.location_id = d.location_id
         and m.review_status = 'auto_accepted'
        order by d.location_id
        """,
        [str(dining_path), str(matches_path)],
    )
    nta_rows = _query_records(
        "select nta_code, nta_name, borough from read_parquet(?) order by nta_code",
        [str(enrichment_dir / "ref_nta2020.parquet")],
    )
    nta_lookup = {str(row["nta_code"]): row for row in nta_rows}

    observations: list[dict[str, Any]] = []
    for row in rows:
        observed_at = _date_from_timestamp(row.get("license_issue_date"))
        nta_code = row.get("nta_code")
        if (
            not row.get("is_active")
            or observed_at is None
            or observed_at > resolved_as_of
            or not nta_code
        ):
            continue
        nta_status = str(row.get("nta_match_status") or "unknown")
        geography_confidence = {
            "source_code": 1.0,
            "matched": 0.95,
            "ambiguous_boundary": 0.6,
        }.get(nta_status, 0.5)
        restaurant_confidence = row.get("restaurant_match_score")
        entity_confidence = (
            float(restaurant_confidence) if restaurant_confidence is not None else 1.0
        )
        location_id = str(row["location_id"])
        observations.append(
            {
                "observation_id": _stable_id(
                    "market_signal_observation",
                    document_id,
                    "supply_license_issued",
                    location_id,
                    observed_at.isoformat(),
                ),
                "signal_type": "supply_license_issued",
                "entity_type": "outdoor_dining_license",
                "entity_key": location_id,
                "entity_name": row.get("assumed_name") or row.get("business_legal_name"),
                "restaurant_snapshot_id": row.get("restaurant_snapshot_id"),
                "restaurant_camis": row.get("restaurant_camis"),
                "cuisine": None,
                "dish": None,
                "policy_topic": None,
                "enrichment_id": enrichment_manifest["enrichment_id"],
                "geography_type": "NTA2020",
                "geography_id": str(nta_code),
                "observed_at": observed_at,
                "signal_value": 1.0,
                "source_document_id": document_id,
                "extraction_method": "structured_field_parse_v1",
                "extraction_confidence": 1.0,
                "entity_match_confidence": round(entity_confidence, 6),
                "geography_match_confidence": geography_confidence,
                "supporting_evidence_span": {
                    "source_row_key": location_id,
                    "fields": {
                        "license_issue_date": observed_at.isoformat(),
                        "license_status": row.get("license_status"),
                        "license_type": row.get("license_type"),
                        "nta_code": nta_code,
                        "nta_match_status": nta_status,
                    },
                },
            }
        )
    if not observations:
        raise MarketTrendError("No eligible Dining Out observations were produced")
    return document, observations, nta_lookup, resolved_as_of


def _clamp(value: float, lower: float = -1.0, upper: float = 1.0) -> float:
    return min(upper, max(lower, value))


def _percentile_ranks(values: dict[str, float | None]) -> dict[str, float | None]:
    present = sorted(value for value in values.values() if value is not None)
    ranks: dict[str, float | None] = {}
    for key, value in values.items():
        if value is None or not present:
            ranks[key] = None
            continue
        less_or_equal = sum(candidate <= value for candidate in present)
        ranks[key] = less_or_equal / len(present)
    return ranks


def _robust_z_score(
    current_value: float, historical_values: list[float]
) -> tuple[float | None, str | None]:
    if len(historical_values) < 2:
        return None, "insufficient_statistical_buckets"
    center = statistics.median(historical_values)
    mad = statistics.median(abs(value - center) for value in historical_values)
    if mad == 0:
        return None, "zero_median_absolute_deviation"
    return (current_value - center) / (1.4826 * mad), None


def _statistical_buckets(
    dates: list[date],
    *,
    current_start: date,
    history_start: date,
    bucket_days: int,
) -> list[float]:
    buckets: list[float] = []
    bucket_end = current_start - timedelta(days=1)
    while bucket_end >= history_start:
        bucket_start = bucket_end - timedelta(days=bucket_days - 1)
        if bucket_start < history_start:
            break
        buckets.append(float(sum(bucket_start <= value <= bucket_end for value in dates)))
        bucket_end = bucket_start - timedelta(days=1)
    return buckets


def _trend_stage(
    *,
    current_value: int,
    baseline_rate: float,
    growth: float | None,
    persistence: float,
    supply_momentum: float,
    history_days: int,
    total_evidence: int,
    config: dict[str, Any],
) -> tuple[str, str | None]:
    windows = config["windows"]
    evidence = config["evidence"]
    thresholds = config["stage_thresholds"]
    if history_days < int(windows["minimum_history_days"]):
        return "insufficient_history", (
            f"available_history={history_days}d; required={windows['minimum_history_days']}d"
        )
    if total_evidence < int(evidence["minimum_total_observations"]):
        return "insufficient_evidence", (
            f"observations={total_evidence}; required={evidence['minimum_total_observations']}"
        )
    if baseline_rate == 0 and current_value >= int(
        evidence["minimum_current_observations_for_emerging"]
    ):
        return "license_supply_activity_emerging", None
    if growth is None:
        return "insufficient_evidence", "growth cannot be computed from a zero baseline"
    if growth >= float(thresholds["accelerating_growth"]) and supply_momentum > 0.25:
        return "license_supply_activity_accelerating", None
    if growth >= float(thresholds["emerging_growth"]):
        return "license_supply_activity_emerging", None
    if growth <= float(thresholds["declining_growth"]) and supply_momentum <= float(
        thresholds["declining_momentum"]
    ):
        return "license_supply_activity_declining", None
    if growth <= float(thresholds["saturating_growth"]):
        return "license_supply_activity_saturating", None
    if abs(growth) <= float(thresholds["stable_growth_band"]) and persistence >= float(
        thresholds["minimum_persistence"]
    ):
        return "license_supply_activity_stable", None
    return "license_supply_activity_stable", None


def _load_competition_inputs(enrichment_dir: Path) -> dict[str, dict[str, Any]]:
    rows = _query_records(
        """
        select
            nta_code,
            nta_name,
            restaurant_count,
            outdoor_restaurant_count,
            outdoor_dining_penetration
        from read_parquet(?)
        """,
        [str(enrichment_dir / "mart_nta_restaurant_kpi.parquet")],
    )
    return {str(row["nta_code"]): row for row in rows}


def calculate_trend_snapshots(
    observations: list[dict[str, Any]],
    *,
    nta_lookup: dict[str, dict[str, Any]],
    competition_inputs: dict[str, dict[str, Any]],
    as_of: date,
    config: dict[str, Any],
    run_id: str,
) -> list[dict[str, Any]]:
    """Calculate transparent KPI stages plus a robust-z diagnostic."""

    windows = config["windows"]
    weights = config["momentum_weights"]
    current_days = int(windows["current_days"])
    baseline_days = int(windows["baseline_days"])
    current_start = as_of - timedelta(days=current_days - 1)
    baseline_end = current_start - timedelta(days=1)
    baseline_start = baseline_end - timedelta(days=baseline_days - 1)
    previous_start = current_start - timedelta(days=current_days)
    history_start = min(row["observed_at"] for row in observations)
    history_days = (as_of - history_start).days + 1

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for observation in observations:
        grouped[observation["geography_id"]].append(observation)
    current_geographies = {
        row["geography_id"] for row in observations if current_start <= row["observed_at"] <= as_of
    }
    geographic_spread = len(current_geographies) / len(grouped) if grouped else 0.0

    penetration = {
        code: (
            None
            if facts.get("outdoor_dining_penetration") is None
            else float(facts["outdoor_dining_penetration"])
        )
        for code, facts in competition_inputs.items()
    }
    competition_percentiles = _percentile_ranks(penetration)
    snapshots: list[dict[str, Any]] = []
    for nta_code, rows in sorted(grouped.items()):
        dates = [row["observed_at"] for row in rows]
        current_count = sum(current_start <= value <= as_of for value in dates)
        baseline_count = sum(baseline_start <= value <= baseline_end for value in dates)
        previous_count = sum(previous_start <= value <= baseline_end for value in dates)
        baseline_rate = baseline_count * current_days / baseline_days
        growth = current_count / baseline_rate - 1 if baseline_rate > 0 else None
        acceleration = (current_count - previous_count) / max(previous_count, 1)
        persistence_bucket_days = int(windows["persistence_bucket_days"])
        bucket_count = math.ceil(current_days / persistence_bucket_days)
        active_buckets = 0
        for bucket in range(bucket_count):
            bucket_end = as_of - timedelta(days=bucket * persistence_bucket_days)
            bucket_start = max(
                current_start, bucket_end - timedelta(days=persistence_bucket_days - 1)
            )
            active_buckets += any(bucket_start <= value <= bucket_end for value in dates)
        persistence = active_buckets / bucket_count

        growth_component = (
            1.0 if baseline_rate == 0 and current_count > 0 else math.tanh(growth or 0.0)
        )
        acceleration_component = math.tanh(acceleration)
        persistence_component = 2 * persistence - 1
        supply_momentum = _clamp(
            float(weights["growth"]) * growth_component
            + float(weights["acceleration"]) * acceleration_component
            + float(weights["persistence"]) * persistence_component
        )
        total_evidence = current_count + baseline_count
        stage, insufficient_reason = _trend_stage(
            current_value=current_count,
            baseline_rate=baseline_rate,
            growth=growth,
            persistence=persistence,
            supply_momentum=supply_momentum,
            history_days=history_days,
            total_evidence=total_evidence,
            config=config,
        )
        source_diversity = len({row["source_document_id"] for row in rows})
        mean_match_confidence = (
            statistics.fmean(
                min(row["entity_match_confidence"], row["geography_match_confidence"])
                for row in rows
                if baseline_start <= row["observed_at"] <= as_of
            )
            if total_evidence
            else 0.0
        )
        history_factor = min(1.0, history_days / (int(windows["minimum_history_days"]) * 2))
        evidence_factor = min(
            1.0, total_evidence / (int(config["evidence"]["minimum_total_observations"]) * 2)
        )
        source_factor = min(1.0, source_diversity / 2)
        metric_confidence = (
            0.30 * history_factor
            + 0.35 * evidence_factor
            + 0.20 * mean_match_confidence
            + 0.15 * source_factor
        )
        if source_diversity == 1:
            metric_confidence = min(
                metric_confidence,
                float(config["evidence"]["single_source_metric_confidence_cap"]),
            )
        if insufficient_reason:
            metric_confidence = min(metric_confidence, 0.49)
        # A structured, official snapshot can be high-quality evidence even when it is
        # insufficient for a broad business inference. Keep these concepts separate.
        data_confidence = 0.60 + 0.40 * mean_match_confidence
        business_inference_confidence = float(
            config["confidence"]["unknown_demand_business_inference_confidence"]
        )

        historical_buckets = _statistical_buckets(
            dates,
            current_start=current_start,
            history_start=history_start,
            bucket_days=int(windows["statistical_bucket_days"]),
        )
        minimum_buckets = int(windows["minimum_statistical_buckets"])
        if len(historical_buckets) < minimum_buckets:
            robust_z, robust_z_reason = None, "insufficient_statistical_buckets"
        else:
            robust_z, robust_z_reason = _robust_z_score(float(current_count), historical_buckets)
        statistical_anomaly = robust_z is not None and abs(robust_z) >= float(
            config["statistics"]["robust_z_threshold"]
        )
        nta = nta_lookup.get(nta_code, {})
        snapshot_id = _stable_id(
            "trend_snapshot", run_id, nta_code, current_start.isoformat(), as_of.isoformat()
        )
        snapshots.append(
            {
                "snapshot_id": snapshot_id,
                "run_id": run_id,
                "entity_type": "outdoor_dining_program",
                "entity_key": "dining_out_license_supply",
                "entity_name": "Dining Out NYC license issuance",
                "geography_type": "NTA2020",
                "geography_id": nta_code,
                "geography_name": nta.get("nta_name"),
                "enrichment_id": rows[0]["enrichment_id"],
                "period_start": current_start,
                "period_end": as_of,
                "window_days": current_days,
                "baseline_start": baseline_start,
                "baseline_end": baseline_end,
                "current_value": float(current_count),
                "baseline_value": round(baseline_rate, 6),
                "baseline_observation_count": baseline_count,
                "growth": None if growth is None else round(growth, 6),
                "acceleration": round(acceleration, 6),
                "persistence": round(persistence, 6),
                "source_diversity": source_diversity,
                "geographic_spread": round(geographic_spread, 6),
                "demand_momentum": None,
                "supply_momentum": round(supply_momentum, 6),
                "active_license_density_percentile": (
                    None
                    if competition_percentiles.get(nta_code) is None
                    else round(float(competition_percentiles[nta_code]), 6)
                ),
                "data_confidence": round(data_confidence, 6),
                "metric_confidence": round(metric_confidence, 6),
                "business_inference_confidence": round(business_inference_confidence, 6),
                "market_opportunity_status": "insufficient_evidence",
                "trend_stage": stage,
                "insufficient_reason": insufficient_reason,
                "robust_z_score": None if robust_z is None else round(robust_z, 6),
                "robust_z_reason": robust_z_reason,
                "statistical_anomaly": statistical_anomaly,
                "history_days": history_days,
                "evidence_document_ids": sorted({row["source_document_id"] for row in rows}),
                "methodology": {
                    "stage_method": "transparent_kpi_rules_v1",
                    "statistical_diagnostic": "non_overlapping_30d_robust_z_v1",
                    "current_days": current_days,
                    "baseline_days": baseline_days,
                    "weights": weights,
                },
            }
        )
    return snapshots


def load_user_profile(path: Path | None) -> UserBusinessProfile:
    if path is None:
        return DEFAULT_PROFILE
    payload = _read_json(path)
    try:
        profile = UserBusinessProfile(**payload)
    except TypeError as exc:
        raise MarketTrendError(f"Invalid user business profile: {exc}") from exc
    if profile.competition_tolerance not in {"low", "medium", "high"}:
        raise MarketTrendError("competition_tolerance must be low, medium, or high")
    return profile


def _relevance(snapshot: dict[str, Any], profile: UserBusinessProfile) -> float:
    score = 0.10
    target = (profile.target_neighborhood or "").casefold()
    if target in {
        str(snapshot["geography_id"]).casefold(),
        str(snapshot.get("geography_name") or "").casefold(),
    }:
        score += 0.50
    if profile.outdoor_dining_interest:
        score += 0.15
    if profile.business_stage == "planned_opening":
        score += 0.10
    if profile.business_type in {"cafe", "full_service_restaurant", "bar"}:
        score += 0.10
    density_percentile = snapshot.get("active_license_density_percentile")
    if (
        profile.competition_tolerance == "low"
        and density_percentile is not None
        and density_percentile >= 0.7
    ):
        score += 0.05
    return round(min(score, 1.0), 6)


def _profile_actions(snapshot: dict[str, Any], profile: UserBusinessProfile) -> list[str]:
    actions = [
        "收集目标 NTA 的客流、交易、预订或搜索意向数据，以补足当前缺失的消费需求证据。",
        "核对许可证发布日期是否受行政批次影响，并与申请、撤回和关闭记录交叉验证。",
    ]
    if profile.business_type == "cafe":
        actions.append("人工复核至少三家同类 café 的营业时段、菜单、价格与座位利用率。")
    elif profile.business_type == "full_service_restaurant":
        actions.append("调查同类全服务餐厅的晚餐翻台、季节性与户外座位实际使用率。")
    elif profile.business_type == "bar":
        actions.append("单独调查酒牌与户外服务限制；Dining Out 许可本身不能回答售酒可行性。")
    elif profile.business_type == "delivery_first":
        actions.append("补采配送半径内的订单密度、配送时长与线上同类菜单数量。")
    density_percentile = snapshot.get("active_license_density_percentile")
    if density_percentile is not None and density_percentile >= 0.7:
        actions.append(
            "该 NTA 的活跃户外许可证密度处于较高分位；"
            "人工确认它是否对应同类竞品，而非其他餐厅类型。"
        )
    return actions


def _headline(snapshot: dict[str, Any]) -> str:
    name = snapshot.get("geography_name") or snapshot["geography_id"]
    stage = snapshot["trend_stage"]
    growth = snapshot.get("growth")
    if stage == "license_supply_activity_declining" and growth is not None:
        return (
            f"{name}: recent Dining Out license issuance activity is below its "
            f"prior-period baseline ({growth:+.0%})"
        )
    if (
        stage
        in {
            "license_supply_activity_accelerating",
            "license_supply_activity_emerging",
        }
        and growth is not None
    ):
        return f"{name} 的 Dining Out 新许可供给正在上升（较基准 {growth:+.0%}）"
    if stage.startswith("insufficient"):
        return f"{name} 的 Dining Out 许可信号证据不足"
    return f"{name} 的 Dining Out 许可证供给活动：{stage}"


def build_trend_card(
    snapshot: dict[str, Any],
    *,
    document: dict[str, Any],
    profile: UserBusinessProfile,
) -> dict[str, Any]:
    growth = snapshot.get("growth")
    current_value = int(snapshot["current_value"])
    baseline_value = snapshot["baseline_value"]
    change_text = (
        f"最近 {snapshot['window_days']} 天记录 {current_value} 个新许可；此前 "
        f"90 天折算为每 30 天 {baseline_value:.1f} 个"
    )
    if growth is not None:
        change_text += f"，变化 {growth:+.1%}。"
    else:
        change_text += "；基准为零，无法计算常规增长率。"
    density_percentile = snapshot.get("active_license_density_percentile")
    why = (
        "This measures official license-supply activity, not consumer demand. "
        "Consumer demand is unavailable, so the result cannot determine whether the overall "
        "restaurant market is declining or whether a market gap exists."
    )
    if density_percentile is not None:
        why += (
            " 该 NTA 的活跃户外许可证密度位于全市有数据 NTA 的约 "
            f"{density_percentile:.0%} 分位；这是竞争背景，不是竞争压力的直接测量。"
        )
    limitations = [
        "只有一个官方许可来源；数据置信度可以较高，但指标置信度按配置封顶，商业推断置信度保持较低。",
        "数据是当前许可快照按 issue date 重建的发放序列，不是完整申请、撤回、关闭或续期历史。",
        "demand_momentum 为 null：没有把许可证、卫生检查、媒体文章或人口指标冒充消费需求。",
        "许可发放可能按行政批次集中，30 天变化不代表因果关系或长期季节性。",
        "本卡支持选址假设筛选，不构成法律、许可或投资建议。",
    ]
    if snapshot.get("insufficient_reason"):
        limitations.insert(0, f"阶段未判定：{snapshot['insufficient_reason']}。")
    card = {
        "card_id": _stable_id("trend_card", snapshot["snapshot_id"], profile.profile_id),
        "headline": _headline(snapshot),
        "entity": {
            "type": snapshot["entity_type"],
            "key": snapshot["entity_key"],
            "name": snapshot["entity_name"],
        },
        "geography": {
            "type": snapshot["geography_type"],
            "code": snapshot["geography_id"],
            "name": snapshot.get("geography_name"),
        },
        "as_of": snapshot["period_end"].isoformat(),
        "period": {
            "start": snapshot["period_start"].isoformat(),
            "end": snapshot["period_end"].isoformat(),
            "window_days": snapshot["window_days"],
            "baseline_start": snapshot["baseline_start"].isoformat(),
            "baseline_end": snapshot["baseline_end"].isoformat(),
        },
        "trend_stage": snapshot["trend_stage"],
        "market_opportunity_status": snapshot["market_opportunity_status"],
        "what_changed": change_text,
        "metrics": {
            "current_value": snapshot["current_value"],
            "baseline_value": snapshot["baseline_value"],
            "growth": growth,
            "acceleration": snapshot["acceleration"],
            "persistence": snapshot["persistence"],
            "source_diversity": snapshot["source_diversity"],
            "geographic_spread": snapshot["geographic_spread"],
            "robust_z_score": snapshot["robust_z_score"],
            "statistical_anomaly": snapshot["statistical_anomaly"],
        },
        "demand_momentum": None,
        "supply_momentum": snapshot["supply_momentum"],
        "active_license_density_percentile": density_percentile,
        "data_confidence": snapshot["data_confidence"],
        "metric_confidence": snapshot["metric_confidence"],
        "business_inference_confidence": snapshot["business_inference_confidence"],
        "why_it_matters": why,
        "user_relevance": {
            "profile_id": profile.profile_id,
            "score": _relevance(snapshot, profile),
            "business_type": profile.business_type,
            "business_stage": profile.business_stage,
        },
        "recommended_actions": _profile_actions(snapshot, profile),
        "limitations": limitations,
        "evidence": [
            {
                "document_id": document["document_id"],
                "title": document["title"],
                "source": document["source_name"],
                "source_type": document["source_type"],
                "published_at": document["published_at"],
                "fetched_at": document["fetched_at"],
                "url": document["url"],
                "content_hash": document["content_hash"],
                "reliability_tier": document["reliability_tier"],
                "supporting_observations": int(
                    snapshot["current_value"] + snapshot["baseline_observation_count"]
                ),
            }
        ],
    }
    validate_trend_card(card)
    return card


def validate_trend_card(card: dict[str, Any]) -> None:
    required = {
        "headline",
        "entity",
        "geography",
        "trend_stage",
        "market_opportunity_status",
        "demand_momentum",
        "supply_momentum",
        "active_license_density_percentile",
        "data_confidence",
        "metric_confidence",
        "business_inference_confidence",
        "why_it_matters",
        "recommended_actions",
        "limitations",
        "evidence",
    }
    missing = sorted(required - card.keys())
    if missing:
        raise MarketTrendError(f"Trend Card is missing required fields: {missing}")
    for key in (
        "data_confidence",
        "metric_confidence",
        "business_inference_confidence",
    ):
        if not 0 <= float(card[key]) <= 1:
            raise MarketTrendError(f"Trend Card {key} must be between 0 and 1")
    for key in ("demand_momentum", "supply_momentum"):
        value = card[key]
        if value is not None and not -1 <= float(value) <= 1:
            raise MarketTrendError(f"Trend Card {key} must be null or between -1 and 1")
    density_percentile = card["active_license_density_percentile"]
    if density_percentile is not None and not 0 <= float(density_percentile) <= 1:
        raise MarketTrendError(
            "Trend Card active_license_density_percentile must be null or between 0 and 1"
        )
    if card["demand_momentum"] is None:
        if card["market_opportunity_status"] != "insufficient_evidence":
            raise MarketTrendError(
                "Unknown demand requires market_opportunity_status=insufficient_evidence"
            )
        if float(card["business_inference_confidence"]) > 0.25:
            raise MarketTrendError(
                "Unknown demand requires low business_inference_confidence (<= 0.25)"
            )
    if not card["evidence"] or any(not item.get("url") for item in card["evidence"]):
        raise MarketTrendError("Every Trend Card must contain traceable evidence URLs")
    if not card["limitations"]:
        raise MarketTrendError("Every Trend Card must contain limitations")


LOCAL_DDL = """
create table if not exists source_documents (
    document_id varchar primary key,
    source_name varchar not null,
    source_type varchar not null,
    title varchar not null,
    url varchar not null,
    published_at varchar,
    fetched_at varchar not null,
    content_hash varchar not null,
    summary varchar,
    reliability_tier varchar not null,
    dataset_id varchar,
    unique (url, content_hash)
);
alter table source_documents add column if not exists dataset_id varchar;
create table if not exists market_signal_observations (
    observation_id varchar primary key,
    signal_type varchar not null,
    entity_type varchar not null,
    entity_key varchar not null,
    entity_name varchar,
    restaurant_snapshot_id varchar,
    restaurant_camis varchar,
    cuisine varchar,
    dish varchar,
    policy_topic varchar,
    enrichment_id varchar not null,
    geography_type varchar not null,
    geography_id varchar not null,
    observed_at date not null,
    signal_value double not null,
    source_document_id varchar not null references source_documents(document_id),
    extraction_method varchar not null,
    extraction_confidence double not null,
    entity_match_confidence double not null,
    geography_match_confidence double,
    supporting_evidence_span varchar not null
);
alter table market_signal_observations add column if not exists cuisine varchar;
alter table market_signal_observations add column if not exists dish varchar;
alter table market_signal_observations add column if not exists policy_topic varchar;
alter table market_signal_observations add column if not exists geography_match_confidence double;
create table if not exists trend_snapshots (
    snapshot_id varchar primary key,
    run_id varchar not null,
    entity_type varchar not null,
    entity_key varchar not null,
    entity_name varchar,
    geography_type varchar not null,
    geography_id varchar not null,
    enrichment_id varchar not null,
    period_start date not null,
    period_end date not null,
    window_days integer not null,
    baseline_start date,
    baseline_end date,
    current_value double not null,
    baseline_value double,
    growth double,
    acceleration double,
    persistence double,
    source_diversity integer not null,
    geographic_spread double,
    demand_momentum double,
    supply_momentum double,
    active_license_density_percentile double,
    data_confidence double not null,
    metric_confidence double not null,
    business_inference_confidence double not null,
    market_opportunity_status varchar not null,
    trend_stage varchar not null,
    insufficient_reason varchar,
    methodology varchar not null,
    robust_z_score double,
    robust_z_reason varchar,
    statistical_anomaly boolean not null
);
alter table trend_snapshots add column if not exists entity_name varchar;
alter table trend_snapshots add column if not exists enrichment_id varchar;
alter table trend_snapshots add column if not exists baseline_start date;
alter table trend_snapshots add column if not exists baseline_end date;
alter table trend_snapshots add column if not exists robust_z_score double;
alter table trend_snapshots add column if not exists robust_z_reason varchar;
alter table trend_snapshots add column if not exists statistical_anomaly boolean;
alter table trend_snapshots add column if not exists active_license_density_percentile double;
alter table trend_snapshots add column if not exists data_confidence double;
alter table trend_snapshots add column if not exists metric_confidence double;
alter table trend_snapshots add column if not exists business_inference_confidence double;
alter table trend_snapshots add column if not exists market_opportunity_status varchar;
create table if not exists trend_snapshot_evidence (
    snapshot_id varchar not null references trend_snapshots(snapshot_id),
    document_id varchar not null references source_documents(document_id),
    supporting_observation_count integer,
    primary key (snapshot_id, document_id)
);
alter table trend_snapshot_evidence
    add column if not exists supporting_observation_count integer;
create table if not exists trend_cards (
    card_id varchar primary key,
    snapshot_id varchar not null references trend_snapshots(snapshot_id),
    profile_id varchar not null,
    relevance_score double not null,
    card_json varchar not null
);
"""


def persist_market_trend_run(
    database_path: Path,
    *,
    document: dict[str, Any],
    observations: list[dict[str, Any]],
    snapshots: list[dict[str, Any]],
    cards: list[dict[str, Any]],
) -> dict[str, int]:
    """Idempotently persist the evidence chain in one local DuckDB transaction."""

    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(database_path))
    try:
        connection.execute(LOCAL_DDL)
        connection.execute("begin transaction")
        connection.execute(
            """
            insert or ignore into source_documents (
                document_id,
                source_name,
                source_type,
                title,
                url,
                published_at,
                fetched_at,
                content_hash,
                summary,
                reliability_tier,
                dataset_id
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                document["document_id"],
                document["source_name"],
                document["source_type"],
                document["title"],
                document["url"],
                document["published_at"],
                document["fetched_at"],
                document["content_hash"],
                document["summary"],
                document["reliability_tier"],
                document.get("dataset_id"),
            ],
        )
        for row in observations:
            connection.execute(
                """
                insert or replace into market_signal_observations (
                    observation_id,
                    signal_type,
                    entity_type,
                    entity_key,
                    entity_name,
                    restaurant_snapshot_id,
                    restaurant_camis,
                    cuisine,
                    dish,
                    policy_topic,
                    enrichment_id,
                    geography_type,
                    geography_id,
                    observed_at,
                    signal_value,
                    source_document_id,
                    extraction_method,
                    extraction_confidence,
                    entity_match_confidence,
                    geography_match_confidence,
                    supporting_evidence_span
                ) values (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                [
                    row["observation_id"],
                    row["signal_type"],
                    row["entity_type"],
                    row["entity_key"],
                    row["entity_name"],
                    row["restaurant_snapshot_id"],
                    row["restaurant_camis"],
                    row.get("cuisine"),
                    row.get("dish"),
                    row.get("policy_topic"),
                    row["enrichment_id"],
                    row["geography_type"],
                    row["geography_id"],
                    row["observed_at"],
                    row["signal_value"],
                    row["source_document_id"],
                    row["extraction_method"],
                    row["extraction_confidence"],
                    row["entity_match_confidence"],
                    row.get("geography_match_confidence"),
                    _canonical_json(row["supporting_evidence_span"]),
                ],
            )
        for row in snapshots:
            connection.execute(
                """
                insert or replace into trend_snapshots (
                    snapshot_id,
                    run_id,
                    entity_type,
                    entity_key,
                    entity_name,
                    geography_type,
                    geography_id,
                    enrichment_id,
                    period_start,
                    period_end,
                    window_days,
                    baseline_start,
                    baseline_end,
                    current_value,
                    baseline_value,
                    growth,
                    acceleration,
                    persistence,
                    source_diversity,
                    geographic_spread,
                    demand_momentum,
                    supply_momentum,
                    active_license_density_percentile,
                    data_confidence,
                    metric_confidence,
                    business_inference_confidence,
                    market_opportunity_status,
                    trend_stage,
                    insufficient_reason,
                    methodology,
                    robust_z_score,
                    robust_z_reason,
                    statistical_anomaly
                ) values (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                [
                    row["snapshot_id"],
                    row["run_id"],
                    row["entity_type"],
                    row["entity_key"],
                    row["entity_name"],
                    row["geography_type"],
                    row["geography_id"],
                    row["enrichment_id"],
                    row["period_start"],
                    row["period_end"],
                    row["window_days"],
                    row["baseline_start"],
                    row["baseline_end"],
                    row["current_value"],
                    row["baseline_value"],
                    row["growth"],
                    row["acceleration"],
                    row["persistence"],
                    row["source_diversity"],
                    row["geographic_spread"],
                    row["demand_momentum"],
                    row["supply_momentum"],
                    row["active_license_density_percentile"],
                    row["data_confidence"],
                    row["metric_confidence"],
                    row["business_inference_confidence"],
                    row["market_opportunity_status"],
                    row["trend_stage"],
                    row["insufficient_reason"],
                    _canonical_json(row["methodology"]),
                    row["robust_z_score"],
                    row["robust_z_reason"],
                    row["statistical_anomaly"],
                ],
            )
            for document_id in row["evidence_document_ids"]:
                connection.execute(
                    """
                    insert or replace into trend_snapshot_evidence (
                        snapshot_id,
                        document_id,
                        supporting_observation_count
                    ) values (?, ?, ?)
                    """,
                    [
                        row["snapshot_id"],
                        document_id,
                        int(row["current_value"] + row["baseline_observation_count"]),
                    ],
                )
        for card in cards:
            connection.execute(
                "insert or replace into trend_cards values (?, ?, ?, ?, ?)",
                [
                    card["card_id"],
                    next(
                        row["snapshot_id"]
                        for row in snapshots
                        if row["geography_id"] == card["geography"]["code"]
                    ),
                    card["user_relevance"]["profile_id"],
                    card["user_relevance"]["score"],
                    _canonical_json(card),
                ],
            )
        connection.execute("commit")
        return {
            table: int(connection.execute(f"select count(*) from {table}").fetchone()[0])
            for table in (
                "source_documents",
                "market_signal_observations",
                "trend_snapshots",
                "trend_snapshot_evidence",
                "trend_cards",
            )
        }
    except Exception:
        connection.execute("rollback")
        raise
    finally:
        connection.close()


TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "at",
    "for",
    "in",
    "is",
    "its",
    "new",
    "of",
    "on",
    "the",
    "to",
}
ENTITY_ALIASES = {
    "east village": "East Village",
    "williamsburg": "Williamsburg",
    "astoria": "Astoria",
    "lower east side": "Lower East Side",
    "new york city": "New York City",
    "nyc": "New York City",
    "citywide": "New York City",
    "across the city": "New York City",
}


def _tokens(text: str) -> list[str]:
    return [token for token in TOKEN_PATTERN.findall(text.casefold()) if token not in STOP_WORDS]


def _features(text: str) -> list[str]:
    tokens = _tokens(text)
    return [
        *tokens,
        *(f"{left}_{right}" for left, right in zip(tokens, tokens[1:], strict=False)),
    ]


def _classify_event(text: str) -> str:
    normalized = text.casefold()
    if re.search(r"\b(license|licenses|permit|permits)\b", normalized) and re.search(
        r"\b(issue|issues|issued|approve|approved|approval|receive|received|grant|granted)\b",
        normalized,
    ):
        return "license_issued"
    if re.search(r"\b(rule|rules|regulation|regulations|policy)\b", normalized) and re.search(
        r"\b(revised|updated|take effect|took effect|in force|change|changed)\b", normalized
    ):
        return "policy_change"
    if re.search(r"\b(open|opens|opened|launched|began serving)\b", normalized):
        return "restaurant_opening"
    if re.search(r"\b(close|closes|closed|closure)\b", normalized):
        return "restaurant_closure"
    if re.search(r"\b(price|prices|cost|costs)\b", normalized) and re.search(
        r"\b(rise|rises|higher|increase|increased)\b", normalized
    ):
        return "price_change"
    if "inspection report" in normalized:
        return "inspection_report"
    if re.search(r"\b(menu|brunch)\b", normalized) and re.search(
        r"\b(add|adds|added|introduce|introduced|new)\b", normalized
    ):
        return "menu_change"
    return "unknown"


def _extract_entities(text: str) -> set[str]:
    normalized = text.casefold()
    return {canonical for alias, canonical in ENTITY_ALIASES.items() if alias in normalized}


def _exact_duplicate_pairs(documents: list[dict[str, Any]]) -> set[tuple[str, str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for document in documents:
        normalized = re.sub(r"[^a-z0-9]", "", document["title"].casefold())
        groups[normalized].append(document["id"])
    return {
        tuple(sorted((left, right)))
        for ids in groups.values()
        for index, left in enumerate(ids)
        for right in ids[index + 1 :]
    }


def _tfidf_duplicate_pairs(
    documents: list[dict[str, Any]], threshold: float
) -> set[tuple[str, str]]:
    feature_counts = [
        Counter(_features(f"{document['title']} {document['text']}")) for document in documents
    ]
    document_frequency = Counter(feature for counts in feature_counts for feature in counts)
    total = len(documents)
    vectors: list[dict[str, float]] = []
    for counts in feature_counts:
        vector = {
            feature: count * (math.log((total + 1) / (document_frequency[feature] + 1)) + 1)
            for feature, count in counts.items()
        }
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
        vectors.append({feature: value / norm for feature, value in vector.items()})
    pairs: set[tuple[str, str]] = set()
    for left_index, left in enumerate(vectors):
        for right_index in range(left_index + 1, len(vectors)):
            right = vectors[right_index]
            score = sum(value * right.get(feature, 0.0) for feature, value in left.items())
            if score >= threshold:
                pairs.add(
                    tuple(sorted((documents[left_index]["id"], documents[right_index]["id"])))
                )
    return pairs


def _expected_duplicate_pairs(documents: list[dict[str, Any]]) -> set[tuple[str, str]]:
    clusters: dict[str, list[str]] = defaultdict(list)
    for document in documents:
        if document.get("duplicate_cluster"):
            clusters[document["duplicate_cluster"]].append(document["id"])
    return {
        tuple(sorted((left, right)))
        for ids in clusters.values()
        for index, left in enumerate(ids)
        for right in ids[index + 1 :]
    }


def _pair_metrics(
    predicted: set[tuple[str, str]], expected: set[tuple[str, str]]
) -> dict[str, float | int]:
    true_positive = len(predicted & expected)
    precision = true_positive / len(predicted) if predicted else 0.0
    recall = true_positive / len(expected) if expected else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "predicted_pairs": len(predicted),
        "expected_pairs": len(expected),
        "true_positive_pairs": true_positive,
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def run_feasibility_benchmark(fixture_path: Path, *, config: dict[str, Any]) -> dict[str, Any]:
    fixture = _read_json(fixture_path)
    documents = fixture.get("documents")
    if not isinstance(documents, list) or not documents:
        raise MarketTrendError("Benchmark fixture must contain documents")
    started = time.perf_counter()
    classifications = []
    expected_entities = 0
    predicted_entities = 0
    correct_entities = 0
    for document in documents:
        text = f"{document['title']} {document['text']}"
        predicted_event = _classify_event(text)
        predicted = _extract_entities(text)
        expected = set(document["expected_entities"])
        classifications.append(predicted_event == document["expected_event_type"])
        expected_entities += len(expected)
        predicted_entities += len(predicted)
        correct_entities += len(predicted & expected)
    exact_pairs = _exact_duplicate_pairs(documents)
    rule_runtime = (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    threshold = float(config["benchmark"]["tfidf_duplicate_threshold"])
    tfidf_pairs = _tfidf_duplicate_pairs(documents, threshold)
    tfidf_runtime = (time.perf_counter() - started) * 1000
    expected_pairs = _expected_duplicate_pairs(documents)
    entity_precision = correct_entities / predicted_entities if predicted_entities else 0.0
    entity_recall = correct_entities / expected_entities if expected_entities else 0.0
    llm_model = os.getenv("MARKET_TREND_LLM_MODEL")
    local_runtime = shutil.which("ollama")
    llm_available = bool(llm_model and local_runtime)
    return {
        "fixture": {
            "path": str(fixture_path),
            "type": fixture.get("fixture_type"),
            "production_evidence": fixture.get("production_evidence"),
            "documents": len(documents),
            "expected_duplicate_pairs": len(expected_pairs),
        },
        "method_a_deterministic": {
            "event_accuracy": round(sum(classifications) / len(classifications), 6),
            "event_coverage": round(
                sum(_classify_event(f"{d['title']} {d['text']}") != "unknown" for d in documents)
                / len(documents),
                6,
            ),
            "entity_precision": round(entity_precision, 6),
            "entity_recall": round(entity_recall, 6),
            "duplicate_detection": _pair_metrics(exact_pairs, expected_pairs),
            "runtime_ms": round(rule_runtime, 3),
            "paid_api_cost_usd": 0.0,
        },
        "method_b_tfidf": {
            "task": "duplicate_event_candidate_recall",
            "threshold": threshold,
            "duplicate_detection": _pair_metrics(tfidf_pairs, expected_pairs),
            "runtime_ms": round(tfidf_runtime, 3),
            "paid_api_cost_usd": 0.0,
        },
        "method_c_llm": {
            "status": "available_but_not_invoked" if llm_available else "not_run",
            "reason": (
                "A local runtime and explicit model are configured; this MVP still keeps LLM "
                "outside the factual scoring path."
                if llm_available
                else "No explicit local model plus runtime was configured; paid APIs were not used."
            ),
            "fallback": "deterministic structured parsing remains fully operational",
            "paid_api_cost_usd": 0.0,
        },
    }


def _json_ready(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value


def run_market_trend_mvp(
    *,
    enrichment_dir: Path,
    enrichment_raw_root: Path,
    database_path: Path,
    config_path: Path = DEFAULT_CONFIG_PATH,
    profile: UserBusinessProfile = DEFAULT_PROFILE,
    as_of: date | None = None,
) -> dict[str, Any]:
    config = load_market_trend_config(config_path)
    document, observations, nta_lookup, resolved_as_of = load_dining_out_evidence(
        enrichment_dir,
        enrichment_raw_root=enrichment_raw_root,
        as_of=as_of,
    )
    config_hash = hashlib.sha256(_canonical_json(config).encode("utf-8")).hexdigest()
    run_id = _stable_id(
        "market_trend_run",
        MARKET_TREND_VERSION,
        document["content_hash"],
        config_hash,
        resolved_as_of.isoformat(),
    )
    snapshots = calculate_trend_snapshots(
        observations,
        nta_lookup=nta_lookup,
        competition_inputs=_load_competition_inputs(enrichment_dir),
        as_of=resolved_as_of,
        config=config,
        run_id=run_id,
    )
    cards = [
        build_trend_card(snapshot, document=document, profile=profile) for snapshot in snapshots
    ]
    cards.sort(
        key=lambda card: (
            card["user_relevance"]["score"],
            card["metric_confidence"],
            card["geography"]["code"],
        ),
        reverse=True,
    )
    counts = persist_market_trend_run(
        database_path,
        document=document,
        observations=observations,
        snapshots=snapshots,
        cards=cards,
    )
    robust_available = [row for row in snapshots if row["robust_z_score"] is not None]
    robust_failures = Counter(
        row["robust_z_reason"] for row in snapshots if row["robust_z_reason"] is not None
    )
    selected = cards[0]
    selected_snapshot = next(
        row for row in snapshots if row["geography_id"] == selected["geography"]["code"]
    )
    payload = {
        "mvp_version": MARKET_TREND_VERSION,
        "run_id": run_id,
        "scenario": config["scenario"],
        "as_of": resolved_as_of.isoformat(),
        "input": {
            "enrichment_dir": str(enrichment_dir),
            "source_document_id": document["document_id"],
            "source_content_hash": document["content_hash"],
            "config_path": str(config_path),
            "config_hash": config_hash,
            "network_required": False,
        },
        "counts": {
            "observations_this_run": len(observations),
            "trend_snapshots_this_run": len(snapshots),
            **counts,
        },
        "trend_method_comparison": {
            "transparent_kpi_rules": {
                "selected_stage": selected["trend_stage"],
                "growth": selected["metrics"]["growth"],
                "supply_momentum": selected["supply_momentum"],
                "explainable": True,
            },
            "robust_z_diagnostic": {
                "selected_z_score": selected_snapshot["robust_z_score"],
                "selected_anomaly": selected_snapshot["statistical_anomaly"],
                "available_geographies": len(robust_available),
                "total_geographies": len(snapshots),
                "failure_reasons": dict(sorted(robust_failures.items())),
                "used_as_stage_authority": False,
            },
        },
        "selected_profile": asdict(profile),
        "selected_trend_card": selected,
        "top_trend_cards": cards[:5],
        "verified_capabilities": [
            "local official snapshot hash validation",
            "deterministic structured ingestion and observation IDs",
            "30-day versus 90-day normalized baseline",
            "supply-scoped stage plus separated data, metric, and business-inference confidence",
            "unknown-demand opportunity gating and research-only recommended actions",
            "robust-z statistical diagnostic",
            "profile-based relevance ranking",
            "idempotent local DuckDB persistence",
        ],
    }
    return _json_ready(payload)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enrichment-dir", type=Path)
    parser.add_argument(
        "--database", type=Path, default=Path("data/processed/market_trends.duckdb")
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat)
    parser.add_argument(
        "--output", type=Path, default=Path("reports/market_trend_mvp_example.json")
    )
    parser.add_argument("--benchmark-fixture", type=Path, default=DEFAULT_BENCHMARK_PATH)
    parser.add_argument(
        "--benchmark-output",
        type=Path,
        default=Path("reports/market_trend_feasibility_metrics.json"),
    )
    args = parser.parse_args()
    settings: Settings = get_settings()
    enrichment_dir = args.enrichment_dir or find_latest_enrichment_output(
        settings.enrichment_staging_data_dir
    )
    config = load_market_trend_config(args.config)
    benchmark = run_feasibility_benchmark(args.benchmark_fixture, config=config)
    result = run_market_trend_mvp(
        enrichment_dir=enrichment_dir,
        enrichment_raw_root=settings.enrichment_raw_data_dir,
        database_path=args.database,
        config_path=args.config,
        profile=load_user_profile(args.profile),
        as_of=args.as_of,
    )
    _write_json(args.benchmark_output, benchmark)
    _write_json(args.output, result)
    print(json.dumps(result["selected_trend_card"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
