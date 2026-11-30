"""What changed between two validated DOHMH snapshots.

Compares the staging output of two transform runs (``data/staging/<snapshot_id>``) and writes
one JSON artifact for the "What changed" page:

- inspections that were added, revised (same inspection, new grade/score/action) or retired
  (DOHMH keeps a rolling window, so old inspections and restaurants drop out);
- restaurants newly listed or no longer listed;
- restaurants whose current letter grade (latest A/B/C) changed, with the direction;
- DOHMH closures and re-openings among the added inspections;
- the same counts by borough.

Both snapshots must be load eligible and their Parquet files must match their manifests.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from src.snapshot import sha256_file

ARTIFACT_NAME = "snapshot_changes"
ARTIFACT_VERSION = 1
DEFAULT_STAGING_ROOT = Path("data/staging")
DEFAULT_OUTPUT = Path("reports/snapshot_changes.json")
BOROUGHS = ("Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island")
GRADE_ORDER = {"A": 0, "B": 1, "C": 2}
CLOSED_PREFIXES = ("Establishment Closed by DOHMH", "Establishment re-closed by DOHMH")
REOPENED_PREFIX = "Establishment re-opened by DOHMH"
TABLES = ("restaurants", "inspections")
LIMITATIONS = [
    "DOHMH publishes a rolling window of inspections. Older inspections and restaurants "
    "without recent activity drop out, so a restaurant that is no longer listed has not "
    "necessarily closed.",
    "A new listing is a new permit record (CAMIS). It can be a new restaurant, a new owner, or "
    "a re-permitted business at the same address.",
    "Current grade is the latest A, B or C on record. Grade Pending (Z, P) and Not Yet Graded "
    "(N) are not counted as a grade change.",
    "Closures are DOHMH enforcement actions recorded in the period. Most closed restaurants "
    "re-open after the problem is fixed; the list shows a re-opening when it is on record.",
]


class SnapshotChangesError(ValueError):
    """Raised when inputs or the artifact fail validation."""


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str
    directory: Path
    hashes: dict[str, str]


def load_snapshot(directory: Path) -> Snapshot:
    manifest_path = directory / "transform_manifest.json"
    if not manifest_path.is_file():
        raise SnapshotChangesError(f"Missing {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not manifest.get("load_eligible"):
        raise SnapshotChangesError(f"Snapshot is not load eligible: {manifest['snapshot_id']}")
    hashes = {}
    for table in TABLES:
        path = directory / f"{table}.parquet"
        expected = manifest["artifacts"][f"{table}.parquet"]["sha256"]
        if not path.is_file() or sha256_file(path) != expected:
            raise SnapshotChangesError(f"{path} is missing or does not match its manifest")
        hashes[table] = expected
    return Snapshot(manifest["snapshot_id"], directory, hashes)


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cursor = con.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def _scalar(con: duckdb.DuckDBPyConnection, sql: str) -> Any:
    return con.execute(sql).fetchone()[0]


def _borough(value: str | None) -> str:
    return value if value in BOROUGHS else "Unknown"


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def compare(previous: Snapshot, current: Snapshot) -> dict[str, Any]:
    if previous.snapshot_id >= current.snapshot_id:
        raise SnapshotChangesError("Previous snapshot must be older than the current one")
    con = duckdb.connect()
    try:
        for alias, snap in (("p", previous), ("c", current)):
            for table in TABLES:
                path = str(snap.directory / f"{table}.parquet").replace("'", "''")
                con.execute(f"create view {alias}_{table} as select * from read_parquet('{path}')")
        con.execute(
            """
            create temp table added as
            select i.*, r.dba, r.boro, r.cuisine_description as cuisine
            from c_inspections i
            join c_restaurants r using (camis)
            where i.inspection_id not in (select inspection_id from p_inspections)
            """
        )
        con.execute(
            """
            create temp table retired as
            select i.*, i.camis in (select camis from c_restaurants) as restaurant_still_listed
            from p_inspections i
            where i.inspection_id not in (select inspection_id from c_inspections)
            """
        )
        revised = _rows(
            con,
            """
            select count(*) as total,
                   count(*) filter (where p.grade is distinct from c.grade) as grade,
                   count(*) filter (where p.score is distinct from c.score) as score,
                   count(*) filter (where p.action is distinct from c.action) as action
            from p_inspections p join c_inspections c using (inspection_id)
            where p.grade is distinct from c.grade
               or p.score is distinct from c.score
               or p.action is distinct from c.action
            """,
        )[0]
        grade_sql = """
            select camis, grade, coalesce(grade_date, inspection_date) as graded_on
            from {alias}_inspections
            where grade in ('A', 'B', 'C')
            qualify row_number() over (
                partition by camis
                order by coalesce(grade_date, inspection_date) desc, inspection_id desc
            ) = 1
        """
        con.execute(f"create temp table p_grade as {grade_sql.format(alias='p')}")
        con.execute(f"create temp table c_grade as {grade_sql.format(alias='c')}")
        grade_changes = _rows(
            con,
            """
            select r.camis, r.dba, r.boro, r.cuisine_description as cuisine,
                   p.grade as from_grade, c.grade as to_grade, c.graded_on
            from c_grade c
            join p_grade p using (camis)
            join c_restaurants r using (camis)
            where p.grade <> c.grade
            order by c.graded_on desc, r.camis
            """,
        )
        first_grades = _rows(
            con,
            """
            select r.boro, c.grade
            from c_grade c join c_restaurants r using (camis)
            where c.camis not in (select camis from p_grade)
            """,
        )
        closures = _rows(
            con,
            f"""
            select a.camis, a.dba, a.boro, a.cuisine, a.inspection_date as closed_on,
                   (select min(o.inspection_date) from c_inspections o
                     where o.camis = a.camis and o.inspection_date >= a.inspection_date
                       and o.action like '{REOPENED_PREFIX}%') as reopened_on
            from added a
            where {" or ".join(f"a.action like '{p}%'" for p in CLOSED_PREFIXES)}
            order by a.inspection_date desc, a.camis
            """,
        )
        reopenings = _scalar(
            con, f"select count(*) from added where action like '{REOPENED_PREFIX}%'"
        )
        new_listings = _rows(
            con,
            """
            select r.camis, r.dba, r.boro, r.cuisine_description as cuisine, r.zipcode,
                   r.not_yet_inspected
            from c_restaurants r
            where r.camis not in (select camis from p_restaurants)
            order by r.boro, r.dba, r.camis
            """,
        )
        removed = _rows(
            con,
            """
            select r.boro, count(*) as n from p_restaurants r
            where r.camis not in (select camis from c_restaurants)
            group by 1
            """,
        )
        added_grades = _rows(
            con, "select grade, count(*) as n from added where grade is not null group by 1"
        )
        added_by_borough = _rows(con, "select boro, count(*) as n from added group by 1")
        summary_sql = """
            select (select count(*) from {a}_restaurants) as restaurants,
                   (select count(*) from {a}_inspections) as inspections,
                   (select max(inspection_date) from {a}_inspections
                     where inspection_date > date '1900-01-01') as data_through
        """
        sides = {alias: _rows(con, summary_sql.format(a=alias))[0] for alias in ("p", "c")}
        previous_through = sides["p"]["data_through"]
        added_range = _rows(
            con,
            f"""
            select count(*) as n,
                   count(*) filter (where inspection_date > date '{previous_through}') as new,
                   min(inspection_date) filter (where inspection_date > date '{previous_through}')
                       as first,
                   max(inspection_date) as last
            from added
            """,
        )[0]
        retired = _rows(
            con,
            """
            select count(*) as total,
                   count(*) filter (where restaurant_still_listed) as aged_out,
                   count(*) filter (where not restaurant_still_listed) as restaurant_left,
                   max(inspection_date) filter (where restaurant_still_listed)
                       as latest_aged_out_date
            from retired
            """,
        )[0]
    finally:
        con.close()

    for row in grade_changes:
        row["direction"] = (
            "improved"
            if GRADE_ORDER[row["to_grade"]] < GRADE_ORDER[row["from_grade"]]
            else "worsened"
        )
        row["boro"] = _borough(row["boro"])
        row["graded_on"] = _iso(row["graded_on"])
    for row in closures:
        row["boro"] = _borough(row["boro"])
        row["closed_on"] = _iso(row["closed_on"])
        row["reopened_on"] = _iso(row["reopened_on"])
    for row in new_listings:
        row["boro"] = _borough(row["boro"])
        row["not_yet_inspected"] = bool(row["not_yet_inspected"])

    by_borough = {
        name: {
            "added_inspections": 0,
            "closures": 0,
            "new_listings": 0,
            "removed_listings": 0,
            "grades_improved": 0,
            "grades_worsened": 0,
        }
        for name in (*BOROUGHS, "Unknown")
    }
    for row in added_by_borough:
        by_borough[_borough(row["boro"])]["added_inspections"] += row["n"]
    for row in closures:
        by_borough[row["boro"]]["closures"] += 1
    for row in new_listings:
        by_borough[row["boro"]]["new_listings"] += 1
    for row in removed:
        by_borough[_borough(row["boro"])]["removed_listings"] += row["n"]
    for row in grade_changes:
        by_borough[row["boro"]][f"grades_{row['direction']}"] += 1
    if not any(by_borough["Unknown"].values()):
        del by_borough["Unknown"]

    matrix: dict[str, dict[str, int]] = {}
    for row in grade_changes:
        matrix.setdefault(row["from_grade"], {}).setdefault(row["to_grade"], 0)
        matrix[row["from_grade"]][row["to_grade"]] += 1
    first_grade_counts = {g: 0 for g in GRADE_ORDER}
    for row in first_grades:
        first_grade_counts[row["grade"]] += 1

    def side(snapshot: Snapshot, values: dict[str, Any]) -> dict[str, Any]:
        return {
            "snapshot_id": snapshot.snapshot_id,
            "restaurants": values["restaurants"],
            "inspections": values["inspections"],
            "data_through": _iso(values["data_through"]),
        }

    return {
        "previous": side(previous, sides["p"]),
        "current": side(current, sides["c"]),
        "inspections": {
            "added": added_range["n"],
            "added_after_previous": added_range["new"],
            "added_backfilled": added_range["n"] - added_range["new"],
            "added_first_date": _iso(added_range["first"]),
            "added_last_date": _iso(added_range["last"]),
            "added_by_grade": {row["grade"]: row["n"] for row in added_grades},
            "revised": revised,
            "retired": {
                **retired,
                "latest_aged_out_date": _iso(retired["latest_aged_out_date"]),
            },
        },
        "restaurants": {
            "new_listings": len(new_listings),
            "new_not_yet_inspected": sum(1 for r in new_listings if r["not_yet_inspected"]),
            "removed_listings": sum(row["n"] for row in removed),
        },
        "grades": {
            "changed": len(grade_changes),
            "improved": sum(1 for r in grade_changes if r["direction"] == "improved"),
            "worsened": sum(1 for r in grade_changes if r["direction"] == "worsened"),
            "matrix": matrix,
            "first_grades": first_grade_counts,
        },
        "closures": {
            "total": len(closures),
            "reopened": sum(1 for r in closures if r["reopened_on"]),
            "reopening_actions": reopenings,
        },
        "by_borough": by_borough,
        "lists": {
            "grade_changes": grade_changes,
            "closures": closures,
            "new_listings": new_listings,
        },
    }


def build_report(previous: Snapshot, current: Snapshot, generated_at: datetime) -> dict[str, Any]:
    report = {
        "artifact": ARTIFACT_NAME,
        "artifact_version": ARTIFACT_VERSION,
        "generated_at_utc": generated_at.astimezone(UTC).isoformat(),
        "input_sha256": {
            f"{label}_{table}": snap.hashes[table]
            for label, snap in (("previous", previous), ("current", current))
            for table in TABLES
        },
        **compare(previous, current),
        "limitations": LIMITATIONS,
    }
    validate_report(report)
    return report


def validate_report(report: dict[str, Any]) -> None:
    """Fail closed on internal inconsistencies before the artifact is written or shown."""

    if (
        report.get("artifact") != ARTIFACT_NAME
        or report.get("artifact_version") != ARTIFACT_VERSION
    ):
        raise SnapshotChangesError("Not a snapshot changes artifact")
    if report["previous"]["snapshot_id"] >= report["current"]["snapshot_id"]:
        raise SnapshotChangesError("Snapshots are out of order")
    lists = report["lists"]
    grades = report["grades"]
    if grades["changed"] != len(lists["grade_changes"]):
        raise SnapshotChangesError("Grade change count does not match its list")
    if grades["improved"] + grades["worsened"] != grades["changed"]:
        raise SnapshotChangesError("Improved + worsened must equal changed")
    if sum(sum(v.values()) for v in grades["matrix"].values()) != grades["changed"]:
        raise SnapshotChangesError("Grade matrix does not add up")
    if report["closures"]["total"] != len(lists["closures"]):
        raise SnapshotChangesError("Closure count does not match its list")
    if report["restaurants"]["new_listings"] != len(lists["new_listings"]):
        raise SnapshotChangesError("New listing count does not match its list")
    inspections = report["inspections"]
    if (
        inspections["added_after_previous"] + inspections["added_backfilled"]
        != inspections["added"]
    ):
        raise SnapshotChangesError("Added inspections do not add up")
    retired = inspections["retired"]
    if retired["aged_out"] + retired["restaurant_left"] != retired["total"]:
        raise SnapshotChangesError("Retired inspections do not add up")
    by_borough = report["by_borough"].values()
    checks = {
        "added_inspections": report["inspections"]["added"],
        "closures": report["closures"]["total"],
        "new_listings": report["restaurants"]["new_listings"],
        "removed_listings": report["restaurants"]["removed_listings"],
        "grades_improved": grades["improved"],
        "grades_worsened": grades["worsened"],
    }
    for key, total in checks.items():
        if sum(row[key] for row in by_borough) != total:
            raise SnapshotChangesError(f"Borough totals do not add up: {key}")
    expected = report["previous"]["inspections"] + report["inspections"]["added"] - retired["total"]
    if expected != report["current"]["inspections"]:
        raise SnapshotChangesError("Inspection counts do not reconcile across snapshots")


def write_report(report: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )


def _two_latest(root: Path) -> tuple[Path, Path]:
    candidates = sorted(
        p for p in root.iterdir() if p.is_dir() and (p / "transform_manifest.json").is_file()
    )
    if len(candidates) < 2:
        raise SnapshotChangesError(f"Need two snapshots under {root}")
    return candidates[-2], candidates[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, help="data/staging/<older snapshot_id>")
    parser.add_argument("--current", type=Path, help="data/staging/<newer snapshot_id>")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    previous_dir, current_dir = (
        (args.previous, args.current)
        if args.previous and args.current
        else _two_latest(DEFAULT_STAGING_ROOT)
    )
    report = build_report(
        load_snapshot(previous_dir), load_snapshot(current_dir), datetime.now(UTC)
    )
    write_report(report, args.output)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "previous": report["previous"],
                "current": report["current"],
                "inspections_added": report["inspections"]["added"],
                "grades": {k: report["grades"][k] for k in ("changed", "improved", "worsened")},
                "closures": report["closures"],
                "restaurants": report["restaurants"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
