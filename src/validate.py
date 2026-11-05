"""Independently validate a loaded DuckDB Snapshot against its immutable Raw CSV."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from src.config import PROJECT_ROOT, Settings, get_settings
from src.keys import inspection_id as expected_inspection_id
from src.keys import violation_id as expected_violation_id
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import CompleteSnapshot, validate_complete_snapshot

VALIDATION_VERSION = 1
VALIDATION_SQL = PROJECT_ROOT / "sql" / "020_validation_checks.sql"
REQUIRED_TABLES = {"loaded_snapshots", "restaurants", "inspections", "violations"}
DEFAULT_LINEAGE_SAMPLE_COUNT = 6

CHECK_HEADER = re.compile(
    r"^-- check: (?P<name>[a-z0-9_.-]+)\n"
    r"-- description: (?P<description>[^\n]+)\n",
    re.MULTILINE,
)


class ValidationSetupError(RuntimeError):
    """Raised when Validation inputs are absent, ambiguous, or structurally unusable."""


@dataclass(frozen=True)
class ValidationCheck:
    name: str
    category: str
    description: str
    failure_count: int
    passed: bool


@dataclass(frozen=True)
class ValidationResult:
    validation_version: int
    snapshot_id: str
    database_path: Path
    raw_snapshot_path: Path
    source_sha256: str
    generated_at_utc: str
    overall_pass: bool
    summary: dict[str, int]
    checks: list[ValidationCheck]
    reconciliation: dict[str, Any]
    lineage_samples: list[dict[str, Any]]
    validation_fingerprint: str
    repeatability: dict[str, Any]

    def as_json(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["database_path"] = _display_path(self.database_path)
        payload["raw_snapshot_path"] = _display_path(self.raw_snapshot_path)
        return payload


@dataclass(frozen=True)
class SQLCheck:
    name: str
    description: str
    query: str


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path.resolve())


def _identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _normalized(column: str) -> str:
    quoted = _identifier(column)
    return f"NULLIF(REGEXP_REPLACE(TRIM({quoted}), '\\s+', ' ', 'g'), '')"


def _parse_validation_sql(path: Path) -> list[SQLCheck]:
    try:
        sql = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationSetupError(f"Cannot read Validation SQL {path}: {exc}") from exc

    matches = list(CHECK_HEADER.finditer(sql))
    if not matches:
        raise ValidationSetupError(f"Validation SQL has no named checks: {path}")

    checks: list[SQLCheck] = []
    names: set[str] = set()
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(sql)
        query = sql[match.end() : end].strip()
        if not query.endswith(";"):
            raise ValidationSetupError(f"Validation check must end with ';': {match['name']}")
        name = match["name"]
        if name in names:
            raise ValidationSetupError(f"Duplicate Validation check name: {name}")
        names.add(name)
        checks.append(
            SQLCheck(
                name=name,
                description=match["description"],
                query=query[:-1].strip(),
            )
        )
    return checks


def _database_tables(connection: duckdb.DuckDBPyConnection) -> set[str]:
    return {
        str(row[0])
        for row in connection.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'main'
            """
        ).fetchall()
    }


def _select_snapshot_id(
    connection: duckdb.DuckDBPyConnection, requested_snapshot_id: str | None
) -> str:
    if requested_snapshot_id is not None:
        count = int(
            connection.execute(
                "SELECT COUNT(*) FROM loaded_snapshots WHERE snapshot_id = ?",
                [requested_snapshot_id],
            ).fetchone()[0]
        )
        if count != 1:
            raise ValidationSetupError(
                f"Snapshot {requested_snapshot_id!r} does not have one committed load marker"
            )
        return requested_snapshot_id

    row = connection.execute(
        """
        SELECT snapshot_id
        FROM loaded_snapshots
        ORDER BY loaded_at_utc DESC, snapshot_id DESC
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        raise ValidationSetupError("Database has no committed Snapshot to validate")
    return str(row[0])


def _find_raw_snapshot(raw_root: Path, snapshot_id: str) -> Path:
    candidates = sorted(
        path for path in raw_root.glob(f"????-??-??/{snapshot_id}") if path.is_dir()
    )
    if len(candidates) != 1:
        raise ValidationSetupError(
            f"Expected exactly one Raw directory for {snapshot_id} under {raw_root}; "
            f"found {len(candidates)}"
        )
    return candidates[0]


def _prepare_validation_inputs(
    connection: duckdb.DuckDBPyConnection,
    snapshot: CompleteSnapshot,
) -> None:
    connection.execute("SET preserve_insertion_order = true")
    connection.execute(
        """
        CREATE TEMP TABLE validation_context (
            snapshot_id VARCHAR NOT NULL,
            source_sha256 VARCHAR NOT NULL,
            raw_metadata_row_count BIGINT NOT NULL
        )
        """
    )
    connection.execute(
        "INSERT INTO validation_context VALUES (?, ?, ?)",
        [snapshot.snapshot_id, snapshot.sha256, snapshot.row_count],
    )

    raw_values = ", ".join(_identifier(column) for column in SOURCE_CSV_COLUMNS)
    csv_path = str(snapshot.csv_path.resolve()).replace("'", "''")
    normalized_columns = {
        "camis": "CAMIS",
        "dba": "DBA",
        "boro": "BORO",
        "building": "BUILDING",
        "street": "STREET",
        "zipcode": "ZIPCODE",
        "phone": "PHONE",
        "cuisine_description": "CUISINE DESCRIPTION",
        "inspection_date_raw": "INSPECTION DATE",
        "action": "ACTION",
        "violation_code": "VIOLATION CODE",
        "violation_description": "VIOLATION DESCRIPTION",
        "critical_flag": "CRITICAL FLAG",
        "score_raw": "SCORE",
        "grade": "GRADE",
        "grade_date_raw": "GRADE DATE",
        "record_date_raw": "RECORD DATE",
        "inspection_type": "INSPECTION TYPE",
        "latitude_raw": "Latitude",
        "longitude_raw": "Longitude",
    }
    normalized_select = ",\n".join(
        f"                {_normalized(source)} AS {target}"
        for target, source in normalized_columns.items()
    )
    connection.execute(
        f"""
        CREATE TEMP TABLE validation_raw AS
        WITH raw_source AS (
            SELECT ROW_NUMBER() OVER ()::BIGINT AS source_row_number, *
            FROM read_csv('{csv_path}', header=true, all_varchar=true)
        ), normalized AS (
            SELECT
                source_row_number,
                SHA256(TO_JSON(LIST_VALUE({raw_values}))) AS source_row_hash,
{normalized_select}
            FROM raw_source
        )
        SELECT
            *,
            CAST(TRY_STRPTIME(inspection_date_raw, '%m/%d/%Y') AS DATE)
                AS inspection_date,
            CAST(TRY_STRPTIME(grade_date_raw, '%m/%d/%Y') AS DATE) AS grade_date,
            CAST(TRY_STRPTIME(record_date_raw, '%m/%d/%Y') AS DATE) AS record_date,
            TRY_CAST(latitude_raw AS DOUBLE) AS latitude,
            TRY_CAST(longitude_raw AS DOUBLE) AS longitude
        FROM normalized
        """
    )


def _run_sql_checks(
    connection: duckdb.DuckDBPyConnection, sql_checks: list[SQLCheck]
) -> list[ValidationCheck]:
    results: list[ValidationCheck] = []
    for check in sql_checks:
        try:
            rows = connection.execute(check.query).fetchall()
        except duckdb.Error as exc:
            raise ValidationSetupError(f"Validation SQL failed for {check.name}: {exc}") from exc
        if len(rows) != 1 or len(rows[0]) != 1 or rows[0][0] is None:
            raise ValidationSetupError(
                f"Validation check {check.name} must return one non-null scalar"
            )
        try:
            failures = int(rows[0][0])
        except (TypeError, ValueError) as exc:
            raise ValidationSetupError(
                f"Validation check {check.name} returned a non-integer failure count"
            ) from exc
        if failures < 0:
            raise ValidationSetupError(
                f"Validation check {check.name} returned a negative failure count"
            )
        results.append(
            ValidationCheck(
                name=check.name,
                category=check.name.split(".", 1)[0],
                description=check.description,
                failure_count=failures,
                passed=failures == 0,
            )
        )
    return results


def _row_dict(columns: list[str], row: tuple[Any, ...]) -> dict[str, Any]:
    return {column: _json_value(value) for column, value in zip(columns, row, strict=True)}


def _json_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _query_one_dict(
    connection: duckdb.DuckDBPyConnection,
    query: str,
    parameters: list[Any] | None = None,
) -> dict[str, Any]:
    cursor = connection.execute(query, parameters or [])
    row = cursor.fetchone()
    if row is None:
        raise ValidationSetupError("Internal Validation aggregate returned no row")
    columns = [str(description[0]) for description in cursor.description]
    return _row_dict(columns, row)


def _reconciliation_metrics(
    connection: duckdb.DuckDBPyConnection, snapshot_id: str
) -> dict[str, Any]:
    raw = _query_one_dict(
        connection,
        """
        SELECT
            COUNT(*)::BIGINT AS raw_rows,
            COUNT(DISTINCT camis)::BIGINT AS distinct_camis,
            COUNT(*) FILTER (
                WHERE inspection_date = DATE '1900-01-01'
            )::BIGINT AS placeholder_rows,
            COUNT(*) FILTER (
                WHERE inspection_date <> DATE '1900-01-01'
            )::BIGINT AS real_inspection_rows,
            COUNT(*) FILTER (
                WHERE inspection_date <> DATE '1900-01-01'
                  AND violation_code IS NOT NULL
            )::BIGINT AS coded_real_rows,
            COUNT(*) FILTER (
                WHERE inspection_date <> DATE '1900-01-01'
                  AND violation_code IS NULL
            )::BIGINT AS null_code_real_rows,
            COUNT(DISTINCT (camis, inspection_date, inspection_type)) FILTER (
                WHERE inspection_date <> DATE '1900-01-01'
            )::BIGINT AS candidate_inspections,
            COUNT(DISTINCT (
                camis, inspection_date, inspection_type, violation_code
            )) FILTER (
                WHERE inspection_date <> DATE '1900-01-01'
                  AND violation_code IS NOT NULL
            )::BIGINT AS canonical_violations
        FROM validation_raw
        """,
    )
    raw["exact_duplicate_surplus_rows"] = int(raw["coded_real_rows"]) - int(
        raw["canonical_violations"]
    )

    clean = _query_one_dict(
        connection,
        """
        SELECT
            (SELECT COUNT(*) FROM restaurants WHERE snapshot_id = ?)::BIGINT
                AS restaurants,
            (SELECT COUNT(*) FROM inspections WHERE snapshot_id = ?)::BIGINT
                AS inspections,
            (SELECT COUNT(*) FROM violations WHERE snapshot_id = ?)::BIGINT
                AS violations,
            (SELECT SUM(source_row_count) FROM restaurants WHERE snapshot_id = ?)::BIGINT
                AS restaurant_source_rows,
            (SELECT SUM(source_row_count) FROM inspections WHERE snapshot_id = ?)::BIGINT
                AS inspection_source_rows,
            (SELECT SUM(source_row_count) FROM violations WHERE snapshot_id = ?)::BIGINT
                AS violation_source_rows,
            (SELECT SUM(source_row_count - 1) FROM violations WHERE snapshot_id = ?)::BIGINT
                AS exact_duplicate_surplus_rows
        """,
        [snapshot_id] * 7,
    )
    equations = [
        {
            "name": "raw_date_partition",
            "left": int(raw["raw_rows"]),
            "right": int(raw["placeholder_rows"]) + int(raw["real_inspection_rows"]),
        },
        {
            "name": "real_code_partition",
            "left": int(raw["real_inspection_rows"]),
            "right": int(raw["coded_real_rows"]) + int(raw["null_code_real_rows"]),
        },
        {
            "name": "canonical_violation_equation",
            "left": int(clean["violations"]),
            "right": int(raw["coded_real_rows"]) - int(raw["exact_duplicate_surplus_rows"]),
        },
    ]
    for equation in equations:
        equation["passed"] = equation["left"] == equation["right"]
    return {"raw": raw, "clean": clean, "equations": equations}


SAMPLE_SELECTORS = (
    (
        "exact_duplicate",
        """
        SELECT r.camis, r.dba, r.boro, i.inspection_id, i.inspection_date,
               i.inspection_type, i.inspection_status
        FROM violations v
        JOIN inspections i USING (snapshot_id, inspection_id)
        JOIN restaurants r USING (snapshot_id, camis)
        WHERE v.snapshot_id = ? AND v.source_row_count > 1
        ORDER BY r.camis, i.inspection_date, i.inspection_id
        """,
    ),
    (
        "no_violations",
        """
        SELECT r.camis, r.dba, r.boro, i.inspection_id, i.inspection_date,
               i.inspection_type, i.inspection_status
        FROM inspections i
        JOIN restaurants r USING (snapshot_id, camis)
        WHERE i.snapshot_id = ? AND i.inspection_status = 'no_violations'
        ORDER BY r.camis, i.inspection_date, i.inspection_id
        """,
    ),
    (
        "cited_missing_code",
        """
        SELECT r.camis, r.dba, r.boro, i.inspection_id, i.inspection_date,
               i.inspection_type, i.inspection_status
        FROM inspections i
        JOIN restaurants r USING (snapshot_id, camis)
        WHERE i.snapshot_id = ? AND i.inspection_status = 'cited_missing_code'
        ORDER BY r.camis, i.inspection_date, i.inspection_id
        """,
    ),
    (
        "reopened",
        """
        SELECT r.camis, r.dba, r.boro, i.inspection_id, i.inspection_date,
               i.inspection_type, i.inspection_status
        FROM inspections i
        JOIN restaurants r USING (snapshot_id, camis)
        WHERE i.snapshot_id = ? AND i.inspection_status = 'reopened'
        ORDER BY r.camis, i.inspection_date, i.inspection_id
        """,
    ),
    (
        "closed",
        """
        SELECT r.camis, r.dba, r.boro, i.inspection_id, i.inspection_date,
               i.inspection_type, i.inspection_status
        FROM inspections i
        JOIN restaurants r USING (snapshot_id, camis)
        WHERE i.snapshot_id = ? AND i.inspection_status = 'closed'
        ORDER BY r.camis, i.inspection_date, i.inspection_id
        """,
    ),
    (
        "multi_violation",
        """
        SELECT r.camis, r.dba, r.boro, i.inspection_id, i.inspection_date,
               i.inspection_type, i.inspection_status
        FROM inspections i
        JOIN restaurants r USING (snapshot_id, camis)
        JOIN violations v USING (snapshot_id, inspection_id)
        WHERE i.snapshot_id = ?
        GROUP BY ALL
        HAVING COUNT(*) >= 3
        ORDER BY r.camis, i.inspection_date, i.inspection_id
        """,
    ),
)

FALLBACK_SAMPLE_QUERY = """
    SELECT r.camis, r.dba, r.boro, i.inspection_id, i.inspection_date,
           i.inspection_type, i.inspection_status
    FROM inspections i
    JOIN restaurants r USING (snapshot_id, camis)
    WHERE i.snapshot_id = ?
    ORDER BY r.camis, i.inspection_date, i.inspection_id
"""


def _candidate_rows(
    connection: duckdb.DuckDBPyConnection, query: str, snapshot_id: str
) -> list[dict[str, Any]]:
    cursor = connection.execute(query, [snapshot_id])
    columns = [str(description[0]) for description in cursor.description]
    return [_row_dict(columns, row) for row in cursor.fetchall()]


def _choose_lineage_candidates(
    connection: duckdb.DuckDBPyConnection,
    snapshot_id: str,
    sample_count: int,
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    selected_camis: set[str] = set()
    for case_type, query in SAMPLE_SELECTORS:
        for candidate in _candidate_rows(connection, query, snapshot_id):
            camis = str(candidate["camis"])
            if camis in selected_camis:
                continue
            candidate["case_type"] = case_type
            selected.append(candidate)
            selected_camis.add(camis)
            break
        if len(selected) >= sample_count:
            return selected

    for candidate in _candidate_rows(connection, FALLBACK_SAMPLE_QUERY, snapshot_id):
        camis = str(candidate["camis"])
        if camis in selected_camis:
            continue
        candidate["case_type"] = "fallback_real_inspection"
        selected.append(candidate)
        selected_camis.add(camis)
        if len(selected) >= sample_count:
            break
    return selected


def _lineage_samples(
    connection: duckdb.DuckDBPyConnection,
    snapshot_id: str,
    sample_count: int,
) -> list[dict[str, Any]]:
    candidates = _choose_lineage_candidates(connection, snapshot_id, sample_count)
    samples: list[dict[str, Any]] = []
    for candidate in candidates:
        camis = str(candidate["camis"])
        inspection_date = str(candidate["inspection_date"])
        inspection_type = str(candidate["inspection_type"])
        inspection_identifier = str(candidate["inspection_id"])

        raw_restaurant_rows = int(
            connection.execute(
                "SELECT COUNT(*) FROM validation_raw WHERE camis = ?", [camis]
            ).fetchone()[0]
        )
        clean_restaurant_rows = int(
            connection.execute(
                """
                SELECT source_row_count FROM restaurants
                WHERE snapshot_id = ? AND camis = ?
                """,
                [snapshot_id, camis],
            ).fetchone()[0]
        )
        inspection_source_row_count = int(
            connection.execute(
                """
                SELECT source_row_count FROM inspections
                WHERE snapshot_id = ? AND inspection_id = ?
                """,
                [snapshot_id, inspection_identifier],
            ).fetchone()[0]
        )

        raw_cursor = connection.execute(
            """
            SELECT source_row_number, source_row_hash, action, violation_code,
                   violation_description, critical_flag
            FROM validation_raw
            WHERE camis = ? AND inspection_date = CAST(? AS DATE)
              AND inspection_type = ?
            ORDER BY source_row_number
            """,
            [camis, inspection_date, inspection_type],
        )
        raw_columns = [str(description[0]) for description in raw_cursor.description]
        raw_rows = [_row_dict(raw_columns, row) for row in raw_cursor.fetchall()]

        violation_cursor = connection.execute(
            """
            SELECT violation_id, violation_code, source_row_hash, source_row_count,
                   is_exact_duplicate_group
            FROM violations
            WHERE snapshot_id = ? AND inspection_id = ?
            ORDER BY violation_code
            """,
            [snapshot_id, inspection_identifier],
        )
        violation_columns = [str(description[0]) for description in violation_cursor.description]
        clean_violations = [
            _row_dict(violation_columns, row) for row in violation_cursor.fetchall()
        ]

        expected_by_code: dict[str, dict[str, Any]] = {}
        for raw_row in raw_rows:
            code = raw_row["violation_code"]
            if code is None:
                continue
            code_text = str(code)
            group = expected_by_code.setdefault(
                code_text,
                {"hashes": [], "row_count": 0},
            )
            group["hashes"].append(str(raw_row["source_row_hash"]))
            group["row_count"] += 1

        actual_by_code = {str(row["violation_code"]): row for row in clean_violations}
        violation_mapping_passed = set(expected_by_code) == set(actual_by_code)
        for code, expected in expected_by_code.items():
            actual = actual_by_code.get(code)
            if actual is None:
                violation_mapping_passed = False
                continue
            if (
                actual["violation_id"] != expected_violation_id(inspection_identifier, code)
                or actual["source_row_count"] != expected["row_count"]
                or actual["source_row_hash"] != min(expected["hashes"])
                or len(set(expected["hashes"])) != 1
            ):
                violation_mapping_passed = False

        checks = {
            "restaurant_source_count_matches": raw_restaurant_rows == clean_restaurant_rows,
            "inspection_id_matches_candidate_key": inspection_identifier
            == expected_inspection_id(camis, inspection_date, inspection_type),
            "inspection_source_count_matches": len(raw_rows) == inspection_source_row_count,
            "source_row_numbers_are_unique": len(
                {int(row["source_row_number"]) for row in raw_rows}
            )
            == len(raw_rows),
            "violation_mapping_matches": violation_mapping_passed,
        }
        sample = {
            "case_type": candidate["case_type"],
            "camis": camis,
            "dba": candidate["dba"],
            "boro": candidate["boro"],
            "restaurant_raw_row_count": raw_restaurant_rows,
            "restaurant_source_row_count": clean_restaurant_rows,
            "inspection_id": inspection_identifier,
            "inspection_date": inspection_date,
            "inspection_type": inspection_type,
            "inspection_status": candidate["inspection_status"],
            "inspection_source_row_count": inspection_source_row_count,
            "raw_rows": raw_rows,
            "clean_violations": clean_violations,
            "checks": checks,
            "passed": all(checks.values()),
        }
        samples.append(sample)
    return samples


def _evaluation_fingerprint(
    snapshot_id: str,
    source_sha256: str,
    checks: list[ValidationCheck],
    reconciliation: dict[str, Any],
    samples: list[dict[str, Any]],
) -> str:
    identity = {
        "validation_version": VALIDATION_VERSION,
        "snapshot_id": snapshot_id,
        "source_sha256": source_sha256,
        "checks": [asdict(check) for check in checks],
        "reconciliation": reconciliation,
        "lineage_samples": samples,
    }
    canonical = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _evaluate_once(
    connection: duckdb.DuckDBPyConnection,
    *,
    snapshot: CompleteSnapshot,
    sql_checks: list[SQLCheck],
    lineage_sample_count: int,
) -> tuple[list[ValidationCheck], dict[str, Any], list[dict[str, Any]], str]:
    checks = _run_sql_checks(connection, sql_checks)
    reconciliation = _reconciliation_metrics(connection, snapshot.snapshot_id)
    samples = _lineage_samples(connection, snapshot.snapshot_id, lineage_sample_count)
    checks.extend(
        [
            ValidationCheck(
                name="lineage.minimum_real_restaurant_samples",
                category="lineage",
                description=(
                    f"At least {lineage_sample_count} distinct Restaurants with real "
                    "Inspections have saved row-level lineage evidence."
                ),
                failure_count=max(0, lineage_sample_count - len(samples)),
                passed=len(samples) >= lineage_sample_count,
            ),
            ValidationCheck(
                name="lineage.sample_mappings",
                category="lineage",
                description="Every saved manual-review sample passes its lineage mappings.",
                failure_count=sum(not sample["passed"] for sample in samples),
                passed=all(sample["passed"] for sample in samples),
            ),
        ]
    )
    fingerprint = _evaluation_fingerprint(
        snapshot.snapshot_id,
        snapshot.sha256,
        checks,
        reconciliation,
        samples,
    )
    return checks, reconciliation, samples, fingerprint


def validate_database(
    database_path: Path,
    *,
    raw_root: Path,
    raw_snapshot: Path | None = None,
    snapshot_id: str | None = None,
    validation_sql_path: Path = VALIDATION_SQL,
    lineage_sample_count: int = DEFAULT_LINEAGE_SAMPLE_COUNT,
    repeatability_runs: int = 2,
) -> ValidationResult:
    """Run read-only Validation and Raw-to-clean reconciliation for one Snapshot."""

    if lineage_sample_count < 5:
        raise ValueError("Stage 10 requires at least 5 lineage samples")
    if repeatability_runs < 1:
        raise ValueError("repeatability_runs must be at least 1")
    database_path = database_path.resolve()
    if not database_path.is_file():
        raise ValidationSetupError(f"DuckDB database does not exist: {database_path}")

    sql_checks = _parse_validation_sql(validation_sql_path)
    try:
        connection = duckdb.connect(str(database_path), read_only=True)
    except duckdb.Error as exc:
        raise ValidationSetupError(f"Cannot open DuckDB read-only: {exc}") from exc

    try:
        missing_tables = sorted(REQUIRED_TABLES - _database_tables(connection))
        if missing_tables:
            raise ValidationSetupError(f"Database is missing required tables: {missing_tables}")
        selected_snapshot_id = _select_snapshot_id(connection, snapshot_id)
        selected_raw = raw_snapshot or _find_raw_snapshot(raw_root, selected_snapshot_id)
        try:
            snapshot = validate_complete_snapshot(selected_raw)
        except Exception as exc:
            raise ValidationSetupError(f"Raw Snapshot validation failed: {exc}") from exc
        if snapshot.snapshot_id != selected_snapshot_id:
            raise ValidationSetupError(
                f"Raw Snapshot {snapshot.snapshot_id} does not match selected database "
                f"Snapshot {selected_snapshot_id}"
            )

        _prepare_validation_inputs(connection, snapshot)
        evaluations = [
            _evaluate_once(
                connection,
                snapshot=snapshot,
                sql_checks=sql_checks,
                lineage_sample_count=lineage_sample_count,
            )
            for _ in range(repeatability_runs)
        ]
    finally:
        connection.close()

    checks, reconciliation, samples, fingerprint = evaluations[0]
    fingerprints = [evaluation[3] for evaluation in evaluations]
    repeatability_passed = len(set(fingerprints)) == 1
    repeatability_check = ValidationCheck(
        name="reproducibility.repeated_validation",
        category="reproducibility",
        description=(
            "Repeated Validation over the same immutable Raw and database inputs returns "
            "the same deterministic fingerprint."
        ),
        failure_count=0 if repeatability_passed else 1,
        passed=repeatability_passed,
    )
    checks = [*checks, repeatability_check]
    passed_count = sum(check.passed for check in checks)
    failed_count = len(checks) - passed_count
    return ValidationResult(
        validation_version=VALIDATION_VERSION,
        snapshot_id=snapshot.snapshot_id,
        database_path=database_path,
        raw_snapshot_path=snapshot.snapshot_dir.resolve(),
        source_sha256=snapshot.sha256,
        generated_at_utc=datetime.now(UTC).isoformat(),
        overall_pass=failed_count == 0,
        summary={
            "total_checks": len(checks),
            "passed_checks": passed_count,
            "failed_checks": failed_count,
            "lineage_samples": len(samples),
        },
        checks=checks,
        reconciliation=reconciliation,
        lineage_samples=samples,
        validation_fingerprint=fingerprint,
        repeatability={
            "runs": repeatability_runs,
            "fingerprints": fingerprints,
            "consistent": repeatability_passed,
        },
    )


def render_lineage_report(result: ValidationResult) -> str:
    """Render the saved human-review evidence for the selected Restaurants."""

    lines = [
        "# Stage 10 Lineage Manual Review",
        "",
        f"- Snapshot: `{result.snapshot_id}`",
        f"- Source SHA-256: `{result.source_sha256}`",
        f"- Samples: {len(result.lineage_samples)} distinct real Restaurants",
        f"- Overall automated lineage result: {'PASS' if result.overall_pass else 'FAIL'}",
        "",
        "每个样例均从 Raw CSV 的 1-based data-row number 出发，复核 Restaurant "
        "source-row count、Inspection candidate key/ID、Inspection source-row count，"
        "以及 violation code、canonical hash、duplicate count 和 clean Violation ID。",
        "",
    ]
    for index, sample in enumerate(result.lineage_samples, start=1):
        lines.extend(
            [
                f"## {index}. {sample['case_type']} — {sample['dba']} (`{sample['camis']}`)",
                "",
                f"- Borough: `{sample['boro']}`",
                f"- Inspection: `{sample['inspection_date']}` / `{sample['inspection_type']}`",
                f"- Inspection ID: `{sample['inspection_id']}`",
                f"- Status: `{sample['inspection_status']}`",
                "- Restaurant lineage: "
                f"Raw {sample['restaurant_raw_row_count']} = clean source_row_count "
                f"{sample['restaurant_source_row_count']}",
                "- Inspection lineage: "
                f"Raw {len(sample['raw_rows'])} = clean source_row_count "
                f"{sample['inspection_source_row_count']}",
                f"- Review verdict: {'PASS' if sample['passed'] else 'FAIL'}",
                "",
                "| Raw row | Source hash | Violation code | Action |",
                "|---:|---|---|---|",
            ]
        )
        for row in sample["raw_rows"]:
            lines.append(
                (
                    "| {source_row_number} | `{source_row_hash}` | {violation_code} | {action} |"
                ).format(
                    source_row_number=row["source_row_number"],
                    source_row_hash=row["source_row_hash"],
                    violation_code=_markdown_cell(row["violation_code"]),
                    action=_markdown_cell(row["action"]),
                )
            )
        lines.extend(
            [
                "",
                "| Clean violation ID | Code | Source rows | Canonical source hash | Duplicate |",
                "|---|---|---:|---|---|",
            ]
        )
        if sample["clean_violations"]:
            for violation in sample["clean_violations"]:
                lines.append(
                    "| `{violation_id}` | `{violation_code}` | {source_row_count} | "
                    "`{source_row_hash}` | {is_exact_duplicate_group} |".format(**violation)
                )
        else:
            lines.append("| — | — | 0 | — | false |")
        lines.extend(
            [
                "",
                "Checks: "
                + ", ".join(
                    f"`{name}`={'PASS' if passed else 'FAIL'}"
                    for name, passed in sample["checks"].items()
                ),
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _markdown_cell(value: Any) -> str:
    if value is None:
        return "`<NULL>`"
    return str(value).replace("|", "\\|").replace("\n", " ")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=None)
    parser.add_argument("--raw-root", type=Path, default=None)
    parser.add_argument("--raw-snapshot", type=Path, default=None)
    parser.add_argument("--snapshot-id", default=None)
    parser.add_argument(
        "--report", type=Path, default=Path("reports/stage10_validation_report.json")
    )
    parser.add_argument(
        "--lineage-report",
        type=Path,
        default=Path("reports/stage10_lineage_review.md"),
    )
    parser.add_argument("--lineage-samples", type=int, default=DEFAULT_LINEAGE_SAMPLE_COUNT)
    parser.add_argument("--repeatability-runs", type=int, default=2)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings: Settings = get_settings()
    result = validate_database(
        args.database or settings.duckdb_path,
        raw_root=args.raw_root or settings.raw_data_dir,
        raw_snapshot=args.raw_snapshot,
        snapshot_id=args.snapshot_id,
        lineage_sample_count=args.lineage_samples,
        repeatability_runs=args.repeatability_runs,
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(result.as_json(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    args.lineage_report.parent.mkdir(parents=True, exist_ok=True)
    args.lineage_report.write_text(render_lineage_report(result), encoding="utf-8")
    print(f"Snapshot: {result.snapshot_id}")
    print(f"Validation: {'PASS' if result.overall_pass else 'FAIL'}")
    print(f"Checks: {result.summary['passed_checks']}/{result.summary['total_checks']} passed")
    print(f"Lineage samples: {result.summary['lineage_samples']}")
    print(f"Fingerprint: {result.validation_fingerprint}")
    if not result.overall_pass:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
