"""Validate Stage 08 artifacts and idempotently load them into DuckDB."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb

from src.config import PROJECT_ROOT, Settings, get_settings
from src.snapshot import SNAPSHOT_ID_PATTERN, sha256_file

CORE_TABLES = ("restaurants", "inspections", "violations")
PARQUET_ARTIFACTS = (
    "standardized_rows.parquet",
    "restaurants.parquet",
    "inspections.parquet",
    "violations.parquet",
    "quality_issues.parquet",
    "quarantine.parquet",
)
REQUIRED_ARTIFACTS = (*PARQUET_ARTIFACTS, "reconciliation.json")
CORE_SCHEMA_SQL = PROJECT_ROOT / "sql" / "001_create_core_schema.sql"
LOAD_METADATA_SQL = PROJECT_ROOT / "sql" / "002_create_load_metadata.sql"


class TransformOutputError(RuntimeError):
    """Raised when Stage 08 artifacts fail manifest or reconciliation validation."""


class LoadError(RuntimeError):
    """Raised when a transactional DuckDB load cannot be safely committed."""


@dataclass(frozen=True)
class ValidatedTransform:
    snapshot_id: str
    transform_dir: Path
    source_sha256: str
    transform_version: int
    transform_fingerprint: str
    transform_manifest_sha256: str
    artifacts: dict[str, Path]
    artifact_metadata: dict[str, dict[str, Any]]
    reconciliation: dict[str, Any]


@dataclass(frozen=True)
class LoadResult:
    snapshot_id: str
    database_path: Path
    transform_fingerprint: str
    already_loaded: bool
    restaurants_rows: int
    inspections_rows: int
    violations_rows: int
    integrity: dict[str, int]
    loaded_at_utc: str

    def as_json(self) -> dict[str, Any]:
        payload = asdict(self)
        try:
            payload["database_path"] = str(
                self.database_path.resolve().relative_to(Path.cwd().resolve())
            )
        except ValueError:
            payload["database_path"] = str(self.database_path)
        return payload


def _read_json(path: Path, *, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TransformOutputError(f"Cannot read {label} {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise TransformOutputError(f"{label} must be a JSON object: {path}")
    return payload


def _canonical_fingerprint(
    *,
    snapshot_id: str,
    source_sha256: str,
    transform_version: int,
    artifact_metadata: dict[str, dict[str, Any]],
) -> str:
    identity = {
        "snapshot_id": snapshot_id,
        "source_sha256": source_sha256,
        "transform_version": transform_version,
        "artifacts": {
            name: {
                "row_count": metadata.get("row_count"),
                "sha256": metadata["sha256"],
            }
            for name, metadata in sorted(artifact_metadata.items())
        },
    }
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parquet_counts(paths: dict[str, Path]) -> dict[str, int]:
    connection = duckdb.connect()
    try:
        counts = {}
        for name, path in paths.items():
            escaped = str(path.resolve()).replace("'", "''")
            try:
                count = connection.execute(
                    f"SELECT COUNT(*) FROM read_parquet('{escaped}')"
                ).fetchone()[0]
            except duckdb.Error as exc:
                raise TransformOutputError(f"Cannot read Parquet artifact {path}: {exc}") from exc
            counts[name] = int(count)
        return counts
    finally:
        connection.close()


def validate_transform_output(transform_dir: Path) -> ValidatedTransform:
    """Fail closed unless every Stage 08 artifact matches its manifest and gate."""

    transform_dir = transform_dir.resolve()
    if not transform_dir.is_dir():
        raise TransformOutputError(f"Transform output directory does not exist: {transform_dir}")
    if not SNAPSHOT_ID_PATTERN.fullmatch(transform_dir.name):
        raise TransformOutputError(
            f"Invalid transform Snapshot directory name: {transform_dir.name}"
        )

    manifest_path = transform_dir / "transform_manifest.json"
    reconciliation_path = transform_dir / "reconciliation.json"
    if not manifest_path.is_file() or not reconciliation_path.is_file():
        raise TransformOutputError(
            f"Incomplete transform output {transform_dir}; manifest or reconciliation is missing"
        )

    manifest = _read_json(manifest_path, label="transform manifest")
    reconciliation = _read_json(reconciliation_path, label="reconciliation")
    required_manifest_keys = {
        "manifest_version",
        "transform_version",
        "snapshot_id",
        "source_sha256",
        "load_eligible",
        "artifacts",
    }
    missing_keys = sorted(required_manifest_keys - manifest.keys())
    if missing_keys:
        raise TransformOutputError(f"Transform manifest is missing keys: {missing_keys}")
    if manifest["manifest_version"] != 1:
        raise TransformOutputError(
            f"Unsupported transform manifest version: {manifest['manifest_version']}"
        )
    snapshot_id = str(manifest["snapshot_id"])
    if snapshot_id != transform_dir.name:
        raise TransformOutputError(
            f"Manifest snapshot_id={snapshot_id!r} does not match directory {transform_dir.name!r}"
        )
    source_sha256 = str(manifest["source_sha256"])
    if len(source_sha256) != 64:
        raise TransformOutputError("Transform manifest source SHA-256 is invalid")
    try:
        transform_version = int(manifest["transform_version"])
    except (TypeError, ValueError) as exc:
        raise TransformOutputError("Transform version must be an integer") from exc

    artifact_metadata = manifest["artifacts"]
    if not isinstance(artifact_metadata, dict):
        raise TransformOutputError("Transform manifest artifacts must be an object")
    missing_artifacts = sorted(set(REQUIRED_ARTIFACTS) - artifact_metadata.keys())
    if missing_artifacts:
        raise TransformOutputError(
            f"Transform manifest is missing required artifacts: {missing_artifacts}"
        )

    artifact_paths: dict[str, Path] = {}
    for name in REQUIRED_ARTIFACTS:
        metadata = artifact_metadata[name]
        if not isinstance(metadata, dict):
            raise TransformOutputError(f"Artifact metadata must be an object: {name}")
        if "sha256" not in metadata or "file_size_bytes" not in metadata:
            raise TransformOutputError(f"Artifact metadata is incomplete: {name}")
        path = transform_dir / name
        if not path.is_file():
            raise TransformOutputError(f"Transform artifact is missing: {path}")
        actual_size = path.stat().st_size
        if metadata["file_size_bytes"] != actual_size:
            raise TransformOutputError(
                f"Artifact size mismatch for {name}: actual={actual_size}, "
                f"manifest={metadata['file_size_bytes']}"
            )
        actual_sha256 = sha256_file(path)
        if metadata["sha256"] != actual_sha256:
            raise TransformOutputError(
                f"Artifact SHA-256 mismatch for {name}: actual={actual_sha256}, "
                f"manifest={metadata['sha256']}"
            )
        artifact_paths[name] = path

    parquet_paths = {name: artifact_paths[name] for name in PARQUET_ARTIFACTS}
    actual_parquet_counts = _parquet_counts(parquet_paths)
    for name, actual_count in actual_parquet_counts.items():
        expected_count = artifact_metadata[name].get("row_count")
        if expected_count != actual_count:
            raise TransformOutputError(
                f"Artifact row count mismatch for {name}: actual={actual_count}, "
                f"manifest={expected_count}"
            )

    if reconciliation.get("snapshot_id") != snapshot_id:
        raise TransformOutputError("Reconciliation snapshot_id does not match manifest")
    if reconciliation.get("source_sha256") != source_sha256:
        raise TransformOutputError("Reconciliation source SHA-256 does not match manifest")
    if reconciliation.get("transform_version") != transform_version:
        raise TransformOutputError("Reconciliation transform version does not match manifest")
    counts = reconciliation.get("counts")
    checks = reconciliation.get("checks")
    if not isinstance(counts, dict) or not isinstance(checks, dict):
        raise TransformOutputError("Reconciliation counts/checks must be objects")
    if manifest["load_eligible"] is not True or checks.get("load_eligible") is not True:
        raise TransformOutputError("Transform output is not eligible for loading")
    failed_checks = sorted(name for name, passed in checks.items() if passed is not True)
    if failed_checks:
        raise TransformOutputError(f"Reconciliation checks failed: {failed_checks}")
    if counts.get("error_issues") != 0 or counts.get("quarantined_source_rows") != 0:
        raise TransformOutputError("Transform output contains ERROR or quarantined source rows")

    expected_counts = {
        "standardized_rows.parquet": counts.get("staging_rows"),
        "restaurants.parquet": counts.get("restaurants"),
        "inspections.parquet": counts.get("inspections"),
        "violations.parquet": counts.get("violations"),
        "quality_issues.parquet": counts.get("quality_issues"),
        "quarantine.parquet": counts.get("error_issues"),
    }
    for name, expected_count in expected_counts.items():
        if actual_parquet_counts[name] != expected_count:
            raise TransformOutputError(
                f"Reconciliation count mismatch for {name}: "
                f"actual={actual_parquet_counts[name]}, reconciliation={expected_count}"
            )

    fingerprint = _canonical_fingerprint(
        snapshot_id=snapshot_id,
        source_sha256=source_sha256,
        transform_version=transform_version,
        artifact_metadata=artifact_metadata,
    )
    return ValidatedTransform(
        snapshot_id=snapshot_id,
        transform_dir=transform_dir,
        source_sha256=source_sha256,
        transform_version=transform_version,
        transform_fingerprint=fingerprint,
        transform_manifest_sha256=sha256_file(manifest_path),
        artifacts=artifact_paths,
        artifact_metadata=artifact_metadata,
        reconciliation=reconciliation,
    )


def find_latest_transform_output(staging_root: Path) -> Path:
    candidates = sorted(
        path
        for path in staging_root.iterdir()
        if path.is_dir() and SNAPSHOT_ID_PATTERN.fullmatch(path.name)
    )
    if not candidates:
        raise FileNotFoundError(f"No timestamped transform output found under {staging_root}")
    validate_transform_output(candidates[-1])
    return candidates[-1]


def _path_sql(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


def _snapshot_counts(connection: duckdb.DuckDBPyConnection, snapshot_id: str) -> dict[str, int]:
    return {
        table: int(
            connection.execute(
                f"SELECT COUNT(*) FROM {table} WHERE snapshot_id = ?", [snapshot_id]
            ).fetchone()[0]
        )
        for table in CORE_TABLES
    }


def _integrity_metrics(connection: duckdb.DuckDBPyConnection, snapshot_id: str) -> dict[str, int]:
    queries = {
        "restaurant_primary_key_duplicates": """
            SELECT COUNT(*) FROM (
                SELECT snapshot_id, camis
                FROM restaurants WHERE snapshot_id = ?
                GROUP BY snapshot_id, camis HAVING COUNT(*) > 1
            )
        """,
        "inspection_primary_key_duplicates": """
            SELECT COUNT(*) FROM (
                SELECT snapshot_id, inspection_id
                FROM inspections WHERE snapshot_id = ?
                GROUP BY snapshot_id, inspection_id HAVING COUNT(*) > 1
            )
        """,
        "inspection_candidate_key_duplicates": """
            SELECT COUNT(*) FROM (
                SELECT snapshot_id, camis, inspection_date, inspection_type
                FROM inspections WHERE snapshot_id = ?
                GROUP BY snapshot_id, camis, inspection_date, inspection_type
                HAVING COUNT(*) > 1
            )
        """,
        "violation_primary_key_duplicates": """
            SELECT COUNT(*) FROM (
                SELECT snapshot_id, violation_id
                FROM violations WHERE snapshot_id = ?
                GROUP BY snapshot_id, violation_id HAVING COUNT(*) > 1
            )
        """,
        "violation_candidate_key_duplicates": """
            SELECT COUNT(*) FROM (
                SELECT snapshot_id, inspection_id, violation_code
                FROM violations WHERE snapshot_id = ?
                GROUP BY snapshot_id, inspection_id, violation_code
                HAVING COUNT(*) > 1
            )
        """,
        "orphan_inspections": """
            SELECT COUNT(*)
            FROM inspections i
            ANTI JOIN restaurants r
              ON r.snapshot_id = i.snapshot_id AND r.camis = i.camis
            WHERE i.snapshot_id = ?
        """,
        "orphan_violations": """
            SELECT COUNT(*)
            FROM violations v
            ANTI JOIN inspections i
              ON i.snapshot_id = v.snapshot_id AND i.inspection_id = v.inspection_id
            WHERE v.snapshot_id = ?
        """,
    }
    return {
        name: int(connection.execute(query, [snapshot_id]).fetchone()[0])
        for name, query in queries.items()
    }


def _validate_loaded_snapshot(
    connection: duckdb.DuckDBPyConnection,
    validated: ValidatedTransform,
) -> tuple[dict[str, int], dict[str, int]]:
    counts = _snapshot_counts(connection, validated.snapshot_id)
    expected = {
        "restaurants": int(validated.reconciliation["counts"]["restaurants"]),
        "inspections": int(validated.reconciliation["counts"]["inspections"]),
        "violations": int(validated.reconciliation["counts"]["violations"]),
    }
    if counts != expected:
        raise LoadError(f"Loaded row counts do not match Transform output: {counts} != {expected}")
    integrity = _integrity_metrics(connection, validated.snapshot_id)
    failures = {name: value for name, value in integrity.items() if value != 0}
    if failures:
        raise LoadError(f"Loaded snapshot failed integrity validation: {failures}")
    return counts, integrity


def load_transform_output(
    transform_dir: Path,
    *,
    database_path: Path,
    core_schema_path: Path = CORE_SCHEMA_SQL,
    metadata_schema_path: Path = LOAD_METADATA_SQL,
) -> LoadResult:
    """Validate and transactionally load one Snapshot, or verify an existing load."""

    validated = validate_transform_output(transform_dir)
    core_sql = core_schema_path.read_text(encoding="utf-8")
    metadata_sql = metadata_schema_path.read_text(encoding="utf-8")
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(database_path))
    transaction_active = False
    try:
        connection.execute("BEGIN TRANSACTION")
        transaction_active = True
        connection.execute(core_sql)
        connection.execute(metadata_sql)

        existing = connection.execute(
            """
            SELECT
                source_sha256,
                transform_version,
                transform_fingerprint,
                transform_manifest_sha256,
                restaurants_rows,
                inspections_rows,
                violations_rows,
                loaded_at_utc
            FROM loaded_snapshots
            WHERE snapshot_id = ?
            """,
            [validated.snapshot_id],
        ).fetchone()
        if existing is not None:
            (
                source_sha256,
                version,
                fingerprint,
                _,
                restaurant_rows,
                inspection_rows,
                violation_rows,
                loaded_at,
            ) = existing
            expected_metadata = (
                validated.source_sha256,
                validated.transform_version,
                validated.transform_fingerprint,
                int(validated.reconciliation["counts"]["restaurants"]),
                int(validated.reconciliation["counts"]["inspections"]),
                int(validated.reconciliation["counts"]["violations"]),
            )
            actual_metadata = (
                source_sha256,
                int(version),
                fingerprint,
                int(restaurant_rows),
                int(inspection_rows),
                int(violation_rows),
            )
            if actual_metadata != expected_metadata:
                raise LoadError(
                    "Snapshot is already registered with different source, artifacts, or counts"
                )
            counts, integrity = _validate_loaded_snapshot(connection, validated)
            connection.execute("COMMIT")
            transaction_active = False
            return LoadResult(
                snapshot_id=validated.snapshot_id,
                database_path=database_path.resolve(),
                transform_fingerprint=validated.transform_fingerprint,
                already_loaded=True,
                restaurants_rows=counts["restaurants"],
                inspections_rows=counts["inspections"],
                violations_rows=counts["violations"],
                integrity=integrity,
                loaded_at_utc=_timestamp_text(loaded_at),
            )

        preexisting_counts = _snapshot_counts(connection, validated.snapshot_id)
        if any(preexisting_counts.values()):
            raise LoadError(
                "Business rows exist for the Snapshot without a committed load marker: "
                f"{preexisting_counts}"
            )

        for table in CORE_TABLES:
            parquet = _path_sql(validated.artifacts[f"{table}.parquet"])
            connection.execute(
                f"INSERT INTO {table} BY NAME SELECT * FROM read_parquet('{parquet}')"
            )

        counts, integrity = _validate_loaded_snapshot(connection, validated)
        connection.execute(
            """
            INSERT INTO loaded_snapshots (
                snapshot_id,
                source_sha256,
                transform_version,
                transform_fingerprint,
                transform_manifest_sha256,
                restaurants_rows,
                inspections_rows,
                violations_rows
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                validated.snapshot_id,
                validated.source_sha256,
                validated.transform_version,
                validated.transform_fingerprint,
                validated.transform_manifest_sha256,
                counts["restaurants"],
                counts["inspections"],
                counts["violations"],
            ],
        )
        loaded_at = connection.execute(
            "SELECT loaded_at_utc FROM loaded_snapshots WHERE snapshot_id = ?",
            [validated.snapshot_id],
        ).fetchone()[0]
        connection.execute("COMMIT")
        transaction_active = False
        return LoadResult(
            snapshot_id=validated.snapshot_id,
            database_path=database_path.resolve(),
            transform_fingerprint=validated.transform_fingerprint,
            already_loaded=False,
            restaurants_rows=counts["restaurants"],
            inspections_rows=counts["inspections"],
            violations_rows=counts["violations"],
            integrity=integrity,
            loaded_at_utc=_timestamp_text(loaded_at),
        )
    except (duckdb.Error, OSError) as exc:
        if transaction_active:
            connection.execute("ROLLBACK")
        if isinstance(exc, LoadError):
            raise
        raise LoadError(f"DuckDB load failed: {exc}") from exc
    except Exception:
        if transaction_active:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def _timestamp_text(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transform-dir", type=Path, default=None)
    parser.add_argument("--database", type=Path, default=None)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/stage09_load_report.json"),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings: Settings = get_settings()
    transform_dir = args.transform_dir or find_latest_transform_output(settings.staging_data_dir)
    database_path = args.database or settings.duckdb_path
    result = load_transform_output(transform_dir, database_path=database_path)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(result.as_json(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Snapshot: {result.snapshot_id}")
    print(f"Database: {result.database_path}")
    print(f"Already loaded: {result.already_loaded}")
    print(
        "Rows: "
        f"{result.restaurants_rows} restaurants, "
        f"{result.inspections_rows} inspections, "
        f"{result.violations_rows} violations"
    )


if __name__ == "__main__":
    main()
