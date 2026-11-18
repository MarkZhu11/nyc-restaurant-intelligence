"""Build weekly candidate metrics and discovery rankings from a general-feed snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from src.attention_signals import _canonical_json, _sha256_bytes
from src.candidate_extraction import extract_candidate_mentions
from src.candidate_normalization import TopicNormalizer
from src.config import get_settings
from src.discovery_ingestion import (
    RAW_ROOT,
    extract_discovery_snapshot,
    find_latest_discovery_snapshot,
    load_discovery_config,
    load_discovery_snapshot,
)
from src.event_deduplication import cluster_business_events
from src.known_topic_monitoring import (
    MonitoringHistoryError,
    load_candidate_registry,
    load_monitoring_history,
)
from src.trend_evaluation import evaluate_trend_history, load_trend_thresholds

OUTPUT_PATH = Path("reports/trend_discovery.json")
DISCOVERY_REPORT_VERSION = 1


class CandidateMetricsError(RuntimeError):
    """Raised when candidate metrics cannot be computed reproducibly."""


def _stable_id(namespace: str, *values: Any) -> str:
    return hashlib.sha256(
        "|".join([namespace, *(str(value) for value in values)]).encode()
    ).hexdigest()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def _published_week(value: str | None) -> date | None:
    if not value:
        return None
    day = date.fromisoformat(value[:10])
    return day - timedelta(days=day.weekday())


def build_candidate_weekly_report(
    documents: list[dict[str, Any]],
    manifest: dict[str, Any],
    *,
    history_by_candidate: dict[str, list[dict[str, Any]]] | None = None,
    normalizer: TopicNormalizer | None = None,
    thresholds: dict[str, Any] | None = None,
    tracked_candidates: list[dict[str, Any]] | None = None,
    history_source: str = "not_configured",
) -> dict[str, Any]:
    history_by_candidate = history_by_candidate or {}
    tracked_candidates = tracked_candidates or []
    normalizer = normalizer or TopicNormalizer.from_files()
    thresholds = thresholds or load_trend_thresholds()
    extracted = extract_candidate_mentions(documents, normalizer)
    topics = {row["candidate_id"]: row for row in extracted["candidate_topics"]}
    extracted_ids = set(topics)
    for tracked in tracked_candidates:
        topics.setdefault(
            tracked["candidate_id"],
            {
                "candidate_id": tracked["candidate_id"],
                "canonical_label": tracked["label"],
                "candidate_type": tracked["candidate_type"],
                "status": tracked["status"],
                "promoted_trend_id": tracked.get("trend_id"),
                "aliases": sorted(set(tracked.get("aliases", []))),
                "first_seen_at": tracked.get("first_seen_at"),
            },
        )
    all_mentions_by_candidate: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for mention in extracted["mentions"]:
        all_mentions_by_candidate[mention["candidate_id"]].append(mention)
    minimum_documents = int(
        thresholds["candidate_lifecycle"]["new_candidate_minimum_unique_documents"]
    )
    tracked_ids = {row["candidate_id"] for row in tracked_candidates}
    admitted_candidate_ids = {
        candidate_id
        for candidate_id, topic in topics.items()
        if candidate_id in tracked_ids
        or topic["status"] == "monitored_topic"
        or len({row["document_id"] for row in all_mentions_by_candidate[candidate_id]})
        >= minimum_documents
    }
    admitted_topics = [
        {**row, "observed_in_run": row["candidate_id"] in extracted_ids}
        for row in topics.values()
        if row["candidate_id"] in admitted_candidate_ids
    ]
    admitted_topics.sort(key=lambda row: (row["candidate_type"], row["canonical_label"]))
    admitted_mentions = [
        row for row in extracted["mentions"] if row["candidate_id"] in admitted_candidate_ids
    ]
    events = cluster_business_events(documents, admitted_mentions)
    document_events = events["document_event_ids"]
    by_document = {row["document_id"]: row for row in documents}
    target_week = date.fromisoformat(manifest["week_start"])
    mentions_by_candidate: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for mention in admitted_mentions:
        if _published_week(mention.get("published_at")) == target_week:
            mentions_by_candidate[mention["candidate_id"]].append(mention)
    topics = {row["candidate_id"]: row for row in admitted_topics}
    metric_rows: list[dict[str, Any]] = []
    evaluations: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    for candidate_id in sorted(admitted_candidate_ids):
        mentions = mentions_by_candidate.get(candidate_id, [])
        topic = topics[candidate_id]
        document_ids = sorted({row["document_id"] for row in mentions})
        event_ids = {
            document_events.get(document_id, _stable_id("document_event", document_id))
            for document_id in document_ids
        }
        publishers = sorted(
            {
                publisher
                for document_id in document_ids
                for publisher in by_document[document_id].get(
                    "cluster_publishers", [by_document[document_id]["publisher"]]
                )
            }
        )
        source_families = sorted(
            {
                family
                for document_id in document_ids
                for family in by_document[document_id].get(
                    "cluster_source_families", [by_document[document_id]["source_family"]]
                )
            }
        )
        duplicate_concentration = (
            max(0.0, 1 - len(event_ids) / len(document_ids)) if document_ids else 0.0
        )
        metric = {
            "metric_id": _stable_id(
                "candidate_weekly_metric",
                candidate_id,
                manifest["week_start"],
                manifest["sampling_frame_id"],
                manifest["sampling_frame_hash"],
            ),
            "candidate_id": candidate_id,
            "week_start": manifest["week_start"],
            "week_end": manifest["week_end"],
            "sampling_frame_id": manifest["sampling_frame_id"],
            "sampling_frame_hash": manifest["sampling_frame_hash"],
            "mention_count": len(mentions),
            "unique_document_count": len(document_ids),
            "unique_event_count": len(event_ids),
            "unique_publisher_count": len(publishers),
            "source_family_count": len(source_families),
            "publishers": publishers,
            "source_families": source_families,
            "geographic_spread": 1 if mentions else 0,
            "menu_adoption_count": None,
            "supply_event_count": sum(
                cluster["event_type"] in {"opening", "closure"}
                for cluster in events["event_clusters"]
                if cluster["event_cluster_id"] in event_ids
            ),
            "duplicate_concentration": round(duplicate_concentration, 6),
            "sampling_completeness": manifest["sampling_completeness"],
            "document_ids": document_ids,
            "event_cluster_ids": sorted(event_ids),
            "source_snapshot_id": manifest["snapshot_id"],
        }
        history = [*history_by_candidate.get(candidate_id, []), metric]
        evaluation = evaluate_trend_history(history, thresholds=thresholds)
        metric["discovery_score"] = evaluation["discovery_score"]
        metric_rows.append(metric)
        evaluation_id = _stable_id(
            "trend_evaluation",
            candidate_id,
            manifest["week_start"],
            manifest["sampling_frame_hash"],
            _canonical_json(evaluation),
        )
        evaluations.append({"evaluation_id": evaluation_id, **evaluation})
        all_candidate_document_ids = sorted(
            {row["document_id"] for row in all_mentions_by_candidate[candidate_id]},
            key=lambda document_id: (
                by_document[document_id].get("published_at") or "",
                document_id,
            ),
            reverse=True,
        )
        evidence = [
            {
                "document_id": document_id,
                "title": by_document[document_id]["title"],
                "source": by_document[document_id]["source_name"],
                "publisher": by_document[document_id]["publisher"],
                "published_at": by_document[document_id].get("published_at"),
                "url": by_document[document_id]["url"],
                "evidence_window": (
                    "completed_week" if document_id in document_ids else "historical_context"
                ),
            }
            for document_id in all_candidate_document_ids[:8]
        ]
        card_core = {
            "candidate_id": candidate_id,
            "canonical_label": topic["canonical_label"],
            "candidate_type": topic["candidate_type"],
            "week_start": manifest["week_start"],
            "week_end": manifest["week_end"],
            "lifecycle_status": evaluation["trend_status"],
            "discovery_score": evaluation["discovery_score"],
            "trend_confidence": evaluation["trend_confidence"],
            "why_surfaced": (
                f"{len(event_ids)} unique event(s) across {len(publishers)} publisher(s) "
                f"in the completed week; {len(all_candidate_document_ids)} deduplicated "
                "document(s) support candidate formation in the available snapshot."
            ),
            "unique_documents": len(document_ids),
            "unique_events": len(event_ids),
            "unique_publishers": len(publishers),
            "source_families": len(source_families),
            "duplicate_concentration": round(duplicate_concentration, 6),
            "sampling_completeness": manifest["sampling_completeness"],
            "growth": evaluation["growth"],
            "acceleration": evaluation["acceleration"],
            "persistence": evaluation["persistence"],
            "failure_reasons": evaluation["failure_reasons"],
            "evidence": evidence,
            "source_run_evidence": {
                "sampling_frame_id": manifest["sampling_frame_id"],
                "sampling_frame_hash": manifest["sampling_frame_hash"],
                "sampling_completeness": manifest["sampling_completeness"],
                "source_status": {row["source_id"]: row["status"] for row in manifest["sources"]},
            },
        }
        cards.append(
            {
                "candidate_card_id": _stable_id("candidate_card", _canonical_json(card_core)),
                **card_core,
            }
        )
    metric_rows.sort(key=lambda row: (-row["discovery_score"], row["candidate_id"]))
    evaluations.sort(key=lambda row: (-row["discovery_score"], row["candidate_id"]))
    cards.sort(key=lambda row: (-row["discovery_score"], row["canonical_label"]))
    source_documents = [row for row in documents if row.get("discovery_eligible")]
    history_hash = _sha256_bytes(_canonical_json(history_by_candidate).encode())
    registry_hash = _sha256_bytes(_canonical_json(tracked_candidates).encode())
    report = {
        "discovery_report_version": DISCOVERY_REPORT_VERSION,
        "run_id": _stable_id(
            "trend_discovery_run",
            manifest["snapshot_id"],
            manifest["documents_sha256"],
            history_hash,
            registry_hash,
        ),
        "week_start": manifest["week_start"],
        "week_end": manifest["week_end"],
        "sampling_frame_id": manifest["sampling_frame_id"],
        "sampling_frame_hash": manifest["sampling_frame_hash"],
        "sampling_completeness": manifest["sampling_completeness"],
        "source_status": manifest["sources"],
        "source_snapshot_id": manifest["snapshot_id"],
        "history_source": history_source,
        "history_hash": history_hash,
        "registry_hash": registry_hash,
        "document_count": len(documents),
        "eligible_document_count": len(source_documents),
        "candidate_topics": admitted_topics,
        "document_candidate_mentions": admitted_mentions,
        "business_event_clusters": events["event_clusters"],
        "candidate_weekly_metrics": metric_rows,
        "trend_evaluations": evaluations,
        "candidate_cards": cards,
        "source_documents": source_documents,
        "limitations": [
            "Discovery Score ranks review candidates; it is not a validated trend score.",
            "Consumer demand is not measured by editorial RSS.",
            "Unknown n-grams require human review before promotion.",
        ],
    }
    report["run_manifest_hash"] = _sha256_bytes(_canonical_json(report).encode())
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/discovery_sources.json"))
    parser.add_argument("--raw-root", type=Path, default=RAW_ROOT)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    config = load_discovery_config(args.config)
    if args.extract:
        snapshot = extract_discovery_snapshot(config, raw_root=args.raw_root)
    else:
        snapshot = args.snapshot or find_latest_discovery_snapshot(args.raw_root)
    documents, manifest = load_discovery_snapshot(snapshot)
    database_url = get_settings().supabase_db_url
    tracked_candidates: list[dict[str, Any]] = []
    history: dict[str, list[dict[str, Any]]] = {}
    history_source = "not_configured"
    normalizer = TopicNormalizer.from_files()
    if database_url:
        try:
            tracked_candidates = load_candidate_registry(database_url)
            dynamic_registry = {"version": 1, "topics": tracked_candidates}
            taxonomy = json.loads(Path("config/topic_taxonomy.json").read_text(encoding="utf-8"))
            normalizer = TopicNormalizer(taxonomy, dynamic_registry)
            history = load_monitoring_history(
                database_url,
                candidate_ids=[row["candidate_id"] for row in tracked_candidates],
                before_week_start=date.fromisoformat(manifest["week_start"]),
                sampling_frame_id=manifest["sampling_frame_id"],
            )
            history_source = "supabase_candidate_weekly_metrics"
        except MonitoringHistoryError:
            history_source = "supabase_unavailable_safe_fallback"
    report = build_candidate_weekly_report(
        documents,
        manifest,
        history_by_candidate=history,
        normalizer=normalizer,
        tracked_candidates=tracked_candidates,
        history_source=history_source,
    )
    _write_json(args.output, report)
    print(
        json.dumps(
            {
                "run_id": report["run_id"],
                "documents": report["document_count"],
                "eligible_documents": report["eligible_document_count"],
                "candidates": len(report["candidate_topics"]),
                "ranked_candidates": len(report["candidate_cards"]),
                "output": str(args.output),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
