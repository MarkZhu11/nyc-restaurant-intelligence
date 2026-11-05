import csv
import json
from pathlib import Path

from src.profile import profile_snapshot
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import sha256_file


def _base_row() -> dict[str, str]:
    return {column: "" for column in SOURCE_CSV_COLUMNS}


def _write_fixture(path: Path) -> None:
    path.parent.mkdir(parents=True)
    rows = []

    placeholder = _base_row()
    placeholder.update(
        {
            "CAMIS": "00000001",
            "DBA": "NEW PLACE",
            "BORO": "0",
            "ZIPCODE": "07304",
            "INSPECTION DATE": "01/01/1900",
            "RECORD DATE": "11/04/2026",
            "CRITICAL FLAG": "Not Applicable",
            "Latitude": "40.75",
            "Longitude": "-73.90",
            "Location": "POINT (-73.90 40.75)",
        }
    )
    rows.append(placeholder)

    no_violation = _base_row()
    no_violation.update(
        {
            "CAMIS": "00000002",
            "DBA": "CLEAN PLACE",
            "BORO": "Queens",
            "ZIPCODE": "11368",
            "INSPECTION DATE": "10/01/2009",
            "INSPECTION TYPE": "Cycle Inspection / Initial Inspection",
            "ACTION": "No violations were recorded at the time of this inspection.",
            "CRITICAL FLAG": "Not Applicable",
            "SCORE": "0",
            "RECORD DATE": "11/04/2026",
            "Latitude": "40.75",
            "Longitude": "-73.90",
            "Location": "POINT (-73.90 40.75)",
        }
    )
    rows.append(no_violation)

    violation = _base_row()
    violation.update(
        {
            "CAMIS": "00000003",
            "DBA": "EXAMPLE",
            "BORO": "Brooklyn",
            "ZIPCODE": "ABCDE",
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
            "Latitude": "0",
            "Longitude": "0",
        }
    )
    rows.append(violation)

    second_violation = violation.copy()
    second_violation["VIOLATION CODE"] = "10F"
    second_violation["VIOLATION DESCRIPTION"] = "Second violation"
    rows.append(second_violation)
    rows.append(second_violation.copy())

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


def test_profile_snapshot_computes_core_quality_metrics(tmp_path: Path) -> None:
    snapshot_path = tmp_path / "2026-11-04" / "20261104T000000Z" / "restaurant_inspections.csv"
    _write_fixture(snapshot_path)

    profile = profile_snapshot(snapshot_path)

    assert profile["row_count"] == 5
    assert profile["column_count"] == 27
    assert profile["overview"]["distinct_camis"] == 3
    assert profile["overview"]["placeholder_inspection_dates"] == 1
    assert profile["overview"]["inspection_dates_before_2010"] == 1
    assert profile["overview"]["inspection_dates_over_10_years_old"] == 1
    assert profile["score"]["missing"] == 1
    assert profile["score"]["score_zero"] == 1
    assert profile["duplicates"]["exact_duplicate_groups"] == 1
    assert profile["duplicates"]["exact_duplicate_surplus_rows"] == 1
    assert profile["duplicates"]["repeated_candidate_inspection_groups"] == 1
    assert profile["geography"]["zero_zero_coordinates"] == 3
    assert profile["geography"]["invalid_zipcode_format"] == 3
    assert profile["geography"]["outside_nyc_zip_numeric_range"] == 1
    assert profile["modeling"]["inspection_key"]["candidate_inspections"] == 2
    assert profile["modeling"]["inspection_key"]["multiple_nonnull_score_conflicts"] == 0
    assert profile["modeling"]["inspection_key"]["distinct_inspection_violation_codes"] == 2
    assert profile["modeling"]["restaurant_attribute_consistency"]["dba_conflicts"] == 0
    assert profile["modeling"]["duplicate_violation_codes"] == {
        "duplicate_code_groups": 1,
        "rows_in_duplicate_code_groups": 2,
        "duplicate_code_surplus_rows": 1,
        "max_rows_per_code_group": 2,
        "non_exact_duplicate_code_groups": 0,
        "non_exact_duplicate_surplus_rows": 0,
        "exact_duplicate_surplus_rows_in_code_groups": 1,
    }
    assert profile["cross_field"]["violation_fields"]["code_description_presence_mismatches"] == 0
    assert profile["enum_drift"]["boro"]["unexpected_values"] == ["0"]


def test_profile_reports_candidate_key_and_restaurant_attribute_conflicts(
    tmp_path: Path,
) -> None:
    snapshot_path = tmp_path / "2026-11-04" / "20261104T010000Z" / "restaurant_inspections.csv"
    snapshot_path.parent.mkdir(parents=True)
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
            "VIOLATION DESCRIPTION": "Example",
            "CRITICAL FLAG": "Critical",
            "SCORE": "10",
            "RECORD DATE": "11/04/2026",
        }
    )
    second = first.copy()
    second.update({"DBA": "SECOND NAME", "VIOLATION CODE": "10F", "SCORE": "20"})
    with snapshot_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=SOURCE_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows([first, second])
    metadata = {
        "snapshot_id": snapshot_path.parent.name,
        "dataset_id": "43nn-pn8j",
        "file_name": snapshot_path.name,
        "file_size_bytes": snapshot_path.stat().st_size,
        "sha256": sha256_file(snapshot_path),
        "row_count": 2,
        "column_count": len(SOURCE_CSV_COLUMNS),
        "columns": list(SOURCE_CSV_COLUMNS),
    }
    snapshot_path.with_name("snapshot_metadata.json").write_text(
        json.dumps(metadata), encoding="utf-8"
    )

    profile = profile_snapshot(snapshot_path)

    assert profile["modeling"]["inspection_key"]["multiple_nonnull_score_conflicts"] == 1
    assert profile["modeling"]["restaurant_attribute_consistency"]["dba_conflicts"] == 1
    assert profile["modeling"]["conflict_examples"]["inspection"][0]["camis"] == "12345678"
    assert profile["modeling"]["conflict_examples"]["restaurant"][0]["camis"] == "12345678"


def test_profile_distinguishes_non_exact_duplicate_violation_codes(tmp_path: Path) -> None:
    snapshot_path = tmp_path / "2026-11-04" / "20261104T020000Z" / "restaurant_inspections.csv"
    snapshot_path.parent.mkdir(parents=True)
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
    with snapshot_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=SOURCE_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows([first, second])
    metadata = {
        "snapshot_id": snapshot_path.parent.name,
        "dataset_id": "43nn-pn8j",
        "file_name": snapshot_path.name,
        "file_size_bytes": snapshot_path.stat().st_size,
        "sha256": sha256_file(snapshot_path),
        "row_count": 2,
        "column_count": len(SOURCE_CSV_COLUMNS),
        "columns": list(SOURCE_CSV_COLUMNS),
    }
    snapshot_path.with_name("snapshot_metadata.json").write_text(
        json.dumps(metadata), encoding="utf-8"
    )

    profile = profile_snapshot(snapshot_path)

    duplicate_codes = profile["modeling"]["duplicate_violation_codes"]
    assert duplicate_codes["non_exact_duplicate_code_groups"] == 1
    assert duplicate_codes["non_exact_duplicate_surplus_rows"] == 1
    assert duplicate_codes["exact_duplicate_surplus_rows_in_code_groups"] == 0
    assert profile["modeling"]["conflict_examples"]["violation"][0]["violation_code"] == "02B"
