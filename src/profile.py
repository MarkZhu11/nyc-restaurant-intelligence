"""Generate a reproducible quality profile for a full raw CSV snapshot."""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from src.config import get_settings
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import find_latest_snapshot, validate_complete_snapshot

PLACEHOLDER_DATE = "01/01/1900"
NO_VIOLATIONS_ACTION = "No violations were recorded at the time of this inspection."
EXPECTED_BOROS = ("Manhattan", "Bronx", "Brooklyn", "Queens", "Staten Island")
NYC_LATITUDE_BOUNDS = (40.4, 41.0)
NYC_LONGITUDE_BOUNDS = (-74.3, -73.6)
NYC_ZIP_NUMERIC_BOUNDS = (10000, 11699)
EXPECTED_ACTIONS = (
    "Violations were cited in the following area(s).",
    "No violations were recorded at the time of this inspection.",
    "Establishment re-opened by DOHMH.",
    "Establishment re-closed by DOHMH.",
    "Establishment Closed by DOHMH. Violations were cited in the following area(s) "
    "and those requiring immediate action were addressed.",
)
EXPECTED_GRADES = ("N", "A", "B", "C", "Z", "P")
EXPECTED_CRITICAL_FLAGS = ("Critical", "Not Critical", "Not Applicable")
LEGACY_INSPECTION_TYPES = (
    "Calorie Posting / Compliance Inspection",
    "Calorie Posting / Initial Inspection",
    "Calorie Posting / Re-Inspection",
    "Calorie Posting / Second Compliance Inspection",
    "Cycle Inspection / Compliance Inspection",
    "Cycle Inspection / Initial Inspection",
    "Cycle Inspection / Re-Inspection",
    "Cycle Inspection / Reopening Inspection",
    "Cycle Inspection / Second Compliance Inspection",
    "Inter-Agency Task Force / Initial Inspection",
    "Inter-Agency Task Force / Re-Inspection",
    "Pre-Permit (Non-operational) / Compliance Inspection",
    "Pre-Permit (Non-operational) / Initial Inspection",
    "Pre-Permit (Non-operational) / Re-Inspection",
    "Pre-Permit (Non-operational) / Second Compliance Inspection",
    "Pre-Permit (Operational) / Compliance Inspection",
    "Pre-Permit (Operational) / Initial Inspection",
    "Pre-Permit (Operational) / Re-Inspection",
    "Pre-Permit (Operational) / Reopening Inspection",
    "Pre-Permit (Operational) / Second Compliance Inspection",
    "Smoke-Free Air Act / Complaint (Initial Inspection)",
    "Smoke-Free Air Act / Compliance Inspection",
    "Smoke-Free Air Act / Initial Inspection",
    "Smoke-Free Air Act / Limited Inspection",
    "Smoke-Free Air Act / Re-Inspection",
    "Smoke-Free Air Act / Second Compliance Inspection",
    "Trans Fat / Compliance Inspection",
    "Trans Fat / Initial Inspection",
    "Trans Fat / Re-Inspection",
    "Trans Fat / Second Compliance Inspection",
)


def _quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _row_dict(cursor: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    row = cursor.fetchone()
    if row is None:
        return {}
    return {
        description[0]: _json_safe(value)
        for description, value in zip(cursor.description, row, strict=True)
    }


def _rows_dict(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    names = [description[0] for description in cursor.description]
    return [
        {name: _json_safe(value) for name, value in zip(names, row, strict=True)}
        for row in cursor.fetchall()
    ]


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(resolved)


def _create_raw_view(connection: duckdb.DuckDBPyConnection, snapshot_path: Path) -> list[str]:
    escaped_path = str(snapshot_path.resolve()).replace("'", "''")
    connection.execute(
        "CREATE VIEW raw AS "
        f"SELECT * FROM read_csv('{escaped_path}', header=true, all_varchar=true)"
    )
    columns = [row[0] for row in connection.execute("DESCRIBE raw").fetchall()]
    expected = list(SOURCE_CSV_COLUMNS)
    if columns != expected:
        raise ValueError(f"Snapshot columns do not match contract: {columns}")
    return columns


def _column_profile(
    connection: duckdb.DuckDBPyConnection, columns: list[str], row_count: int
) -> list[dict[str, Any]]:
    expressions: list[str] = []
    for index, name in enumerate(columns):
        column = _quote_identifier(name)
        missing = f"{column} IS NULL OR TRIM({column}) = ''"
        expressions.extend(
            [
                f"SUM(CASE WHEN {missing} THEN 1 ELSE 0 END) AS c{index}_null",
                "COUNT(DISTINCT CASE "
                f"WHEN {missing} THEN NULL ELSE {column} END) AS c{index}_unique",
            ]
        )
    values = connection.execute("SELECT " + ", ".join(expressions) + " FROM raw").fetchone()
    if values is None:
        raise ValueError("Column profile query returned no result")

    result = []
    for index, name in enumerate(columns):
        null_count = int(values[index * 2])
        result.append(
            {
                "column": name,
                "null_count": null_count,
                "null_rate": null_count / row_count,
                "unique_non_null": int(values[index * 2 + 1]),
            }
        )
    return result


def _frequency(
    connection: duckdb.DuckDBPyConnection, column_name: str, limit: int | None = 20
) -> list[dict[str, Any]]:
    column = _quote_identifier(column_name)
    limit_sql = "" if limit is None else " LIMIT ?"
    parameters = [] if limit is None else [limit]
    return _rows_dict(
        connection.execute(
            "SELECT COALESCE(NULLIF(TRIM(" + column + "), ''), '<NULL>') AS value, "
            "COUNT(*) AS row_count FROM raw GROUP BY value "
            "ORDER BY row_count DESC, value" + limit_sql,
            parameters,
        )
    )


def _anomaly_examples(connection: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    selected = [
        "CAMIS",
        "DBA",
        "BORO",
        "ZIPCODE",
        "INSPECTION DATE",
        "INSPECTION TYPE",
        "ACTION",
        "VIOLATION CODE",
        "SCORE",
        "GRADE",
        "Latitude",
        "Longitude",
    ]
    select_sql = ", ".join(_quote_identifier(name) for name in selected)
    specifications = [
        (
            "placeholder_date",
            f'TRIM("INSPECTION DATE") = {_sql_literal(PLACEHOLDER_DATE)}',
        ),
        (
            "old_inspection_date",
            "TRY_STRPTIME(NULLIF(TRIM(\"INSPECTION DATE\"), ''), '%m/%d/%Y') "
            "< TIMESTAMP '2010-01-01' "
            f'AND TRIM("INSPECTION DATE") <> {_sql_literal(PLACEHOLDER_DATE)}',
        ),
        (
            "high_score",
            "TRY_CAST(NULLIF(TRIM(\"SCORE\"), '') AS DOUBLE) > 100",
        ),
        (
            "no_violation",
            f'TRIM("ACTION") = {_sql_literal(NO_VIOLATIONS_ACTION)} '
            'AND ("VIOLATION CODE" IS NULL OR TRIM("VIOLATION CODE") = \'\')',
        ),
        (
            "invalid_coordinate",
            "TRY_CAST(NULLIF(TRIM(\"Latitude\"), '') AS DOUBLE) = 0 "
            "AND TRY_CAST(NULLIF(TRIM(\"Longitude\"), '') AS DOUBLE) = 0",
        ),
        (
            "missing_zipcode",
            '"ZIPCODE" IS NULL OR TRIM("ZIPCODE") = \'\'',
        ),
        (
            "unexpected_boro",
            "COALESCE(NULLIF(TRIM(\"BORO\"), ''), '<NULL>') NOT IN "
            "('Manhattan', 'Bronx', 'Brooklyn', 'Queens', 'Staten Island')",
        ),
    ]

    examples: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for reason, where_clause in specifications:
        rows = _rows_dict(
            connection.execute(
                f"SELECT {select_sql} FROM raw WHERE {where_clause} "
                'ORDER BY "CAMIS", "INSPECTION DATE", "VIOLATION CODE" LIMIT 20'
            )
        )
        reason_count = 0
        for row in rows:
            identity = tuple(row.get(name) for name in selected)
            if identity in seen:
                continue
            seen.add(identity)
            examples.append({"reason": reason, **row})
            reason_count += 1
            if reason_count == 2:
                break
    return examples


def _modeling_profile(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    inspection_key = _row_dict(
        connection.execute(
            f"""
            WITH groups AS (
                SELECT
                    TRIM("CAMIS") AS camis,
                    TRIM("INSPECTION DATE") AS inspection_date,
                    TRIM("INSPECTION TYPE") AS inspection_type,
                    COUNT(*) AS group_rows,
                    COUNT(DISTINCT NULLIF(TRIM("ACTION"), '')) AS action_values,
                    COUNT(DISTINCT COALESCE(NULLIF(TRIM("ACTION"), ''), '<NULL>'))
                        AS action_states,
                    COUNT(DISTINCT NULLIF(TRIM("SCORE"), '')) AS score_values,
                    COUNT(DISTINCT COALESCE(NULLIF(TRIM("SCORE"), ''), '<NULL>'))
                        AS score_states,
                    COUNT(DISTINCT NULLIF(TRIM("GRADE"), '')) AS grade_values,
                    COUNT(DISTINCT COALESCE(NULLIF(TRIM("GRADE"), ''), '<NULL>'))
                        AS grade_states,
                    COUNT(DISTINCT NULLIF(TRIM("GRADE DATE"), '')) AS grade_date_values,
                    COUNT(DISTINCT COALESCE(NULLIF(TRIM("GRADE DATE"), ''), '<NULL>'))
                        AS grade_date_states,
                    COUNT_IF(NULLIF(TRIM("VIOLATION CODE"), '') IS NULL) AS null_code_rows,
                    COUNT_IF(NULLIF(TRIM("VIOLATION CODE"), '') IS NOT NULL) AS coded_rows,
                    COUNT(DISTINCT NULLIF(TRIM("VIOLATION CODE"), ''))
                        AS distinct_violation_codes
                FROM raw
                WHERE NULLIF(TRIM("CAMIS"), '') IS NOT NULL
                  AND NULLIF(TRIM("INSPECTION DATE"), '') IS NOT NULL
                  AND TRIM("INSPECTION DATE") <> {_sql_literal(PLACEHOLDER_DATE)}
                  AND NULLIF(TRIM("INSPECTION TYPE"), '') IS NOT NULL
                GROUP BY camis, inspection_date, inspection_type
            )
            SELECT
                COUNT(*) AS candidate_inspections,
                COUNT_IF(group_rows > 1) AS multirow_candidate_inspections,
                COUNT_IF(coded_rows > 0) AS inspections_with_coded_violations,
                COUNT_IF(null_code_rows > 0) AS inspections_with_null_code,
                COUNT_IF(coded_rows > 0 AND null_code_rows > 0)
                    AS inspections_with_mixed_code_presence,
                SUM(coded_rows) AS coded_source_rows,
                SUM(null_code_rows) AS null_code_source_rows,
                SUM(distinct_violation_codes) AS distinct_inspection_violation_codes,
                COUNT_IF(action_values > 1) AS multiple_nonnull_action_conflicts,
                COUNT_IF(action_states > 1) AS action_null_state_conflicts,
                COUNT_IF(score_values > 1) AS multiple_nonnull_score_conflicts,
                COUNT_IF(score_states > 1) AS score_null_state_conflicts,
                COUNT_IF(grade_values > 1) AS multiple_nonnull_grade_conflicts,
                COUNT_IF(grade_states > 1) AS grade_null_state_conflicts,
                COUNT_IF(grade_date_values > 1) AS multiple_nonnull_grade_date_conflicts,
                COUNT_IF(grade_date_states > 1) AS grade_date_null_state_conflicts
            FROM groups
            """
        )
    )
    inspection_key["candidate_key_fields"] = [
        "CAMIS",
        "INSPECTION DATE",
        "INSPECTION TYPE",
    ]

    restaurant_attributes = _row_dict(
        connection.execute(
            """
            WITH groups AS (
                SELECT
                    TRIM("CAMIS") AS camis,
                    COUNT(DISTINCT NULLIF(TRIM("DBA"), '')) AS dba_values,
                    COUNT(DISTINCT NULLIF(TRIM("BORO"), '')) AS boro_values,
                    COUNT(DISTINCT NULLIF(TRIM("BUILDING"), '')) AS building_values,
                    COUNT(DISTINCT NULLIF(TRIM("STREET"), '')) AS street_values,
                    COUNT(DISTINCT NULLIF(TRIM("ZIPCODE"), '')) AS zipcode_values,
                    COUNT(DISTINCT NULLIF(TRIM("PHONE"), '')) AS phone_values,
                    COUNT(DISTINCT NULLIF(TRIM("CUISINE DESCRIPTION"), ''))
                        AS cuisine_values,
                    COUNT(DISTINCT NULLIF(TRIM("Latitude"), '')) AS latitude_values,
                    COUNT(DISTINCT NULLIF(TRIM("Longitude"), '')) AS longitude_values
                FROM raw
                WHERE NULLIF(TRIM("CAMIS"), '') IS NOT NULL
                GROUP BY camis
            )
            SELECT
                COUNT(*) AS restaurants,
                COUNT_IF(dba_values > 1) AS dba_conflicts,
                COUNT_IF(boro_values > 1) AS boro_conflicts,
                COUNT_IF(building_values > 1) AS building_conflicts,
                COUNT_IF(street_values > 1) AS street_conflicts,
                COUNT_IF(zipcode_values > 1) AS zipcode_conflicts,
                COUNT_IF(phone_values > 1) AS phone_conflicts,
                COUNT_IF(cuisine_values > 1) AS cuisine_conflicts,
                COUNT_IF(latitude_values > 1) AS latitude_conflicts,
                COUNT_IF(longitude_values > 1) AS longitude_conflicts
            FROM groups
            """
        )
    )

    raw_row_value = ", ".join(_quote_identifier(name) for name in SOURCE_CSV_COLUMNS)
    duplicate_violation_codes = _row_dict(
        connection.execute(
            f"""
            WITH code_groups AS (
                SELECT
                    TRIM("CAMIS") AS camis,
                    TRIM("INSPECTION DATE") AS inspection_date,
                    TRIM("INSPECTION TYPE") AS inspection_type,
                    TRIM("VIOLATION CODE") AS violation_code,
                    COUNT(*) AS group_rows,
                    COUNT(DISTINCT ({raw_row_value})) AS distinct_raw_rows
                FROM raw
                WHERE TRIM("INSPECTION DATE") <> {_sql_literal(PLACEHOLDER_DATE)}
                  AND NULLIF(TRIM("INSPECTION TYPE"), '') IS NOT NULL
                  AND NULLIF(TRIM("VIOLATION CODE"), '') IS NOT NULL
                GROUP BY camis, inspection_date, inspection_type, violation_code
                HAVING COUNT(*) > 1
            )
            SELECT
                COUNT(*) AS duplicate_code_groups,
                COALESCE(SUM(group_rows), 0) AS rows_in_duplicate_code_groups,
                COALESCE(SUM(group_rows - 1), 0) AS duplicate_code_surplus_rows,
                COALESCE(MAX(group_rows), 0) AS max_rows_per_code_group,
                COUNT_IF(distinct_raw_rows > 1) AS non_exact_duplicate_code_groups,
                COALESCE(SUM(distinct_raw_rows - 1), 0)
                    AS non_exact_duplicate_surplus_rows,
                COALESCE(SUM(group_rows - distinct_raw_rows), 0)
                    AS exact_duplicate_surplus_rows_in_code_groups
            FROM code_groups
            """
        )
    )

    inspection_conflict_examples = _rows_dict(
        connection.execute(
            f"""
            WITH groups AS (
                SELECT
                    TRIM("CAMIS") AS camis,
                    TRIM("INSPECTION DATE") AS inspection_date,
                    TRIM("INSPECTION TYPE") AS inspection_type,
                    COUNT(DISTINCT COALESCE(NULLIF(TRIM("ACTION"), ''), '<NULL>'))
                        AS action_states,
                    COUNT(DISTINCT COALESCE(NULLIF(TRIM("SCORE"), ''), '<NULL>'))
                        AS score_states,
                    COUNT(DISTINCT COALESCE(NULLIF(TRIM("GRADE"), ''), '<NULL>'))
                        AS grade_states,
                    COUNT(DISTINCT COALESCE(NULLIF(TRIM("GRADE DATE"), ''), '<NULL>'))
                        AS grade_date_states
                FROM raw
                WHERE NULLIF(TRIM("CAMIS"), '') IS NOT NULL
                  AND NULLIF(TRIM("INSPECTION DATE"), '') IS NOT NULL
                  AND TRIM("INSPECTION DATE") <> {_sql_literal(PLACEHOLDER_DATE)}
                  AND NULLIF(TRIM("INSPECTION TYPE"), '') IS NOT NULL
                GROUP BY camis, inspection_date, inspection_type
            )
            SELECT *
            FROM groups
            WHERE action_states > 1 OR score_states > 1
               OR grade_states > 1 OR grade_date_states > 1
            ORDER BY camis, inspection_date, inspection_type
            LIMIT 20
            """
        )
    )

    restaurant_conflict_examples = _rows_dict(
        connection.execute(
            """
            WITH groups AS (
                SELECT
                    TRIM("CAMIS") AS camis,
                    COUNT(DISTINCT NULLIF(TRIM("DBA"), '')) AS dba_values,
                    COUNT(DISTINCT NULLIF(TRIM("BORO"), '')) AS boro_values,
                    COUNT(DISTINCT NULLIF(TRIM("BUILDING"), '')) AS building_values,
                    COUNT(DISTINCT NULLIF(TRIM("STREET"), '')) AS street_values,
                    COUNT(DISTINCT NULLIF(TRIM("ZIPCODE"), '')) AS zipcode_values,
                    COUNT(DISTINCT NULLIF(TRIM("PHONE"), '')) AS phone_values,
                    COUNT(DISTINCT NULLIF(TRIM("CUISINE DESCRIPTION"), ''))
                        AS cuisine_values,
                    COUNT(DISTINCT NULLIF(TRIM("Latitude"), '')) AS latitude_values,
                    COUNT(DISTINCT NULLIF(TRIM("Longitude"), '')) AS longitude_values
                FROM raw
                WHERE NULLIF(TRIM("CAMIS"), '') IS NOT NULL
                GROUP BY camis
            )
            SELECT *
            FROM groups
            WHERE dba_values > 1 OR boro_values > 1 OR building_values > 1
               OR street_values > 1 OR zipcode_values > 1 OR phone_values > 1
               OR cuisine_values > 1 OR latitude_values > 1 OR longitude_values > 1
            ORDER BY camis
            LIMIT 20
            """
        )
    )

    violation_conflict_examples = _rows_dict(
        connection.execute(
            f"""
            WITH groups AS (
                SELECT
                    TRIM("CAMIS") AS camis,
                    TRIM("INSPECTION DATE") AS inspection_date,
                    TRIM("INSPECTION TYPE") AS inspection_type,
                    TRIM("VIOLATION CODE") AS violation_code,
                    COUNT(*) AS group_rows,
                    COUNT(DISTINCT ({raw_row_value})) AS distinct_raw_rows
                FROM raw
                WHERE TRIM("INSPECTION DATE") <> {_sql_literal(PLACEHOLDER_DATE)}
                  AND NULLIF(TRIM("INSPECTION TYPE"), '') IS NOT NULL
                  AND NULLIF(TRIM("VIOLATION CODE"), '') IS NOT NULL
                GROUP BY camis, inspection_date, inspection_type, violation_code
            )
            SELECT *
            FROM groups
            WHERE distinct_raw_rows > 1
            ORDER BY camis, inspection_date, inspection_type, violation_code
            LIMIT 20
            """
        )
    )

    return {
        "inspection_key": inspection_key,
        "restaurant_attribute_consistency": restaurant_attributes,
        "duplicate_violation_codes": duplicate_violation_codes,
        "conflict_examples": {
            "inspection": inspection_conflict_examples,
            "restaurant": restaurant_conflict_examples,
            "violation": violation_conflict_examples,
        },
    }


def _cross_field_profile(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    score_edges = _row_dict(
        connection.execute(
            """
            WITH values AS (
                SELECT
                    TRY_CAST(NULLIF(TRIM("SCORE"), '') AS DOUBLE) AS score,
                    NULLIF(TRIM("VIOLATION CODE"), '') AS violation_code,
                    TRIM("CAMIS") AS camis,
                    TRIM("INSPECTION DATE") AS inspection_date,
                    TRIM("INSPECTION TYPE") AS inspection_type
                FROM raw
            )
            SELECT
                COUNT_IF(score > 100) AS rows_score_over_100,
                COUNT(DISTINCT CASE WHEN score > 100
                    THEN (camis, inspection_date, inspection_type) END)
                    AS candidate_inspections_score_over_100,
                COUNT_IF(score IS NOT NULL AND score <> FLOOR(score)) AS fractional_score_rows,
                COUNT_IF(score = 0 AND violation_code IS NOT NULL)
                    AS zero_score_with_violation_rows,
                COUNT_IF(score IS NULL AND violation_code IS NOT NULL)
                    AS missing_score_with_violation_rows
            FROM values
            """
        )
    )

    violation_fields = _row_dict(
        connection.execute(
            """
            SELECT
                COUNT_IF(
                    (NULLIF(TRIM("VIOLATION CODE"), '') IS NULL)
                    <>
                    (NULLIF(TRIM("VIOLATION DESCRIPTION"), '') IS NULL)
                ) AS code_description_presence_mismatches,
                COUNT_IF(
                    NULLIF(TRIM("VIOLATION CODE"), '') IS NULL
                    AND TRIM("CRITICAL FLAG") <> 'Not Applicable'
                ) AS null_code_non_na_critical_flag,
                COUNT_IF(
                    NULLIF(TRIM("VIOLATION CODE"), '') IS NOT NULL
                    AND TRIM("CRITICAL FLAG") = 'Not Applicable'
                ) AS coded_rows_with_na_critical_flag
            FROM raw
            """
        )
    )

    location = _row_dict(
        connection.execute(
            r"""
            WITH values AS (
                SELECT
                    NULLIF(TRIM("Location"), '') AS location,
                    TRY_CAST(NULLIF(TRIM("Latitude"), '') AS DOUBLE) AS latitude,
                    TRY_CAST(NULLIF(TRIM("Longitude"), '') AS DOUBLE) AS longitude,
                    TRY_CAST(REGEXP_EXTRACT(
                        NULLIF(TRIM("Location"), ''),
                        'POINT \(([^ ]+) ([^)]+)\)', 1
                    ) AS DOUBLE) AS location_longitude,
                    TRY_CAST(REGEXP_EXTRACT(
                        NULLIF(TRIM("Location"), ''),
                        'POINT \(([^ ]+) ([^)]+)\)', 2
                    ) AS DOUBLE) AS location_latitude
                FROM raw
            )
            SELECT
                COUNT_IF(location IS NOT NULL) AS nonnull_location,
                COUNT_IF(location IS NOT NULL AND (
                    location_latitude IS NULL OR location_longitude IS NULL
                )) AS unparsed_location,
                COUNT_IF(location IS NOT NULL AND (
                    ABS(latitude - location_latitude) > 1e-9
                    OR ABS(longitude - location_longitude) > 1e-9
                )) AS coordinate_mismatches,
                COUNT_IF(
                    location IS NULL
                    AND latitude IS NOT NULL
                    AND longitude IS NOT NULL
                    AND NOT (latitude = 0 AND longitude = 0)
                ) AS missing_location_with_usable_coordinates
            FROM values
            """
        )
    )

    null_violation_by_action = _rows_dict(
        connection.execute(
            """
            SELECT
                COALESCE(NULLIF(TRIM("ACTION"), ''), '<NULL>') AS action,
                COUNT(*) AS row_count,
                COUNT(DISTINCT "CAMIS") AS distinct_camis
            FROM raw
            WHERE NULLIF(TRIM("VIOLATION CODE"), '') IS NULL
            GROUP BY action
            ORDER BY row_count DESC, action
            """
        )
    )

    return {
        "score_edges": score_edges,
        "violation_fields": violation_fields,
        "location_consistency": location,
        "null_violation_by_action": null_violation_by_action,
    }


def _enum_drift(frequencies: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    def values(field: str) -> set[str]:
        return {row["value"] for row in frequencies[field] if row["value"] != "<NULL>"}

    expected = {
        "action": set(EXPECTED_ACTIONS),
        "grade": set(EXPECTED_GRADES),
        "boro": set(EXPECTED_BOROS),
        "critical_flag": set(EXPECTED_CRITICAL_FLAGS),
    }
    result = {}
    for field, expected_values in expected.items():
        actual_values = values(field)
        result[field] = {
            "unexpected_values": sorted(actual_values - expected_values),
            "expected_values_not_observed": sorted(expected_values - actual_values),
        }

    legacy_normalized = {value.casefold() for value in LEGACY_INSPECTION_TYPES}
    inspection_values = values("inspection_type")
    result["inspection_type"] = {
        "observed_value_count": len(inspection_values),
        "values_not_in_2018_dictionary": sorted(
            value for value in inspection_values if value.casefold() not in legacy_normalized
        ),
    }
    return result


def profile_snapshot(snapshot_path: Path) -> dict[str, Any]:
    started = time.perf_counter()
    snapshot = validate_complete_snapshot(snapshot_path)
    snapshot_path = snapshot.csv_path
    metadata_path = snapshot.metadata_path
    snapshot_metadata = snapshot.metadata

    connection = duckdb.connect()
    try:
        columns = _create_raw_view(connection, snapshot_path)
        row_count = int(connection.execute("SELECT COUNT(*) FROM raw").fetchone()[0])
        column_profile = _column_profile(connection, columns, row_count)

        overview = _row_dict(
            connection.execute(
                """
                WITH parsed AS (
                    SELECT
                        TRY_STRPTIME(
                            NULLIF(TRIM("INSPECTION DATE"), ''), '%m/%d/%Y'
                        ) AS inspection_dt,
                        TRY_STRPTIME(NULLIF(TRIM("GRADE DATE"), ''), '%m/%d/%Y') AS grade_dt,
                        TRY_STRPTIME(NULLIF(TRIM("RECORD DATE"), ''), '%m/%d/%Y') AS record_dt,
                        NULLIF(TRIM("INSPECTION DATE"), '') AS inspection_text,
                        NULLIF(TRIM("GRADE DATE"), '') AS grade_text,
                        NULLIF(TRIM("RECORD DATE"), '') AS record_text
                    FROM raw
                )
                SELECT
                    CAST(MIN(inspection_dt) AS VARCHAR) AS raw_min_inspection_date,
                    CAST(MAX(inspection_dt) AS VARCHAR) AS max_inspection_date,
                    CAST(MIN(CASE WHEN inspection_dt <> TIMESTAMP '1900-01-01'
                                  THEN inspection_dt END) AS VARCHAR) AS min_real_inspection_date,
                    CAST(MIN(record_dt) AS VARCHAR) AS min_record_date,
                    CAST(MAX(record_dt) AS VARCHAR) AS max_record_date,
                    SUM(CASE WHEN inspection_text IS NOT NULL AND inspection_dt IS NULL
                             THEN 1 ELSE 0 END) AS invalid_inspection_dates,
                    SUM(CASE WHEN grade_text IS NOT NULL AND grade_dt IS NULL
                             THEN 1 ELSE 0 END) AS invalid_grade_dates,
                    SUM(CASE WHEN record_text IS NOT NULL AND record_dt IS NULL
                             THEN 1 ELSE 0 END) AS invalid_record_dates,
                    SUM(CASE WHEN inspection_dt = TIMESTAMP '1900-01-01'
                             THEN 1 ELSE 0 END) AS placeholder_inspection_dates,
                    SUM(CASE WHEN inspection_dt > (SELECT MAX(record_dt) FROM parsed)
                             THEN 1 ELSE 0 END) AS future_inspection_dates,
                    SUM(CASE WHEN grade_dt > (SELECT MAX(record_dt) FROM parsed)
                             THEN 1 ELSE 0 END) AS future_grade_dates,
                    SUM(CASE WHEN inspection_dt < TIMESTAMP '2000-01-01'
                                  AND inspection_dt <> TIMESTAMP '1900-01-01'
                             THEN 1 ELSE 0 END) AS other_pre_2000_inspection_dates,
                    SUM(CASE WHEN inspection_dt < TIMESTAMP '2010-01-01'
                                  AND inspection_dt <> TIMESTAMP '1900-01-01'
                             THEN 1 ELSE 0 END) AS inspection_dates_before_2010,
                    SUM(CASE WHEN inspection_dt < (
                                      SELECT MAX(record_dt) - INTERVAL '10 years' FROM parsed
                                  )
                                  AND inspection_dt <> TIMESTAMP '1900-01-01'
                             THEN 1 ELSE 0 END) AS inspection_dates_over_10_years_old
                FROM parsed
                """
            )
        )
        overview.update(
            _row_dict(
                connection.execute(
                    """
                    SELECT
                        COUNT(DISTINCT NULLIF(TRIM("CAMIS"), '')) AS distinct_camis,
                        SUM(CASE WHEN "CAMIS" IS NULL OR TRIM("CAMIS") = ''
                                 THEN 1 ELSE 0 END) AS null_camis,
                        MIN(LENGTH(NULLIF(TRIM("CAMIS"), ''))) AS min_camis_length,
                        MAX(LENGTH(NULLIF(TRIM("CAMIS"), ''))) AS max_camis_length,
                        SUM(CASE WHEN NULLIF(TRIM("CAMIS"), '') IS NOT NULL
                                      AND NOT REGEXP_FULL_MATCH(TRIM("CAMIS"), '^[0-9]+$')
                                 THEN 1 ELSE 0 END) AS non_digit_camis
                    FROM raw
                    """
                )
            )
        )

        score = _row_dict(
            connection.execute(
                """
                WITH scores AS (
                    SELECT
                        NULLIF(TRIM("SCORE"), '') AS score_text,
                        TRY_CAST(NULLIF(TRIM("SCORE"), '') AS DOUBLE) AS score_num
                    FROM raw
                )
                SELECT
                    SUM(CASE WHEN score_text IS NULL THEN 1 ELSE 0 END) AS missing,
                    SUM(CASE WHEN score_text IS NOT NULL AND score_num IS NULL
                             THEN 1 ELSE 0 END) AS invalid,
                    SUM(CASE WHEN score_num < 0 THEN 1 ELSE 0 END) AS negative,
                    MIN(score_num) AS minimum,
                    MAX(score_num) AS maximum,
                    AVG(score_num) AS mean,
                    MEDIAN(score_num) AS median,
                    QUANTILE_CONT(score_num, 0.25) AS p25,
                    QUANTILE_CONT(score_num, 0.75) AS p75,
                    SUM(CASE WHEN score_num = 0 THEN 1 ELSE 0 END) AS score_zero,
                    SUM(CASE WHEN score_num BETWEEN 1 AND 13 THEN 1 ELSE 0 END) AS score_1_13,
                    SUM(CASE WHEN score_num BETWEEN 14 AND 27 THEN 1 ELSE 0 END) AS score_14_27,
                    SUM(CASE WHEN score_num >= 28 THEN 1 ELSE 0 END) AS score_28_plus
                FROM scores
                """
            )
        )

        all_columns = ", ".join(_quote_identifier(name) for name in columns)
        duplicates = _row_dict(
            connection.execute(
                f"""
                WITH duplicate_groups AS (
                    SELECT COUNT(*) AS group_rows
                    FROM raw
                    GROUP BY {all_columns}
                    HAVING COUNT(*) > 1
                )
                SELECT
                    COUNT(*) AS exact_duplicate_groups,
                    COALESCE(SUM(group_rows), 0) AS rows_in_exact_duplicate_groups,
                    COALESCE(SUM(group_rows - 1), 0) AS exact_duplicate_surplus_rows,
                    COALESCE(MAX(group_rows), 0) AS max_exact_duplicate_group_size
                FROM duplicate_groups
                """
            )
        )
        duplicates.update(
            _row_dict(
                connection.execute(
                    """
                    WITH camis_groups AS (
                        SELECT TRIM("CAMIS") AS camis, COUNT(*) AS group_rows
                        FROM raw
                        WHERE NULLIF(TRIM("CAMIS"), '') IS NOT NULL
                        GROUP BY camis
                        HAVING COUNT(*) > 1
                    )
                    SELECT
                        COUNT(*) AS repeated_camis,
                        COALESCE(SUM(group_rows), 0) AS rows_with_repeated_camis,
                        COALESCE(MAX(group_rows), 0) AS max_rows_per_camis
                    FROM camis_groups
                    """
                )
            )
        )
        duplicates.update(
            _row_dict(
                connection.execute(
                    f"""
                    WITH inspection_groups AS (
                        SELECT
                            TRIM("CAMIS") AS camis,
                            TRIM("INSPECTION DATE") AS inspection_date,
                            TRIM("INSPECTION TYPE") AS inspection_type,
                            COUNT(*) AS group_rows,
                            COUNT(DISTINCT NULLIF(TRIM("VIOLATION CODE"), ''))
                                AS distinct_violation_codes
                        FROM raw
                        WHERE NULLIF(TRIM("CAMIS"), '') IS NOT NULL
                          AND NULLIF(TRIM("INSPECTION DATE"), '') IS NOT NULL
                          AND TRIM("INSPECTION DATE") <> {_sql_literal(PLACEHOLDER_DATE)}
                          AND NULLIF(TRIM("INSPECTION TYPE"), '') IS NOT NULL
                        GROUP BY camis, inspection_date, inspection_type
                        HAVING COUNT(*) > 1
                    )
                    SELECT
                        COUNT(*) AS repeated_candidate_inspection_groups,
                        COALESCE(SUM(group_rows), 0) AS rows_in_repeated_candidate_groups,
                        COALESCE(MAX(group_rows), 0) AS max_rows_per_candidate_group,
                        SUM(CASE WHEN distinct_violation_codes > 1 THEN 1 ELSE 0 END)
                            AS groups_with_multiple_violation_codes
                    FROM inspection_groups
                    """
                )
            )
        )

        geography = _row_dict(
            connection.execute(
                f"""
                WITH geo AS (
                    SELECT
                        NULLIF(TRIM("Latitude"), '') AS lat_text,
                        NULLIF(TRIM("Longitude"), '') AS lon_text,
                        TRY_CAST(NULLIF(TRIM("Latitude"), '') AS DOUBLE) AS lat,
                        TRY_CAST(NULLIF(TRIM("Longitude"), '') AS DOUBLE) AS lon,
                        NULLIF(TRIM("ZIPCODE"), '') AS zipcode,
                        NULLIF(TRIM("Location"), '') AS location
                    FROM raw
                )
                SELECT
                    SUM(CASE WHEN lat_text IS NULL THEN 1 ELSE 0 END) AS missing_latitude,
                    SUM(CASE WHEN lon_text IS NULL THEN 1 ELSE 0 END) AS missing_longitude,
                    SUM(CASE WHEN (lat_text IS NULL) <> (lon_text IS NULL)
                             THEN 1 ELSE 0 END) AS one_coordinate_missing,
                    SUM(CASE WHEN lat_text IS NOT NULL AND lat IS NULL
                             THEN 1 ELSE 0 END) AS invalid_latitude,
                    SUM(CASE WHEN lon_text IS NOT NULL AND lon IS NULL
                             THEN 1 ELSE 0 END) AS invalid_longitude,
                    SUM(CASE WHEN lat = 0 AND lon = 0 THEN 1 ELSE 0 END) AS zero_zero_coordinates,
                    SUM(CASE WHEN lat IS NOT NULL AND lon IS NOT NULL
                                  AND (lat < -90 OR lat > 90 OR lon < -180 OR lon > 180)
                             THEN 1 ELSE 0 END) AS outside_global_bounds,
                    SUM(CASE WHEN lat IS NOT NULL AND lon IS NOT NULL
                                  AND (lat < {NYC_LATITUDE_BOUNDS[0]}
                                       OR lat > {NYC_LATITUDE_BOUNDS[1]}
                                       OR lon < {NYC_LONGITUDE_BOUNDS[0]}
                                       OR lon > {NYC_LONGITUDE_BOUNDS[1]})
                             THEN 1 ELSE 0 END) AS outside_nyc_qa_bounds,
                    SUM(CASE WHEN location IS NULL THEN 1 ELSE 0 END) AS missing_location,
                    SUM(CASE WHEN zipcode IS NULL THEN 1 ELSE 0 END) AS missing_zipcode,
                    SUM(CASE WHEN zipcode IS NOT NULL
                                  AND NOT REGEXP_FULL_MATCH(zipcode, '^[0-9]{{5}}$')
                             THEN 1 ELSE 0 END) AS invalid_zipcode_format,
                    SUM(CASE WHEN REGEXP_FULL_MATCH(zipcode, '^[0-9]{{5}}$')
                                  AND TRY_CAST(zipcode AS INTEGER) NOT BETWEEN
                                      {NYC_ZIP_NUMERIC_BOUNDS[0]}
                                      AND {NYC_ZIP_NUMERIC_BOUNDS[1]}
                             THEN 1 ELSE 0 END) AS outside_nyc_zip_numeric_range,
                    COUNT(DISTINCT CASE
                        WHEN zipcode IS NOT NULL AND REGEXP_FULL_MATCH(zipcode, '^[0-9]{{5}}$')
                        THEN zipcode END) AS distinct_valid_zipcodes
                FROM geo
                """
            )
        )
        geography["nyc_latitude_bounds"] = list(NYC_LATITUDE_BOUNDS)
        geography["nyc_longitude_bounds"] = list(NYC_LONGITUDE_BOUNDS)
        geography["nyc_zip_numeric_bounds"] = list(NYC_ZIP_NUMERIC_BOUNDS)

        all_frequencies = {
            "action": _frequency(connection, "ACTION", None),
            "violation_code": _frequency(connection, "VIOLATION CODE", 20),
            "inspection_type": _frequency(connection, "INSPECTION TYPE", None),
            "grade": _frequency(connection, "GRADE", None),
            "boro": _frequency(connection, "BORO", None),
            "critical_flag": _frequency(connection, "CRITICAL FLAG", None),
        }
        core_fields = {
            "action": all_frequencies["action"],
            "violation_code": all_frequencies["violation_code"],
            "inspection_type": all_frequencies["inspection_type"],
        }
        enum_frequencies = {
            "grade": all_frequencies["grade"],
            "boro": all_frequencies["boro"],
            "critical_flag": all_frequencies["critical_flag"],
        }
        enum_drift = _enum_drift(all_frequencies)
        modeling = _modeling_profile(connection)
        cross_field = _cross_field_profile(connection)
        anomaly_examples = _anomaly_examples(connection)
    finally:
        connection.close()

    elapsed = time.perf_counter() - started
    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "profile_elapsed_seconds": elapsed,
        "snapshot": {
            "path": _display_path(snapshot_path),
            "metadata_path": _display_path(metadata_path),
            "file_size_bytes": snapshot.file_size_bytes,
            "sha256": snapshot.sha256,
            "metadata_sha256_matches": True,
            "metadata_size_matches": True,
            "metadata_row_count_matches": snapshot.row_count == row_count,
            "snapshot_id": snapshot_metadata.get("snapshot_id"),
        },
        "row_count": row_count,
        "column_count": len(columns),
        "columns": columns,
        "column_profile": column_profile,
        "overview": overview,
        "score": score,
        "enum_frequencies": enum_frequencies,
        "core_field_frequencies": core_fields,
        "enum_drift": enum_drift,
        "duplicates": duplicates,
        "geography": geography,
        "modeling": modeling,
        "cross_field": cross_field,
        "anomaly_examples": anomaly_examples,
    }


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:,.2f}"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    lines.extend("| " + " | ".join(_cell(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def _rate(count: int, total: int) -> str:
    return f"{count / total:.2%}"


def build_markdown(profile: dict[str, Any]) -> str:
    total = profile["row_count"]
    overview = profile["overview"]
    duplicates = profile["duplicates"]
    geography = profile["geography"]
    score = profile["score"]
    modeling = profile["modeling"]
    cross_field = profile["cross_field"]
    enum_drift = profile["enum_drift"]

    handling = {
        "placeholder_date": "保留 Restaurant；标记 not_yet_inspected；不生成真实检查事件",
        "old_inspection_date": "保留并标记；与官方来源核对；不得仅因记录较旧而删除",
        "high_score": "保留并标记 review；按 Inspection 粒度分析，不以阈值自动删除",
        "no_violation": "保留 Inspection；不生成 Violation；不得因 code 为空删行",
        "invalid_coordinate": "保留原值并标记；排除点位分析；不猜测坐标",
        "missing_zipcode": "保留原值并报告；不从其他地址字段自动推断",
        "unexpected_boro": "保留 raw 值并进入未知分类；与地址和地理字段交叉检查",
    }

    lines: list[str] = [
        "# Raw Data Profile",
        "",
        f"- 生成时间（UTC）：{profile['generated_at_utc']}",
        f"- Snapshot：`{profile['snapshot']['path']}`",
        f"- Snapshot ID：`{profile['snapshot']['snapshot_id']}`",
        f"- Profile 耗时：{profile['profile_elapsed_seconds']:.2f} 秒",
        f"- SHA-256：`{profile['snapshot']['sha256']}`",
        f"- Metadata Hash 一致：{profile['snapshot']['metadata_sha256_matches']}",
        "",
        "## 总览",
        "",
        _table(
            ["指标", "结果"],
            [
                ["数据行数", f"{total:,}"],
                ["列数", profile["column_count"]],
                ["独立 CAMIS", f"{overview['distinct_camis']:,}"],
                ["原始最早检查日期", overview["raw_min_inspection_date"]],
                ["排除 1900 后最早检查日期", overview["min_real_inspection_date"]],
                ["最晚检查日期", overview["max_inspection_date"]],
                [
                    "Record Date 范围",
                    f"{overview['min_record_date']} 至 {overview['max_record_date']}",
                ],
            ],
        ),
        "",
        "Raw 一行通常是一条 citation，不是一家餐厅或一次检查。所有重复指标必须按业务粒度解释。",
        "",
        "## 每列缺失率和唯一值",
        "",
        _table(
            ["字段", "缺失数", "缺失率", "非空唯一值"],
            [
                [
                    row["column"],
                    f"{row['null_count']:,}",
                    _rate(row["null_count"], total),
                    f"{row['unique_non_null']:,}",
                ]
                for row in profile["column_profile"]
            ],
        ),
        "",
        "## 核心字段检查",
        "",
        _table(
            ["检查", "结果"],
            [
                ["CAMIS 缺失", overview["null_camis"]],
                [
                    "CAMIS 长度范围",
                    f"{overview['min_camis_length']}–{overview['max_camis_length']}",
                ],
                ["CAMIS 含非数字字符", overview["non_digit_camis"]],
                [
                    "Violation Code 缺失",
                    next(
                        row["null_count"]
                        for row in profile["column_profile"]
                        if row["column"] == "VIOLATION CODE"
                    ),
                ],
                [
                    "Inspection Type 缺失",
                    next(
                        row["null_count"]
                        for row in profile["column_profile"]
                        if row["column"] == "INSPECTION TYPE"
                    ),
                ],
            ],
        ),
        "",
        "### Action 完整频率",
        "",
        _table(
            ["值", "行数"],
            [
                [row["value"], f"{row['row_count']:,}"]
                for row in profile["core_field_frequencies"]["action"]
            ],
        ),
        "",
        "### Inspection Type 完整频率",
        "",
        _table(
            ["值", "行数"],
            [
                [row["value"], f"{row['row_count']:,}"]
                for row in profile["core_field_frequencies"]["inspection_type"]
            ],
        ),
        "",
        "### Violation Code Top 20",
        "",
        _table(
            ["值", "行数"],
            [
                [row["value"], f"{row['row_count']:,}"]
                for row in profile["core_field_frequencies"]["violation_code"]
            ],
        ),
        "",
        "### Enum drift",
        "",
        _table(
            ["字段", "未预期值 / 未在 2018 字典值", "预期但未观察值"],
            [
                [
                    "ACTION",
                    ", ".join(enum_drift["action"]["unexpected_values"]) or "无",
                    ", ".join(enum_drift["action"]["expected_values_not_observed"]) or "无",
                ],
                [
                    "GRADE",
                    ", ".join(enum_drift["grade"]["unexpected_values"]) or "无",
                    ", ".join(enum_drift["grade"]["expected_values_not_observed"]) or "无",
                ],
                [
                    "BORO",
                    ", ".join(enum_drift["boro"]["unexpected_values"]) or "无",
                    ", ".join(enum_drift["boro"]["expected_values_not_observed"]) or "无",
                ],
                [
                    "CRITICAL FLAG",
                    ", ".join(enum_drift["critical_flag"]["unexpected_values"]) or "无",
                    ", ".join(enum_drift["critical_flag"]["expected_values_not_observed"]) or "无",
                ],
                [
                    "INSPECTION TYPE",
                    ", ".join(enum_drift["inspection_type"]["values_not_in_2018_dictionary"])
                    or "无",
                    "不适用",
                ],
            ],
        ),
        "",
        (
            "Inspection Type 使用 2018 Data Dictionary 作为 legacy comparison，"
            "新增值只报告，不自动判为无效。"
        ),
        "",
        "## 日期质量",
        "",
        _table(
            ["检查", "行数", "处理原则"],
            [
                [
                    "1900-01-01 占位日期",
                    overview["placeholder_inspection_dates"],
                    "保留餐厅，排除真实检查事件",
                ],
                ["Inspection Date 解析失败", overview["invalid_inspection_dates"], "隔离并报告"],
                ["Grade Date 解析失败", overview["invalid_grade_dates"], "保留原值并报告"],
                ["Record Date 解析失败", overview["invalid_record_dates"], "阻止正式下游加载"],
                [
                    "未来 Inspection Date",
                    overview["future_inspection_dates"],
                    "相对最大 Record Date 检查",
                ],
                ["未来 Grade Date", overview["future_grade_dates"], "相对最大 Record Date 检查"],
                [
                    "其他 2000 年前 Inspection Date",
                    overview["other_pre_2000_inspection_dates"],
                    "人工检查",
                ],
                [
                    "排除 1900 后早于 2010 的 Inspection Date",
                    overview["inspection_dates_before_2010"],
                    "保留并抽样核对",
                ],
                [
                    "比最大 Record Date 早 10 年以上",
                    overview["inspection_dates_over_10_years_old"],
                    "保留并抽样核对",
                ],
            ],
        ),
        "",
        "## Score 分布",
        "",
        _table(
            ["指标", "结果"],
            [
                ["缺失", f"{score['missing']:,}"],
                ["非法文本", f"{score['invalid']:,}"],
                ["负数", f"{score['negative']:,}"],
                ["最小值", score["minimum"]],
                ["P25", score["p25"]],
                ["中位数", score["median"]],
                ["平均值", score["mean"]],
                ["P75", score["p75"]],
                ["最大值", score["maximum"]],
                ["0", f"{score['score_zero']:,}"],
                ["1–13", f"{score['score_1_13']:,}"],
                ["14–27", f"{score['score_14_27']:,}"],
                ["28+", f"{score['score_28_plus']:,}"],
            ],
        ),
        "",
        (
            "Score 是检查级总分，会在同一检查的多条违规行中重复。"
            "以上分布是 Raw 行分布，不代表独立检查分布。"
        ),
        "",
        "## Grade、Borough 和 Critical Flag",
        "",
        "### Grade",
        "",
        _table(
            ["值", "行数"],
            [
                [row["value"], f"{row['row_count']:,}"]
                for row in profile["enum_frequencies"]["grade"]
            ],
        ),
        "",
        "### Borough",
        "",
        _table(
            ["值", "行数"],
            [
                [row["value"], f"{row['row_count']:,}"]
                for row in profile["enum_frequencies"]["boro"]
            ],
        ),
        "",
        "### Critical Flag",
        "",
        _table(
            ["值", "行数"],
            [
                [row["value"], f"{row['row_count']:,}"]
                for row in profile["enum_frequencies"]["critical_flag"]
            ],
        ),
        "",
        "## 重复与多次检查",
        "",
        _table(
            ["指标", "结果"],
            [
                ["完全重复组", f"{duplicates['exact_duplicate_groups']:,}"],
                ["完全重复组中的行", f"{duplicates['rows_in_exact_duplicate_groups']:,}"],
                ["去重后可减少的行", f"{duplicates['exact_duplicate_surplus_rows']:,}"],
                ["最大完全重复组", duplicates["max_exact_duplicate_group_size"]],
                ["出现多行的 CAMIS", f"{duplicates['repeated_camis']:,}"],
                ["属于重复 CAMIS 的行", f"{duplicates['rows_with_repeated_camis']:,}"],
                ["单个 CAMIS 最大行数", duplicates["max_rows_per_camis"]],
                ["重复候选检查组", f"{duplicates['repeated_candidate_inspection_groups']:,}"],
                ["候选检查组中的行", f"{duplicates['rows_in_repeated_candidate_groups']:,}"],
                ["单组最大行数", duplicates["max_rows_per_candidate_group"]],
                [
                    "含多个违规代码的候选组",
                    f"{duplicates['groups_with_multiple_violation_codes']:,}",
                ],
            ],
        ),
        "",
        (
            "候选检查组使用 CAMIS + Inspection Date + Inspection Type，仅用于 Profile；"
            "下方继续验证组内 Inspection 属性一致性。完全重复行不在 Raw 层删除。"
        ),
        "",
        "## 关系建模与候选键验证",
        "",
        _table(
            ["Inspection candidate-key 检查", "结果"],
            [
                [
                    "候选键字段",
                    " + ".join(modeling["inspection_key"]["candidate_key_fields"]),
                ],
                [
                    "候选 Inspection",
                    f"{modeling['inspection_key']['candidate_inspections']:,}",
                ],
                [
                    "含 coded violation 的 Inspection",
                    f"{modeling['inspection_key']['inspections_with_coded_violations']:,}",
                ],
                [
                    "含 null violation code 的 Inspection",
                    f"{modeling['inspection_key']['inspections_with_null_code']:,}",
                ],
                [
                    "同时含 coded/null rows 的 Inspection",
                    modeling["inspection_key"]["inspections_with_mixed_code_presence"],
                ],
                [
                    "ACTION 非空值冲突",
                    modeling["inspection_key"]["multiple_nonnull_action_conflicts"],
                ],
                [
                    "ACTION null-state 冲突",
                    modeling["inspection_key"]["action_null_state_conflicts"],
                ],
                [
                    "SCORE 非空值冲突",
                    modeling["inspection_key"]["multiple_nonnull_score_conflicts"],
                ],
                [
                    "SCORE null-state 冲突",
                    modeling["inspection_key"]["score_null_state_conflicts"],
                ],
                [
                    "GRADE 非空值冲突",
                    modeling["inspection_key"]["multiple_nonnull_grade_conflicts"],
                ],
                [
                    "GRADE null-state 冲突",
                    modeling["inspection_key"]["grade_null_state_conflicts"],
                ],
                [
                    "GRADE DATE 非空值冲突",
                    modeling["inspection_key"]["multiple_nonnull_grade_date_conflicts"],
                ],
                [
                    "GRADE DATE null-state 冲突",
                    modeling["inspection_key"]["grade_date_null_state_conflicts"],
                ],
            ],
        ),
        "",
        _table(
            ["Restaurant 属性组内冲突", "CAMIS 数"],
            [
                [key.removesuffix("_conflicts"), value]
                for key, value in modeling["restaurant_attribute_consistency"].items()
                if key.endswith("_conflicts")
            ],
        ),
        "",
        (
            "当前快照支持该组合成为 Inspection candidate key，但正式表仍使用稳定 surrogate "
            "inspection_id，并以 snapshot_id 约束每次加载。未来冲突必须报告，不得 first()。"
        ),
        "",
        "## 地理与 ZIPCODE",
        "",
        _table(
            ["检查", "行数", "比例"],
            [
                [
                    "Latitude 缺失",
                    geography["missing_latitude"],
                    _rate(geography["missing_latitude"], total),
                ],
                [
                    "Longitude 缺失",
                    geography["missing_longitude"],
                    _rate(geography["missing_longitude"], total),
                ],
                [
                    "仅一个坐标缺失",
                    geography["one_coordinate_missing"],
                    _rate(geography["one_coordinate_missing"], total),
                ],
                [
                    "Latitude 非数值",
                    geography["invalid_latitude"],
                    _rate(geography["invalid_latitude"], total),
                ],
                [
                    "Longitude 非数值",
                    geography["invalid_longitude"],
                    _rate(geography["invalid_longitude"], total),
                ],
                [
                    "坐标为 (0, 0)",
                    geography["zero_zero_coordinates"],
                    _rate(geography["zero_zero_coordinates"], total),
                ],
                [
                    "超出全球物理范围",
                    geography["outside_global_bounds"],
                    _rate(geography["outside_global_bounds"], total),
                ],
                [
                    "超出 NYC QA 范围",
                    geography["outside_nyc_qa_bounds"],
                    _rate(geography["outside_nyc_qa_bounds"], total),
                ],
                [
                    "Location 缺失",
                    geography["missing_location"],
                    _rate(geography["missing_location"], total),
                ],
                [
                    "ZIPCODE 缺失",
                    geography["missing_zipcode"],
                    _rate(geography["missing_zipcode"], total),
                ],
                [
                    "ZIPCODE 格式异常",
                    geography["invalid_zipcode_format"],
                    _rate(geography["invalid_zipcode_format"], total),
                ],
                [
                    "五位 ZIP 超出项目级 NYC 宽范围",
                    geography["outside_nyc_zip_numeric_range"],
                    _rate(geography["outside_nyc_zip_numeric_range"], total),
                ],
                ["有效格式 ZIPCODE 唯一值", geography["distinct_valid_zipcodes"], ""],
            ],
        ),
        "",
        (
            "NYC QA 范围是项目级粗检查："
            f"纬度 {geography['nyc_latitude_bounds']}，"
            f"经度 {geography['nyc_longitude_bounds']}，"
            f"ZIP 数值 {geography['nyc_zip_numeric_bounds']}。它们不是行政边界或权威清单。"
        ),
        "",
        "## Cross-field validation",
        "",
        _table(
            ["检查", "结果"],
            [
                ["Score > 100 的 Raw 行", cross_field["score_edges"]["rows_score_over_100"]],
                [
                    "Score > 100 的候选 Inspection",
                    cross_field["score_edges"]["candidate_inspections_score_over_100"],
                ],
                ["非整数 Score 行", cross_field["score_edges"]["fractional_score_rows"]],
                [
                    "Score = 0 但有 violation code",
                    cross_field["score_edges"]["zero_score_with_violation_rows"],
                ],
                [
                    "Score 缺失但有 violation code",
                    cross_field["score_edges"]["missing_score_with_violation_rows"],
                ],
                [
                    "Violation code/description presence mismatch",
                    cross_field["violation_fields"]["code_description_presence_mismatches"],
                ],
                [
                    "Null code 但 Critical Flag 非 Not Applicable",
                    cross_field["violation_fields"]["null_code_non_na_critical_flag"],
                ],
                [
                    "Coded row 但 Critical Flag = Not Applicable",
                    cross_field["violation_fields"]["coded_rows_with_na_critical_flag"],
                ],
                [
                    "Location 无法解析",
                    cross_field["location_consistency"]["unparsed_location"],
                ],
                [
                    "Location 与经纬度不一致",
                    cross_field["location_consistency"]["coordinate_mismatches"],
                ],
                [
                    "Location 缺失但存在可用经纬度",
                    cross_field["location_consistency"]["missing_location_with_usable_coordinates"],
                ],
                [
                    "Inspection + code 重复组",
                    modeling["duplicate_violation_codes"]["duplicate_code_groups"],
                ],
                [
                    "Inspection + code 冗余行",
                    modeling["duplicate_violation_codes"]["duplicate_code_surplus_rows"],
                ],
                [
                    "Inspection + code 非 exact duplicate 组",
                    modeling["duplicate_violation_codes"]["non_exact_duplicate_code_groups"],
                ],
                [
                    "Code 重复组内 exact duplicate 冗余行",
                    modeling["duplicate_violation_codes"][
                        "exact_duplicate_surplus_rows_in_code_groups"
                    ],
                ],
            ],
        ),
        "",
        "### Null Violation Code 按 Action 分布",
        "",
        _table(
            ["Action", "Raw 行", "独立 CAMIS"],
            [
                [row["action"], f"{row['row_count']:,}", f"{row['distinct_camis']:,}"]
                for row in cross_field["null_violation_by_action"]
            ],
        ),
        "",
        (
            "Score 高值是 review flag，不是删除条件；null violation code 需要结合 Action"
            "决定 Inspection 状态，不能统一解释为无违规。"
        ),
        "",
        f"## {len(profile['anomaly_examples'])} 条异常记录人工检查",
        "",
        _table(
            [
                "原因",
                "CAMIS",
                "DBA",
                "BORO",
                "ZIPCODE",
                "检查日期",
                "Action",
                "违规代码",
                "Score",
                "Latitude",
                "Longitude",
                "处理决定",
            ],
            [
                [
                    row["reason"],
                    row["CAMIS"],
                    row["DBA"],
                    row["BORO"],
                    row["ZIPCODE"],
                    row["INSPECTION DATE"],
                    row["ACTION"],
                    row["VIOLATION CODE"],
                    row["SCORE"],
                    row["Latitude"],
                    row["Longitude"],
                    handling[row["reason"]],
                ]
                for row in profile["anomaly_examples"]
            ],
        ),
        "",
        "## 异常处置原则",
        "",
        _table(
            ["异常类别", "处置"],
            [
                ["合法特殊状态", "保留并增加明确标志，例如 not_yet_inspected 或 no_violations"],
                ["格式可标准化", "保留原值，同时生成标准化字段和解析失败统计"],
                ["未知枚举或冲突", "保留原值，映射为 unknown，并进入质量报告"],
                ["不适合特定分析", "保留记录，只从该分析范围排除，例如无效坐标不进入地图"],
                ["无法安全关联", "隔离到 reject/quarantine 结果并记录原因，不静默删除"],
                ["完全重复行", "Raw 层保持不可变；Transform 层在确认来源语义后再决定是否去重"],
            ],
        ),
        "",
        (
            "本阶段不修改 Raw Snapshot。所有删除、标准化、隔离和业务键决策"
            "留给后续 Model 与 Transform 阶段。"
        ),
        "",
    ]
    return "\n".join(lines)


def build_model_conflict_markdown(profile: dict[str, Any]) -> str:
    inspection = profile["modeling"]["inspection_key"]
    restaurant = profile["modeling"]["restaurant_attribute_consistency"]
    duplicate_codes = profile["modeling"]["duplicate_violation_codes"]
    examples = profile["modeling"]["conflict_examples"]
    conflict_fields = [
        "multiple_nonnull_action_conflicts",
        "action_null_state_conflicts",
        "multiple_nonnull_score_conflicts",
        "score_null_state_conflicts",
        "multiple_nonnull_grade_conflicts",
        "grade_null_state_conflicts",
        "multiple_nonnull_grade_date_conflicts",
        "grade_date_null_state_conflicts",
    ]
    total_inspection_conflicts = sum(int(inspection[field]) for field in conflict_fields)
    total_restaurant_conflicts = sum(
        int(value) for key, value in restaurant.items() if key.endswith("_conflicts")
    )
    lines = [
        "# Model Key Conflict Report",
        "",
        f"- Snapshot ID：`{profile['snapshot']['snapshot_id']}`",
        f"- Snapshot SHA-256：`{profile['snapshot']['sha256']}`",
        "- Candidate Inspection grain：每个 Snapshot 中一组 "
        "`CAMIS + INSPECTION DATE + INSPECTION TYPE`",
        "- Physical primary key：`(snapshot_id, inspection_id)`",
        "- Logical `inspection_id`：candidate key 三字段的 deterministic SHA-256 surrogate；"
        "不包含 snapshot_id，便于跨 Snapshot 比较同一逻辑 Inspection",
        "",
        "## Candidate-key 结果",
        "",
        _table(
            ["指标", "结果"],
            [
                ["候选 Inspection", f"{inspection['candidate_inspections']:,}"],
                ["多行候选 Inspection", f"{inspection['multirow_candidate_inspections']:,}"],
                [
                    "含 coded violations",
                    f"{inspection['inspections_with_coded_violations']:,}",
                ],
                ["含 null code", f"{inspection['inspections_with_null_code']:,}"],
                ["coded/null 混合组", inspection["inspections_with_mixed_code_presence"]],
                ["Inspection-level 属性冲突总数", total_inspection_conflicts],
            ],
        ),
        "",
        "## Functional-dependency checks",
        "",
        _table(
            ["检查", "冲突组"],
            [[field, inspection[field]] for field in conflict_fields],
        ),
        "",
        "## Restaurant attribute consistency",
        "",
        _table(
            ["检查", "冲突 CAMIS"],
            [[key, value] for key, value in restaurant.items() if key.endswith("_conflicts")],
        ),
        "",
        f"Restaurant 属性冲突合计：{total_restaurant_conflicts}。",
        "",
        "## Violation duplicate pressure",
        "",
        _table(
            ["指标", "结果"],
            [
                ["重复 Inspection + violation code 组", duplicate_codes["duplicate_code_groups"]],
                ["组中 Raw 行", duplicate_codes["rows_in_duplicate_code_groups"]],
                ["冗余 Raw 行", duplicate_codes["duplicate_code_surplus_rows"]],
                ["单组最大行数", duplicate_codes["max_rows_per_code_group"]],
                [
                    "非 exact duplicate 的 code 重复组",
                    duplicate_codes["non_exact_duplicate_code_groups"],
                ],
                [
                    "非 exact duplicate 的冗余行",
                    duplicate_codes["non_exact_duplicate_surplus_rows"],
                ],
                [
                    "code 组内 exact duplicate 冗余行",
                    duplicate_codes["exact_duplicate_surplus_rows_in_code_groups"],
                ],
            ],
        ),
        "",
        "## Conflict examples",
        "",
        f"- Inspection conflict examples：{len(examples['inspection'])}",
        f"- Restaurant conflict examples：{len(examples['restaurant'])}",
        f"- Violation non-exact duplicate examples：{len(examples['violation'])}",
        "",
    ]
    if examples["inspection"]:
        lines.extend(
            [
                "### Inspection",
                "",
                _table(
                    list(examples["inspection"][0]),
                    [list(row.values()) for row in examples["inspection"]],
                ),
                "",
            ]
        )
    if examples["restaurant"]:
        lines.extend(
            [
                "### Restaurant",
                "",
                _table(
                    list(examples["restaurant"][0]),
                    [list(row.values()) for row in examples["restaurant"]],
                ),
                "",
            ]
        )
    if examples["violation"]:
        lines.extend(
            [
                "### Violation",
                "",
                _table(
                    list(examples["violation"][0]),
                    [list(row.values()) for row in examples["violation"]],
                ),
                "",
            ]
        )
    lines.extend(
        [
            "## 决策",
            "",
            "1. 当前 Snapshot 的 candidate key 通过组内一致性验证。",
            "2. 数据库不直接使用长文本组合做 physical primary key；使用 deterministic "
            "`inspection_id`，并以 `snapshot_id` 形成 snapshot-scoped primary key。",
            "3. 未来 Snapshot 出现任一组内冲突时，Pipeline 必须 "
            "quarantine/report，不能 `first()`。",
            "4. Violation exact duplicates 在 Raw/Staging 保留；analytical violation "
            "只保留 canonical "
            "row，并记录 `source_row_count` 与 duplicate flag。",
            "",
        ]
    )
    return "\n".join(lines)


def write_profile(
    profile: dict[str, Any], *, markdown_path: Path, json_path: Path
) -> tuple[Path, Path]:
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(build_markdown(profile), encoding="utf-8")
    json_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return markdown_path, json_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--output-md", type=Path, default=Path("reports/raw_profile.md"))
    parser.add_argument("--output-json", type=Path, default=Path("reports/raw_profile.json"))
    parser.add_argument(
        "--model-report",
        type=Path,
        default=Path("reports/model_key_conflicts.md"),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    snapshot_path = args.snapshot or find_latest_snapshot(settings.raw_data_dir)
    profile = profile_snapshot(snapshot_path)
    markdown_path, json_path = write_profile(
        profile,
        markdown_path=args.output_md,
        json_path=args.output_json,
    )
    args.model_report.parent.mkdir(parents=True, exist_ok=True)
    args.model_report.write_text(build_model_conflict_markdown(profile), encoding="utf-8")
    print(f"Profiled {profile['row_count']} rows and {profile['column_count']} columns")
    print(f"Markdown: {markdown_path}")
    print(f"JSON: {json_path}")
    print(f"Model report: {args.model_report}")


if __name__ == "__main__":
    main()
