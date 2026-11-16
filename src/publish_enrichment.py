"""Transactionally publish a validated enrichment bundle to Supabase PostgreSQL."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import psycopg
from psycopg import sql

from src.config import Settings, get_settings
from src.enrichment import ARTIFACTS, validate_enrichment_output
from src.publish_supabase import SupabasePublishError, validate_database_url
from src.snapshot import sha256_file

COPY_BATCH_SIZE = 10_000
TABLE_ORDER = (
    "ref_nta2020",
    "ref_census_tract_nta2020",
    "fact_acs_tract",
    "bridge_restaurant_nta2020",
    "dining_out_locations",
    "restaurant_dining_out_matches",
    "mart_nta_restaurant_kpi",
)
COUNT_COLUMNS = {
    "ref_nta2020": "nta_rows",
    "ref_census_tract_nta2020": "crosswalk_rows",
    "fact_acs_tract": "acs_rows",
    "bridge_restaurant_nta2020": "restaurant_bridge_rows",
    "dining_out_locations": "dining_out_rows",
    "restaurant_dining_out_matches": "dining_match_rows",
    "mart_nta_restaurant_kpi": "nta_kpi_rows",
}


@dataclass(frozen=True)
class EnrichmentPublishResult:
    enrichment_id: str
    restaurant_snapshot_id: str
    status: str
    already_published: bool
    counts: dict[str, int]
    integrity: dict[str, int]
    loaded_at_utc: str

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def _table(name: str) -> sql.Identifier:
    return sql.Identifier("public", name)


def _copy_parquet(
    cursor: psycopg.Cursor[Any],
    connection: duckdb.DuckDBPyConnection,
    *,
    table: str,
    parquet_path: Path,
) -> int:
    columns = ARTIFACTS[table]
    escaped_path = str(parquet_path.resolve()).replace("'", "''")
    projection = ", ".join(columns)
    source = connection.execute(f"select {projection} from read_parquet('{escaped_path}')")
    statement = sql.SQL("copy {} ({}) from stdin").format(
        _table(table),
        sql.SQL(", ").join(sql.Identifier(column) for column in columns),
    )
    copied = 0
    with cursor.copy(statement) as copy:
        while rows := source.fetchmany(COPY_BATCH_SIZE):
            for row in rows:
                copy.write_row(row)
            copied += len(rows)
    return copied


def _counts(cursor: psycopg.Cursor[Any], enrichment_id: str) -> dict[str, int]:
    result: dict[str, int] = {}
    for table in TABLE_ORDER:
        cursor.execute(
            sql.SQL("select count(*) from {} where enrichment_id = %s").format(_table(table)),
            (enrichment_id,),
        )
        result[table] = int(cursor.fetchone()[0])
    return result


def _integrity(cursor: psycopg.Cursor[Any], enrichment_id: str) -> dict[str, int]:
    cursor.execute(
        """
        select
            (
                select count(*)
                from public.bridge_restaurant_nta2020 b
                left join public.restaurants r
                  on r.snapshot_id = b.restaurant_snapshot_id and r.camis = b.camis
                where b.enrichment_id = %s and r.camis is null
            ),
            (
                select count(*)
                from public.ref_census_tract_nta2020 c
                left join public.ref_nta2020 n
                  on n.enrichment_id = c.enrichment_id and n.nta_code = c.nta_code
                where c.enrichment_id = %s and n.nta_code is null
            ),
            (
                select count(*)
                from public.restaurant_dining_out_matches m
                left join public.dining_out_locations d
                  on d.enrichment_id = m.enrichment_id
                 and d.location_id = m.location_id
                where m.enrichment_id = %s and d.location_id is null
            ),
            (
                select count(*)
                from public.mart_nta_restaurant_kpi k
                left join public.ref_nta2020 n
                  on n.enrichment_id = k.enrichment_id and n.nta_code = k.nta_code
                where k.enrichment_id = %s and n.nta_code is null
            )
        """,
        (enrichment_id, enrichment_id, enrichment_id, enrichment_id),
    )
    values = cursor.fetchone()
    return {
        "orphan_restaurant_bridge_rows": int(values[0]),
        "orphan_crosswalk_rows": int(values[1]),
        "orphan_dining_matches": int(values[2]),
        "orphan_kpi_rows": int(values[3]),
    }


def _timestamp_text(value: Any) -> str:
    return value.isoformat() if isinstance(value, datetime) else str(value)


def find_latest_enrichment_output(root: Path) -> Path:
    candidates = sorted(
        path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")
    )
    if not candidates:
        raise FileNotFoundError(f"No enrichment output found under {root}")
    return candidates[-1]


def publish_enrichment_output(
    output_dir: Path,
    *,
    database_url: str,
) -> EnrichmentPublishResult:
    """Publish all artifacts and the load marker in one PostgreSQL transaction."""

    manifest = validate_enrichment_output(output_dir)
    enrichment_id = manifest["enrichment_id"]
    restaurant_snapshot_id = manifest["restaurant_snapshot_id"]
    status = (
        "full_analytics_ready" if manifest["full_analytics_ready"] else "geography_dining_ready"
    )
    expected_counts = {
        table: int(manifest["artifacts"][table]["row_count"]) for table in TABLE_ORDER
    }
    source_manifest_hash = manifest["source_manifest_sha256"]
    enrichment_manifest_hash = sha256_file(output_dir / "enrichment_manifest.json")

    duckdb_connection = duckdb.connect()
    try:
        with psycopg.connect(
            validate_database_url(database_url),
            autocommit=False,
            connect_timeout=15,
            application_name="nyc-restaurant-enrichment",
            prepare_threshold=None,
            sslmode="require",
        ) as postgres_connection:
            with postgres_connection.cursor() as cursor:
                cursor.execute("set local lock_timeout = '10s'")
                cursor.execute("set local statement_timeout = '15min'")
                cursor.execute(
                    """
                    select
                        restaurant_snapshot_id,
                        source_manifest_sha256,
                        enrichment_manifest_sha256,
                        status,
                        nta_rows,
                        crosswalk_rows,
                        acs_rows,
                        restaurant_bridge_rows,
                        dining_out_rows,
                        dining_match_rows,
                        nta_kpi_rows,
                        loaded_at_utc
                    from public.loaded_enrichments
                    where enrichment_id = %s
                    """,
                    (enrichment_id,),
                )
                existing = cursor.fetchone()
                expected_marker = (
                    restaurant_snapshot_id,
                    source_manifest_hash,
                    enrichment_manifest_hash,
                    status,
                    *(expected_counts[table] for table in TABLE_ORDER),
                )
                if existing is not None:
                    if tuple(existing[:-1]) != expected_marker:
                        raise SupabasePublishError(
                            "Enrichment is already published with different metadata"
                        )
                    actual_counts = _counts(cursor, enrichment_id)
                    integrity = _integrity(cursor, enrichment_id)
                    if actual_counts != expected_counts or any(integrity.values()):
                        raise SupabasePublishError(
                            "Existing enrichment failed count or integrity verification"
                        )
                    return EnrichmentPublishResult(
                        enrichment_id=enrichment_id,
                        restaurant_snapshot_id=restaurant_snapshot_id,
                        status=status,
                        already_published=True,
                        counts=actual_counts,
                        integrity=integrity,
                        loaded_at_utc=_timestamp_text(existing[-1]),
                    )

                preexisting = _counts(cursor, enrichment_id)
                if any(preexisting.values()):
                    raise SupabasePublishError(
                        f"Enrichment rows exist without a committed load marker: {preexisting}"
                    )
                copied = {
                    table: _copy_parquet(
                        cursor,
                        duckdb_connection,
                        table=table,
                        parquet_path=output_dir / manifest["artifacts"][table]["file_name"],
                    )
                    for table in TABLE_ORDER
                }
                if copied != expected_counts:
                    raise SupabasePublishError(
                        f"COPY row counts do not match artifacts: {copied} != {expected_counts}"
                    )
                actual_counts = _counts(cursor, enrichment_id)
                integrity = _integrity(cursor, enrichment_id)
                if actual_counts != expected_counts or any(integrity.values()):
                    raise SupabasePublishError(
                        "Published enrichment failed count or integrity verification"
                    )
                cursor.execute(
                    """
                    insert into public.loaded_enrichments (
                        enrichment_id,
                        restaurant_snapshot_id,
                        source_manifest_sha256,
                        enrichment_manifest_sha256,
                        acs_vintage,
                        status,
                        nta_rows,
                        crosswalk_rows,
                        acs_rows,
                        restaurant_bridge_rows,
                        dining_out_rows,
                        dining_match_rows,
                        nta_kpi_rows
                    ) values (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    ) returning loaded_at_utc
                    """,
                    (
                        enrichment_id,
                        restaurant_snapshot_id,
                        source_manifest_hash,
                        enrichment_manifest_hash,
                        2024 if manifest["full_analytics_ready"] else None,
                        status,
                        *(actual_counts[table] for table in TABLE_ORDER),
                    ),
                )
                loaded_at = cursor.fetchone()[0]
                return EnrichmentPublishResult(
                    enrichment_id=enrichment_id,
                    restaurant_snapshot_id=restaurant_snapshot_id,
                    status=status,
                    already_published=False,
                    counts=actual_counts,
                    integrity=integrity,
                    loaded_at_utc=_timestamp_text(loaded_at),
                )
    except (psycopg.Error, duckdb.Error, OSError) as exc:
        raise SupabasePublishError(f"Enrichment publication failed: {exc}") from exc
    finally:
        duckdb_connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/supabase_enrichment_publish_report.json"),
    )
    args = parser.parse_args()
    settings: Settings = get_settings()
    output_dir = args.output_dir or find_latest_enrichment_output(
        settings.enrichment_staging_data_dir
    )
    result = publish_enrichment_output(
        output_dir,
        database_url=validate_database_url(settings.supabase_db_url),
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(result.as_json(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result.as_json(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
