import csv
import json
from pathlib import Path

import duckdb

from src.keys import inspection_id, violation_id
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import sha256_file
from src.transform import PARQUET_TABLES, transform_snapshot

SCHEMA_SQL = Path(__file__).parents[1] / "sql" / "001_create_core_schema.sql"


def _base_row() -> dict[str, str]:
    return {column: "" for column in SOURCE_CSV_COLUMNS}


def _write_snapshot(path: Path, rows: list[dict[str, str]]) -> Path:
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


def _valid_fixture(path: Path) -> Path:
    placeholder = _base_row()
    placeholder.update(
        {
            "CAMIS": "00000001",
            "DBA": "NEW PLACE",
            "BORO": "0",
            "ZIPCODE": "07304",
            "INSPECTION DATE": "01/01/1900",
            "CRITICAL FLAG": "Not Applicable",
            "RECORD DATE": "11/04/2026",
        }
    )
    no_violation = _base_row()
    no_violation.update(
        {
            "CAMIS": "00000002",
            "DBA": "CLEAN PLACE",
            "BORO": "Queens",
            "ZIPCODE": "11368",
            "INSPECTION DATE": "10/01/2026",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "ACTION": "No violations were recorded at the time of this inspection.",
            "CRITICAL FLAG": "Not Applicable",
            "SCORE": "0",
            "RECORD DATE": "11/04/2026",
        }
    )
    first_violation = _base_row()
    first_violation.update(
        {
            "CAMIS": "00000003",
            "DBA": "  EXAMPLE   PLACE ",
            "BORO": "Brooklyn",
            "ZIPCODE": "00123",
            "INSPECTION DATE": "09/01/2026",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "ACTION": "Violations were cited in the following area(s).",
            "VIOLATION CODE": "02B",
            "VIOLATION DESCRIPTION": "First violation",
            "CRITICAL FLAG": "Critical",
            "SCORE": "12",
            "GRADE": "A",
            "GRADE DATE": "09/01/2026",
            "RECORD DATE": "11/04/2026",
        }
    )
    second_violation = first_violation.copy()
    second_violation["VIOLATION CODE"] = "10F"
    second_violation["VIOLATION DESCRIPTION"] = "Second violation"
    return _write_snapshot(
        path,
        [
            placeholder,
            no_violation,
            first_violation,
            second_violation,
            second_violation.copy(),
        ],
    )


def _rows(path: Path) -> list[tuple[object, ...]]:
    connection = duckdb.connect()
    try:
        escaped = str(path).replace("'", "''")
        return connection.execute(
            f"SELECT * FROM read_parquet('{escaped}') ORDER BY ALL"
        ).fetchall()
    finally:
        connection.close()


def test_transform_creates_typed_entities_lineage_and_reconciliation(tmp_path: Path) -> None:
    snapshot_path = _valid_fixture(
        tmp_path / "raw" / "2026-11-04" / "20261104T030000Z" / "restaurant_inspections.csv"
    )

    result = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")

    assert result.reconciliation["counts"]["raw_rows"] == 5
    assert result.reconciliation["counts"]["restaurants"] == 3
    assert result.reconciliation["counts"]["inspections"] == 2
    assert result.reconciliation["counts"]["violations"] == 2
    assert result.reconciliation["counts"]["exact_duplicate_surplus_rows"] == 1
    assert result.reconciliation["counts"]["error_issues"] == 0
    assert result.reconciliation["checks"]["load_eligible"] is True
    assert all((result.output_dir / f"{name}.parquet").is_file() for name in PARQUET_TABLES)

    connection = duckdb.connect()
    try:
        output = str(result.output_dir).replace("'", "''")
        restaurant = connection.execute(
            f"""
            SELECT dba, zipcode, not_yet_inspected, source_row_count
            FROM read_parquet('{output}/restaurants.parquet')
            WHERE camis = '00000003'
            """
        ).fetchone()
        assert restaurant == ("EXAMPLE PLACE", "00123", False, 3)
        assert connection.execute(
            f"""
            SELECT not_yet_inspected
            FROM read_parquet('{output}/restaurants.parquet')
            WHERE camis = '00000001'
            """
        ).fetchone()[0]

        no_violation = connection.execute(
            f"""
            SELECT inspection_status, has_violations, missing_violation_code
            FROM read_parquet('{output}/inspections.parquet')
            WHERE camis = '00000002'
            """
        ).fetchone()
        assert no_violation == ("no_violations", False, False)

        expected_inspection_id = inspection_id(
            "00000003", "2026-09-01", "Cycle Inspection / Initial Inspection"
        )
        transformed_ids = connection.execute(
            f"""
            SELECT inspection_id, violation_id, violation_code
            FROM read_parquet('{output}/violations.parquet')
            ORDER BY violation_code
            """
        ).fetchall()
        assert transformed_ids == [
            (
                expected_inspection_id,
                violation_id(expected_inspection_id, "02B"),
                "02B",
            ),
            (
                expected_inspection_id,
                violation_id(expected_inspection_id, "10F"),
                "10F",
            ),
        ]
    finally:
        connection.close()


def test_transform_quarantines_inspection_attribute_conflicts(tmp_path: Path) -> None:
    first = _base_row()
    first.update(
        {
            "CAMIS": "12345678",
            "DBA": "EXAMPLE",
            "BORO": "Queens",
            "INSPECTION DATE": "11/01/2026",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "ACTION": "Violations were cited in the following area(s).",
            "VIOLATION CODE": "02B",
            "VIOLATION DESCRIPTION": "First",
            "CRITICAL FLAG": "Critical",
            "SCORE": "10",
            "RECORD DATE": "11/04/2026",
        }
    )
    second = first.copy()
    second.update({"VIOLATION CODE": "10F", "VIOLATION DESCRIPTION": "Second", "SCORE": "20"})
    snapshot_path = _write_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T040000Z" / "restaurant_inspections.csv",
        [first, second],
    )

    result = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")

    assert result.reconciliation["counts"]["restaurants"] == 1
    assert result.reconciliation["counts"]["inspections"] == 0
    assert result.reconciliation["counts"]["violations"] == 0
    assert result.reconciliation["counts"]["inspection_conflict_groups"] == 1
    assert result.reconciliation["counts"]["error_issues"] == 2
    assert result.reconciliation["checks"]["load_eligible"] is False
    quarantine = _rows(result.output_dir / "quarantine.parquet")
    assert len(quarantine) == 2
    assert {row[4] for row in quarantine} == {"INSPECTION_ATTRIBUTE_CONFLICT"}


def test_transform_is_logically_deterministic_across_output_roots(tmp_path: Path) -> None:
    snapshot_path = _valid_fixture(
        tmp_path / "raw" / "2026-11-04" / "20261104T050000Z" / "restaurant_inspections.csv"
    )

    first = transform_snapshot(snapshot_path, output_root=tmp_path / "first")
    second = transform_snapshot(snapshot_path, output_root=tmp_path / "second")

    assert first.reconciliation == second.reconciliation
    for table in PARQUET_TABLES:
        assert _rows(first.output_dir / f"{table}.parquet") == _rows(
            second.output_dir / f"{table}.parquet"
        )


def test_transform_outputs_satisfy_stage07_schema(tmp_path: Path) -> None:
    snapshot_path = _valid_fixture(
        tmp_path / "raw" / "2026-11-04" / "20261104T060000Z" / "restaurant_inspections.csv"
    )
    result = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")
    connection = duckdb.connect()
    try:
        connection.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        output = str(result.output_dir).replace("'", "''")
        for table in ("restaurants", "inspections", "violations"):
            connection.execute(
                f"""
                INSERT INTO {table} BY NAME
                SELECT * FROM read_parquet('{output}/{table}.parquet')
                """
            )
        assert connection.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0] == 3
        assert connection.execute("SELECT COUNT(*) FROM inspections").fetchone()[0] == 2
        assert connection.execute("SELECT COUNT(*) FROM violations").fetchone()[0] == 2
    finally:
        connection.close()


def test_transform_marks_invalid_values_and_missing_keys(tmp_path: Path) -> None:
    invalid_score = _base_row()
    invalid_score.update(
        {
            "CAMIS": "12345678",
            "DBA": "EXAMPLE",
            "BORO": "Queens",
            "INSPECTION DATE": "11/01/2026",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "ACTION": "Violations were cited in the following area(s).",
            "VIOLATION CODE": "02B",
            "VIOLATION DESCRIPTION": "Example",
            "CRITICAL FLAG": "Critical",
            "SCORE": "not-a-number",
            "RECORD DATE": "11/04/2026",
        }
    )
    missing_camis = invalid_score.copy()
    missing_camis.update({"CAMIS": "", "SCORE": "10"})
    snapshot_path = _write_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T070000Z" / "restaurant_inspections.csv",
        [invalid_score, missing_camis],
    )

    result = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")
    connection = duckdb.connect()
    try:
        output = str(result.output_dir).replace("'", "''")
        score = connection.execute(
            f"""
            SELECT score_raw, score, invalid_score
            FROM read_parquet('{output}/standardized_rows.parquet')
            WHERE camis = '12345678'
            """
        ).fetchone()
        assert score == ("not-a-number", None, True)
        reasons = {
            row[0]
            for row in connection.execute(
                f"""
                SELECT reason_code
                FROM read_parquet('{output}/quality_issues.parquet')
                """
            ).fetchall()
        }
        assert {"INVALID_SCORE", "MISSING_CAMIS"} <= reasons
    finally:
        connection.close()

    assert result.reconciliation["counts"]["restaurants"] == 1
    assert result.reconciliation["counts"]["quarantined_source_rows"] == 1
    assert result.reconciliation["checks"]["load_eligible"] is False


def test_transform_quarantines_non_exact_violation_conflicts(tmp_path: Path) -> None:
    first = _base_row()
    first.update(
        {
            "CAMIS": "12345678",
            "DBA": "EXAMPLE",
            "BORO": "Queens",
            "INSPECTION DATE": "11/01/2026",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "ACTION": "Violations were cited in the following area(s).",
            "VIOLATION CODE": "02B",
            "VIOLATION DESCRIPTION": "First description",
            "CRITICAL FLAG": "Critical",
            "SCORE": "10",
            "RECORD DATE": "11/04/2026",
        }
    )
    second = first.copy()
    second["VIOLATION DESCRIPTION"] = "Changed description"
    snapshot_path = _write_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T080000Z" / "restaurant_inspections.csv",
        [first, second],
    )

    result = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")

    assert result.reconciliation["counts"]["restaurants"] == 1
    assert result.reconciliation["counts"]["inspections"] == 1
    assert result.reconciliation["counts"]["violations"] == 0
    assert result.reconciliation["counts"]["violation_conflict_groups"] == 1
    assert result.reconciliation["issues_by_reason"] == {
        "INVALID_OR_MISSING_COORDINATES": 2,
        "MISSING_ZIPCODE": 2,
        "NON_EXACT_VIOLATION_CONFLICT": 2,
    }
    assert result.reconciliation["checks"]["load_eligible"] is False


def test_transform_quarantines_restaurant_conflicts_and_dependents(tmp_path: Path) -> None:
    first = _base_row()
    first.update(
        {
            "CAMIS": "12345678",
            "DBA": "FIRST NAME",
            "BORO": "Queens",
            "INSPECTION DATE": "11/01/2026",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "ACTION": "Violations were cited in the following area(s).",
            "VIOLATION CODE": "02B",
            "VIOLATION DESCRIPTION": "First",
            "CRITICAL FLAG": "Critical",
            "SCORE": "10",
            "RECORD DATE": "11/04/2026",
        }
    )
    second = first.copy()
    second.update(
        {
            "DBA": "SECOND NAME",
            "VIOLATION CODE": "10F",
            "VIOLATION DESCRIPTION": "Second",
        }
    )
    snapshot_path = _write_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T090000Z" / "restaurant_inspections.csv",
        [first, second],
    )

    result = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")

    assert result.reconciliation["counts"]["restaurants"] == 0
    assert result.reconciliation["counts"]["inspections"] == 0
    assert result.reconciliation["counts"]["violations"] == 0
    assert result.reconciliation["counts"]["restaurant_conflict_groups"] == 1
    assert result.reconciliation["counts"]["quarantined_source_rows"] == 2
    assert result.reconciliation["checks"]["load_eligible"] is False
