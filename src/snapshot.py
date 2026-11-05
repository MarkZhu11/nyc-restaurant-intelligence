"""Contracts for publishing, discovering, and validating complete raw snapshots."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from src.schema_contract import SOURCE_CSV_COLUMNS

CSV_FILE_NAME = "restaurant_inspections.csv"
METADATA_FILE_NAME = "snapshot_metadata.json"
SNAPSHOT_ID_PATTERN = re.compile(r"^\d{8}T\d{6}Z$")


class CSVValidationError(RuntimeError):
    """Raised when a source CSV violates the raw schema contract."""


class SnapshotIntegrityError(RuntimeError):
    """Raised when a snapshot bundle is incomplete or fails its manifest checks."""


@dataclass(frozen=True)
class CSVInspection:
    row_count: int
    columns: list[str]
    record_date_min: str | None
    record_date_max: str | None
    record_date_unique: int
    invalid_record_dates: int


@dataclass(frozen=True)
class CompleteSnapshot:
    snapshot_id: str
    snapshot_dir: Path
    csv_path: Path
    metadata_path: Path
    metadata: dict[str, Any]
    row_count: int
    columns: list[str]
    file_size_bytes: int
    sha256: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_csv(path: Path) -> CSVInspection:
    """Validate the 27-column CSV and return row and RECORD DATE metadata."""

    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise CSVValidationError("Downloaded CSV has no header") from exc

        expected = list(SOURCE_CSV_COLUMNS)
        if header != expected:
            missing = sorted(set(expected) - set(header))
            unexpected = sorted(set(header) - set(expected))
            raise CSVValidationError(
                "CSV header does not match the 27-column contract; "
                f"missing={missing}, unexpected={unexpected}"
            )

        record_date_index = header.index("RECORD DATE")
        record_dates = set()
        parsed_record_dates = []
        invalid_record_dates = 0
        row_count = 0
        for csv_line, row in enumerate(reader, start=2):
            if len(row) != len(header):
                raise CSVValidationError(
                    f"CSV row {csv_line} has {len(row)} fields; expected {len(header)}"
                )
            row_count += 1
            record_date = row[record_date_index].strip()
            if not record_date:
                continue
            record_dates.add(record_date)
            try:
                parsed_record_dates.append(datetime.strptime(record_date, "%m/%d/%Y").date())
            except ValueError:
                invalid_record_dates += 1

    if row_count == 0:
        raise CSVValidationError("Downloaded CSV contains no data rows")

    return CSVInspection(
        row_count=row_count,
        columns=header,
        record_date_min=(min(parsed_record_dates).isoformat() if parsed_record_dates else None),
        record_date_max=(max(parsed_record_dates).isoformat() if parsed_record_dates else None),
        record_date_unique=len(record_dates),
        invalid_record_dates=invalid_record_dates,
    )


def validate_csv(path: Path) -> tuple[int, list[str]]:
    inspection = inspect_csv(path)
    return inspection.row_count, inspection.columns


def _load_metadata(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotIntegrityError(f"Cannot read snapshot metadata {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SnapshotIntegrityError(f"Snapshot metadata must be an object: {path}")
    return payload


def validate_complete_snapshot(
    snapshot: Path,
    *,
    expected_dataset_id: str = "43nn-pn8j",
) -> CompleteSnapshot:
    """Fail closed unless CSV and metadata form a complete, matching snapshot."""

    snapshot_dir = snapshot.parent if snapshot.name == CSV_FILE_NAME else snapshot
    csv_path = snapshot_dir / CSV_FILE_NAME
    metadata_path = snapshot_dir / METADATA_FILE_NAME
    missing = [str(path) for path in (csv_path, metadata_path) if not path.is_file()]
    if missing:
        raise SnapshotIntegrityError(
            f"Incomplete snapshot {snapshot_dir}; missing required files: {missing}"
        )

    metadata = _load_metadata(metadata_path)
    required = {
        "snapshot_id",
        "dataset_id",
        "file_name",
        "file_size_bytes",
        "sha256",
        "row_count",
        "column_count",
        "columns",
    }
    missing_keys = sorted(required - metadata.keys())
    if missing_keys:
        raise SnapshotIntegrityError(f"Snapshot metadata is missing required keys: {missing_keys}")

    snapshot_id = str(metadata["snapshot_id"])
    if snapshot_id != snapshot_dir.name:
        raise SnapshotIntegrityError(
            f"Snapshot ID {snapshot_id!r} does not match directory {snapshot_dir.name!r}"
        )
    if not SNAPSHOT_ID_PATTERN.fullmatch(snapshot_id):
        raise SnapshotIntegrityError(f"Invalid snapshot ID format: {snapshot_id!r}")
    if metadata["dataset_id"] != expected_dataset_id:
        raise SnapshotIntegrityError(
            f"Snapshot dataset_id={metadata['dataset_id']!r}; expected {expected_dataset_id!r}"
        )
    if metadata["file_name"] != CSV_FILE_NAME:
        raise SnapshotIntegrityError(
            f"Snapshot file_name={metadata['file_name']!r}; expected {CSV_FILE_NAME!r}"
        )

    actual_size = csv_path.stat().st_size
    if metadata["file_size_bytes"] != actual_size:
        raise SnapshotIntegrityError(
            "Snapshot file size does not match metadata: "
            f"actual={actual_size}, metadata={metadata['file_size_bytes']}"
        )
    actual_sha256 = sha256_file(csv_path)
    if metadata["sha256"] != actual_sha256:
        raise SnapshotIntegrityError(
            "Snapshot SHA-256 does not match metadata: "
            f"actual={actual_sha256}, metadata={metadata['sha256']}"
        )

    try:
        inspection = inspect_csv(csv_path)
    except CSVValidationError as exc:
        raise SnapshotIntegrityError(f"Snapshot CSV validation failed: {exc}") from exc
    if metadata["row_count"] != inspection.row_count:
        raise SnapshotIntegrityError(
            "Snapshot row count does not match metadata: "
            f"actual={inspection.row_count}, metadata={metadata['row_count']}"
        )
    if metadata["column_count"] != len(inspection.columns):
        raise SnapshotIntegrityError(
            "Snapshot column count does not match metadata: "
            f"actual={len(inspection.columns)}, metadata={metadata['column_count']}"
        )
    if metadata["columns"] != inspection.columns:
        raise SnapshotIntegrityError("Snapshot columns do not match metadata")

    return CompleteSnapshot(
        snapshot_id=snapshot_id,
        snapshot_dir=snapshot_dir,
        csv_path=csv_path,
        metadata_path=metadata_path,
        metadata=metadata,
        row_count=inspection.row_count,
        columns=inspection.columns,
        file_size_bytes=actual_size,
        sha256=actual_sha256,
    )


def find_latest_snapshot(raw_root: Path) -> Path:
    """Return the newest timestamped snapshot only after full bundle validation."""

    snapshot_dirs = sorted(
        path
        for path in raw_root.glob("????-??-??/*")
        if path.is_dir() and SNAPSHOT_ID_PATTERN.fullmatch(path.name)
    )
    if not snapshot_dirs:
        raise FileNotFoundError(f"No timestamped snapshot found under {raw_root}")
    return validate_complete_snapshot(snapshot_dirs[-1]).csv_path
