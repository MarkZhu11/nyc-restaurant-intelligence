"""Replace the published restaurant snapshot in Supabase without passing the 0.5 GB free plan.

One DOHMH snapshot with its enrichment, 311 matches and serving marts takes about 400 MB, so a
second one cannot be added next to it. This command swaps the whole set:

1. **Preflight (read-only).** Validates the new Transform output, the enrichment built for
   that snapshot and, optionally, the 311 build matched to it. Reads the database size and the
   size of every table that will be emptied, and projects the size after the swap. Nothing is
   changed; ``--dry-run`` stops here.
2. **Clear.** One transaction empties every snapshot-scoped table with ``TRUNCATE ... RESTRICT``
   (space comes back at commit, no VACUUM needed). RESTRICT makes the transaction fail, and
   change nothing, if any other table still references one of them. It also checks that the
   loaded snapshot is the one named in ``--confirm-replace``.
3. **Load.** The existing loaders publish the core snapshot, the enrichment and the 311 build,
   each in its own transaction, then both serving marts are refreshed.

The site shows no restaurant data from step 2 until step 3 finishes (a few minutes). If a
load step fails, fix the cause and run the same command again with ``--resume``: it skips the
clear step and the loaders skip what is already published.

Usage (needs ``SUPABASE_DB_URL``)::

    python -m src.replace_snapshot --transform-dir data/staging/<new_snapshot> \\
        --enrichment-dir data/enrichment/staging/<enrichment_id> \\
        --complaints-build data/enrichment/staging/complaints_311/<run>__<new_snapshot> \\
        --dry-run
    # then the same command with --confirm-replace <currently loaded snapshot id>
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from src.config import get_settings
from src.enrichment import validate_enrichment_output
from src.load import CORE_TABLES, validate_transform_output
from src.publish_supabase import SupabasePublishError, validate_database_url

FREE_PLAN_BYTES = 500 * 1024 * 1024
# Leave room for the news store, WAL and growth between loads.
DEFAULT_LIMIT_BYTES = 470 * 1024 * 1024

# Every table that holds rows of one restaurant snapshot or of an enrichment built on it.
# Children before parents; TRUNCATE takes them in one statement, so order is for reading only.
# tests/test_replace_snapshot.py checks that this covers every table with a foreign key path
# to public.restaurants or public.loaded_snapshots.
REPLACE_TABLES: tuple[str, ...] = (
    # Serving marts (rebuilt by refresh functions).
    "public.mart_restaurant_risk_current",
    "public.mart_outdoor_dining_candidates",
    # 311 complaints matched to the snapshot's restaurants.
    "public.restaurant_311_matches",
    "public.complaints_311",
    "public.loaded_complaint_runs",
    # Enrichment built on the snapshot (all keyed by enrichment_id).
    "public.fact_outdoor_dining_compliance",
    "public.restaurant_dining_out_matches",
    "public.bridge_restaurant_nta2020",
    "public.mart_nta_restaurant_kpi",
    "public.dining_out_locations",
    "public.fact_acs_tract",
    "public.ref_census_tract_nta2020",
    "public.loaded_enrichments",
    # Retired Stage 13-15 trend tables that reference restaurants / NTAs (empty since 2026-12-06).
    "public.market_signal_observations",
    "public.trend_snapshot_evidence",
    "public.trend_snapshots",
    "public.ref_nta2020",
    # Core snapshot.
    "public.violations",
    "public.inspections",
    "public.restaurants",
    "public.loaded_snapshots",
)
CORE_SIZE_TABLES = tuple(f"public.{name}" for name in CORE_TABLES)


class ReplaceSnapshotError(RuntimeError):
    """Raised when the swap is unsafe or a step fails."""


@dataclass(frozen=True)
class Plan:
    snapshot_id: str
    core_rows: dict[str, int]
    enrichment_dir: Path
    enrichment_id: str
    complaints_build: Path | None
    complaints_raw: Path | None


@dataclass
class DatabaseState:
    loaded_snapshots: list[str]
    database_bytes: int
    table_bytes: dict[str, int]
    core_rows: dict[str, int]
    missing_tables: list[str] = field(default_factory=list)

    @property
    def clearable_bytes(self) -> int:
        return sum(self.table_bytes.values())


def build_plan(
    transform_dir: Path,
    enrichment_dir: Path,
    complaints_build: Path | None = None,
    complaints_raw: Path | None = None,
) -> Plan:
    """Validate every artifact before anything in the database is touched."""

    validated = validate_transform_output(transform_dir)
    manifest = validate_enrichment_output(enrichment_dir)
    if manifest["restaurant_snapshot_id"] != validated.snapshot_id:
        raise ReplaceSnapshotError(
            f"Enrichment {manifest['enrichment_id']} was built on snapshot "
            f"{manifest['restaurant_snapshot_id']}, not {validated.snapshot_id}"
        )
    if complaints_build is not None:
        report = json.loads((complaints_build / "match_report.json").read_text(encoding="utf-8"))
        if report.get("restaurant_snapshot_id") != validated.snapshot_id:
            raise ReplaceSnapshotError(
                f"311 build {complaints_build.name} was matched to snapshot "
                f"{report.get('restaurant_snapshot_id')}, not {validated.snapshot_id}"
            )
        if complaints_raw is None or not (complaints_raw / "metadata.json").exists():
            raise ReplaceSnapshotError("--complaints-raw must point at the 311 raw run directory")
    return Plan(
        snapshot_id=validated.snapshot_id,
        core_rows={table: int(validated.reconciliation["counts"][table]) for table in CORE_TABLES},
        enrichment_dir=enrichment_dir,
        enrichment_id=manifest["enrichment_id"],
        complaints_build=complaints_build,
        complaints_raw=complaints_raw,
    )


def read_state(cursor: psycopg.Cursor[Any]) -> DatabaseState:
    cursor.execute("select snapshot_id from public.loaded_snapshots order by loaded_at_utc")
    loaded = [row[0] for row in cursor.fetchall()]
    cursor.execute("select pg_database_size(current_database())")
    database_bytes = int(cursor.fetchone()[0])
    table_bytes: dict[str, int] = {}
    missing: list[str] = []
    for name in REPLACE_TABLES:
        cursor.execute(
            "select case when to_regclass(%s) is null then null "
            "else pg_total_relation_size(to_regclass(%s)) end",
            (name, name),
        )
        size = cursor.fetchone()[0]
        if size is None:
            missing.append(name)
        else:
            table_bytes[name] = int(size)
    core_rows = {}
    for table in CORE_TABLES:
        cursor.execute(sql.SQL("select count(*) from public.{}").format(sql.Identifier(table)))
        core_rows[table] = int(cursor.fetchone()[0])
    return DatabaseState(loaded, database_bytes, table_bytes, core_rows, missing)


def project_bytes(state: DatabaseState, plan: Plan) -> int:
    """Database size after the swap: everything cleared comes back, scaled by core row growth."""

    old_rows = sum(state.core_rows.values())
    new_rows = sum(plan.core_rows.values())
    growth = new_rows / old_rows if old_rows else 1.0
    kept = state.database_bytes - state.clearable_bytes
    return int(kept + state.clearable_bytes * max(growth, 1.0))


def check_swap(state: DatabaseState, plan: Plan, confirm: str | None, *, resume: bool) -> None:
    if resume:
        if state.loaded_snapshots not in ([], [plan.snapshot_id]):
            raise ReplaceSnapshotError(
                f"--resume expects nothing or {plan.snapshot_id} loaded, found "
                f"{state.loaded_snapshots}"
            )
        return
    if plan.snapshot_id in state.loaded_snapshots:
        raise ReplaceSnapshotError(f"Snapshot {plan.snapshot_id} is already loaded")
    if len(state.loaded_snapshots) > 1:
        raise ReplaceSnapshotError(
            f"Expected at most one loaded snapshot, found {state.loaded_snapshots}"
        )
    current = state.loaded_snapshots[0] if state.loaded_snapshots else ""
    if current and plan.snapshot_id < current:
        raise ReplaceSnapshotError(
            f"New snapshot {plan.snapshot_id} is older than the loaded {current}"
        )
    if confirm != current:
        raise ReplaceSnapshotError(
            f"Pass --confirm-replace {current or '<empty>'} to replace the loaded snapshot"
        )


def clear_tables(cursor: psycopg.Cursor[Any], expected_current: list[str]) -> list[str]:
    """Empty every snapshot-scoped table in the caller's transaction; returns what was cleared."""

    cursor.execute("set local lock_timeout = '10s'")
    cursor.execute("select snapshot_id from public.loaded_snapshots order by 1 for update")
    found = [row[0] for row in cursor.fetchall()]
    if sorted(found) != sorted(expected_current):
        raise ReplaceSnapshotError(f"Loaded snapshots changed to {found}; nothing was cleared")
    present = []
    for name in REPLACE_TABLES:
        cursor.execute("select to_regclass(%s) is not null", (name,))
        if cursor.fetchone()[0]:
            present.append(name)
    targets = sql.SQL(", ").join(sql.Identifier(*name.split(".", 1)) for name in present)
    cursor.execute(sql.SQL("truncate table {} restrict").format(targets))
    return present


def _connect(database_url: str) -> psycopg.Connection[Any]:
    return psycopg.connect(
        validate_database_url(database_url),
        autocommit=False,
        connect_timeout=15,
        application_name="nyc-restaurant-replace-snapshot",
        prepare_threshold=None,
        sslmode="require",
    )


@dataclass
class Steps:
    """The loaders, injectable for tests."""

    publish_core: Callable[..., Any]
    publish_enrichment: Callable[..., Any]
    publish_complaints: Callable[..., Any]
    refresh_marts: Callable[..., Any]

    @classmethod
    def default(cls) -> Steps:
        from src.publish_complaints_311 import publish_build
        from src.publish_enrichment import publish_enrichment_output
        from src.publish_supabase import publish_transform_output
        from src.refresh_serving_marts import refresh

        return cls(publish_transform_output, publish_enrichment_output, publish_build, refresh)


def _jsonable(value: Any) -> Any:
    if hasattr(value, "as_json"):
        return value.as_json()
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    return value


def replace_snapshot(
    transform_dir: Path,
    plan: Plan,
    *,
    database_url: str,
    confirm: str | None,
    dry_run: bool = False,
    resume: bool = False,
    limit_bytes: int = DEFAULT_LIMIT_BYTES,
    connect: Callable[[str], psycopg.Connection[Any]] = _connect,
    steps: Steps | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    with connect(database_url) as connection, connection.cursor() as cursor:
        state = read_state(cursor)
        connection.rollback()
    projected = project_bytes(state, plan)
    report: dict[str, Any] = {
        "new_snapshot_id": plan.snapshot_id,
        "new_enrichment_id": plan.enrichment_id,
        "loaded_snapshots_before": state.loaded_snapshots,
        "database_mb_before": round(state.database_bytes / 2**20, 1),
        "clearable_mb": round(state.clearable_bytes / 2**20, 1),
        "projected_mb_after": round(projected / 2**20, 1),
        "limit_mb": round(limit_bytes / 2**20, 1),
        "missing_tables": state.missing_tables,
        "complaints_311": plan.complaints_build is not None,
    }
    if projected > limit_bytes:
        raise ReplaceSnapshotError(
            f"Projected size {report['projected_mb_after']} MB is over the "
            f"{report['limit_mb']} MB limit; nothing was changed"
        )
    check_swap(state, plan, confirm, resume=resume)
    if dry_run:
        report["dry_run"] = True
        return report

    steps = steps or Steps.default()
    if not resume:
        with connect(database_url) as connection, connection.cursor() as cursor:
            report["cleared_tables"] = clear_tables(cursor, state.loaded_snapshots)
            connection.commit()
        log(f"Cleared {len(report['cleared_tables'])} tables; loading {plan.snapshot_id}")

    try:
        report["core"] = _jsonable(steps.publish_core(transform_dir, database_url=database_url))
        log("Core snapshot loaded")
        report["enrichment"] = _jsonable(
            steps.publish_enrichment(plan.enrichment_dir, database_url=database_url)
        )
        log("Enrichment loaded")
        if plan.complaints_build is not None:
            report["complaints_311"] = _jsonable(
                steps.publish_complaints(
                    plan.complaints_build, plan.complaints_raw, database_url=database_url
                )
            )
            log("311 complaints loaded")
        report["marts"] = _jsonable(steps.refresh_marts(database_url, ["risk", "outdoor"]))
        log("Serving marts refreshed")
    except Exception as exc:
        raise ReplaceSnapshotError(
            f"Load failed after the old snapshot was cleared: {exc}. The site has no restaurant "
            "data until this finishes: fix the cause and rerun the same command with --resume."
        ) from exc

    with connect(database_url) as connection, connection.cursor() as cursor:
        cursor.execute("select pg_database_size(current_database())")
        report["database_mb_after"] = round(int(cursor.fetchone()[0]) / 2**20, 1)
        connection.rollback()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--transform-dir", type=Path, required=True)
    parser.add_argument("--enrichment-dir", type=Path, required=True)
    parser.add_argument("--complaints-build", type=Path)
    parser.add_argument("--complaints-raw", type=Path, help="default: derived from the build")
    parser.add_argument("--confirm-replace", metavar="SNAPSHOT_ID")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--limit-mb", type=float, default=DEFAULT_LIMIT_BYTES / 2**20)
    parser.add_argument("--report", type=Path, default=Path("reports/replace_snapshot_report.json"))
    args = parser.parse_args(argv)

    settings = get_settings()
    complaints_raw = args.complaints_raw
    if args.complaints_build is not None and complaints_raw is None:
        complaints_raw = (
            settings.enrichment_raw_data_dir
            / "complaints_311"
            / args.complaints_build.name.split("__")[0]
        )
    plan = build_plan(
        args.transform_dir, args.enrichment_dir, args.complaints_build, complaints_raw
    )
    report = replace_snapshot(
        args.transform_dir,
        plan,
        database_url=validate_database_url(settings.supabase_db_url),
        confirm=args.confirm_replace,
        dry_run=args.dry_run,
        resume=args.resume,
        limit_bytes=int(args.limit_mb * 2**20),
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ReplaceSnapshotError, SupabasePublishError) as exc:
        raise SystemExit(f"replace_snapshot: {exc}") from exc
