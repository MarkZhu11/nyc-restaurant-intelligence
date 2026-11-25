"""Outdoor Dining Opportunity Analyzer v1: run the production views on a local snapshot.

The analysis logic lives in one place, the Supabase migration
``supabase/migrations/20261124230000_outdoor_dining_opportunity.sql``. This module
does not reimplement it. It starts a throwaway embedded PostgreSQL (``pgserver``),
applies every migration, loads one validated transform snapshot and its enrichment
bundle, and reads the same ``api_outdoor_dining_*`` views the Edge Function serves.
It then checks the counts against ``mart_nta_restaurant_kpi`` and writes a summary.

Usage::

    python -m src.outdoor_dining_opportunity \
        --snapshot data/staging/<snapshot_id> \
        --enrichment data/enrichment/staging/<enrichment_id>
"""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import psycopg
from psycopg import sql

from src.enrichment import ACS_VINTAGE, validate_enrichment_output
from src.load import validate_transform_output
from src.publish_enrichment import ARTIFACTS as ENRICHMENT_COLUMNS
from src.publish_supabase import TABLE_COLUMNS as CORE_COLUMNS
from src.snapshot import sha256_file

ROOT = Path(__file__).parents[1]
MIGRATIONS = ROOT / "supabase" / "migrations"
REPORT_PATH = ROOT / "reports" / "outdoor_dining_opportunity_v1.json"
CSV_DIR = ROOT / "output" / "outdoor_dining"
COPY_BATCH_SIZE = 10_000
TOP_NTAS = 15
TOP_CANDIDATES_PER_NTA = 10
ENRICHMENT_TABLES = (
    "ref_nta2020",
    "bridge_restaurant_nta2020",
    "dining_out_locations",
    "restaurant_dining_out_matches",
    "mart_nta_restaurant_kpi",
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _copy(
    cursor: psycopg.Cursor[Any],
    duck: duckdb.DuckDBPyConnection,
    table: str,
    columns: tuple[str, ...],
    path: Path,
) -> int:
    escaped = str(path.resolve()).replace("'", "''")
    source = duck.execute(f"select {', '.join(columns)} from read_parquet('{escaped}')")
    statement = sql.SQL("copy {} ({}) from stdin").format(
        sql.Identifier("public", table),
        sql.SQL(", ").join(sql.Identifier(column) for column in columns),
    )
    copied = 0
    with cursor.copy(statement) as copy:
        while rows := source.fetchmany(COPY_BATCH_SIZE):
            for row in rows:
                copy.write_row(row)
            copied += len(rows)
    return copied


def load_local_database(uri: str, snapshot_dir: Path, enrichment_dir: Path) -> dict[str, Any]:
    """Apply all migrations and load the tables the outdoor views read."""

    transform = validate_transform_output(snapshot_dir)
    manifest = validate_enrichment_output(enrichment_dir)
    if manifest["restaurant_snapshot_id"] != transform.snapshot_id:
        raise ValueError("Enrichment bundle was built from a different restaurant snapshot")

    counts: dict[str, int] = {}
    duck = duckdb.connect()
    try:
        with psycopg.connect(uri, autocommit=True) as connection:
            for role in ("anon", "authenticated", "service_role"):
                connection.execute(
                    f"do $$ begin create role {role}; "
                    "exception when duplicate_object then null; end $$"
                )
            for migration in sorted(MIGRATIONS.glob("*.sql")):
                connection.execute(migration.read_text(encoding="utf-8"))
        with psycopg.connect(uri, autocommit=False) as connection:
            with connection.cursor() as cursor:
                # Foreign keys were validated upstream; violations are not needed here.
                cursor.execute("set session_replication_role = replica")
                for table in ("restaurants", "inspections"):
                    counts[table] = _copy(
                        cursor,
                        duck,
                        table,
                        CORE_COLUMNS[table],
                        transform.artifacts[f"{table}.parquet"],
                    )
                for table in ENRICHMENT_TABLES:
                    file_name = manifest["artifacts"][table]["file_name"]
                    counts[table] = _copy(
                        cursor,
                        duck,
                        table,
                        ENRICHMENT_COLUMNS[table],
                        enrichment_dir / file_name,
                    )
                cursor.execute(
                    "insert into public.loaded_snapshots (snapshot_id, source_sha256, "
                    "transform_version, transform_fingerprint, transform_manifest_sha256, "
                    "restaurants_rows, inspections_rows, violations_rows) "
                    "values (%s, %s, %s, %s, %s, %s, %s, 0)",
                    (
                        transform.snapshot_id,
                        transform.source_sha256,
                        transform.transform_version,
                        transform.transform_fingerprint,
                        transform.transform_manifest_sha256,
                        counts["restaurants"],
                        counts["inspections"],
                    ),
                )
                cursor.execute(
                    "insert into public.loaded_enrichments (enrichment_id, "
                    "restaurant_snapshot_id, source_manifest_sha256, "
                    "enrichment_manifest_sha256, acs_vintage, status, nta_rows, crosswalk_rows, "
                    "acs_rows, restaurant_bridge_rows, dining_out_rows, dining_match_rows, "
                    "nta_kpi_rows) values (%s, %s, %s, %s, %s, %s, %s, 0, 0, %s, %s, %s, %s)",
                    (
                        manifest["enrichment_id"],
                        transform.snapshot_id,
                        manifest["source_manifest_sha256"],
                        sha256_file(enrichment_dir / "enrichment_manifest.json"),
                        ACS_VINTAGE if manifest.get("acs_loaded") else None,
                        "full_analytics_ready"
                        if manifest.get("full_analytics_ready")
                        else "geography_dining_ready",
                        counts["ref_nta2020"],
                        counts["bridge_restaurant_nta2020"],
                        counts["dining_out_locations"],
                        counts["restaurant_dining_out_matches"],
                        counts["mart_nta_restaurant_kpi"],
                    ),
                )
                cursor.execute("set session_replication_role = origin")
                cursor.execute("analyze")
            connection.commit()
    finally:
        duck.close()
    return {
        "snapshot_id": transform.snapshot_id,
        "enrichment_id": manifest["enrichment_id"],
        "transform_manifest_sha256": transform.transform_manifest_sha256,
        "enrichment_manifest_sha256": sha256_file(enrichment_dir / "enrichment_manifest.json"),
        "loaded_rows": counts,
    }


def _query(connection: psycopg.Connection[Any], query: str) -> list[dict[str, Any]]:
    cursor = connection.execute(query)
    names = [column.name for column in cursor.description]
    return [
        {name: _jsonable(value) for name, value in zip(names, row, strict=True)}
        for row in cursor.fetchall()
    ]


def _write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        if not rows:
            handle.write("")
            return
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: json.dumps(value) if isinstance(value, (list, dict)) else value
                    for key, value in row.items()
                }
            )


def summarize(uri: str, provenance: dict[str, Any], csv_dir: Path) -> dict[str, Any]:
    with psycopg.connect(uri) as connection:
        ntas = _query(
            connection,
            "select * from public.api_outdoor_dining_nta "
            "order by penetration desc, restaurant_count desc",
        )
        candidates = _query(
            connection,
            "select * from public.api_outdoor_dining_candidates "
            "where nta_penetration_tier = 'high' "
            "order by nta_code, adoption_score desc nulls last, possible_same_site, "
            "nearby_outdoor_count_250m desc, dba",
        )
        kpi = {
            row["nta_code"]: row
            for row in _query(
                connection,
                "select nta_code, restaurant_count, outdoor_restaurant_count "
                "from public.mart_nta_restaurant_kpi",
            )
        }
        # Latency of the two API reads on the largest NTA, as a serving sanity check.
        largest = max(ntas, key=lambda row: row["restaurant_count"])["nta_code"] if ntas else None
        timings: dict[str, float] = {}
        for name, query in (
            ("nta_view_ms", "select * from public.api_outdoor_dining_nta"),
            (
                "largest_nta_candidates_ms",
                f"select * from public.api_outdoor_dining_candidates where nta_code = '{largest}' "
                "order by adoption_score desc nulls last limit 200",
            ),
        ):
            started = time.perf_counter()
            connection.execute(query).fetchall()
            timings[name] = round((time.perf_counter() - started) * 1000, 1)
        timings["largest_nta"] = largest
        checks = _query(
            connection,
            "select check_id, label, applies_to, candidate_data_source, data_status "
            "from public.ref_outdoor_dining_compliance_checks order by display_order",
        )

    mismatches = [
        {
            "nta_code": row["nta_code"],
            "view": [row["restaurant_count"], row["outdoor_count"]],
            "mart": [
                kpi.get(row["nta_code"], {}).get("restaurant_count"),
                kpi.get(row["nta_code"], {}).get("outdoor_restaurant_count"),
            ],
        }
        for row in ntas
        if (
            kpi.get(row["nta_code"], {}).get("restaurant_count"),
            kpi.get(row["nta_code"], {}).get("outdoor_restaurant_count"),
        )
        != (row["restaurant_count"], row["outdoor_count"])
    ]

    tiers: dict[str, int] = {}
    for row in ntas:
        tiers[row["penetration_tier"]] = tiers.get(row["penetration_tier"], 0) + 1
    high = [row for row in ntas if row["penetration_tier"] == "high"]
    by_nta: dict[str, list[dict[str, Any]]] = {}
    for row in candidates:
        by_nta.setdefault(row["nta_code"], []).append(row)

    restaurant_total = sum(row["restaurant_count"] for row in ntas)
    outdoor_total = sum(row["outdoor_count"] for row in ntas)
    boroughs: dict[str, dict[str, Any]] = {}
    for row in ntas:
        entry = boroughs.setdefault(
            row["borough"] or "Unknown",
            {"restaurant_count": 0, "outdoor_count": 0, "high_ntas": 0},
        )
        entry["restaurant_count"] += row["restaurant_count"]
        entry["outdoor_count"] += row["outdoor_count"]
        entry["high_ntas"] += row["penetration_tier"] == "high"
    for entry in boroughs.values():
        entry["penetration"] = round(entry["outdoor_count"] / entry["restaurant_count"], 4)

    _write_csv(ntas, csv_dir / "nta_outdoor_penetration.csv")
    _write_csv(candidates, csv_dir / "candidates_high_penetration_ntas.csv")

    keep = (
        "camis",
        "dba",
        "address",
        "cuisine_description",
        "adoption_score",
        "adoption_band",
        "nearby_outdoor_count_250m",
        "nearest_outdoor_meters",
        "same_cuisine_nta_outdoor_share",
        "cuisine_city_outdoor_rate",
        "shared_address_venue",
        "possible_same_site",
        "compliance_status",
    )
    return {
        "generated_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "method": "supabase/migrations/20261124230000_outdoor_dining_opportunity.sql",
        "provenance": provenance,
        "data_as_of_date": ntas[0]["data_as_of_date"] if ntas else None,
        "serving_timings": timings,
        "city": {
            "nta_count": len(ntas),
            "restaurant_count": restaurant_total,
            "outdoor_count": outdoor_total,
            "penetration": round(outdoor_total / restaurant_total, 4) if restaurant_total else None,
            "tiers": tiers,
            "pending_review_count": sum(row["pending_review_count"] for row in ntas),
        },
        "boroughs": boroughs,
        "consistency_with_mart_nta_restaurant_kpi": {
            "ntas_compared": len(ntas),
            "mismatch_count": len(mismatches),
            "mismatches": mismatches[:20],
        },
        "high_penetration": {
            "nta_count": len(high),
            "restaurant_count": sum(row["restaurant_count"] for row in high),
            "outdoor_count": sum(row["outdoor_count"] for row in high),
            "candidate_count": len(candidates),
            "candidates_with_outdoor_peer_within_100m": sum(
                1 for row in candidates if row["nearby_outdoor_count_100m"] > 0
            ),
            "candidates_by_adoption_band": {
                band: sum(1 for row in candidates if row["adoption_band"] == band)
                for band in ("very_high", "high", "moderate", "low", "unavailable")
            },
            "flagged_possible_same_site": sum(1 for row in candidates if row["possible_same_site"]),
            "flagged_shared_address_venue": sum(
                1 for row in candidates if row["shared_address_venue"]
            ),
            "flagged_stale_record": sum(1 for row in candidates if row["stale_record"]),
        },
        "top_high_penetration_ntas": [
            {
                **{
                    key: row[key]
                    for key in (
                        "nta_code",
                        "nta_name",
                        "borough",
                        "restaurant_count",
                        "outdoor_count",
                        "candidate_count",
                        "sidewalk_outdoor_count",
                        "roadway_outdoor_count",
                        "penetration",
                        "penetration_lower_95",
                        "penetration_index",
                    )
                },
                "top_candidates": [
                    {key: candidate[key] for key in keep}
                    for candidate in by_nta.get(row["nta_code"], [])[:TOP_CANDIDATES_PER_NTA]
                ],
            }
            for row in high[:TOP_NTAS]
        ],
        "compliance_checks": checks,
        "limitations": [
            "Supply-side only: no consumer demand, foot traffic, rent or revenue data.",
            "Compliance is not assessed; every candidate is compliance_status=not_assessed.",
            "Dining Out has no CAMIS; only auto_accepted matches count as outdoor, and "
            "needs_review restaurants are excluded from both outdoor and candidate lists.",
            "One license snapshot; no history of openings, expirations or seasonality.",
        ],
    }


def run(snapshot_dir: Path, enrichment_dir: Path, output: Path, csv_dir: Path) -> dict[str, Any]:
    import pgserver  # dev dependency; only needed for this local runner

    with tempfile.TemporaryDirectory(prefix="outdoor-pg-") as directory:
        server = pgserver.get_server(directory, cleanup_mode="stop")
        uri = server.get_uri()
        provenance = load_local_database(uri, snapshot_dir, enrichment_dir)
        report = summarize(uri, provenance, csv_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--enrichment", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=REPORT_PATH)
    parser.add_argument("--csv-dir", type=Path, default=CSV_DIR)
    args = parser.parse_args()
    report = run(args.snapshot, args.enrichment, args.output, args.csv_dir)
    city = report["city"]
    print(
        json.dumps(
            {
                "city": city,
                "high_penetration": report["high_penetration"],
                "mart_mismatches": report["consistency_with_mart_nta_restaurant_kpi"][
                    "mismatch_count"
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
