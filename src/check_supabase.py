"""Run a credential-safe, read-only Supabase PostgreSQL health check."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import psycopg

from src.config import get_settings
from src.publish_supabase import validate_database_url

TABLES = ("inspections", "loaded_snapshots", "restaurants", "violations")
SCHEMA_SQL = Path(__file__).resolve().parents[1] / "sql" / "030_create_supabase_schema.sql"
EXPECTED_COLUMNS = {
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
    "loaded_snapshots": (
        "snapshot_id",
        "source_sha256",
        "transform_version",
        "transform_fingerprint",
        "transform_manifest_sha256",
        "restaurants_rows",
        "inspections_rows",
        "violations_rows",
        "loaded_at_utc",
    ),
}


def _expected_schema_objects() -> tuple[set[str], set[str]]:
    schema = SCHEMA_SQL.read_text(encoding="utf-8").lower()
    constraints = set(re.findall(r"\bconstraint\s+([a-z][a-z0-9_]*)", schema))
    constraints.update({"loaded_snapshots_pkey", "loaded_snapshots_transform_fingerprint_key"})
    indexes = set(re.findall(r"\bcreate index if not exists\s+([a-z][a-z0-9_]*)", schema))
    return constraints, indexes


def check_supabase(database_url: str) -> dict[str, Any]:
    """Return safe connection, row-count, RLS, and referential-integrity facts."""

    with psycopg.connect(
        validate_database_url(database_url),
        connect_timeout=15,
        application_name="nyc-restaurant-intelligence-check",
        prepare_threshold=None,
        sslmode="require",
    ) as connection:
        connection.execute("set transaction read only")
        server_version = connection.execute("select current_setting('server_version')").fetchone()[
            0
        ]
        counts = connection.execute(
            """
            select
                (select count(*) from public.restaurants),
                (select count(*) from public.inspections),
                (select count(*) from public.violations),
                (select count(*) from public.loaded_snapshots)
            """
        ).fetchone()
        rls_rows = connection.execute(
            """
            select relname, relrowsecurity
            from pg_class
            where relnamespace = 'public'::regnamespace
              and relname = any(%s)
            order by relname
            """,
            (list(TABLES),),
        ).fetchall()
        column_rows = connection.execute(
            """
            select table_name, array_agg(column_name::text order by ordinal_position)
            from information_schema.columns
            where table_schema = 'public' and table_name = any(%s)
            group by table_name
            order by table_name
            """,
            (list(TABLES),),
        ).fetchall()
        constraint_rows = connection.execute(
            """
            select con.conname
            from pg_constraint con
            join pg_class rel on rel.oid = con.conrelid
            where rel.relnamespace = 'public'::regnamespace
              and rel.relname = any(%s)
            order by con.conname
            """,
            (list(TABLES),),
        ).fetchall()
        index_rows = connection.execute(
            """
            select indexname
            from pg_indexes
            where schemaname = 'public' and tablename = any(%s)
            order by indexname
            """,
            (list(TABLES),),
        ).fetchall()
        public_privileges = connection.execute(
            """
            select count(*)
            from information_schema.role_table_grants
            where table_schema = 'public'
              and table_name = any(%s)
              and grantee in ('anon', 'authenticated')
            """,
            (list(TABLES),),
        ).fetchone()[0]
        integrity = connection.execute(
            """
            select
                (
                    select count(*)
                    from public.inspections i
                    left join public.restaurants r
                      on r.snapshot_id = i.snapshot_id and r.camis = i.camis
                    where r.camis is null
                ),
                (
                    select count(*)
                    from public.violations v
                    left join public.inspections i
                      on i.snapshot_id = v.snapshot_id
                     and i.inspection_id = v.inspection_id
                    where i.inspection_id is null
                )
            """
        ).fetchone()
        connection.rollback()

    expected_constraints, expected_indexes = _expected_schema_objects()
    actual_columns = {table: tuple(columns) for table, columns in column_rows}
    actual_constraints = {row[0] for row in constraint_rows}
    actual_indexes = {row[0] for row in index_rows}
    report = {
        "connected": True,
        "server_version": server_version,
        "counts": {
            "restaurants": counts[0],
            "inspections": counts[1],
            "violations": counts[2],
            "loaded_snapshots": counts[3],
        },
        "rls": {name: enabled for name, enabled in rls_rows},
        "schema": {
            "columns_match": actual_columns == EXPECTED_COLUMNS,
            "constraints_match": actual_constraints == expected_constraints,
            "required_indexes_present": expected_indexes <= actual_indexes,
            "anon_authenticated_privileges": public_privileges,
        },
        "integrity": {
            "orphan_inspections": integrity[0],
            "orphan_violations": integrity[1],
        },
    }
    expected_rls = set(TABLES)
    if set(report["rls"]) != expected_rls or not all(report["rls"].values()):
        raise RuntimeError("Supabase RLS check failed")
    if not all(
        (
            report["schema"]["columns_match"],
            report["schema"]["constraints_match"],
            report["schema"]["required_indexes_present"],
            report["schema"]["anon_authenticated_privileges"] == 0,
        )
    ):
        raise RuntimeError(f"Supabase schema check failed: {report['schema']}")
    if any(report["integrity"].values()):
        raise RuntimeError("Supabase referential-integrity check failed")
    return report


def main() -> None:
    settings = get_settings()
    try:
        report = check_supabase(validate_database_url(settings.supabase_db_url))
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    except psycopg.Error as exc:
        raise SystemExit(f"Supabase read-only check failed: {type(exc).__name__}") from None
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
