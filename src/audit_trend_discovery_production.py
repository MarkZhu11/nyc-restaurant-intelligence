"""Read-only production audit for Trend Discovery history and serving security."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import psycopg

from src.config import get_settings
from src.publish_supabase import validate_database_url

DEFAULT_OUTPUT = Path("reports/supabase_trend_discovery_audit.json")
DEFAULT_FRAME = "google_news_nyc_restaurant_general_v1"


def _rows(
    cursor: psycopg.Cursor[Any], query: str, params: tuple[Any, ...] = ()
) -> list[dict[str, Any]]:
    cursor.execute(query, params)
    names = [column.name for column in cursor.description or []]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def audit_production(database_url: str, sampling_frame_id: str) -> dict[str, Any]:
    """Return a JSON-safe, read-only production audit without exposing credentials."""

    with (
        psycopg.connect(
            validate_database_url(database_url),
            autocommit=True,
            connect_timeout=15,
            application_name="nyc-trend-discovery-audit",
            prepare_threshold=None,
            sslmode="require",
        ) as connection,
        connection.cursor() as cursor,
    ):
        source_runs = _rows(
            cursor,
            """select count(*)::int as run_count,
                      count(distinct week_start)::int as distinct_week_count,
                      min(week_start)::text as first_week_start,
                      max(week_start)::text as last_week_start,
                      count(distinct sampling_frame_hash)::int as frame_hash_count,
                      min(sampling_completeness) as minimum_completeness,
                      max(sampling_completeness) as maximum_completeness,
                      sum(document_count)::int as run_document_count,
                      bool_and(successful_source_count = expected_source_count)
                          as all_expected_sources_succeeded
               from private_market_trends.discovery_source_runs
               where sampling_frame_id = %s""",
            (sampling_frame_id,),
        )[0]
        missing_weeks = _rows(
            cursor,
            """with bounds as (
                   select min(week_start) as minimum_week, max(week_start) as maximum_week
                   from private_market_trends.discovery_source_runs
                   where sampling_frame_id = %s
               ), expected as (
                   select generate_series(minimum_week, maximum_week, interval '7 days')::date
                       as week_start
                   from bounds where minimum_week is not null
               )
               select expected.week_start::text
               from expected
               left join private_market_trends.discovery_source_runs runs
                 on runs.week_start = expected.week_start
                and runs.sampling_frame_id = %s
               where runs.run_id is null
               order by expected.week_start""",
            (sampling_frame_id, sampling_frame_id),
        )
        duplicate_run_weeks = _rows(
            cursor,
            """select week_start::text, count(*)::int as immutable_run_count,
                      array_agg(run_id order by created_at) as run_ids
               from private_market_trends.discovery_source_runs
               where sampling_frame_id = %s
               group by week_start having count(*) > 1
               order by week_start""",
            (sampling_frame_id,),
        )
        metrics = _rows(
            cursor,
            """select count(*)::int as metric_count,
                      count(*) filter (where unique_document_count = 0)::int
                          as zero_mention_metric_count,
                      count(distinct candidate_id)::int as candidate_count,
                      count(distinct week_start)::int as distinct_week_count,
                      min(sampling_completeness) as minimum_completeness
               from private_market_trends.candidate_weekly_metrics
               where sampling_frame_id = %s""",
            (sampling_frame_id,),
        )[0]
        candidate_history = _rows(
            cursor,
            """select candidate_id, count(*)::int as metric_weeks,
                      count(*) filter (where unique_document_count = 0)::int as zero_weeks,
                      sum(unique_document_count)::int as unique_document_total
               from private_market_trends.candidate_weekly_metrics
               where sampling_frame_id = %s
               group by candidate_id
               order by metric_weeks desc, candidate_id""",
            (sampling_frame_id,),
        )
        rls_tables = _rows(
            cursor,
            """select tablename, rowsecurity
               from pg_tables where schemaname = 'private_market_trends'
               order by tablename""",
        )
        policies = _rows(
            cursor,
            """select schemaname, tablename, policyname, cmd, roles
               from pg_policies
               where schemaname in ('private_market_trends', 'public')
                 and (tablename like 'discovery%%' or tablename like 'candidate%%')
               order by schemaname, tablename, policyname""",
        )
        client_private_grants = _rows(
            cursor,
            """select grantee, table_schema, table_name, privilege_type
               from information_schema.table_privileges
               where grantee in ('anon', 'authenticated')
                 and table_schema = 'private_market_trends'
               order by grantee, table_name, privilege_type""",
        )
        serving_views = _rows(
            cursor,
            """select c.relname as view_name, c.reloptions,
                      has_table_privilege('anon', c.oid, 'select') as anon_select,
                      has_table_privilege('authenticated', c.oid, 'select')
                          as authenticated_select
               from pg_class c
               join pg_namespace n on n.oid = c.relnamespace
               where n.nspname = 'public'
                 and c.relname in (
                     'trend_discovery_latest_api', 'trend_discovery_history_api'
                 )
               order by c.relname""",
        )
    return {
        "sampling_frame_id": sampling_frame_id,
        "source_runs": source_runs,
        "missing_weeks": missing_weeks,
        "duplicate_run_weeks": duplicate_run_weeks,
        "metrics": metrics,
        "candidate_history": candidate_history,
        "rls": {
            "all_private_tables_enabled": all(row["rowsecurity"] for row in rls_tables),
            "tables": rls_tables,
            "policies": policies,
            "client_private_grants": client_private_grants,
            "serving_views": serving_views,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sampling-frame-id", default=DEFAULT_FRAME)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    payload = audit_production(get_settings().supabase_db_url, args.sampling_frame_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
