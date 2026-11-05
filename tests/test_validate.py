import csv
import json
from pathlib import Path

import duckdb
import pytest

from src.load import load_transform_output
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import sha256_file
from src.transform import (
    CITED_ACTION,
    CLOSED_ACTION,
    NO_VIOLATIONS_ACTION,
    REOPENED_ACTION,
    transform_snapshot,
)
from src.validate import ValidationSetupError, render_lineage_report, validate_database


def _base_row(camis: str, dba: str) -> dict[str, str]:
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


def _coded_row(
    camis: str,
    dba: str,
    code: str,
    *,
    action: str = CITED_ACTION,
) -> dict[str, str]:
    row = _base_row(camis, dba)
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


def _write_snapshot(path: Path) -> Path:
    duplicate = _coded_row("10000001", "DUPLICATE CAFE", "02B")
    no_violations = _base_row("10000002", "NO VIOLATIONS CAFE")
    no_violations.update(
        {
            "ACTION": NO_VIOLATIONS_ACTION,
            "CRITICAL FLAG": "Not Applicable",
            "SCORE": "0",
        }
    )
    missing_code = _base_row("10000003", "MISSING CODE CAFE")
    missing_code.update(
        {
            "ACTION": CITED_ACTION,
            "CRITICAL FLAG": "Not Applicable",
        }
    )
    reopened = _coded_row("10000004", "REOPENED CAFE", "10F", action=REOPENED_ACTION)
    closed = _coded_row("10000005", "CLOSED CAFE", "08A", action=CLOSED_ACTION)
    multi_rows = [_coded_row("10000006", "MULTI CAFE", code) for code in ("04L", "05H", "08C")]
    rows = [
        duplicate,
        duplicate.copy(),
        no_violations,
        missing_code,
        reopened,
        closed,
        *multi_rows,
    ]

    path.parent.mkdir(parents=True)
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=SOURCE_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    metadata = {
        "snapshot_id": path.parent.name,
        "dataset_id": "43nn-pn8j",
        "file_name": path.name,
        "file_size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "row_count": len(rows),
        "column_count": len(SOURCE_CSV_COLUMNS),
        "columns": list(SOURCE_CSV_COLUMNS),
    }
    path.with_name("snapshot_metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return path


def _loaded_database(tmp_path: Path) -> tuple[Path, Path]:
    snapshot_path = _write_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T180000Z" / "restaurant_inspections.csv"
    )
    transformed = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")
    database_path = tmp_path / "processed" / "test.duckdb"
    load_transform_output(transformed.output_dir, database_path=database_path)
    return database_path, tmp_path / "raw"


def test_independent_validation_reconciles_raw_and_saves_six_lineage_cases(
    tmp_path: Path,
) -> None:
    database_path, raw_root = _loaded_database(tmp_path)
    database_hash_before = sha256_file(database_path)

    result = validate_database(
        database_path,
        raw_root=raw_root,
        lineage_sample_count=6,
        repeatability_runs=2,
    )

    assert result.overall_pass is True
    assert result.summary["failed_checks"] == 0
    assert result.summary["lineage_samples"] == 6
    assert result.reconciliation["raw"]["raw_rows"] == 9
    assert result.reconciliation["clean"]["restaurants"] == 6
    assert result.reconciliation["clean"]["inspections"] == 6
    assert result.reconciliation["clean"]["violations"] == 6
    assert result.reconciliation["raw"]["exact_duplicate_surplus_rows"] == 1
    assert result.repeatability["consistent"] is True
    assert len(set(result.repeatability["fingerprints"])) == 1
    assert {sample["case_type"] for sample in result.lineage_samples} == {
        "exact_duplicate",
        "no_violations",
        "cited_missing_code",
        "reopened",
        "closed",
        "multi_violation",
    }
    assert all(sample["passed"] for sample in result.lineage_samples)
    assert "6 distinct real Restaurants" in render_lineage_report(result)
    assert sha256_file(database_path) == database_hash_before

    connection = duckdb.connect(str(database_path))
    try:
        connection.execute(
            """
            UPDATE inspections SET inspection_status = 'unknown'
            WHERE snapshot_id = '20261104T180000Z' AND camis = '10000002'
            """
        )
    finally:
        connection.close()

    failed = validate_database(
        database_path,
        raw_root=raw_root,
        lineage_sample_count=6,
        repeatability_runs=1,
    )
    assert failed.overall_pass is False
    failures = {check.name: check.failure_count for check in failed.checks if not check.passed}
    assert failures["semantics.inspection_status_derivation"] == 1


def test_validation_fails_closed_when_database_tables_are_missing(tmp_path: Path) -> None:
    database_path = tmp_path / "empty.duckdb"
    duckdb.connect(str(database_path)).close()

    with pytest.raises(ValidationSetupError, match="missing required tables"):
        validate_database(database_path, raw_root=tmp_path / "raw")
