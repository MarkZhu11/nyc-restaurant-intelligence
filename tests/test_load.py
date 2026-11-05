import csv
import json
from pathlib import Path

import duckdb
import pytest

from src.load import (
    LoadError,
    TransformOutputError,
    find_latest_transform_output,
    load_transform_output,
    validate_transform_output,
)
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import sha256_file
from src.transform import transform_snapshot

EXAMPLE_SQL = Path(__file__).parents[1] / "sql" / "010_example_queries.sql"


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


def _valid_snapshot(path: Path) -> Path:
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
    violation = _base_row()
    violation.update(
        {
            "CAMIS": "00000003",
            "DBA": "EXAMPLE",
            "BORO": "Brooklyn",
            "ZIPCODE": "11201",
            "CUISINE DESCRIPTION": "Italian",
            "INSPECTION DATE": "09/01/2026",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "ACTION": "Violations were cited in the following area(s).",
            "VIOLATION CODE": "02B",
            "VIOLATION DESCRIPTION": "Example violation",
            "CRITICAL FLAG": "Critical",
            "SCORE": "12",
            "GRADE": "A",
            "GRADE DATE": "09/01/2026",
            "RECORD DATE": "11/04/2026",
        }
    )
    return _write_snapshot(path, [placeholder, no_violation, violation])


def test_load_is_transactional_and_idempotent(tmp_path: Path) -> None:
    snapshot_path = _valid_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T100000Z" / "restaurant_inspections.csv"
    )
    transformed = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")
    database_path = tmp_path / "processed" / "test.duckdb"

    first = load_transform_output(transformed.output_dir, database_path=database_path)
    second = load_transform_output(transformed.output_dir, database_path=database_path)

    assert first.already_loaded is False
    assert second.already_loaded is True
    assert first.loaded_at_utc == second.loaded_at_utc
    assert (first.restaurants_rows, first.inspections_rows, first.violations_rows) == (3, 2, 1)
    assert first.integrity == second.integrity
    assert set(first.integrity.values()) == {0}

    connection = duckdb.connect(str(database_path))
    try:
        assert connection.execute("SELECT COUNT(*) FROM loaded_snapshots").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0] == 3
        assert connection.execute("SELECT COUNT(*) FROM inspections").fetchone()[0] == 2
        assert connection.execute("SELECT COUNT(*) FROM violations").fetchone()[0] == 1
        connection.execute(EXAMPLE_SQL.read_text(encoding="utf-8"))
    finally:
        connection.close()


def test_same_artifacts_with_new_manifest_timestamp_are_idempotent(tmp_path: Path) -> None:
    snapshot_path = _valid_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T110000Z" / "restaurant_inspections.csv"
    )
    first_transform = transform_snapshot(snapshot_path, output_root=tmp_path / "first")
    second_transform = transform_snapshot(snapshot_path, output_root=tmp_path / "second")
    database_path = tmp_path / "test.duckdb"

    first = load_transform_output(first_transform.output_dir, database_path=database_path)
    second = load_transform_output(second_transform.output_dir, database_path=database_path)

    assert first.transform_fingerprint == second.transform_fingerprint
    assert first.already_loaded is False
    assert second.already_loaded is True


def test_manifest_validation_rejects_tampered_artifact_before_database_write(
    tmp_path: Path,
) -> None:
    snapshot_path = _valid_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T120000Z" / "restaurant_inspections.csv"
    )
    transformed = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")
    restaurant_artifact = transformed.output_dir / "restaurants.parquet"
    restaurant_artifact.write_bytes(restaurant_artifact.read_bytes() + b"tampered")
    database_path = tmp_path / "test.duckdb"

    with pytest.raises(TransformOutputError, match="size mismatch"):
        load_transform_output(transformed.output_dir, database_path=database_path)

    assert not database_path.exists()


def test_load_rejects_transform_with_error_quarantine(tmp_path: Path) -> None:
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
    second.update({"VIOLATION CODE": "10F", "SCORE": "20"})
    snapshot_path = _write_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T130000Z" / "restaurant_inspections.csv",
        [first, second],
    )
    transformed = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")
    database_path = tmp_path / "test.duckdb"

    with pytest.raises(TransformOutputError, match="not eligible"):
        load_transform_output(transformed.output_dir, database_path=database_path)

    assert not database_path.exists()


def test_latest_transform_output_fails_closed_on_incomplete_newest_directory(
    tmp_path: Path,
) -> None:
    snapshot_path = _valid_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T140000Z" / "restaurant_inspections.csv"
    )
    transform_snapshot(snapshot_path, output_root=tmp_path / "staging")
    incomplete = tmp_path / "staging" / "20261104T150000Z"
    incomplete.mkdir()
    (incomplete / "transform_manifest.json").write_text("{}", encoding="utf-8")

    with pytest.raises(TransformOutputError, match="manifest or reconciliation is missing"):
        find_latest_transform_output(tmp_path / "staging")


def test_validate_transform_output_returns_verified_fingerprint(tmp_path: Path) -> None:
    snapshot_path = _valid_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T160000Z" / "restaurant_inspections.csv"
    )
    transformed = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")

    validated = validate_transform_output(transformed.output_dir)

    assert validated.snapshot_id == "20261104T160000Z"
    assert len(validated.transform_fingerprint) == 64
    assert len(validated.transform_manifest_sha256) == 64


def test_schema_failure_rolls_back_all_database_tables(tmp_path: Path) -> None:
    snapshot_path = _valid_snapshot(
        tmp_path / "raw" / "2026-11-04" / "20261104T170000Z" / "restaurant_inspections.csv"
    )
    transformed = transform_snapshot(snapshot_path, output_root=tmp_path / "staging")
    invalid_metadata_sql = tmp_path / "invalid_metadata.sql"
    invalid_metadata_sql.write_text("THIS IS NOT VALID SQL;", encoding="utf-8")
    database_path = tmp_path / "test.duckdb"

    with pytest.raises(LoadError, match="DuckDB load failed"):
        load_transform_output(
            transformed.output_dir,
            database_path=database_path,
            metadata_schema_path=invalid_metadata_sql,
        )

    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        table_count = connection.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchone()[0]
        assert table_count == 0
    finally:
        connection.close()
