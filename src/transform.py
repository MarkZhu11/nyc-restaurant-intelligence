"""Transform one complete raw snapshot into typed, lineage-aware Parquet tables."""

from __future__ import annotations

import argparse
import json
import logging
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from src.config import Settings, get_settings
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import (
    CompleteSnapshot,
    find_latest_snapshot,
    sha256_file,
    validate_complete_snapshot,
)

LOGGER = logging.getLogger(__name__)
TRANSFORM_VERSION = 1

NO_VIOLATIONS_ACTION = "No violations were recorded at the time of this inspection."
REOPENED_ACTION = "Establishment re-opened by DOHMH."
RECLOSED_ACTION = "Establishment re-closed by DOHMH."
CLOSED_ACTION = (
    "Establishment Closed by DOHMH. Violations were cited in the following area(s) "
    "and those requiring immediate action were addressed."
)
CITED_ACTION = "Violations were cited in the following area(s)."

EXPECTED_BOROS = ("Manhattan", "Bronx", "Brooklyn", "Queens", "Staten Island")
EXPECTED_GRADES = ("N", "A", "B", "C", "Z", "P")
EXPECTED_CRITICAL_FLAGS = ("Critical", "Not Critical", "Not Applicable")
EXPECTED_ACTIONS = (
    CITED_ACTION,
    NO_VIOLATIONS_ACTION,
    REOPENED_ACTION,
    RECLOSED_ACTION,
    CLOSED_ACTION,
)

PARQUET_TABLES = (
    "standardized_rows",
    "restaurants",
    "inspections",
    "violations",
    "quality_issues",
    "quarantine",
)


@dataclass(frozen=True)
class TransformResult:
    snapshot_id: str
    output_dir: Path
    reconciliation_path: Path
    manifest_path: Path
    reconciliation: dict[str, Any]


def _identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _normalized(column: str) -> str:
    quoted = _identifier(column)
    return f"NULLIF(REGEXP_REPLACE(TRIM({quoted}), '\\s+', ' ', 'g'), '')"


def _sql_list(values: tuple[str, ...]) -> str:
    return ", ".join(_literal(value) for value in values)


def _scalar(connection: duckdb.DuckDBPyConnection, query: str) -> int:
    value = connection.execute(query).fetchone()[0]
    return int(value or 0)


def _copy_table(
    connection: duckdb.DuckDBPyConnection,
    *,
    table: str,
    destination: Path,
    order_by: str,
) -> None:
    escaped = str(destination).replace("'", "''")
    connection.execute(
        f"COPY (SELECT * FROM {table} ORDER BY {order_by}) "
        f"TO '{escaped}' (FORMAT PARQUET, COMPRESSION ZSTD)"
    )


def _create_staging(
    connection: duckdb.DuckDBPyConnection,
    snapshot: CompleteSnapshot,
) -> None:
    csv_path = str(snapshot.csv_path.resolve()).replace("'", "''")
    connection.execute("SET preserve_insertion_order = true")
    connection.execute(
        f"""
        CREATE TEMP TABLE raw_source AS
        SELECT ROW_NUMBER() OVER ()::BIGINT AS source_row_number, *
        FROM read_csv('{csv_path}', header=true, all_varchar=true)
        """
    )

    raw_values = ", ".join(_identifier(name) for name in SOURCE_CSV_COLUMNS)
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
        "community_board_raw": "Community Board",
        "council_district_raw": "Council District",
        "census_tract": "Census Tract",
        "bin": "BIN",
        "bbl": "BBL",
        "nta": "NTA",
        "location_wkt": "Location",
    }
    normalized_select = ",\n".join(
        f"            {_normalized(source)} AS {target}"
        for target, source in normalized_columns.items()
    )
    connection.execute(
        f"""
        CREATE TEMP TABLE normalized_rows AS
        SELECT
            {_literal(snapshot.snapshot_id)} AS snapshot_id,
            {_literal(snapshot.sha256)} AS source_file_sha256,
            source_row_number,
            SHA256(TO_JSON(LIST_VALUE({raw_values}))) AS source_row_hash,
{normalized_select}
        FROM raw_source
        """
    )

    connection.execute(
        """
        CREATE TEMP TABLE parsed_rows AS
        SELECT
            *,
            CAST(TRY_STRPTIME(inspection_date_raw, '%m/%d/%Y') AS DATE)
                AS inspection_date,
            CAST(TRY_STRPTIME(grade_date_raw, '%m/%d/%Y') AS DATE) AS grade_date,
            CAST(TRY_STRPTIME(record_date_raw, '%m/%d/%Y') AS DATE) AS record_date,
            TRY_CAST(score_raw AS DOUBLE) AS score_value,
            TRY_CAST(latitude_raw AS DOUBLE) AS latitude,
            TRY_CAST(longitude_raw AS DOUBLE) AS longitude,
            TRY_CAST(community_board_raw AS INTEGER) AS community_board,
            TRY_CAST(council_district_raw AS INTEGER) AS council_district
        FROM normalized_rows
        """
    )

    connection.execute(
        f"""
        CREATE TEMP TABLE staged_base AS
        SELECT
            *,
            source_row_hash AS duplicate_group_hash,
            ROW_NUMBER() OVER (
                PARTITION BY source_row_hash ORDER BY source_row_number
            )::BIGINT AS duplicate_ordinal,
            COUNT(*) OVER (PARTITION BY source_row_hash)::BIGINT
                AS duplicate_group_size,
            CASE
                WHEN score_value IS NOT NULL AND score_value = TRUNC(score_value)
                THEN CAST(score_value AS INTEGER)
            END AS score,
            camis IS NULL AS missing_camis,
            inspection_date_raw IS NULL AS missing_inspection_date,
            inspection_date_raw IS NOT NULL AND inspection_date IS NULL
                AS invalid_inspection_date,
            inspection_date = DATE '1900-01-01' AS is_placeholder_date,
            inspection_date IS NOT NULL
                AND inspection_date <> DATE '1900-01-01'
                AND inspection_type IS NULL AS missing_real_inspection_type,
            score_raw IS NOT NULL AND score_value IS NULL AS invalid_score,
            score_value IS NOT NULL AND score_value <> TRUNC(score_value)
                AS fractional_score,
            score_value < 0 AS negative_score,
            grade_date_raw IS NOT NULL AND grade_date IS NULL AS invalid_grade_date,
            record_date_raw IS NOT NULL AND record_date IS NULL AS invalid_record_date,
            latitude_raw IS NOT NULL AND latitude IS NULL AS invalid_latitude,
            longitude_raw IS NOT NULL AND longitude IS NULL AS invalid_longitude,
            latitude = 0 AND longitude = 0 AS zero_coordinates,
            latitude IS NOT NULL AND longitude IS NOT NULL
                AND (latitude < 40.4 OR latitude > 41.0
                     OR longitude < -74.3 OR longitude > -73.6)
                AS outside_nyc_qa_bounds,
            boro IS NOT NULL AND boro NOT IN ({_sql_list(EXPECTED_BOROS)})
                AS unknown_boro,
            action IS NOT NULL AND action NOT IN ({_sql_list(EXPECTED_ACTIONS)})
                AS unknown_action,
            inspection_date IS NOT NULL
                AND inspection_date <> DATE '1900-01-01'
                AND action IS NULL AS missing_real_action,
            grade IS NOT NULL AND grade NOT IN ({_sql_list(EXPECTED_GRADES)})
                AS unknown_grade,
            critical_flag IS NOT NULL
                AND critical_flag NOT IN ({_sql_list(EXPECTED_CRITICAL_FLAGS)})
                AS unknown_critical_flag,
            (violation_code IS NULL) <> (violation_description IS NULL)
                AS violation_field_presence_mismatch,
            score_value > 100 AS high_score,
            inspection_date IS NOT NULL
                AND inspection_date <> DATE '1900-01-01'
                AND inspection_date < DATE '2010-01-01' AS old_inspection_date,
            zipcode IS NULL AS missing_zipcode,
            zipcode IS NOT NULL
                AND NOT REGEXP_FULL_MATCH(zipcode, '^[0-9]{{5}}$')
                AS invalid_zipcode_format,
            REGEXP_FULL_MATCH(zipcode, '^[0-9]{{5}}$')
                AND TRY_CAST(zipcode AS INTEGER) NOT BETWEEN 10000 AND 11699
                AS outside_nyc_zip_range,
            community_board_raw IS NOT NULL AND community_board IS NULL
                AS invalid_community_board,
            council_district_raw IS NOT NULL AND council_district IS NULL
                AS invalid_council_district,
            latitude IS NULL OR longitude IS NULL AS missing_coordinates,
            violation_code IS NOT NULL AND critical_flag = 'Not Applicable'
                AS coded_not_applicable_critical_flag,
            action = {_literal(NO_VIOLATIONS_ACTION)}
                AND violation_code IS NOT NULL AS action_code_conflict
        FROM parsed_rows
        """
    )

    connection.execute(
        """
        CREATE TEMP TABLE staging_rows AS
        SELECT
            *,
            COALESCE(
                invalid_score OR fractional_score OR negative_score
                    OR invalid_grade_date
                    OR invalid_latitude OR invalid_longitude OR zero_coordinates
                    OR outside_nyc_qa_bounds OR unknown_boro OR unknown_grade
                    OR unknown_action OR missing_real_action
                    OR unknown_critical_flag OR violation_field_presence_mismatch
                    OR high_score OR old_inspection_date OR missing_zipcode
                    OR invalid_zipcode_format OR outside_nyc_zip_range
                    OR invalid_community_board OR invalid_council_district
                    OR missing_coordinates OR coded_not_applicable_critical_flag
                    OR action_code_conflict,
                FALSE
            ) AS has_data_quality_warning
        FROM staged_base
        """
    )


def _create_conflicts(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(
        """
        CREATE TEMP TABLE restaurant_conflicts AS
        WITH groups AS (
            SELECT
                snapshot_id,
                camis,
                COUNT(DISTINCT dba) AS dba_values,
                COUNT(DISTINCT boro) AS boro_values,
                COUNT(DISTINCT building) AS building_values,
                COUNT(DISTINCT street) AS street_values,
                COUNT(DISTINCT zipcode) AS zipcode_values,
                COUNT(DISTINCT phone) AS phone_values,
                COUNT(DISTINCT cuisine_description) AS cuisine_values,
                COUNT(DISTINCT latitude) AS latitude_values,
                COUNT(DISTINCT longitude) AS longitude_values
            FROM staging_rows
            WHERE camis IS NOT NULL
            GROUP BY snapshot_id, camis
        )
        SELECT *
        FROM groups
        WHERE dba_values > 1 OR boro_values > 1 OR building_values > 1
           OR street_values > 1 OR zipcode_values > 1 OR phone_values > 1
           OR cuisine_values > 1 OR latitude_values > 1 OR longitude_values > 1
        """
    )

    connection.execute(
        """
        CREATE TEMP TABLE inspection_conflicts AS
        WITH groups AS (
            SELECT
                snapshot_id,
                camis,
                inspection_date,
                inspection_type,
                COUNT(DISTINCT COALESCE(action, '<NULL>')) AS action_states,
                COUNT(DISTINCT COALESCE(score_raw, '<NULL>')) AS score_states,
                COUNT(DISTINCT COALESCE(grade, '<NULL>')) AS grade_states,
                COUNT(DISTINCT COALESCE(grade_date_raw, '<NULL>'))
                    AS grade_date_states
            FROM staging_rows
            WHERE camis IS NOT NULL
              AND inspection_date IS NOT NULL
              AND inspection_date <> DATE '1900-01-01'
              AND inspection_type IS NOT NULL
            GROUP BY snapshot_id, camis, inspection_date, inspection_type
        )
        SELECT *
        FROM groups
        WHERE action_states > 1 OR score_states > 1
           OR grade_states > 1 OR grade_date_states > 1
        """
    )

    connection.execute(
        """
        CREATE TEMP TABLE violation_conflicts AS
        WITH groups AS (
            SELECT
                snapshot_id,
                camis,
                inspection_date,
                inspection_type,
                violation_code,
                COUNT(*) AS group_rows,
                COUNT(DISTINCT source_row_hash) AS distinct_source_rows
            FROM staging_rows
            WHERE camis IS NOT NULL
              AND inspection_date IS NOT NULL
              AND inspection_date <> DATE '1900-01-01'
              AND inspection_type IS NOT NULL
              AND violation_code IS NOT NULL
            GROUP BY
                snapshot_id, camis, inspection_date, inspection_type, violation_code
        )
        SELECT *
        FROM groups
        WHERE distinct_source_rows > 1
        """
    )


def _row_issue(
    *,
    reason: str,
    severity: str,
    disposition: str,
    detail: str,
    condition: str,
    entity: str = "raw_row",
) -> str:
    return f"""
        SELECT
            s.snapshot_id,
            s.source_row_number,
            s.source_row_hash,
            {_literal(entity)} AS affected_entity,
            {_literal(reason)} AS reason_code,
            {_literal(severity)} AS severity,
            {_literal(disposition)} AS disposition,
            {_literal(detail)} AS detail
        FROM staging_rows s
        WHERE {condition}
    """


def _create_quality_issues(connection: duckdb.DuckDBPyConnection) -> None:
    issues = [
        _row_issue(
            reason="MISSING_CAMIS",
            severity="ERROR",
            disposition="quarantine",
            detail="CAMIS is required for every modeled entity",
            condition="s.missing_camis",
        ),
        _row_issue(
            reason="MISSING_INSPECTION_DATE",
            severity="ERROR",
            disposition="restaurant_only",
            detail="Restaurant is retained but no Inspection can be formed",
            condition="s.missing_inspection_date",
            entity="inspection",
        ),
        _row_issue(
            reason="INVALID_INSPECTION_DATE",
            severity="ERROR",
            disposition="restaurant_only",
            detail="Inspection date is not parseable as MM/DD/YYYY",
            condition="s.invalid_inspection_date",
            entity="inspection",
        ),
        _row_issue(
            reason="MISSING_REAL_INSPECTION_TYPE",
            severity="ERROR",
            disposition="restaurant_only",
            detail="A real inspection date requires an inspection type",
            condition="s.missing_real_inspection_type",
            entity="inspection",
        ),
        _row_issue(
            reason="INVALID_RECORD_DATE",
            severity="ERROR",
            disposition="quarantine",
            detail="Record date is present but not parseable",
            condition="s.invalid_record_date",
        ),
        _row_issue(
            reason="PLACEHOLDER_DATE",
            severity="INFO",
            disposition="restaurant_only",
            detail="1900-01-01 represents a restaurant not yet inspected",
            condition="s.is_placeholder_date",
            entity="inspection",
        ),
        _row_issue(
            reason="EXACT_DUPLICATE",
            severity="INFO",
            disposition="canonicalized",
            detail="Raw row is retained in Staging and collapsed only in clean Violation",
            condition="s.duplicate_ordinal > 1",
            entity="violation",
        ),
        _row_issue(
            reason="NULL_VIOLATION_CODE",
            severity="INFO",
            disposition="inspection_only",
            detail="Real inspection is retained without a fabricated Violation",
            condition=(
                "s.inspection_date IS NOT NULL "
                "AND NOT s.is_placeholder_date AND s.violation_code IS NULL"
            ),
            entity="violation",
        ),
        _row_issue(
            reason="INVALID_SCORE",
            severity="WARNING",
            disposition="retained_with_null_score",
            detail="Unparseable score is retained in score_raw",
            condition="s.invalid_score OR s.fractional_score",
            entity="inspection",
        ),
        _row_issue(
            reason="NEGATIVE_SCORE",
            severity="WARNING",
            disposition="retained",
            detail="Negative score is retained and flagged for review",
            condition="s.negative_score",
            entity="inspection",
        ),
        _row_issue(
            reason="INVALID_GRADE_DATE",
            severity="WARNING",
            disposition="retained_with_null_grade_date",
            detail="Unparseable grade date is retained in grade_date_raw",
            condition="s.invalid_grade_date",
            entity="inspection",
        ),
        _row_issue(
            reason="UNKNOWN_BORO",
            severity="WARNING",
            disposition="retained",
            detail="Borough is outside the expected value set",
            condition="s.unknown_boro",
            entity="restaurant",
        ),
        _row_issue(
            reason="UNKNOWN_OR_MISSING_ACTION",
            severity="WARNING",
            disposition="retained_with_unknown_status",
            detail="Real inspection Action is missing or outside the expected set",
            condition="s.unknown_action OR s.missing_real_action",
            entity="inspection",
        ),
        _row_issue(
            reason="UNKNOWN_GRADE",
            severity="WARNING",
            disposition="retained",
            detail="Grade is outside the expected value set",
            condition="s.unknown_grade",
            entity="inspection",
        ),
        _row_issue(
            reason="UNKNOWN_CRITICAL_FLAG",
            severity="WARNING",
            disposition="retained",
            detail="Critical flag is outside the expected value set",
            condition="s.unknown_critical_flag",
            entity="violation",
        ),
        _row_issue(
            reason="VIOLATION_FIELD_PRESENCE_MISMATCH",
            severity="WARNING",
            disposition="retained",
            detail="Violation code and description do not share the same null state",
            condition="s.violation_field_presence_mismatch",
            entity="violation",
        ),
        _row_issue(
            reason="HIGH_SCORE",
            severity="WARNING",
            disposition="retained",
            detail="Score exceeds 100 and requires review, not deletion",
            condition="s.high_score",
            entity="inspection",
        ),
        _row_issue(
            reason="OLD_INSPECTION_DATE",
            severity="WARNING",
            disposition="retained",
            detail="Inspection predates 2010 and is retained for review",
            condition="s.old_inspection_date",
            entity="inspection",
        ),
        _row_issue(
            reason="MISSING_ZIPCODE",
            severity="WARNING",
            disposition="retained",
            detail="ZIPCODE remains null and is not inferred",
            condition="s.missing_zipcode",
            entity="restaurant",
        ),
        _row_issue(
            reason="INVALID_ZIPCODE",
            severity="WARNING",
            disposition="retained",
            detail="ZIPCODE format or project-level NYC numeric range requires review",
            condition="s.invalid_zipcode_format OR s.outside_nyc_zip_range",
            entity="restaurant",
        ),
        _row_issue(
            reason="INVALID_ADMINISTRATIVE_CODE",
            severity="WARNING",
            disposition="retained_with_null_typed_value",
            detail="Community Board or Council District is not parseable as an integer",
            condition="s.invalid_community_board OR s.invalid_council_district",
            entity="restaurant",
        ),
        _row_issue(
            reason="INVALID_OR_MISSING_COORDINATES",
            severity="WARNING",
            disposition="retained_excluded_from_point_analysis",
            detail="Coordinates are missing, invalid, zero, or outside project QA bounds",
            condition=(
                "s.missing_coordinates OR s.invalid_latitude OR s.invalid_longitude "
                "OR s.zero_coordinates OR s.outside_nyc_qa_bounds"
            ),
            entity="restaurant",
        ),
        _row_issue(
            reason="CODED_NOT_APPLICABLE_CRITICAL_FLAG",
            severity="WARNING",
            disposition="retained",
            detail="Coded violation has a Not Applicable critical flag",
            condition="s.coded_not_applicable_critical_flag",
            entity="violation",
        ),
        _row_issue(
            reason="ACTION_CODE_CONFLICT",
            severity="WARNING",
            disposition="retained_with_unknown_status",
            detail="No-violations Action appears with a violation code",
            condition="s.action_code_conflict",
            entity="inspection",
        ),
        _row_issue(
            reason="RESTAURANT_ATTRIBUTE_CONFLICT",
            severity="ERROR",
            disposition="quarantine_restaurant_and_dependents",
            detail="CAMIS has multiple non-null current Restaurant attribute values",
            condition=(
                "EXISTS (SELECT 1 FROM restaurant_conflicts c "
                "WHERE c.snapshot_id = s.snapshot_id AND c.camis = s.camis)"
            ),
            entity="restaurant",
        ),
        _row_issue(
            reason="INSPECTION_ATTRIBUTE_CONFLICT",
            severity="ERROR",
            disposition="quarantine_inspection_and_violations",
            detail="Candidate inspection has conflicting inspection-level attributes",
            condition=(
                "EXISTS (SELECT 1 FROM inspection_conflicts c "
                "WHERE c.snapshot_id = s.snapshot_id AND c.camis = s.camis "
                "AND c.inspection_date = s.inspection_date "
                "AND c.inspection_type = s.inspection_type)"
            ),
            entity="inspection",
        ),
        _row_issue(
            reason="NON_EXACT_VIOLATION_CONFLICT",
            severity="ERROR",
            disposition="quarantine_violation",
            detail="Inspection and code identify multiple non-identical Raw rows",
            condition=(
                "EXISTS (SELECT 1 FROM violation_conflicts c "
                "WHERE c.snapshot_id = s.snapshot_id AND c.camis = s.camis "
                "AND c.inspection_date = s.inspection_date "
                "AND c.inspection_type = s.inspection_type "
                "AND c.violation_code = s.violation_code)"
            ),
            entity="violation",
        ),
    ]
    connection.execute("CREATE TEMP TABLE quality_issues AS\n" + "\nUNION ALL\n".join(issues))
    connection.execute(
        """
        CREATE TEMP TABLE quarantine AS
        SELECT * FROM quality_issues WHERE severity = 'ERROR'
        """
    )


def _create_entities(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(
        """
        CREATE TEMP TABLE restaurants AS
        SELECT
            s.snapshot_id,
            s.camis,
            MIN(s.dba) AS dba,
            MIN(s.boro) AS boro,
            MIN(s.building) AS building,
            MIN(s.street) AS street,
            MIN(s.zipcode) AS zipcode,
            MIN(s.phone) AS phone,
            MIN(s.cuisine_description) AS cuisine_description,
            MIN(s.latitude) AS latitude,
            MIN(s.longitude) AS longitude,
            MIN(s.community_board) AS community_board,
            MIN(s.council_district) AS council_district,
            MIN(s.census_tract) AS census_tract,
            MIN(s.bin) AS bin,
            MIN(s.bbl) AS bbl,
            MIN(s.nta) AS nta,
            MIN(s.location_wkt) AS location_wkt,
            MAX(s.record_date) AS record_date,
            COUNT_IF(
                s.inspection_date IS NOT NULL
                AND s.inspection_date <> DATE '1900-01-01'
            ) = 0 AS not_yet_inspected,
            COALESCE(
                BOOL_OR(
                    s.unknown_boro OR s.invalid_latitude OR s.invalid_longitude
                    OR s.zero_coordinates OR s.outside_nyc_qa_bounds
                    OR s.missing_zipcode OR s.invalid_zipcode_format
                    OR s.outside_nyc_zip_range OR s.invalid_community_board
                    OR s.invalid_council_district OR s.missing_coordinates
                ),
                FALSE
            ) AS has_data_quality_warning,
            COUNT(*)::BIGINT AS source_row_count
        FROM staging_rows s
        WHERE s.camis IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM restaurant_conflicts c
              WHERE c.snapshot_id = s.snapshot_id AND c.camis = s.camis
          )
        GROUP BY s.snapshot_id, s.camis
        """
    )

    connection.execute(
        f"""
        CREATE TEMP TABLE inspections AS
        WITH grouped AS (
            SELECT
                s.snapshot_id,
                s.camis,
                s.inspection_date,
                s.inspection_type,
                MIN(s.action) AS action,
                MIN(s.score) AS score,
                MIN(s.grade) AS grade,
                MIN(s.grade_date) AS grade_date,
                MAX(s.record_date) AS record_date,
                COUNT_IF(s.violation_code IS NOT NULL) > 0 AS has_violations,
                COUNT_IF(s.violation_code IS NOT NULL) AS coded_rows,
                COALESCE(
                    BOOL_OR(
                        s.invalid_score OR s.fractional_score OR s.negative_score
                        OR s.invalid_grade_date OR s.unknown_grade OR s.unknown_action
                        OR s.missing_real_action OR s.high_score
                        OR s.old_inspection_date OR s.action_code_conflict
                    ),
                    FALSE
                ) AS row_warning,
                COUNT(*)::BIGINT AS source_row_count
            FROM staging_rows s
            WHERE s.camis IS NOT NULL
              AND s.inspection_date IS NOT NULL
              AND s.inspection_date <> DATE '1900-01-01'
              AND s.inspection_type IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM restaurant_conflicts c
                  WHERE c.snapshot_id = s.snapshot_id AND c.camis = s.camis
              )
              AND NOT EXISTS (
                  SELECT 1 FROM inspection_conflicts c
                  WHERE c.snapshot_id = s.snapshot_id AND c.camis = s.camis
                    AND c.inspection_date = s.inspection_date
                    AND c.inspection_type = s.inspection_type
              )
            GROUP BY s.snapshot_id, s.camis, s.inspection_date, s.inspection_type
        ), classified AS (
            SELECT
                *,
                CASE
                    WHEN action = {_literal(NO_VIOLATIONS_ACTION)} AND coded_rows = 0
                        THEN 'no_violations'
                    WHEN action = {_literal(REOPENED_ACTION)} THEN 'reopened'
                    WHEN action = {_literal(RECLOSED_ACTION)} THEN 'reclosed'
                    WHEN action = {_literal(CLOSED_ACTION)} THEN 'closed'
                    WHEN action = {_literal(CITED_ACTION)} AND coded_rows > 0
                        THEN 'violations_cited'
                    WHEN action = {_literal(CITED_ACTION)} AND coded_rows = 0
                        THEN 'cited_missing_code'
                    ELSE 'unknown'
                END AS inspection_status
            FROM grouped
        )
        SELECT
            snapshot_id,
            'insp_' || SUBSTR(
                SHA256(TO_JSON(LIST_VALUE(
                    camis,
                    STRFTIME(inspection_date, '%Y-%m-%d'),
                    inspection_type
                ))),
                1,
                32
            ) AS inspection_id,
            camis,
            inspection_date,
            inspection_type,
            action,
            score,
            grade,
            grade_date,
            record_date,
            inspection_status,
            has_violations,
            NOT has_violations AND action IN (
                {_literal(CITED_ACTION)}, {_literal(CLOSED_ACTION)},
                {_literal(RECLOSED_ACTION)}
            ) AS missing_violation_code,
            row_warning OR inspection_status = 'unknown'
                OR (NOT has_violations AND action IN (
                    {_literal(CITED_ACTION)}, {_literal(CLOSED_ACTION)},
                    {_literal(RECLOSED_ACTION)}
                )) AS has_data_quality_warning,
            source_row_count
        FROM classified
        """
    )

    connection.execute(
        """
        CREATE TEMP TABLE violations AS
        WITH grouped AS (
            SELECT
                s.snapshot_id,
                i.inspection_id,
                s.violation_code,
                MIN(s.violation_description) AS violation_description,
                MIN(s.critical_flag) AS critical_flag,
                MIN(s.source_row_hash) AS source_row_hash,
                COUNT(*)::BIGINT AS source_row_count,
                COALESCE(
                    BOOL_OR(
                        s.unknown_critical_flag
                        OR s.violation_field_presence_mismatch
                        OR s.coded_not_applicable_critical_flag
                    ),
                    FALSE
                ) AS has_data_quality_warning
            FROM staging_rows s
            JOIN inspections i
              ON i.snapshot_id = s.snapshot_id
             AND i.camis = s.camis
             AND i.inspection_date = s.inspection_date
             AND i.inspection_type = s.inspection_type
            WHERE s.violation_code IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM violation_conflicts c
                  WHERE c.snapshot_id = s.snapshot_id AND c.camis = s.camis
                    AND c.inspection_date = s.inspection_date
                    AND c.inspection_type = s.inspection_type
                    AND c.violation_code = s.violation_code
              )
            GROUP BY s.snapshot_id, i.inspection_id, s.violation_code
        )
        SELECT
            snapshot_id,
            'viol_' || SUBSTR(
                SHA256(TO_JSON(LIST_VALUE(inspection_id, violation_code))), 1, 32
            ) AS violation_id,
            inspection_id,
            violation_code,
            violation_description,
            critical_flag,
            source_row_hash,
            source_row_count,
            source_row_count > 1 AS is_exact_duplicate_group,
            has_data_quality_warning
        FROM grouped
        """
    )


def _reconciliation(
    connection: duckdb.DuckDBPyConnection, snapshot: CompleteSnapshot
) -> dict[str, Any]:
    raw_rows = _scalar(connection, "SELECT COUNT(*) FROM staging_rows")
    placeholder_rows = _scalar(
        connection, "SELECT COUNT(*) FROM staging_rows WHERE is_placeholder_date"
    )
    real_inspection_rows = _scalar(
        connection,
        """
        SELECT COUNT(*) FROM staging_rows
        WHERE inspection_date IS NOT NULL AND NOT is_placeholder_date
        """,
    )
    missing_inspection_date_rows = _scalar(
        connection, "SELECT COUNT(*) FROM staging_rows WHERE missing_inspection_date"
    )
    invalid_inspection_date_rows = _scalar(
        connection, "SELECT COUNT(*) FROM staging_rows WHERE invalid_inspection_date"
    )
    coded_real_rows = _scalar(
        connection,
        """
        SELECT COUNT(*) FROM staging_rows
        WHERE inspection_date IS NOT NULL AND NOT is_placeholder_date
          AND violation_code IS NOT NULL
        """,
    )
    null_code_real_rows = _scalar(
        connection,
        """
        SELECT COUNT(*) FROM staging_rows
        WHERE inspection_date IS NOT NULL AND NOT is_placeholder_date
          AND violation_code IS NULL
        """,
    )
    counts = {
        "raw_rows": raw_rows,
        "staging_rows": raw_rows,
        "placeholder_rows": placeholder_rows,
        "real_inspection_rows": real_inspection_rows,
        "missing_inspection_date_rows": missing_inspection_date_rows,
        "invalid_inspection_date_rows": invalid_inspection_date_rows,
        "coded_real_rows": coded_real_rows,
        "null_code_real_rows": null_code_real_rows,
        "restaurants": _scalar(connection, "SELECT COUNT(*) FROM restaurants"),
        "inspections": _scalar(connection, "SELECT COUNT(*) FROM inspections"),
        "violations": _scalar(connection, "SELECT COUNT(*) FROM violations"),
        "restaurant_source_rows": _scalar(
            connection, "SELECT SUM(source_row_count) FROM restaurants"
        ),
        "inspection_source_rows": _scalar(
            connection, "SELECT SUM(source_row_count) FROM inspections"
        ),
        "violation_source_rows": _scalar(
            connection, "SELECT SUM(source_row_count) FROM violations"
        ),
        "exact_duplicate_surplus_rows": _scalar(
            connection,
            "SELECT SUM(source_row_count - 1) FROM violations",
        ),
        "restaurant_conflict_groups": _scalar(
            connection, "SELECT COUNT(*) FROM restaurant_conflicts"
        ),
        "inspection_conflict_groups": _scalar(
            connection, "SELECT COUNT(*) FROM inspection_conflicts"
        ),
        "violation_conflict_groups": _scalar(
            connection, "SELECT COUNT(*) FROM violation_conflicts"
        ),
        "quality_issues": _scalar(connection, "SELECT COUNT(*) FROM quality_issues"),
        "error_issues": _scalar(
            connection, "SELECT COUNT(*) FROM quality_issues WHERE severity = 'ERROR'"
        ),
        "quarantined_source_rows": _scalar(
            connection, "SELECT COUNT(DISTINCT source_row_number) FROM quarantine"
        ),
        "warning_issues": _scalar(
            connection, "SELECT COUNT(*) FROM quality_issues WHERE severity = 'WARNING'"
        ),
        "info_issues": _scalar(
            connection, "SELECT COUNT(*) FROM quality_issues WHERE severity = 'INFO'"
        ),
    }
    checks = {
        "snapshot_row_count_matches": raw_rows == snapshot.row_count,
        "staging_preserves_all_raw_rows": counts["staging_rows"] == raw_rows,
        "date_partition_matches": raw_rows
        == placeholder_rows
        + real_inspection_rows
        + missing_inspection_date_rows
        + invalid_inspection_date_rows,
        "real_code_partition_matches": real_inspection_rows
        == coded_real_rows + null_code_real_rows,
        "restaurant_lineage_covers_raw": counts["restaurant_source_rows"] == raw_rows,
        "inspection_lineage_covers_real_rows": (
            counts["inspection_source_rows"] == real_inspection_rows
        ),
        "violation_lineage_covers_coded_rows": (counts["violation_source_rows"] == coded_real_rows),
        "canonical_violation_equation_matches": counts["violations"]
        == counts["violation_source_rows"] - counts["exact_duplicate_surplus_rows"],
    }
    checks["load_eligible"] = counts["error_issues"] == 0 and all(checks.values())
    issues_by_reason = {
        reason: int(count)
        for reason, count in connection.execute(
            """
            SELECT reason_code, COUNT(*)
            FROM quality_issues
            GROUP BY reason_code
            ORDER BY reason_code
            """
        ).fetchall()
    }
    return {
        "transform_version": TRANSFORM_VERSION,
        "snapshot_id": snapshot.snapshot_id,
        "source_sha256": snapshot.sha256,
        "counts": counts,
        "issues_by_reason": issues_by_reason,
        "checks": checks,
    }


def _write_outputs(
    connection: duckdb.DuckDBPyConnection,
    *,
    snapshot: CompleteSnapshot,
    working_dir: Path,
    reconciliation: dict[str, Any],
) -> tuple[Path, Path]:
    table_orders = {
        "standardized_rows": "source_row_number",
        "restaurants": "snapshot_id, camis",
        "inspections": "snapshot_id, inspection_id",
        "violations": "snapshot_id, violation_id",
        "quality_issues": "source_row_number, reason_code, affected_entity",
        "quarantine": "source_row_number, reason_code, affected_entity",
    }
    table_sources = {"standardized_rows": "staging_rows"}
    artifacts: dict[str, dict[str, Any]] = {}
    for output_name in PARQUET_TABLES:
        table = table_sources.get(output_name, output_name)
        destination = working_dir / f"{output_name}.parquet"
        _copy_table(
            connection,
            table=table,
            destination=destination,
            order_by=table_orders[output_name],
        )
        artifacts[destination.name] = {
            "row_count": _scalar(connection, f"SELECT COUNT(*) FROM {table}"),
            "file_size_bytes": destination.stat().st_size,
            "sha256": sha256_file(destination),
        }

    reconciliation_path = working_dir / "reconciliation.json"
    reconciliation_path.write_text(
        json.dumps(reconciliation, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    artifacts[reconciliation_path.name] = {
        "file_size_bytes": reconciliation_path.stat().st_size,
        "sha256": sha256_file(reconciliation_path),
    }

    manifest = {
        "manifest_version": 1,
        "transform_version": TRANSFORM_VERSION,
        "snapshot_id": snapshot.snapshot_id,
        "source_csv": str(snapshot.csv_path),
        "source_sha256": snapshot.sha256,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "load_eligible": reconciliation["checks"]["load_eligible"],
        "artifacts": artifacts,
    }
    manifest_path = working_dir / "transform_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return reconciliation_path, manifest_path


def transform_snapshot(
    snapshot_path: Path,
    *,
    output_root: Path,
) -> TransformResult:
    """Transform one validated Snapshot and atomically publish all Stage 08 outputs."""

    snapshot = validate_complete_snapshot(snapshot_path)
    output_dir = output_root / snapshot.snapshot_id
    working_dir = output_root / f".{snapshot.snapshot_id}.incomplete"
    if output_dir.exists() or working_dir.exists():
        raise FileExistsError(f"Transform output path already exists: {output_dir}")
    output_root.mkdir(parents=True, exist_ok=True)
    working_dir.mkdir()

    connection = duckdb.connect()
    try:
        _create_staging(connection, snapshot)
        _create_conflicts(connection)
        _create_quality_issues(connection)
        _create_entities(connection)
        reconciliation = _reconciliation(connection, snapshot)
        reconciliation_path, manifest_path = _write_outputs(
            connection,
            snapshot=snapshot,
            working_dir=working_dir,
            reconciliation=reconciliation,
        )
        working_dir.rename(output_dir)
        return TransformResult(
            snapshot_id=snapshot.snapshot_id,
            output_dir=output_dir,
            reconciliation_path=output_dir / reconciliation_path.name,
            manifest_path=output_dir / manifest_path.name,
            reconciliation=reconciliation,
        )
    except Exception:
        if working_dir.exists():
            shutil.rmtree(working_dir)
        raise
    finally:
        connection.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--output-root", type=Path, default=None)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/stage08_reconciliation.json"),
    )
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = parse_args()
    settings: Settings = get_settings()
    snapshot_path = args.snapshot or find_latest_snapshot(settings.raw_data_dir)
    output_root = args.output_root or settings.staging_data_dir
    result = transform_snapshot(snapshot_path, output_root=output_root)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(result.reconciliation, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    counts = result.reconciliation["counts"]
    print(f"Snapshot: {result.snapshot_id}")
    print(f"Output: {result.output_dir}")
    print(
        "Rows: "
        f"{counts['restaurants']} restaurants, "
        f"{counts['inspections']} inspections, "
        f"{counts['violations']} violations"
    )
    print(f"Load eligible: {result.reconciliation['checks']['load_eligible']}")


if __name__ == "__main__":
    main()
