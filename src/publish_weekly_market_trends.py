"""Publish one validated weekly multi-trend run to Supabase transactionally."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from src.config import get_settings
from src.publish_supabase import SupabasePublishError, validate_database_url
from src.weekly_market_trends import validate_weekly_card

REPORT_PATH = Path("reports/weekly_market_trends.json")


@dataclass(frozen=True)
class WeeklyPublishResult:
    run_id: str
    already_published: bool
    source_document_count: int
    observation_count: int
    card_count: int
    catalog_count: int
    latest_count: int


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def publish_weekly_report(report_path: Path, database_url: str) -> WeeklyPublishResult:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    for card in report["cards"]:
        validate_weekly_card(card)
    expected = (
        len(report["source_documents"]),
        len(report["observations"]),
        len(report["cards"]),
    )
    try:
        with (
            psycopg.connect(
                validate_database_url(database_url),
                autocommit=False,
                connect_timeout=15,
                application_name="nyc-weekly-market-trend-publisher",
                prepare_threshold=None,
                sslmode="require",
            ) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute("set local lock_timeout = '10s'")
            cursor.execute("set local statement_timeout = '10min'")
            existing = cursor.execute(
                """select document_count, observation_count, published_card_count
                   from private_market_trends.market_trend_weekly_runs
                   where run_id = %s""",
                (report["run_id"],),
            ).fetchone()
            if existing is not None:
                if tuple(existing) != (
                    report["document_count"],
                    expected[1],
                    expected[2],
                ):
                    raise SupabasePublishError("Weekly run marker metadata differs")
                catalog_count = cursor.execute(
                    "select count(*) from public.market_trend_catalog_api"
                ).fetchone()[0]
                latest_count = cursor.execute(
                    "select count(*) from public.market_trend_latest_api"
                ).fetchone()[0]
                return WeeklyPublishResult(
                    report["run_id"], True, *expected, catalog_count, latest_count
                )

            for trend in report["trend_definitions"]:
                cursor.execute(
                    """insert into private_market_trends.trend_definitions (
                        trend_id, label, description, entity_type, aliases,
                        default_geographies, enabled_signals, minimum_history_weeks,
                        config_version, active, updated_at
                    ) values (%s,%s,%s,%s,%s,%s,%s,12,%s,true,now())
                    on conflict (trend_id) do update set
                        label = excluded.label,
                        description = excluded.description,
                        entity_type = excluded.entity_type,
                        aliases = excluded.aliases,
                        default_geographies = excluded.default_geographies,
                        enabled_signals = excluded.enabled_signals,
                        config_version = excluded.config_version,
                        active = true,
                        updated_at = now()""",
                    (
                        trend["trend_id"],
                        trend["label"],
                        trend["description"],
                        trend["entity_type"],
                        Jsonb(trend["aliases"]),
                        Jsonb(trend["geographies"]),
                        Jsonb(trend["enabled_signals"]),
                        report["config_version"],
                    ),
                )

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
                        %s,%s,%s,%s,%s,false,null,null
                    ) on conflict (document_id) do update set
                        source_id = coalesce(public.source_documents.source_id, excluded.source_id),
                        publisher = coalesce(public.source_documents.publisher, excluded.publisher),
                        source_family = coalesce(
                            public.source_documents.source_family, excluded.source_family
                        ),
                        sampling_frame_id = coalesce(
                            public.source_documents.sampling_frame_id,
                            excluded.sampling_frame_id
                        )""",
                    (
                        document["document_id"],
                        document["source_name"],
                        document["title"],
                        document["url"],
                        document.get("published_at"),
                        document["fetched_at"],
                        document["content_hash"],
                        document.get("summary"),
                        document.get("source_id"),
                        document.get("publisher", document["source_name"]),
                        document.get("source_family", document["source_id"]),
                        report["candidate_weekly_metrics"][0]["sampling_frame_id"],
                        document.get("document_cluster_id"),
                    ),
                )

            for observation in report["observations"]:
                cursor.execute(
                    """insert into public.market_signal_observations (
                        observation_id, signal_type, entity_type, entity_key, entity_name,
                        enrichment_id, geography_type, geography_id, observed_at, signal_value,
                        source_document_id, extraction_method, extraction_confidence,
                        entity_match_confidence, geography_match_confidence,
                        supporting_evidence_span, event_type, event_status
                    ) values (
                        %s,%s,%s,%s,%s,null,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                    ) on conflict (observation_id) do nothing""",
                    (
                        observation["observation_id"],
                        observation["signal_type"],
                        observation["entity_type"],
                        observation["entity_key"],
                        observation["entity_name"],
                        observation["geography_type"],
                        observation["geography_id"],
                        observation["observed_at"],
                        observation["signal_value"],
                        observation["source_document_id"],
                        observation["extraction_method"],
                        observation["extraction_confidence"],
                        observation["entity_match_confidence"],
                        observation["geography_match_confidence"],
                        Jsonb(observation["supporting_evidence_span"]),
                        observation["event_type"],
                        observation["event_status"],
                    ),
                )

            for card in report["cards"]:
                content_hash = hashlib.sha256(_canonical(card).encode()).hexdigest()
                cursor.execute(
                    """insert into private_market_trends.market_trend_cards (
                        card_id, card_version, card_type, entity_key, geography_type,
                        geography_id, as_of, market_opportunity_status, data_confidence,
                        metric_confidence, business_inference_confidence, card_json,
                        content_hash, source_run_ids, published_at, trend_id, week_start,
                        week_end, decision_readiness, freshness_status, source_status
                    ) values (
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),
                        %s,%s,%s,%s,%s,%s
                    ) on conflict (card_id) do nothing""",
                    (
                        card["card_id"],
                        card["card_version"],
                        card["card_type"],
                        card["entity"]["key"],
                        card["geography"]["type"],
                        card["geography"]["code"],
                        card["as_of"],
                        card["market_opportunity_status"],
                        card["confidence"]["data_confidence"],
                        card["confidence"]["metric_confidence"],
                        card["confidence"]["business_inference_confidence"],
                        Jsonb(card),
                        content_hash,
                        Jsonb(card["source_runs"]),
                        card["trend_id"],
                        card["week_start"],
                        card["week_end"],
                        card["decision_readiness"],
                        card["freshness_status"],
                        Jsonb(card["source_status"]),
                    ),
                )

            trend_definitions = {row["trend_id"]: row for row in report["trend_definitions"]}
            for metric in report["candidate_weekly_metrics"]:
                trend = trend_definitions[metric["candidate_id"]]
                cursor.execute(
                    """insert into private_market_trends.candidate_topics (
                        candidate_id, canonical_label, normalized_label, candidate_type,
                        status, first_seen_at, last_seen_at, review_status,
                        promoted_trend_id
                    ) values (%s,%s,%s,%s,'monitored_topic',%s,%s,'accepted',%s)
                    on conflict (candidate_id) do update set
                        last_seen_at = greatest(
                            private_market_trends.candidate_topics.last_seen_at,
                            excluded.last_seen_at
                        ),
                        status = 'monitored_topic',
                        review_status = 'accepted',
                        promoted_trend_id = excluded.promoted_trend_id,
                        updated_at = now()""",
                    (
                        metric["candidate_id"],
                        trend["label"],
                        trend["label"].casefold(),
                        (
                            "business_format"
                            if trend["entity_type"] == "restaurant_and_menu_concept"
                            else "dish_beverage"
                        ),
                        report["week_start"],
                        report["week_end"],
                        metric["candidate_id"],
                    ),
                )
                for alias in trend["aliases"]:
                    cursor.execute(
                        """insert into private_market_trends.candidate_topic_aliases (
                            candidate_id, alias, normalized_alias, match_method, confidence
                        ) values (%s,%s,%s,'known_topic_registry_v1',1.0)
                        on conflict (candidate_id, normalized_alias) do update set
                            alias = excluded.alias,
                            match_method = excluded.match_method,
                            confidence = excluded.confidence""",
                        (
                            metric["candidate_id"],
                            alias,
                            alias.casefold().replace("-", " "),
                        ),
                    )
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

            cursor.execute(
                """insert into private_market_trends.market_trend_weekly_runs (
                    run_id, week_start, week_end, config_version, pipeline_version,
                    status, source_status, document_count, observation_count,
                    published_card_count, model_provider, run_manifest_hash,
                    started_at, completed_at
                ) values (%s,%s,%s,%s,%s,'published',%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    report["run_id"],
                    report["week_start"],
                    report["week_end"],
                    report["config_version"],
                    report["pipeline_version"],
                    Jsonb(report["source_status"]),
                    report["document_count"],
                    expected[1],
                    expected[2],
                    report["model_provider"],
                    report["run_manifest_hash"],
                    report["started_at"],
                    report["completed_at"],
                ),
            )
            catalog_count = cursor.execute(
                "select count(*) from public.market_trend_catalog_api"
            ).fetchone()[0]
            latest_count = cursor.execute(
                "select count(*) from public.market_trend_latest_api"
            ).fetchone()[0]
            if catalog_count < len(report["trend_definitions"]):
                raise SupabasePublishError("Trend catalog is missing configured definitions")
            return WeeklyPublishResult(
                report["run_id"], False, *expected, catalog_count, latest_count
            )
    except (psycopg.Error, OSError) as exc:
        raise SupabasePublishError(f"Weekly Market Trend publication failed: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    parser.add_argument(
        "--publish-report",
        type=Path,
        default=Path("reports/supabase_weekly_market_trend_publish_report.json"),
    )
    args = parser.parse_args()
    result = publish_weekly_report(args.report, get_settings().supabase_db_url)
    payload = asdict(result)
    args.publish_report.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
