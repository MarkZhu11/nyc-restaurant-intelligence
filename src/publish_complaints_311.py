"""Publish a 311 complaint build to Supabase and refresh the neighborhood triage mart.

One transaction loads the run marker, complaints, and restaurant matches; a second refreshes
``mart_restaurant_risk_current`` (the ranked-neighborhood source). Re-running with the same
build is a no-op apart from the refresh.

Usage::

    python -m src.publish_complaints_311 \
        --build data/enrichment/staging/complaints_311/<run>__<snapshot_id>
    python -m src.publish_complaints_311 --refresh-only
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import duckdb
import psycopg
from psycopg import sql

from src.config import get_settings
from src.publish_supabase import SupabasePublishError, validate_database_url

COPY_BATCH_SIZE = 10_000
COMPLAINT_COLUMNS = (
    "unique_key",
    "created_date",
    "created_day",
    "closed_date",
    "complaint_type",
    "descriptor",
    "category",
    "location_type",
    "incident_address",
    "incident_zip",
    "bbl",
    "latitude",
    "longitude",
    "status",
    "resolution_description",
)
MATCH_COLUMNS = ("unique_key", "camis", "match_method", "candidate_count")


def _copy(
    cursor: psycopg.Cursor[Any],
    duck: duckdb.DuckDBPyConnection,
    *,
    table: str,
    parquet: Path,
    columns: tuple[str, ...],
    run_id: str,
) -> int:
    escaped = str(parquet.resolve()).replace("'", "''")
    source = duck.execute(f"select {', '.join(columns)} from read_parquet('{escaped}')")
    statement = sql.SQL("copy {} ({}) from stdin").format(
        sql.Identifier("public", table),
        sql.SQL(", ").join(sql.Identifier(c) for c in ("complaint_run_id", *columns)),
    )
    copied = 0
    with cursor.copy(statement) as copy:
        while rows := source.fetchmany(COPY_BATCH_SIZE):
            for row in rows:
                copy.write_row((run_id, *row))
            copied += len(rows)
    return copied


def _connect(database_url: str) -> psycopg.Connection[Any]:
    return psycopg.connect(
        validate_database_url(database_url),
        autocommit=False,
        connect_timeout=15,
        application_name="nyc-restaurant-311",
        prepare_threshold=None,
        sslmode="require",
    )


def publish_build(build_dir: Path, raw_dir: Path, *, database_url: str) -> dict[str, Any]:
    report = json.loads((build_dir / "match_report.json").read_text())
    raw_metadata = json.loads((raw_dir / "metadata.json").read_text())
    run_id = build_dir.name
    duck = duckdb.connect()
    complaint_rows = duck.execute(
        f"select count(*) from read_parquet('{(build_dir / 'complaints_311.parquet').as_posix()}')"
    ).fetchone()[0]
    match_rows = duck.execute(
        "select count(*) from read_parquet("
        f"'{(build_dir / 'restaurant_311_matches.parquet').as_posix()}')"
    ).fetchone()[0]
    with _connect(database_url) as connection, connection.cursor() as cursor:
        cursor.execute("set local lock_timeout = '10s'")
        cursor.execute("set local statement_timeout = '15min'")
        cursor.execute(
            "select complaint_rows, match_rows from public.loaded_complaint_runs "
            "where complaint_run_id = %s",
            (run_id,),
        )
        existing = cursor.fetchone()
        if existing is not None:
            if tuple(existing) != (complaint_rows, match_rows):
                raise SupabasePublishError("311 run already published with different counts")
            return {"complaint_run_id": run_id, "already_published": True}
        cursor.execute(
            "insert into public.loaded_complaint_runs (complaint_run_id, raw_run_id, "
            "restaurant_snapshot_id, methodology_version, window_start, window_end_exclusive, "
            "complaint_rows, match_rows, match_report, raw_sha256) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                run_id,
                report["raw_run_id"],
                report["restaurant_snapshot_id"],
                report["methodology_version"],
                report["window_start"],
                report["window_end_exclusive"],
                complaint_rows,
                match_rows,
                json.dumps(report, default=str),
                raw_metadata["sha256"],
            ),
        )
        copied_complaints = _copy(
            cursor,
            duck,
            table="complaints_311",
            parquet=build_dir / "complaints_311.parquet",
            columns=COMPLAINT_COLUMNS,
            run_id=run_id,
        )
        copied_matches = _copy(
            cursor,
            duck,
            table="restaurant_311_matches",
            parquet=build_dir / "restaurant_311_matches.parquet",
            columns=MATCH_COLUMNS,
            run_id=run_id,
        )
        if (copied_complaints, copied_matches) != (complaint_rows, match_rows):
            raise SupabasePublishError("311 copy counts do not match the build")
        connection.commit()
    return {
        "complaint_run_id": run_id,
        "already_published": False,
        "complaint_rows": copied_complaints,
        "match_rows": copied_matches,
    }


def refresh_triage_mart(*, database_url: str) -> int:
    with _connect(database_url) as connection, connection.cursor() as cursor:
        cursor.execute("set local statement_timeout = '15min'")
        cursor.execute("select public.refresh_restaurant_risk_current()")
        refreshed = int(cursor.fetchone()[0])
        connection.commit()
    return refreshed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--raw", type=Path, help="raw run dir; default derived from --build")
    parser.add_argument("--refresh-only", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    result: dict[str, Any] = {}
    if not args.refresh_only:
        if args.build is None:
            raise SystemExit("--build is required unless --refresh-only")
        raw_dir = args.raw or (
            settings.enrichment_raw_data_dir / "complaints_311" / args.build.name.split("__")[0]
        )
        result["publish"] = publish_build(
            args.build, raw_dir, database_url=settings.supabase_db_url or ""
        )
    result["refreshed_restaurants"] = refresh_triage_mart(
        database_url=settings.supabase_db_url or ""
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
