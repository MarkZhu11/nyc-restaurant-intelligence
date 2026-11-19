"""Load comparable monitoring history without exposing backend-only discovery tables."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

import psycopg

from src.publish_supabase import validate_database_url


class MonitoringHistoryError(RuntimeError):
    """Raised when monitoring history cannot be read safely."""


def load_candidate_registry(database_url: str) -> list[dict[str, Any]]:
    """Load active discovery aliases so zero-mention weeks remain observable."""

    try:
        with (
            psycopg.connect(
                validate_database_url(database_url),
                autocommit=True,
                connect_timeout=15,
                application_name="nyc-candidate-registry-reader",
                prepare_threshold=None,
                sslmode="require",
            ) as connection,
            connection.cursor() as cursor,
        ):
            rows = cursor.execute(
                """select
                       candidate.candidate_id,
                       candidate.canonical_label,
                       candidate.candidate_type,
                       candidate.status,
                       candidate.promoted_trend_id,
                       coalesce(
                           jsonb_agg(alias.alias order by alias.confidence desc, alias.alias)
                               filter (where alias.alias is not null),
                           '[]'::jsonb
                       ) as aliases
                   from private_market_trends.candidate_topics candidate
                   left join private_market_trends.candidate_topic_aliases alias
                     on alias.candidate_id = candidate.candidate_id
                   where candidate.status not in ('rejected', 'merged', 'expired')
                   group by candidate.candidate_id
                   order by candidate.candidate_id"""
            ).fetchall()
    except psycopg.Error as exc:
        raise MonitoringHistoryError(f"Cannot load candidate registry: {exc}") from exc
    return [
        {
            "candidate_id": row[0],
            "label": row[1],
            "candidate_type": row[2],
            "status": row[3],
            "trend_id": row[4],
            "aliases": list(row[5]),
        }
        for row in rows
    ]


def load_monitoring_history(
    database_url: str,
    *,
    candidate_ids: list[str],
    before_week_start: date,
    sampling_frame_id: str,
) -> dict[str, list[dict[str, Any]]]:
    """Read prior weekly metrics within one stable sampling-frame namespace."""

    if not candidate_ids:
        return {}
    try:
        with (
            psycopg.connect(
                validate_database_url(database_url),
                autocommit=True,
                connect_timeout=15,
                application_name="nyc-known-topic-history-reader",
                prepare_threshold=None,
                sslmode="require",
            ) as connection,
            connection.cursor() as cursor,
        ):
            rows = cursor.execute(
                """select
                       candidate_id, week_start, week_end, sampling_frame_id,
                       sampling_frame_hash, mention_count, unique_document_count,
                       unique_event_count, unique_publisher_count, source_family_count,
                       duplicate_concentration, sampling_completeness,
                       menu_adoption_count, supply_event_count
                   from private_market_trends.candidate_weekly_metrics
                   where candidate_id = any(%s)
                     and week_start < %s
                     and sampling_frame_id = %s
                   order by candidate_id, week_start""",
                (candidate_ids, before_week_start, sampling_frame_id),
            ).fetchall()
    except psycopg.Error as exc:
        raise MonitoringHistoryError(f"Cannot load monitoring history: {exc}") from exc
    result: dict[str, list[dict[str, Any]]] = defaultdict(list)
    columns = (
        "candidate_id",
        "week_start",
        "week_end",
        "sampling_frame_id",
        "sampling_frame_hash",
        "mention_count",
        "unique_document_count",
        "unique_event_count",
        "unique_publisher_count",
        "source_family_count",
        "duplicate_concentration",
        "sampling_completeness",
        "menu_adoption_count",
        "supply_event_count",
    )
    for row in rows:
        payload = dict(zip(columns, row, strict=True))
        payload["week_start"] = payload["week_start"].isoformat()
        payload["week_end"] = payload["week_end"].isoformat()
        result[payload["candidate_id"]].append(payload)
    return dict(result)
