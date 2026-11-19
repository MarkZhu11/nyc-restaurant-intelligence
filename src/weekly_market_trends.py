"""Config-driven weekly multi-trend ingestion, rule extraction, and safe card generation."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from src.attention_signals import (
    _canonical_json,
    _http_get,
    _sha256_bytes,
    classify_event,
    normalize_title,
    parse_feed,
)
from src.event_deduplication import cluster_business_events
from src.known_topic_monitoring import MonitoringHistoryError, load_monitoring_history
from src.open_source_ai import OpenSourceAIError, configured_model, extract_ambiguous_event
from src.trend_evaluation import evaluate_trend_history, load_trend_thresholds

CONFIG_PATH = Path("config/weekly_market_trends.json")
RAW_ROOT = Path("data/attention/weekly")
OUTPUT_PATH = Path("reports/weekly_market_trends.json")
WEEKLY_TREND_VERSION = 1


class WeeklyTrendError(RuntimeError):
    """Raised when a weekly trend artifact violates its reproducibility contract."""


def _stable_id(namespace: str, *values: Any) -> str:
    raw = "|".join([namespace, *(str(value) for value in values)])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WeeklyTrendError(f"Cannot read valid JSON: {path}") from exc
    if not isinstance(value, dict):
        raise WeeklyTrendError(f"Expected JSON object: {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def load_weekly_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    config = _read_json(path)
    if config.get("version") != WEEKLY_TREND_VERSION:
        raise WeeklyTrendError("Unsupported weekly trend configuration version")
    trend_ids = [row.get("trend_id") for row in config.get("trends", [])]
    if not trend_ids or len(set(trend_ids)) != len(trend_ids):
        raise WeeklyTrendError("Trend definitions require unique nonempty trend_id values")
    known = set(trend_ids)
    if any(feed.get("trend_id") not in known for feed in config.get("feeds", [])):
        raise WeeklyTrendError("Every feed must reference a configured trend")
    return config


def completed_week_bounds(moment: datetime, timezone: str) -> tuple[date, date]:
    local_day = moment.astimezone(ZoneInfo(timezone)).date()
    current_week_start = local_day - timedelta(days=local_day.weekday())
    week_end = current_week_start - timedelta(days=1)
    return week_end - timedelta(days=6), week_end


def extract_weekly_snapshot(
    config: dict[str, Any],
    *,
    raw_root: Path = RAW_ROOT,
    now: datetime | None = None,
    session: requests.Session | None = None,
    timeout: int = 45,
) -> Path:
    fetched_at = (now or datetime.now(UTC)).astimezone(UTC)
    snapshot_id = fetched_at.strftime("%Y%m%dT%H%M%SZ")
    snapshot_dir = raw_root / snapshot_id
    snapshot_dir.mkdir(parents=True, exist_ok=False)
    http = session or requests.Session()
    documents: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    for feed in config["feeds"]:
        try:
            response = _http_get(http, feed["url"], timeout)
            parsed = parse_feed(response.content, feed=feed, fetched_at=fetched_at)
            documents.extend(
                {
                    **row,
                    "trend_id": feed["trend_id"],
                    "source_family": feed["source_family"],
                    "publisher": feed["publisher"],
                }
                for row in parsed
            )
            sources.append(
                {
                    "source_id": feed["id"],
                    "trend_id": feed["trend_id"],
                    "url": feed["url"],
                    "status": "ok",
                    "http_status": response.status_code,
                    "response_sha256": _sha256_bytes(response.content),
                    "document_count": len(parsed),
                }
            )
        except Exception as exc:
            # The error type is retained, but credentials, bodies, and full exception text are not.
            sources.append(
                {
                    "source_id": feed["id"],
                    "trend_id": feed["trend_id"],
                    "url": feed["url"],
                    "status": "unavailable",
                    "error_type": type(exc).__name__,
                    "document_count": 0,
                }
            )
    documents.sort(key=lambda row: (row["trend_id"], row["document_id"]))
    document_payload = {"documents": documents}
    week_start, week_end = completed_week_bounds(
        fetched_at, config["schedule"]["completed_week_timezone"]
    )
    manifest = {
        "snapshot_id": snapshot_id,
        "fetched_at": fetched_at.isoformat(),
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "config_version": config["version"],
        "pipeline_version": config["pipeline_version"],
        "sources": sources,
        "documents_sha256": _sha256_bytes(_canonical_json(document_payload).encode()),
        "storage_policy": "metadata, URL, hash, date, title, and <=500-character summary only",
    }
    _write_json(snapshot_dir / "documents.json", document_payload)
    _write_json(snapshot_dir / "manifest.json", manifest)
    return snapshot_dir


def find_latest_weekly_snapshot(raw_root: Path = RAW_ROOT) -> Path:
    candidates = sorted(path for path in raw_root.iterdir() if path.is_dir())
    if not candidates:
        raise WeeklyTrendError(f"No weekly snapshots under {raw_root}")
    return candidates[-1]


def load_weekly_snapshot(snapshot_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    payload = _read_json(snapshot_dir / "documents.json")
    manifest = _read_json(snapshot_dir / "manifest.json")
    actual = _sha256_bytes(_canonical_json(payload).encode())
    if actual != manifest.get("documents_sha256"):
        raise WeeklyTrendError("Weekly source snapshot hash mismatch")
    return payload["documents"], manifest


def _topic_match(document: dict[str, Any], aliases: list[str]) -> tuple[str, str, float] | None:
    title = document["title"]
    summary = document.get("summary") or ""
    title_folded = title.casefold()
    summary_folded = summary.casefold()
    alias = next((value for value in aliases if value.casefold() in title_folded), None)
    if alias:
        return "title", title, 0.95
    alias = next((value for value in aliases if value.casefold() in summary_folded), None)
    if alias:
        start = summary_folded.index(alias.casefold())
        return "summary", summary[max(0, start - 80) : start + 180], 0.70
    return None


def _published_day(document: dict[str, Any]) -> date | None:
    value = document.get("published_at")
    return None if not value else date.fromisoformat(value[:10])


def _deduplicate(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_content: dict[tuple[str, str], dict[str, Any]] = {}
    for row in documents:
        by_content.setdefault((row["url"], row["content_hash"]), row)
    by_title: dict[str, dict[str, Any]] = {}
    for row in by_content.values():
        by_title.setdefault(normalize_title(row["title"]), row)
    return sorted(
        by_title.values(),
        key=lambda row: (row.get("published_at") or "", row["document_id"]),
        reverse=True,
    )


def _enrich(
    document: dict[str, Any],
    trend: dict[str, Any],
    *,
    model_config: tuple[str, str] | None,
    session: requests.Session | None,
) -> dict[str, Any] | None:
    topic = _topic_match(document, trend["aliases"])
    if topic is None:
        return None
    location, span, confidence = topic
    event_type, event_status = classify_event(document["title"])
    method = "rules_title_summary_v1"
    model_status = "not_needed"
    if event_type == "other" and model_config is not None:
        try:
            extracted = extract_ambiguous_event(
                document["title"],
                document.get("summary") or "",
                base_url=model_config[0],
                model=model_config[1],
                session=session,
            )
            event_type = extracted.event_type
            event_status = extracted.event_status
            span = extracted.supporting_span
            confidence = min(confidence, extracted.confidence)
            method = f"open_source_llm_json_v1:{extracted.model}"
            model_status = "used"
        except (requests.RequestException, OpenSourceAIError):
            model_status = "unavailable_safe_fallback"
    return {
        **document,
        "topic_match_location": location,
        "supporting_evidence_span": span,
        "extraction_confidence": confidence,
        "extraction_method": method,
        "event_type": event_type,
        "event_status": event_status,
        "model_status": model_status,
    }


def validate_weekly_card(card: dict[str, Any]) -> None:
    required = {
        "card_id",
        "trend_id",
        "week_start",
        "week_end",
        "decision_readiness",
        "market_opportunity_status",
        "consumer_demand",
        "evidence",
        "limitations",
    }
    missing = sorted(required - card.keys())
    if missing:
        raise WeeklyTrendError(f"Weekly card missing fields: {missing}")
    start = date.fromisoformat(card["week_start"])
    end = date.fromisoformat(card["week_end"])
    if end != start + timedelta(days=6) or start.weekday() != 0:
        raise WeeklyTrendError("Weekly card does not cover Monday through Sunday")
    if card["consumer_demand"] is None:
        if card["market_opportunity_status"] != "insufficient_evidence":
            raise WeeklyTrendError("Unknown demand must force insufficient_evidence")
        if card["confidence"]["business_inference_confidence"] > 0.25:
            raise WeeklyTrendError("Unknown demand requires low business inference confidence")
    if not card["evidence"] or any(not row.get("url") for row in card["evidence"]):
        raise WeeklyTrendError("Published weekly cards require traceable evidence")


def build_weekly_report(
    documents: list[dict[str, Any]],
    manifest: dict[str, Any],
    config: dict[str, Any],
    *,
    model_session: requests.Session | None = None,
    history_by_topic: dict[str, list[dict[str, Any]]] | None = None,
    history_source: str = "not_configured",
) -> dict[str, Any]:
    week_start = date.fromisoformat(manifest["week_start"])
    week_end = date.fromisoformat(manifest["week_end"])
    baseline_weeks = int(config["windows"]["baseline_weeks"])
    baseline_start = week_start - timedelta(weeks=baseline_weeks)
    baseline_end = week_start - timedelta(days=1)
    model_config = configured_model()
    history_by_topic = history_by_topic or {}
    thresholds = load_trend_thresholds()
    observations: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    trend_summaries: list[dict[str, Any]] = []
    weekly_metrics: list[dict[str, Any]] = []
    trend_evaluations: list[dict[str, Any]] = []

    feed_by_id = {row["id"]: row for row in config["feeds"]}

    for trend in config["trends"]:
        enriched = [
            result
            for document in documents
            if document["trend_id"] == trend["trend_id"]
            and (
                result := _enrich(document, trend, model_config=model_config, session=model_session)
            )
            is not None
        ]
        unique = _deduplicate(enriched)
        for row in unique:
            feed = feed_by_id.get(row["source_id"], {})
            row.setdefault("source_family", feed.get("source_family", row["source_id"]))
            row.setdefault("publisher", feed.get("publisher", row["source_name"]))
            row.setdefault("cluster_publishers", [row["publisher"]])
            row.setdefault("cluster_source_families", [row["source_family"]])
        current = [
            row
            for row in unique
            if _published_day(row) is not None and week_start <= _published_day(row) <= week_end
        ]
        baseline = [
            row
            for row in unique
            if _published_day(row) is not None
            and baseline_start <= _published_day(row) <= baseline_end
        ]
        relevant = current + baseline
        current_mentions = [
            {
                "document_id": row["document_id"],
                "candidate_id": trend["trend_id"],
            }
            for row in current
        ]
        event_result = cluster_business_events(current, current_mentions)
        unique_event_count = len(event_result["event_clusters"])
        publishers = sorted(
            {
                publisher
                for row in current
                for publisher in row.get("cluster_publishers", [row["publisher"]])
            }
        )
        source_families = sorted(
            {
                family
                for row in current
                for family in row.get("cluster_source_families", [row["source_family"]])
            }
        )
        expected_sources = [row for row in config["feeds"] if row["trend_id"] == trend["trend_id"]]
        successful_sources = [
            row
            for row in manifest["sources"]
            if row["trend_id"] == trend["trend_id"] and row["status"] == "ok"
        ]
        sampling_completeness = len(successful_sources) / max(1, len(expected_sources))
        frame_payload = {
            "sampling_frame_id": config["sampling_frame"]["sampling_frame_id"],
            "feeds": [
                {key: feed[key] for key in ("id", "url", "source_family", "publisher", "scope")}
                for feed in sorted(expected_sources, key=lambda row: row["id"])
            ],
        }
        frame_hash = _sha256_bytes(_canonical_json(frame_payload).encode())
        current_metric = {
            "metric_id": _stable_id(
                "candidate_weekly_metric",
                trend["trend_id"],
                week_start,
                config["sampling_frame"]["sampling_frame_id"],
                frame_hash,
            ),
            "candidate_id": trend["trend_id"],
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "sampling_frame_id": config["sampling_frame"]["sampling_frame_id"],
            "sampling_frame_hash": frame_hash,
            "mention_count": len(current),
            "unique_document_count": len(current),
            "unique_event_count": unique_event_count,
            "unique_publisher_count": len(publishers),
            "source_family_count": len(source_families),
            "publishers": publishers,
            "source_families": source_families,
            "geographic_spread": 1 if current else 0,
            "menu_adoption_count": None,
            "supply_event_count": sum(
                row["event_type"] in {"opening", "closure"}
                for row in event_result["event_clusters"]
            ),
            "duplicate_concentration": (
                round(max(0.0, 1 - unique_event_count / len(current)), 6) if current else 0.0
            ),
            "sampling_completeness": round(sampling_completeness, 6),
            "document_ids": [row["document_id"] for row in current],
            "event_cluster_ids": [
                row["event_cluster_id"] for row in event_result["event_clusters"]
            ],
            "source_snapshot_id": manifest["snapshot_id"],
        }
        history = [*history_by_topic.get(trend["trend_id"], []), current_metric]
        evaluation = evaluate_trend_history(history, thresholds=thresholds)
        current_metric["discovery_score"] = evaluation["discovery_score"]
        weekly_metrics.append(current_metric)
        trend_evaluations.append(
            {
                "evaluation_id": _stable_id(
                    "trend_evaluation",
                    trend["trend_id"],
                    week_start,
                    frame_hash,
                    _canonical_json(evaluation),
                ),
                **evaluation,
            }
        )
        comparable_prior = [
            row
            for row in history[:-1]
            if row["sampling_frame_id"] == current_metric["sampling_frame_id"]
            and row.get("sampling_frame_hash") == current_metric["sampling_frame_hash"]
        ]
        recent_prior = comparable_prior[-baseline_weeks:]
        baseline_mentions = sum(int(row.get("mention_count") or 0) for row in recent_prior)
        baseline_per_week = baseline_mentions / len(recent_prior) if recent_prior else None
        growth = evaluation["growth"]
        source_diversity = evaluation["source_family_count"]
        historical_article_weeks = len(
            {
                (_published_day(row) - timedelta(days=_published_day(row).weekday())).isoformat()
                for row in unique
                if _published_day(row) is not None
            }
        )
        enough_evidence = len(relevant) >= int(
            config["windows"]["minimum_topic_documents"]
        ) and source_diversity >= int(config["windows"]["minimum_sources"])
        completed_snapshot_weeks = evaluation["comparable_weeks"]
        attention_status = evaluation["trend_status"]
        for row in unique:
            observations.append(
                {
                    "observation_id": _stable_id(
                        "weekly_observation", trend["trend_id"], row["document_id"]
                    ),
                    "trend_id": trend["trend_id"],
                    "signal_type": "media_topic_mention",
                    "entity_type": "topic",
                    "entity_key": trend["trend_id"],
                    "entity_name": trend["label"],
                    "geography_type": "city",
                    "geography_id": "NYC",
                    "observed_at": row["published_at"],
                    "signal_value": 1.0,
                    "source_document_id": row["document_id"],
                    "extraction_method": row["extraction_method"],
                    "extraction_confidence": row["extraction_confidence"],
                    "entity_match_confidence": row["extraction_confidence"],
                    "geography_match_confidence": 0.85,
                    "supporting_evidence_span": row["supporting_evidence_span"],
                    "event_type": row["event_type"],
                    "event_status": row["event_status"],
                    "model_status": row["model_status"],
                }
            )
        trend_summaries.append(
            {
                "trend_id": trend["trend_id"],
                "label": trend["label"],
                "current_week_mentions": len(current),
                "baseline_mentions": baseline_mentions,
                "baseline_per_week": (
                    None if baseline_per_week is None else round(baseline_per_week, 6)
                ),
                "observed_growth": growth,
                "source_diversity": source_diversity,
                "completed_snapshot_weeks": completed_snapshot_weeks,
                "historical_article_weeks": historical_article_weeks,
                "status": attention_status,
                "trend_confidence": evaluation["trend_confidence"],
                "failure_reasons": evaluation["failure_reasons"],
                "publishable": bool(unique),
            }
        )
        if not unique:
            continue
        evidence_pool = relevant or unique
        evidence = [
            {
                "evidence_type": "media_topic_mention",
                "dimension": "attention_momentum",
                "document_id": row["document_id"],
                "title": row["title"],
                "source": row["source_name"],
                "published_at": row["published_at"],
                "url": row["url"],
                "content_hash": row["content_hash"],
                "scope": "NYC topic-query feed",
                "supporting_evidence_span": row["supporting_evidence_span"],
            }
            for row in evidence_pool[:12]
        ]
        core = {
            "card_version": 2,
            "card_type": "weekly_multi_signal",
            "trend_id": trend["trend_id"],
            "entity": {
                "type": trend["entity_type"],
                "key": trend["trend_id"],
                "name": trend["label"],
            },
            "geography": {"type": "city", "code": "NYC", "name": "New York City"},
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "as_of": week_end.isoformat(),
            "headline": (
                f"{trend['label']}: {len(current)} eligible mention(s) in the completed "
                "week; demand remains unknown"
            ),
            "what_changed": {
                "attention": (
                    f"{len(current)} eligible mention(s) in the completed week versus "
                    + (
                        f"{baseline_per_week:.2f} per week in {len(recent_prior)} comparable "
                        "prior snapshot week(s)."
                        if baseline_per_week is not None
                        else "no comparable prior snapshot baseline."
                    )
                ),
                "supply": "Topic-specific weekly supply is not yet available.",
                "menu": "Longitudinal menu adoption is not yet available.",
            },
            "supply_activity": None,
            "attention_momentum": {
                "status": attention_status,
                "value": growth if attention_status == "validated_attention_trend" else None,
                "current_week_mentions": len(current),
                "baseline_mentions": baseline_mentions,
                "baseline_weeks": len(recent_prior),
                "baseline_per_week": (
                    None if baseline_per_week is None else round(baseline_per_week, 6)
                ),
                "observed_growth": growth,
                "acceleration": evaluation["acceleration"],
                "persistence": evaluation["persistence"],
                "source_diversity": source_diversity,
                "completed_snapshot_weeks": completed_snapshot_weeks,
                "historical_article_weeks": historical_article_weeks,
                "sampling_frame_id": current_metric["sampling_frame_id"],
                "sampling_frame_hash": frame_hash,
                "sampling_completeness": sampling_completeness,
                "unique_event_count": unique_event_count,
                "unique_publisher_count": len(publishers),
                "duplicate_concentration": current_metric["duplicate_concentration"],
                "trend_confidence": evaluation["trend_confidence"],
                "failure_reasons": evaluation["failure_reasons"],
                "evidence_recency": "current_window" if relevant else "historical_context_only",
                "scope": "NYC topic-query feeds; attention is not consumer demand.",
            },
            "menu_adoption": None,
            "search_intent_momentum": None,
            "consumer_demand": None,
            "competition_context": None,
            "decision_readiness": "early_research" if enough_evidence else "not_ready",
            "market_opportunity_status": "insufficient_evidence",
            "freshness_status": (
                "partial"
                if any(
                    row["status"] != "ok"
                    for row in manifest["sources"]
                    if row["trend_id"] == trend["trend_id"]
                )
                else "current"
            ),
            "confidence": {
                "data_confidence": round(
                    sum(
                        row["status"] == "ok"
                        for row in manifest["sources"]
                        if row["trend_id"] == trend["trend_id"]
                    )
                    / max(
                        1, sum(row["trend_id"] == trend["trend_id"] for row in manifest["sources"])
                    ),
                    6,
                ),
                "metric_confidence": evaluation["trend_confidence"],
                "business_inference_confidence": 0.05,
            },
            "why_it_matters": (
                "The weekly series establishes a repeatable attention baseline without "
                "mislabeling media coverage as demand or an investment opportunity."
            ),
            "recommended_actions": [
                "Continue the same sampling frame until at least 12 comparable weeks exist.",
                "Add topic-specific supply and menu panels before making an opportunity claim.",
                (
                    "Acquire an independent search, reservation, traffic, or transaction "
                    "demand signal."
                ),
            ],
            "limitations": [
                "Topic-query RSS feeds are an attention sample, not consumer demand.",
                "The first weekly runs do not provide seasonal or persistence evidence.",
                "Supply activity and longitudinal menu adoption are not yet topic-specific.",
                "No opportunity score is calculated.",
            ],
            "evidence": evidence,
            "source_runs": {"weekly_source_snapshot_id": manifest["snapshot_id"]},
            "source_status": {
                row["source_id"]: row["status"]
                for row in manifest["sources"]
                if row["trend_id"] == trend["trend_id"]
            },
        }
        card = {"card_id": _stable_id("weekly_trend_card", core), **core}
        validate_weekly_card(card)
        cards.append(card)

    history_hash = _sha256_bytes(_canonical_json(history_by_topic).encode())
    run_core = {
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "config_version": config["version"],
        "pipeline_version": config["pipeline_version"],
        "snapshot_id": manifest["snapshot_id"],
        "documents_sha256": manifest["documents_sha256"],
        "history_hash": history_hash,
    }
    run_id = _stable_id("weekly_market_trend_run", run_core)
    model_statuses = {row["model_status"] for row in observations}
    observed_document_ids = {row["source_document_id"] for row in observations}
    source_documents = list(
        {
            row["document_id"]: row
            for row in documents
            if row["document_id"] in observed_document_ids
        }.values()
    )
    source_documents.sort(key=lambda row: row["document_id"])
    report = {
        "weekly_trend_version": WEEKLY_TREND_VERSION,
        "run_id": run_id,
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "config_version": config["version"],
        "pipeline_version": config["pipeline_version"],
        "started_at": manifest["fetched_at"],
        "completed_at": datetime.now(UTC).isoformat(),
        "status": "partial"
        if any(row["status"] != "ok" for row in manifest["sources"])
        else "validated",
        "model_provider": (
            model_config[1] if model_config and "used" in model_statuses else "rules_only"
        ),
        "model_fallback_status": sorted(model_statuses),
        "history_source": history_source,
        "history_hash": history_hash,
        "source_status": manifest["sources"],
        "document_count": len(documents),
        "source_documents": source_documents,
        "observation_count": len(observations),
        "published_card_count": len(cards),
        "trend_definitions": config["trends"],
        "trend_summaries": trend_summaries,
        "candidate_weekly_metrics": weekly_metrics,
        "trend_evaluations": trend_evaluations,
        "observations": observations,
        "cards": cards,
    }
    report["run_manifest_hash"] = _sha256_bytes(_canonical_json(report).encode())
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--raw-root", type=Path, default=RAW_ROOT)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--extract", action="store_true")
    args = parser.parse_args()
    config = load_weekly_config(args.config)
    if args.extract:
        snapshot = extract_weekly_snapshot(config, raw_root=args.raw_root)
    else:
        snapshot = args.snapshot or find_latest_weekly_snapshot(args.raw_root)
    documents, manifest = load_weekly_snapshot(snapshot)
    history: dict[str, list[dict[str, Any]]] = {}
    history_source = "not_configured"
    database_url = None
    try:
        from src.config import get_settings

        database_url = get_settings().supabase_db_url
    except (OSError, ValueError):
        database_url = None
    if database_url:
        try:
            history = load_monitoring_history(
                database_url,
                candidate_ids=[row["trend_id"] for row in config["trends"]],
                before_week_start=date.fromisoformat(manifest["week_start"]),
                sampling_frame_id=manifest["sampling_frame_id"],
            )
            history_source = "supabase_candidate_weekly_metrics"
        except MonitoringHistoryError:
            history_source = "supabase_unavailable_safe_fallback"
    report = build_weekly_report(
        documents,
        manifest,
        config,
        history_by_topic=history,
        history_source=history_source,
    )
    _write_json(args.output, report)
    print(
        json.dumps(
            {
                "run_id": report["run_id"],
                "week_start": report["week_start"],
                "week_end": report["week_end"],
                "documents": report["document_count"],
                "observations": report["observation_count"],
                "cards": report["published_card_count"],
                "output": str(args.output),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
