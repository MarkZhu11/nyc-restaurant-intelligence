"""Publish one validated Transform snapshot to Supabase PostgreSQL."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import duckdb
import psycopg
from psycopg import sql

from src.config import Settings, get_settings
from src.load import (
    CORE_TABLES,
    ValidatedTransform,
    find_latest_transform_output,
    validate_transform_output,
)

SUPABASE_SCHEMA = "public"
COPY_BATCH_SIZE = 10_000
TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "restaurants": (
        "snapshot_id",
        "camis",
        "dba",
        "boro",
        "building",
        "street",
        "zipcode",
        "phone",
        "cuisine_description",
        "latitude",
        "longitude",
        "community_board",
        "council_district",
        "census_tract",
        "bin",
        "bbl",
        "nta",
        "location_wkt",
        "record_date",
        "not_yet_inspected",
        "has_data_quality_warning",
        "source_row_count",
    ),
    "inspections": (
        "snapshot_id",
        "inspection_id",
        "camis",
        "inspection_date",
        "inspection_type",
        "action",
        "score",
        "grade",
        "grade_date",
        "record_date",
        "inspection_status",
        "has_violations",
        "missing_violation_code",
        "has_data_quality_warning",
        "source_row_count",
    ),
    "violations": (
        "snapshot_id",
        "violation_id",
        "inspection_id",
        "violation_code",
        "violation_description",
        "critical_flag",
        "source_row_hash",
        "source_row_count",
        "is_exact_duplicate_group",
        "has_data_quality_warning",
    ),
}


class SupabasePublishError(RuntimeError):
    """Raised when a validated snapshot cannot be safely published."""


@dataclass(frozen=True)
class SupabasePublishResult:
    snapshot_id: str
    transform_fingerprint: str
    already_published: bool
    restaurants_rows: int
    inspections_rows: int
    violations_rows: int
    integrity: dict[str, int]
    loaded_at_utc: str

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def validate_database_url(value: str | None) -> str:
    """Return a usable PostgreSQL URL without ever including it in an error."""

    if not value:
        raise SupabasePublishError(
            "SUPABASE_DB_URL is missing; copy a connection string from the "
            "Supabase Connect dialog into the ignored local .env file"
        )
    parsed = urlsplit(value)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname:
        raise SupabasePublishError("SUPABASE_DB_URL must be a PostgreSQL connection string")
    return value


def _table(schema: str, name: str) -> sql.Identifier:
    return sql.Identifier(schema, name)


def _snapshot_counts(cursor: psycopg.Cursor[Any], snapshot_id: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in CORE_TABLES:
        cursor.execute(
            sql.SQL("select count(*) from {} where snapshot_id = %s").format(
                _table(SUPABASE_SCHEMA, table)
            ),
            (snapshot_id,),
        )
        counts[table] = int(cursor.fetchone()[0])
    return counts


def _integrity_metrics(cursor: psycopg.Cursor[Any], snapshot_id: str) -> dict[str, int]:
    queries = {
        "restaurant_primary_key_duplicates": """
            select count(*) from (
                select snapshot_id, camis
                from public.restaurants where snapshot_id = %s
                group by snapshot_id, camis having count(*) > 1
            ) duplicates
        """,
        "inspection_primary_key_duplicates": """
            select count(*) from (
                select snapshot_id, inspection_id
                from public.inspections where snapshot_id = %s
                group by snapshot_id, inspection_id having count(*) > 1
            ) duplicates
        """,
        "inspection_candidate_key_duplicates": """
            select count(*) from (
                select snapshot_id, camis, inspection_date, inspection_type
                from public.inspections where snapshot_id = %s
                group by snapshot_id, camis, inspection_date, inspection_type
                having count(*) > 1
            ) duplicates
        """,
        "violation_primary_key_duplicates": """
            select count(*) from (
                select snapshot_id, violation_id
                from public.violations where snapshot_id = %s
                group by snapshot_id, violation_id having count(*) > 1
            ) duplicates
        """,
        "violation_candidate_key_duplicates": """
            select count(*) from (
                select snapshot_id, inspection_id, violation_code
                from public.violations where snapshot_id = %s
                group by snapshot_id, inspection_id, violation_code
                having count(*) > 1
            ) duplicates
        """,
        "orphan_inspections": """
            select count(*)
            from public.inspections i
            left join public.restaurants r
              on r.snapshot_id = i.snapshot_id and r.camis = i.camis
            where i.snapshot_id = %s and r.camis is null
        """,
        "orphan_violations": """
            select count(*)
            from public.violations v
            left join public.inspections i
              on i.snapshot_id = v.snapshot_id
             and i.inspection_id = v.inspection_id
            where v.snapshot_id = %s and i.inspection_id is null
        """,
    }
    metrics: dict[str, int] = {}
    for name, query in queries.items():
        cursor.execute(query, (snapshot_id,))
        metrics[name] = int(cursor.fetchone()[0])
    return metrics


def _validate_published_snapshot(
    cursor: psycopg.Cursor[Any], validated: ValidatedTransform
) -> tuple[dict[str, int], dict[str, int]]:
    counts = _snapshot_counts(cursor, validated.snapshot_id)
    expected = {
        "restaurants": int(validated.reconciliation["counts"]["restaurants"]),
        "inspections": int(validated.reconciliation["counts"]["inspections"]),
        "violations": int(validated.reconciliation["counts"]["violations"]),
    }
    if counts != expected:
        raise SupabasePublishError(
            f"Published row counts do not match Transform output: {counts} != {expected}"
        )
    integrity = _integrity_metrics(cursor, validated.snapshot_id)
    failures = {name: value for name, value in integrity.items() if value != 0}
    if failures:
        raise SupabasePublishError(f"Published snapshot failed integrity checks: {failures}")
    return counts, integrity


def _copy_parquet(
    cursor: psycopg.Cursor[Any],
    duckdb_connection: duckdb.DuckDBPyConnection,
    *,
    table: str,
    parquet_path: Path,
) -> int:
    columns = TABLE_COLUMNS[table]
    escaped_path = str(parquet_path.resolve()).replace("'", "''")
    projection = ", ".join(columns)
    source = duckdb_connection.execute(f"select {projection} from read_parquet('{escaped_path}')")
    copy_statement = sql.SQL("copy {} ({}) from stdin").format(
        _table(SUPABASE_SCHEMA, table),
        sql.SQL(", ").join(sql.Identifier(column) for column in columns),
    )
    copied = 0
    with cursor.copy(copy_statement) as copy:
        while rows := source.fetchmany(COPY_BATCH_SIZE):
            for row in rows:
                copy.write_row(row)
            copied += len(rows)
    return copied


def _timestamp_text(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def publish_transform_output(
    transform_dir: Path,
    *,
    database_url: str,
) -> SupabasePublishResult:
    """Transactionally publish one validated snapshot or verify an existing load."""

    validated = validate_transform_output(transform_dir)
    safe_database_url = validate_database_url(database_url)
    duckdb_connection = duckdb.connect()
    try:
        with psycopg.connect(
            safe_database_url,
            autocommit=False,
            connect_timeout=15,
            application_name="nyc-restaurant-intelligence",
            prepare_threshold=None,
            sslmode="require",
        ) as postgres_connection:
            with postgres_connection.cursor() as cursor:
                cursor.execute("set local lock_timeout = '10s'")
                cursor.execute("set local statement_timeout = '15min'")
                cursor.execute(
                    """
                    select
                        source_sha256,
                        transform_version,
                        transform_fingerprint,
                        restaurants_rows,
                        inspections_rows,
                        violations_rows,
                        loaded_at_utc
                    from public.loaded_snapshots
                    where snapshot_id = %s
                    """,
                    (validated.snapshot_id,),
                )
                existing = cursor.fetchone()
                if existing is not None:
                    expected_metadata = (
                        validated.source_sha256,
                        validated.transform_version,
                        validated.transform_fingerprint,
                        int(validated.reconciliation["counts"]["restaurants"]),
                        int(validated.reconciliation["counts"]["inspections"]),
                        int(validated.reconciliation["counts"]["violations"]),
                    )
                    actual_metadata = (
                        existing[0],
                        int(existing[1]),
                        existing[2],
                        int(existing[3]),
                        int(existing[4]),
                        int(existing[5]),
                    )
                    if actual_metadata != expected_metadata:
                        raise SupabasePublishError(
                            "Snapshot is already published with different source, "
                            "artifacts, or row counts"
                        )
                    counts, integrity = _validate_published_snapshot(cursor, validated)
                    return SupabasePublishResult(
                        snapshot_id=validated.snapshot_id,
                        transform_fingerprint=validated.transform_fingerprint,
                        already_published=True,
                        restaurants_rows=counts["restaurants"],
                        inspections_rows=counts["inspections"],
                        violations_rows=counts["violations"],
                        integrity=integrity,
                        loaded_at_utc=_timestamp_text(existing[6]),
                    )

                preexisting_counts = _snapshot_counts(cursor, validated.snapshot_id)
                if any(preexisting_counts.values()):
                    raise SupabasePublishError(
                        "Business rows exist for the snapshot without a committed load marker: "
                        f"{preexisting_counts}"
                    )

                copied_counts = {
                    table: _copy_parquet(
                        cursor,
                        duckdb_connection,
                        table=table,
                        parquet_path=validated.artifacts[f"{table}.parquet"],
                    )
                    for table in CORE_TABLES
                }
                expected_counts = {
                    table: int(validated.reconciliation["counts"][table]) for table in CORE_TABLES
                }
                if copied_counts != expected_counts:
                    raise SupabasePublishError(
                        f"COPY row counts do not match Transform output: "
                        f"{copied_counts} != {expected_counts}"
                    )

                counts, integrity = _validate_published_snapshot(cursor, validated)
                cursor.execute(
                    """
                    insert into public.loaded_snapshots (
                        snapshot_id,
                        source_sha256,
                        transform_version,
                        transform_fingerprint,
                        transform_manifest_sha256,
                        restaurants_rows,
                        inspections_rows,
                        violations_rows
                    ) values (%s, %s, %s, %s, %s, %s, %s, %s)
                    returning loaded_at_utc
                    """,
                    (
                        validated.snapshot_id,
                        validated.source_sha256,
                        validated.transform_version,
                        validated.transform_fingerprint,
                        validated.transform_manifest_sha256,
                        counts["restaurants"],
                        counts["inspections"],
                        counts["violations"],
                    ),
                )
                loaded_at = cursor.fetchone()[0]
                return SupabasePublishResult(
                    snapshot_id=validated.snapshot_id,
                    transform_fingerprint=validated.transform_fingerprint,
                    already_published=False,
                    restaurants_rows=counts["restaurants"],
                    inspections_rows=counts["inspections"],
                    violations_rows=counts["violations"],
                    integrity=integrity,
                    loaded_at_utc=_timestamp_text(loaded_at),
                )
    except (psycopg.Error, duckdb.Error, OSError) as exc:
        raise SupabasePublishError(f"Supabase publication failed: {exc}") from exc
    finally:
        duckdb_connection.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transform-dir", type=Path, default=None)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/supabase_publish_report.json"),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings: Settings = get_settings()
    transform_dir = args.transform_dir or find_latest_transform_output(settings.staging_data_dir)
    result = publish_transform_output(
        transform_dir,
        database_url=validate_database_url(settings.supabase_db_url),
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(result.as_json(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Snapshot: {result.snapshot_id}")
    print(f"Already published: {result.already_published}")
    print(
        "Rows: "
        f"{result.restaurants_rows} restaurants, "
        f"{result.inspections_rows} inspections, "
        f"{result.violations_rows} violations"
    )


if __name__ == "__main__":
    main()
