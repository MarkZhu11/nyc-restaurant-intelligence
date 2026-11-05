import csv
import json
from pathlib import Path

from src.pipeline import run_pipeline
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import sha256_file
from src.transform import (
    CITED_ACTION,
    CLOSED_ACTION,
    NO_VIOLATIONS_ACTION,
    REOPENED_ACTION,
)


def _row(camis: str, dba: str) -> dict[str, str]:
    row = {column: "" for column in SOURCE_CSV_COLUMNS}
    row.update(
        {
            "CAMIS": camis,
            "DBA": dba,
            "BORO": "Queens",
            "BUILDING": "1",
            "STREET": "TEST STREET",
            "ZIPCODE": "11368",
            "PHONE": "7185550100",
            "CUISINE DESCRIPTION": "American",
            "INSPECTION DATE": "10/01/2026",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "RECORD DATE": "11/04/2026",
            "Latitude": "40.75",
            "Longitude": "-73.85",
        }
    )
    return row


def _coded(
    camis: str,
    dba: str,
    code: str,
    *,
    action: str = CITED_ACTION,
) -> dict[str, str]:
    row = _row(camis, dba)
    row.update(
        {
            "ACTION": action,
            "VIOLATION CODE": code,
            "VIOLATION DESCRIPTION": f"Description for {code}",
            "CRITICAL FLAG": "Critical",
            "SCORE": "12",
            "GRADE": "A",
            "GRADE DATE": "10/01/2026",
        }
    )
    return row


def _snapshot(tmp_path: Path) -> tuple[Path, Path]:
    duplicate = _coded("20000001", "DUPLICATE", "02B")
    no_violations = _row("20000002", "NO VIOLATIONS")
    no_violations.update(
        {
            "ACTION": NO_VIOLATIONS_ACTION,
            "CRITICAL FLAG": "Not Applicable",
            "SCORE": "0",
        }
    )
    missing_code = _row("20000003", "MISSING CODE")
    missing_code.update({"ACTION": CITED_ACTION, "CRITICAL FLAG": "Not Applicable"})
    rows = [
        duplicate,
        duplicate.copy(),
        no_violations,
        missing_code,
        _coded("20000004", "REOPENED", "10F", action=REOPENED_ACTION),
        _coded("20000005", "CLOSED", "08A", action=CLOSED_ACTION),
        *[_coded("20000006", "MULTI", code) for code in ("04L", "05H", "08C")],
    ]
    raw_root = tmp_path / "raw"
    csv_path = raw_root / "2026-11-04" / "20261104T190000Z" / "restaurant_inspections.csv"
    csv_path.parent.mkdir(parents=True)
    with csv_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=SOURCE_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    metadata = {
        "snapshot_id": csv_path.parent.name,
        "dataset_id": "43nn-pn8j",
        "file_name": csv_path.name,
        "file_size_bytes": csv_path.stat().st_size,
        "sha256": sha256_file(csv_path),
        "row_count": len(rows),
        "column_count": len(SOURCE_CSV_COLUMNS),
        "columns": list(SOURCE_CSV_COLUMNS),
    }
    csv_path.with_name("snapshot_metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return csv_path, raw_root


def test_pipeline_runs_raw_to_duckdb_reports_quality_and_reuses_outputs(
    tmp_path: Path,
) -> None:
    snapshot, raw_root = _snapshot(tmp_path)
    staging_root = tmp_path / "staging"
    database = tmp_path / "processed" / "pipeline.duckdb"
    reports = tmp_path / "reports"

    first = run_pipeline(
        snapshot,
        raw_root=raw_root,
        staging_root=staging_root,
        database_path=database,
        reports_dir=reports,
        repeatability_runs=1,
    )

    assert first.overall_pass is True
    assert first.transform_reused is False
    assert first.load_already_committed is False
    assert first.counts == {
        "raw_rows": 9,
        "restaurants": 6,
        "inspections": 6,
        "violations": 6,
    }
    assert [stage["name"] for stage in first.stages] == [
        "raw_snapshot",
        "profile",
        "transform",
        "load",
        "validate",
        "quality_report",
    ]
    expected_outputs = {
        "raw_profile.md",
        "raw_profile.json",
        "model_key_conflicts.md",
        "stage08_reconciliation.json",
        "stage09_load_report.json",
        "stage10_validation_report.json",
        "stage10_lineage_review.md",
        "data_quality_report.md",
        "data_quality_report.json",
        "pipeline_run_report.json",
    }
    assert expected_outputs <= {path.name for path in reports.iterdir()}
    quality = json.loads((reports / "data_quality_report.json").read_text())
    assert quality["overall_pass"] is True
    assert quality["summary"]["failed_validation_checks"] == 0
    assert quality["summary"]["lineage_samples"] == 6

    second = run_pipeline(
        snapshot,
        raw_root=raw_root,
        staging_root=staging_root,
        database_path=database,
        reports_dir=reports,
        repeatability_runs=1,
    )
    assert second.overall_pass is True
    assert second.transform_reused is True
    assert second.load_already_committed is True
    assert second.counts == first.counts
    assert second.validation_fingerprint == first.validation_fingerprint
