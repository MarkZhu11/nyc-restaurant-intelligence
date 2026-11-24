"""Transactionally publish one validated Neighborhood Opportunity artifact to Supabase."""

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
from src.neighborhood_opportunity import DEFAULT_OUTPUT, validate_report
from src.publish_supabase import SupabasePublishError, validate_database_url


@dataclass(frozen=True)
class OpportunityPublishResult:
    run_id: str
    already_published: bool
    nta_rows: int
    cuisine_cells: int


def run_id_for(report: dict[str, Any]) -> str:
    canonical = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cuisine_cells(report: dict[str, Any]) -> list[tuple[Any, ...]]:
    """Flatten the cuisine matrix to (nta_code, cuisine, observed, expected, headroom, gap)."""

    rows = []
    for cuisine, arrays in report["cuisine_matrix"].items():
        for i, code in enumerate(report["nta_order"]):
            observed, expected = arrays["observed"][i], arrays["expected"][i]
            if observed == 0 and expected == 0:
                continue
            rows.append(
                (code, cuisine, observed, expected, arrays["headroom"][i], arrays["is_gap"][i])
            )
    return rows


def publish_report(
    report: dict[str, Any], database_url: str, *, sslmode: str = "require"
) -> OpportunityPublishResult:
    validate_report(report)
    run_id = run_id_for(report)
    cells = cuisine_cells(report)
    neighborhoods = report["neighborhoods"]
    try:
        with (
            psycopg.connect(
                validate_database_url(database_url),
                autocommit=False,
                connect_timeout=15,
                application_name="nyc-neighborhood-opportunity-publisher",
                prepare_threshold=None,
                sslmode=sslmode,
            ) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute("set local lock_timeout = '10s'")
            cursor.execute("set local statement_timeout = '5min'")
            existing = cursor.execute(
                "select published_at from private_neighborhood_opportunity.runs where run_id = %s",
                (run_id,),
            ).fetchone()
            if existing is not None:
                return OpportunityPublishResult(run_id, True, len(neighborhoods), len(cells))
            summary = report["summary"]
            cursor.execute(
                """insert into private_neighborhood_opportunity.runs (
                    run_id, artifact_version, restaurant_snapshot_id, enrichment_id,
                    acs_vintage, generated_at_utc, nta_eligible, nta_excluded, cuisine_count,
                    gap_cell_count, config, backtest, artifact
                ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    run_id,
                    report["artifact_version"],
                    report["restaurant_snapshot_id"],
                    report["enrichment_id"],
                    report["acs_vintage"],
                    report["generated_at_utc"],
                    summary["nta_eligible"],
                    summary["nta_excluded"],
                    summary["cuisines"],
                    summary["gap_cells"],
                    Jsonb(report["config"]),
                    Jsonb(report["backtest"]),
                    Jsonb(report),
                ),
            )
            cursor.executemany(
                """insert into private_neighborhood_opportunity.nta_scores (
                    run_id, nta_code, nta_name, borough, population, restaurant_count,
                    restaurants_per_1000, median_income_approx, walk_transit_share,
                    population_density, recent_openings_per_1000, percentiles, default_score,
                    default_rank, gap_count, peers, top_gaps
                ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                [
                    (
                        run_id,
                        row["nta_code"],
                        row["nta_name"],
                        row["borough"],
                        row["population"],
                        row["restaurant_count"],
                        row["restaurants_per_1000"],
                        row["median_income_approx"],
                        row["walk_transit_share"],
                        row["population_density"],
                        row["recent_openings_per_1000"],
                        Jsonb(row["percentiles"]),
                        row["default_score"],
                        row["default_rank"],
                        row["gap_count"],
                        Jsonb(row["peers"]),
                        Jsonb(row["top_gaps"]),
                    )
                    for row in neighborhoods
                ],
            )
            cursor.executemany(
                """insert into private_neighborhood_opportunity.nta_cuisine_cells (
                    run_id, nta_code, cuisine, observed, expected, headroom, is_gap
                ) values (%s,%s,%s,%s,%s,%s,%s)""",
                [(run_id, *cell) for cell in cells],
            )
            # The commit marker: rows become readable only once every insert succeeded.
            cursor.execute(
                "update private_neighborhood_opportunity.runs set published_at = now() "
                "where run_id = %s",
                (run_id,),
            )
            return OpportunityPublishResult(run_id, False, len(neighborhoods), len(cells))
    except (psycopg.Error, OSError) as exc:
        raise SupabasePublishError(f"Neighborhood Opportunity publication failed: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--publish-report",
        type=Path,
        default=Path("reports/supabase_neighborhood_opportunity_publish_report.json"),
    )
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    result = publish_report(report, get_settings().supabase_db_url)
    payload = asdict(result)
    args.publish_report.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
