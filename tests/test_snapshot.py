import csv
import json
from pathlib import Path

import pytest

from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import (
    SnapshotIntegrityError,
    find_latest_snapshot,
    sha256_file,
    validate_complete_snapshot,
)


def _write_complete_snapshot(root: Path, snapshot_id: str) -> Path:
    date = f"{snapshot_id[:4]}-{snapshot_id[4:6]}-{snapshot_id[6:8]}"
    snapshot_dir = root / date / snapshot_id
    snapshot_dir.mkdir(parents=True)
    csv_path = snapshot_dir / "restaurant_inspections.csv"
    row = {column: "" for column in SOURCE_CSV_COLUMNS}
    row.update(
        {
            "CAMIS": "12345678",
            "DBA": "EXAMPLE",
            "BORO": "Queens",
            "INSPECTION DATE": "11/01/2026",
            "RECORD DATE": "11/04/2026",
            "CRITICAL FLAG": "Not Applicable",
        }
    )
    with csv_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=SOURCE_CSV_COLUMNS)
        writer.writeheader()
        writer.writerow(row)
    metadata = {
        "snapshot_id": snapshot_id,
        "dataset_id": "43nn-pn8j",
        "file_name": csv_path.name,
        "file_size_bytes": csv_path.stat().st_size,
        "sha256": sha256_file(csv_path),
        "row_count": 1,
        "column_count": len(SOURCE_CSV_COLUMNS),
        "columns": list(SOURCE_CSV_COLUMNS),
    }
    (snapshot_dir / "snapshot_metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return snapshot_dir


def test_latest_snapshot_requires_complete_newest_bundle(tmp_path: Path) -> None:
    _write_complete_snapshot(tmp_path, "20261104T100000Z")
    incomplete = tmp_path / "2026-11-04" / "20261104T110000Z"
    incomplete.mkdir(parents=True)
    (incomplete / "restaurant_inspections.csv").write_text("incomplete", encoding="utf-8")

    with pytest.raises(SnapshotIntegrityError, match="Incomplete snapshot"):
        find_latest_snapshot(tmp_path)


def test_complete_snapshot_rejects_hash_mismatch(tmp_path: Path) -> None:
    snapshot_dir = _write_complete_snapshot(tmp_path, "20261104T100000Z")
    csv_path = snapshot_dir / "restaurant_inspections.csv"
    csv_path.write_bytes(csv_path.read_bytes().replace(b"EXAMPLE", b"CHANGED"))

    with pytest.raises(SnapshotIntegrityError, match="SHA-256 does not match"):
        validate_complete_snapshot(snapshot_dir)


def test_complete_snapshot_returns_verified_bundle(tmp_path: Path) -> None:
    snapshot_dir = _write_complete_snapshot(tmp_path, "20261104T100000Z")

    snapshot = validate_complete_snapshot(snapshot_dir)

    assert snapshot.snapshot_id == "20261104T100000Z"
    assert snapshot.row_count == 1
    assert snapshot.csv_path.name == "restaurant_inspections.csv"
