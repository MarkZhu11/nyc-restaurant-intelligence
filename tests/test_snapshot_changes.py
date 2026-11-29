import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from src.snapshot import sha256_file
from src.snapshot_changes import (
    SnapshotChangesError,
    build_report,
    load_snapshot,
    validate_report,
)

ROOT = Path(__file__).parents[1]
CLOSED = "Establishment Closed by DOHMH. Violations were cited in the following area(s)."
REOPENED = "Establishment re-opened by DOHMH."
CITED = "Violations were cited in the following area(s)."


def _restaurant(camis: str, boro: str = "Queens", not_yet: bool = False) -> dict:
    return {
        "camis": camis,
        "dba": f"Place {camis}",
        "boro": boro,
        "cuisine_description": "Pizza",
        "zipcode": "11101",
        "not_yet_inspected": not_yet,
    }


def _inspection(iid: str, camis: str, day: date, grade: str | None, action: str = CITED) -> dict:
    return {
        "inspection_id": iid,
        "camis": camis,
        "inspection_date": day,
        "inspection_type": "Cycle Inspection / Initial Inspection",
        "action": action,
        "score": 10 if grade == "A" else 20 if grade == "B" else 30 if grade == "C" else None,
        "grade": grade,
        "grade_date": day if grade else None,
    }


def _write(directory: Path, snapshot_id: str, restaurants: list, inspections: list) -> Path:
    directory.mkdir(parents=True)
    con = duckdb.connect()
    artifacts = {}
    for name, rows in (("restaurants", restaurants), ("inspections", inspections)):
        columns = list(rows[0])
        values = ", ".join("(" + ", ".join(_sql(row[c]) for c in columns) + ")" for row in rows)
        column_list = ", ".join(columns)
        con.execute(f"create table {name} ({column_list}) as select * from (values {values})")
        path = directory / f"{name}.parquet"
        con.execute(f"copy {name} to '{path}' (format parquet)")
        artifacts[f"{name}.parquet"] = {"sha256": sha256_file(path)}
    manifest = {"snapshot_id": snapshot_id, "load_eligible": True, "artifacts": artifacts}
    (directory / "transform_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return directory


def _sql(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, date):
        return f"date '{value.isoformat()}'"
    if isinstance(value, int):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


@pytest.fixture
def snapshots(tmp_path: Path):
    old_day, new_day = date(2026, 10, 1), date(2026, 11, 20)
    previous = _write(
        tmp_path / "20261104T160158Z",
        "20261104T160158Z",
        [_restaurant("1"), _restaurant("2", "Brooklyn"), _restaurant("3"), _restaurant("9")],
        [
            _inspection("i1", "1", old_day, "B"),
            _inspection("i2", "2", old_day, "A"),
            _inspection("i3", "3", old_day, "A"),
            _inspection("i9", "9", date(2023, 1, 5), "A"),  # restaurant 9 leaves
            _inspection("old", "1", date(2023, 1, 5), "A"),  # ages out
        ],
    )
    current = _write(
        tmp_path / "20261129T041553Z",
        "20261129T041553Z",
        [
            _restaurant("1"),
            _restaurant("2", "Brooklyn"),
            _restaurant("3"),
            _restaurant("4", "Manhattan", not_yet=True),
        ],
        [
            _inspection("i1", "1", old_day, "B"),
            _inspection("i2", "2", old_day, "A"),
            _inspection("i3", "3", old_day, "A"),
            _inspection("n1", "1", new_day, "A"),  # B -> A
            _inspection("n2", "2", new_day, "C", CLOSED),  # A -> C, closed
            _inspection("n3", "2", date(2026, 11, 22), None, REOPENED),
            _inspection("n4", "3", new_day, None),  # ungraded, no change
        ],
    )
    return load_snapshot(previous), load_snapshot(current)


def test_compare_counts_every_kind_of_change(snapshots) -> None:
    report = build_report(*snapshots, datetime(2026, 11, 29, tzinfo=UTC))
    assert report["previous"]["data_through"] == "2026-10-01"
    assert report["current"]["data_through"] == "2026-11-22"
    assert report["inspections"]["added"] == 4
    assert report["inspections"]["added_after_previous"] == 4
    assert report["inspections"]["added_first_date"] == "2026-11-20"
    assert report["inspections"]["retired"] == {
        "total": 2,
        "aged_out": 1,
        "restaurant_left": 1,
        "latest_aged_out_date": "2023-01-05",
    }
    assert report["grades"]["changed"] == 2
    assert report["grades"]["matrix"] == {"B": {"A": 1}, "A": {"C": 1}}
    directions = {r["camis"]: r["direction"] for r in report["lists"]["grade_changes"]}
    assert directions == {"1": "improved", "2": "worsened"}
    assert report["closures"] == {"total": 1, "reopened": 1, "reopening_actions": 1}
    assert report["lists"]["closures"][0]["reopened_on"] == "2026-11-22"
    assert report["restaurants"] == {
        "new_listings": 1,
        "new_not_yet_inspected": 1,
        "removed_listings": 1,
    }
    assert report["by_borough"]["Brooklyn"]["closures"] == 1
    assert report["by_borough"]["Manhattan"]["new_listings"] == 1
    assert report["by_borough"]["Queens"]["removed_listings"] == 1
    assert "Unknown" not in report["by_borough"]


def test_validate_report_rejects_inconsistent_artifacts(snapshots) -> None:
    report = build_report(*snapshots, datetime(2026, 11, 29, tzinfo=UTC))
    broken = copy.deepcopy(report)
    broken["lists"]["closures"].pop()
    with pytest.raises(SnapshotChangesError):
        validate_report(broken)
    broken = copy.deepcopy(report)
    broken["by_borough"]["Queens"]["added_inspections"] += 1
    with pytest.raises(SnapshotChangesError):
        validate_report(broken)
    broken = copy.deepcopy(report)
    broken["current"]["inspections"] += 1
    with pytest.raises(SnapshotChangesError):
        validate_report(broken)


def test_snapshots_must_be_in_order_and_match_manifests(snapshots, tmp_path: Path) -> None:
    previous, current = snapshots
    with pytest.raises(SnapshotChangesError):
        build_report(current, previous, datetime(2026, 11, 29, tzinfo=UTC))
    (current.directory / "restaurants.parquet").write_bytes(b"tampered")
    with pytest.raises(SnapshotChangesError):
        load_snapshot(current.directory)


def test_committed_artifact_is_valid() -> None:
    report = json.loads((ROOT / "reports" / "snapshot_changes.json").read_text("utf-8"))
    validate_report(report)
