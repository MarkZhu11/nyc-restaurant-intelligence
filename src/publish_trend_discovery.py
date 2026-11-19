"""Transactionally publish one validated Trend Discovery run to backend-only tables."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from src.candidate_normalization import normalize_phrase
from src.config import get_settings
from src.publish_supabase import SupabasePublishError, validate_database_url

REPORT_PATH = Path("reports/trend_discovery.json")


@dataclass(frozen=True)
class DiscoveryPublishResult:
    run_id: str
    already_published: bool
    source_document_count: int
    candidate_count: int
    mention_count: int
    event_cluster_count: int
    metric_count: int
    evaluation_count: int
    card_count: int


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def validate_discovery_report(report: dict[str, Any]) -> None:
    expected_hash = report.get("run_manifest_hash")
    unhashed = {key: value for key, value in report.items() if key != "run_manifest_hash"}
    actual_hash = hashlib.sha256(_canonical(unhashed).encode()).hexdigest()
    if expected_hash != actual_hash:
        raise SupabasePublishError("Trend Discovery report manifest hash mismatch")
    if not report.get("sampling_frame_id") or len(report.get("sampling_frame_hash", "")) != 64:
        raise SupabasePublishError("Trend Discovery report lacks a valid sampling frame")
    if not 0 <= float(report.get("sampling_completeness", -1)) <= 1:
        raise SupabasePublishError("Invalid discovery sampling completeness")
    if any(
        not evidence.get("url")
        for card in report.get("candidate_cards", [])
        for evidence in card.get("evidence", [])
    ):
        raise SupabasePublishError("Discovery evidence must remain traceable")


_validate_report = validate_discovery_report


def publish_discovery_report(report_path: Path, database_url: str) -> DiscoveryPublishResult:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    validate_discovery_report(report)
    counts = (
        len(report["source_documents"]),
        len(report["candidate_topics"]),
        len(report["document_candidate_mentions"]),
        len(report["business_event_clusters"]),
        len(report["candidate_weekly_metrics"]),
        len(report["trend_evaluations"]),
        len(report["candidate_cards"]),
    )
    try:
        with (
            psycopg.connect(
                validate_database_url(database_url),
                autocommit=False,
                connect_timeout=15,
                application_name="nyc-trend-discovery-publisher",
                prepare_threshold=None,
                sslmode="require",
            ) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute("set local lock_timeout = '10s'")
            cursor.execute("set local statement_timeout = '10min'")
            existing = cursor.execute(
                """select document_count, eligible_document_count
                   from private_market_trends.discovery_source_runs
                   where run_id = %s""",
                (report["run_id"],),
            ).fetchone()
            if existing is not None:
                if tuple(existing) != (
                    report["document_count"],
                    report["eligible_document_count"],
                ):
                    raise SupabasePublishError("Discovery run marker metadata differs")
                return DiscoveryPublishResult(report["run_id"], True, *counts)

            for document in report["source_documents"]:
                cursor.execute(
                    """insert into public.source_documents (
                        document_id, source_name, source_type, title, url, published_at,
                        fetched_at, content_hash, summary, reliability_tier, dataset_id,
                        source_id, publisher, source_family, sampling_frame_id,
                        document_cluster_id, discovery_eligible,
                        restaurant_relevance_confidence, geography_match_confidence
                    ) values (
                        %s,%s,'news_article',%s,%s,%s,%s,%s,%s,'C_secondary',null,
                        %s,%s,%s,%s,%s,%s,%s,%s
                    ) on conflict (document_id) do update set
                        publisher = excluded.publisher,
                        source_family = excluded.source_family,
                        sampling_frame_id = excluded.sampling_frame_id,
                        document_cluster_id = excluded.document_cluster_id,
                        discovery_eligible = excluded.discovery_eligible,
                        restaurant_relevance_confidence =
                            excluded.restaurant_relevance_confidence,
                        geography_match_confidence = excluded.geography_match_confidence""",
                    (
                        document["document_id"],
                        document["source_name"],
                        document["title"],
                        document["url"],
                        document.get("published_at"),
                        document["fetched_at"],
                        document["content_hash"],
                        document.get("summary"),
                        document["source_id"],
                        document["publisher"],
                        document["source_family"],
                        document["sampling_frame_id"],
                        document["document_cluster_id"],
                        document["discovery_eligible"],
                        document["restaurant_relevance_confidence"],
                        document["geography_confidence"],
                    ),
                )

            evaluations = {row["candidate_id"]: row for row in report["trend_evaluations"]}
            mentions_by_candidate: dict[str, list[dict[str, Any]]] = {}
            for mention in report["document_candidate_mentions"]:
                mentions_by_candidate.setdefault(mention["candidate_id"], []).append(mention)
            for topic in report["candidate_topics"]:
                topic_mentions = mentions_by_candidate.get(topic["candidate_id"], [])
                dates = sorted(
                    row["published_at"]
                    for row in topic_mentions
                    if row.get("published_at") is not None
                )
                first_seen = dates[0] if dates else topic.get("first_seen_at")
                first_seen = first_seen or report["week_start"]
                # A zero-valued tracking row must not falsely advance last_seen_at.
                last_seen = dates[-1] if dates else first_seen
                evaluation = evaluations.get(topic["candidate_id"])
                discovered_status = (
                    topic["status"]
                    if topic.get("promoted_trend_id")
                    else evaluation["trend_status"]
                    if evaluation
                    else "new_candidate"
                )
                review_status = "accepted" if topic.get("promoted_trend_id") else "pending"
                cursor.execute(
                    """insert into private_market_trends.candidate_topics (
                        candidate_id, canonical_label, normalized_label, candidate_type,
                        status, first_seen_at, last_seen_at, review_status,
                        promoted_trend_id
                    ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    on conflict (candidate_id) do update set
                        canonical_label = case
                            when private_market_trends.candidate_topics.review_status = 'pending'
                            then excluded.canonical_label
                            else private_market_trends.candidate_topics.canonical_label
                        end,
                        status = case
                            when private_market_trends.candidate_topics.status in (
                                'monitored_topic', 'rejected', 'merged'
                            ) then private_market_trends.candidate_topics.status
                            else excluded.status
                        end,
                        last_seen_at = greatest(
                            private_market_trends.candidate_topics.last_seen_at,
                            excluded.last_seen_at
                        ),
                        updated_at = now()""",
                    (
                        topic["candidate_id"],
                        topic["canonical_label"],
                        normalize_phrase(topic["canonical_label"]),
                        topic["candidate_type"],
                        discovered_status,
                        first_seen,
                        last_seen,
                        review_status,
                        topic.get("promoted_trend_id"),
                    ),
                )
                confidence_by_alias = {
                    alias: max(
                        (
                            row["confidence"]
                            for row in topic_mentions
                            if normalize_phrase(alias) in normalize_phrase(row["evidence_span"])
                        ),
                        default=0.6,
                    )
                    for alias in topic["aliases"]
                }
                for alias in topic["aliases"]:
                    cursor.execute(
                        """insert into private_market_trends.candidate_topic_aliases (
                            candidate_id, alias, normalized_alias, match_method, confidence
                        ) values (%s,%s,%s,'discovery_extraction_v1',%s)
                        on conflict (candidate_id, normalized_alias) do update set
                            confidence = greatest(
                                private_market_trends.candidate_topic_aliases.confidence,
                                excluded.confidence
                            )""",
                        (
                            topic["candidate_id"],
                            alias,
                            normalize_phrase(alias),
                            confidence_by_alias[alias],
                        ),
                    )

            for mention in report["document_candidate_mentions"]:
                cursor.execute(
                    """insert into private_market_trends.document_candidate_mentions (
                        mention_id, document_id, candidate_id, evidence_span,
                        extraction_method, confidence
                    ) values (%s,%s,%s,%s,%s,%s)
                    on conflict (document_id, candidate_id) do nothing""",
                    (
                        mention["mention_id"],
                        mention["document_id"],
                        mention["candidate_id"],
                        mention["evidence_span"],
                        mention["extraction_method"],
                        mention["confidence"],
                    ),
                )

            for event in report["business_event_clusters"]:
                cursor.execute(
                    """insert into private_market_trends.business_event_clusters (
                        event_cluster_id, event_type, entity, geography, event_date,
                        document_count, unique_publisher_count, source_family_count
                    ) values (%s,%s,%s,%s,%s,%s,%s,%s)
                    on conflict (event_cluster_id) do update set
                        document_count = greatest(
                            private_market_trends.business_event_clusters.document_count,
                            excluded.document_count
                        ),
                        unique_publisher_count = greatest(
                            private_market_trends.business_event_clusters.unique_publisher_count,
                            excluded.unique_publisher_count
                        ),
                        source_family_count = greatest(
                            private_market_trends.business_event_clusters.source_family_count,
                            excluded.source_family_count
                        )""",
                    (
                        event["event_cluster_id"],
                        event["event_type"],
                        event["entity"],
                        event["geography"],
                        event["event_date"],
                        event["document_count"],
                        len(event["publishers"]),
                        len(event["source_families"]),
                    ),
                )
                for document_id in event["document_ids"]:
                    cursor.execute(
                        """insert into private_market_trends.business_event_cluster_documents (
                            event_cluster_id, document_id
                        ) values (%s,%s) on conflict do nothing""",
                        (event["event_cluster_id"], document_id),
                    )

            for metric in report["candidate_weekly_metrics"]:
                cursor.execute(
                    """insert into private_market_trends.candidate_weekly_metrics (
                        metric_id, candidate_id, week_start, week_end, sampling_frame_id,
                        sampling_frame_hash, mention_count, unique_document_count,
                        unique_event_count, unique_publisher_count, source_family_count,
                        geographic_spread, menu_adoption_count, supply_event_count,
                        duplicate_concentration, sampling_completeness, discovery_score,
                        source_snapshot_id, document_ids, event_cluster_ids
                    ) values (
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                    ) on conflict (
                        candidate_id, week_start, sampling_frame_id, sampling_frame_hash
                    ) do nothing""",
                    (
                        metric["metric_id"],
                        metric["candidate_id"],
                        metric["week_start"],
                        metric["week_end"],
                        metric["sampling_frame_id"],
                        metric["sampling_frame_hash"],
                        metric["mention_count"],
                        metric["unique_document_count"],
                        metric["unique_event_count"],
                        metric["unique_publisher_count"],
                        metric["source_family_count"],
                        metric["geographic_spread"],
                        metric["menu_adoption_count"],
                        metric["supply_event_count"],
                        metric["duplicate_concentration"],
                        metric["sampling_completeness"],
                        metric["discovery_score"],
                        metric["source_snapshot_id"],
                        Jsonb(metric["document_ids"]),
                        Jsonb(metric["event_cluster_ids"]),
                    ),
                )

            for evaluation in report["trend_evaluations"]:
                cursor.execute(
                    """insert into private_market_trends.trend_evaluations (
                        evaluation_id, candidate_id, evaluated_week_start,
                        sampling_frame_id, sampling_frame_hash, trend_status, growth,
                        acceleration, persistence, discovery_score, trend_confidence,
                        failure_reasons, evaluation_json
                    ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    on conflict (
                        candidate_id, evaluated_week_start, sampling_frame_id,
                        sampling_frame_hash
                    ) do nothing""",
                    (
                        evaluation["evaluation_id"],
                        evaluation["candidate_id"],
                        evaluation["evaluated_week_start"],
                        evaluation["sampling_frame_id"],
                        evaluation["sampling_frame_hash"],
                        evaluation["trend_status"],
                        evaluation["growth"],
                        evaluation["acceleration"],
                        evaluation["persistence"],
                        evaluation["discovery_score"],
                        evaluation["trend_confidence"],
                        Jsonb(evaluation["failure_reasons"]),
                        Jsonb(evaluation),
                    ),
                )

            for card in report["candidate_cards"]:
                content_hash = hashlib.sha256(_canonical(card).encode()).hexdigest()
                cursor.execute(
                    """insert into private_market_trends.discovery_candidate_cards (
                        candidate_card_id, candidate_id, canonical_label,
                        candidate_type, week_start, week_end, lifecycle_status,
                        discovery_score, trend_confidence, sampling_frame_id,
                        sampling_frame_hash, source_snapshot_id, card_json, content_hash
                    ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    on conflict (
                        candidate_id, week_start, sampling_frame_id, sampling_frame_hash
                    ) do nothing""",
                    (
                        card["candidate_card_id"],
                        card["candidate_id"],
                        card["canonical_label"],
                        card["candidate_type"],
                        card["week_start"],
                        card["week_end"],
                        card["lifecycle_status"],
                        card["discovery_score"],
                        card["trend_confidence"],
                        report["sampling_frame_id"],
                        report["sampling_frame_hash"],
                        report["source_snapshot_id"],
                        Jsonb(card),
                        content_hash,
                    ),
                )

            cursor.execute(
                """insert into private_market_trends.discovery_source_runs (
                    run_id, source_snapshot_id, week_start, week_end,
                    sampling_frame_id, sampling_frame_hash, sampling_completeness,
                    expected_source_count, successful_source_count, source_status,
                    document_count, eligible_document_count, run_manifest_hash
                ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    report["run_id"],
                    report["source_snapshot_id"],
                    report["week_start"],
                    report["week_end"],
                    report["sampling_frame_id"],
                    report["sampling_frame_hash"],
                    report["sampling_completeness"],
                    len(report["source_status"]),
                    sum(row["status"] == "ok" for row in report["source_status"]),
                    Jsonb(report["source_status"]),
                    report["document_count"],
                    report["eligible_document_count"],
                    report["run_manifest_hash"],
                ),
            )
            return DiscoveryPublishResult(report["run_id"], False, *counts)
    except (psycopg.Error, OSError) as exc:
        raise SupabasePublishError(f"Trend Discovery publication failed: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    parser.add_argument(
        "--publish-report",
        type=Path,
        default=Path("reports/supabase_trend_discovery_publish_report.json"),
    )
    parser.add_argument(
        "--allow-without-history",
        action="store_true",
        help="Publish even if the report was computed without prior weekly metrics.",
    )
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    if report.get("history_source") != "supabase_candidate_weekly_metrics" and not (
        args.allow_without_history
    ):
        raise SystemExit(
            "Refusing to publish: the discovery report was computed without prior weekly "
            f"metrics (history_source={report.get('history_source')!r}). Growth, persistence "
            "and lifecycle status would be misleading. Re-run with database access, or pass "
            "--allow-without-history to publish it deliberately."
        )
    result = publish_discovery_report(args.report, get_settings().supabase_db_url)
    payload = asdict(result)
    args.publish_report.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
