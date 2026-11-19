"""Transactionally publish validated Market Trend facts and the reviewed serving card."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import duckdb
import psycopg
from psycopg.types.json import Jsonb

from src.config import get_settings
from src.publish_supabase import SupabasePublishError, validate_database_url
from src.two_sided_trends import validate_two_sided_trend_card

DATABASE = Path("data/processed/market_trends.duckdb")
CARD_REPORT = Path("reports/two_sided_trend_card.json")
ATTENTION_REPORT = Path("reports/attention_signal_spike.json")

TABLE_COLUMNS = {
    "source_documents": (
        "document_id",
        "source_name",
        "source_type",
        "title",
        "url",
        "published_at",
        "fetched_at",
        "content_hash",
        "summary",
        "reliability_tier",
        "dataset_id",
    ),
    "market_signal_observations": (
        "observation_id",
        "signal_type",
        "entity_type",
        "entity_key",
        "entity_name",
        "restaurant_snapshot_id",
        "restaurant_camis",
        "cuisine",
        "dish",
        "policy_topic",
        "enrichment_id",
        "geography_type",
        "geography_id",
        "observed_at",
        "signal_value",
        "source_document_id",
        "extraction_method",
        "extraction_confidence",
        "entity_match_confidence",
        "geography_match_confidence",
        "supporting_evidence_span",
    ),
    "trend_snapshots": (
        "snapshot_id",
        "run_id",
        "entity_type",
        "entity_key",
        "entity_name",
        "geography_type",
        "geography_id",
        "enrichment_id",
        "period_start",
        "period_end",
        "window_days",
        "baseline_start",
        "baseline_end",
        "current_value",
        "baseline_value",
        "growth",
        "acceleration",
        "persistence",
        "source_diversity",
        "geographic_spread",
        "demand_momentum",
        "supply_momentum",
        "active_license_density_percentile",
        "data_confidence",
        "metric_confidence",
        "business_inference_confidence",
        "market_opportunity_status",
        "trend_stage",
        "insufficient_reason",
        "methodology",
        "robust_z_score",
        "robust_z_reason",
        "statistical_anomaly",
    ),
    "trend_snapshot_evidence": (
        "snapshot_id",
        "document_id",
        "supporting_observation_count",
    ),
}


@dataclass(frozen=True)
class MarketTrendPublishResult:
    run_id: str
    card_id: str
    already_published: bool
    counts: dict[str, int]
    serving_view_rows: int


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _copy_duckdb_table(
    cursor: psycopg.Cursor[Any], source: duckdb.DuckDBPyConnection, table: str
) -> int:
    columns = TABLE_COLUMNS[table]
    rows = source.execute(f"select {', '.join(columns)} from {table}")
    placeholders = ", ".join(["%s"] * len(columns))
    statement = f"insert into public.{table} ({', '.join(columns)}) values ({placeholders})"
    count = 0
    while batch := rows.fetchmany(2_000):
        cursor.executemany(statement, batch)
        count += len(batch)
    return count


def publish_market_trends(
    database_url: str,
    database: Path = DATABASE,
    card_report: Path = CARD_REPORT,
    attention_report: Path = ATTENTION_REPORT,
) -> MarketTrendPublishResult:
    card = json.loads(card_report.read_text(encoding="utf-8"))
    attention = json.loads(attention_report.read_text(encoding="utf-8"))
    validate_two_sided_trend_card(card)
    run_id = hashlib.sha256(_canonical(card["source_runs"]).encode()).hexdigest()
    source = duckdb.connect(str(database), read_only=True)
    expected = {
        table: int(source.execute(f"select count(*) from {table}").fetchone()[0])
        for table in TABLE_COLUMNS
    }
    expected["source_documents"] += len(attention["attention_card"]["evidence"])
    expected["market_signal_observations"] += len(attention["attention_observations"])

    try:
        with (
            psycopg.connect(
                validate_database_url(database_url),
                autocommit=False,
                connect_timeout=15,
                application_name="nyc-market-trend-publisher",
                prepare_threshold=None,
                sslmode="require",
            ) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute("set local lock_timeout = '10s'")
            cursor.execute("set local statement_timeout = '15min'")
            cursor.execute(
                "select card_id, observation_count, snapshot_count, evidence_link_count "
                "from private_market_trends.loaded_market_trend_runs where run_id = %s",
                (run_id,),
            )
            existing = cursor.fetchone()
            if existing:
                if existing != (
                    card["card_id"],
                    expected["market_signal_observations"],
                    expected["trend_snapshots"],
                    expected["trend_snapshot_evidence"],
                ):
                    raise SupabasePublishError("Existing Market Trend run marker differs")
                view_count = cursor.execute(
                    "select count(*) from public.market_trend_cards_api where card_id = %s",
                    (card["card_id"],),
                ).fetchone()[0]
                return MarketTrendPublishResult(run_id, card["card_id"], True, expected, view_count)

            counts = {table: _copy_duckdb_table(cursor, source, table) for table in TABLE_COLUMNS}
            for evidence in attention["attention_card"]["evidence"]:
                is_menu = evidence["evidence_type"] == "official_menu_presence"
                cursor.execute(
                    """insert into public.source_documents (
                        document_id, source_name, source_type, title, url, published_at,
                        fetched_at, content_hash, summary, reliability_tier, dataset_id
                    ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,null)""",
                    (
                        evidence["document_id"],
                        evidence["source"],
                        "restaurant_webpage" if is_menu else "news_article",
                        evidence["title"],
                        evidence["url"],
                        evidence.get("published_at"),
                        evidence.get("fetched_at") or evidence.get("published_at"),
                        evidence["content_hash"],
                        evidence["supporting_evidence_span"],
                        "B_primary" if is_menu else "C_secondary",
                    ),
                )
            counts["source_documents"] += len(attention["attention_card"]["evidence"])
            for observation in attention["attention_observations"]:
                cursor.execute(
                    """insert into public.market_signal_observations (
                        observation_id, signal_type, entity_type, entity_key, entity_name,
                        enrichment_id, geography_type, geography_id, observed_at, signal_value,
                        source_document_id, extraction_method, extraction_confidence,
                        entity_match_confidence, geography_match_confidence,
                        supporting_evidence_span, event_type, event_status
                    ) values (%s,%s,%s,%s,%s,null,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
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
                        observation.get("entity_match_confidence") or 1.0,
                        observation["geography_match_confidence"],
                        Jsonb(observation["supporting_evidence_span"]),
                        observation.get("event_type"),
                        observation.get("event_status"),
                    ),
                )
            counts["market_signal_observations"] += len(attention["attention_observations"])
            if counts != expected:
                raise SupabasePublishError(f"Published counts differ: {counts} != {expected}")

            content_hash = hashlib.sha256(_canonical(card).encode()).hexdigest()
            cursor.execute(
                """insert into private_market_trends.market_trend_cards (
                    card_id, card_version, card_type, entity_key, geography_type, geography_id,
                    as_of, market_opportunity_status, data_confidence, metric_confidence,
                    business_inference_confidence, card_json, content_hash, source_run_ids,
                    published_at
                ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())""",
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
                ),
            )
            cursor.execute(
                """insert into private_market_trends.loaded_market_trend_runs
                    (run_id, card_id, observation_count, snapshot_count, evidence_link_count)
                    values (%s,%s,%s,%s,%s)""",
                (
                    run_id,
                    card["card_id"],
                    counts["market_signal_observations"],
                    counts["trend_snapshots"],
                    counts["trend_snapshot_evidence"],
                ),
            )
            view_count = cursor.execute(
                "select count(*) from public.market_trend_cards_api where card_id = %s",
                (card["card_id"],),
            ).fetchone()[0]
            if view_count != 1:
                raise SupabasePublishError("Published card is absent from serving view")
            return MarketTrendPublishResult(run_id, card["card_id"], False, counts, view_count)
    except (psycopg.Error, duckdb.Error, OSError) as exc:
        raise SupabasePublishError(f"Market Trend publication failed: {exc}") from exc
    finally:
        source.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report", type=Path, default=Path("reports/supabase_market_trend_publish_report.json")
    )
    args = parser.parse_args()
    result = publish_market_trends(get_settings().supabase_db_url)
    payload = asdict(result)
    args.report.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
