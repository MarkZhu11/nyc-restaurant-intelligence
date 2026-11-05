from pathlib import Path

import duckdb
import pytest

SCHEMA_SQL = Path(__file__).parents[1] / "sql" / "001_create_core_schema.sql"
SNAPSHOT_ID = "20261104T160158Z"
CAMIS = "12345678"
INSPECTION_ID = "insp_0123456789abcdef0123456789abcdef"
VIOLATION_ID = "viol_0123456789abcdef0123456789abcdef"
ROW_HASH = "a" * 64


def _database() -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    connection.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
    return connection


def _insert_restaurant(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(
        """
        INSERT INTO restaurants (
            snapshot_id, camis, dba, zipcode, not_yet_inspected, source_row_count
        ) VALUES (?, ?, 'EXAMPLE', '10001', FALSE, 1)
        """,
        [SNAPSHOT_ID, CAMIS],
    )


def _insert_inspection(
    connection: duckdb.DuckDBPyConnection,
    *,
    inspection_identifier: str = INSPECTION_ID,
    camis: str = CAMIS,
    status: str = "violations_cited",
    has_violations: bool = True,
) -> None:
    connection.execute(
        """
        INSERT INTO inspections (
            snapshot_id,
            inspection_id,
            camis,
            inspection_date,
            inspection_type,
            inspection_status,
            has_violations,
            source_row_count
        ) VALUES (?, ?, ?, DATE '2026-11-01', 'Cycle Inspection / Initial Inspection',
                  ?, ?, 1)
        """,
        [SNAPSHOT_ID, inspection_identifier, camis, status, has_violations],
    )


def test_schema_executes_twice_and_declares_three_core_tables() -> None:
    connection = _database()
    try:
        connection.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        tables = {
            row[0]
            for row in connection.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'main'
                """
            ).fetchall()
        }
        assert tables == {"restaurants", "inspections", "violations"}

        restaurant_types = {
            row[0]: row[1] for row in connection.execute("DESCRIBE restaurants").fetchall()
        }
        assert restaurant_types["camis"] == "VARCHAR"
        assert restaurant_types["zipcode"] == "VARCHAR"
        assert restaurant_types["latitude"] == "DOUBLE"

        inspection_types = {
            row[0]: row[1] for row in connection.execute("DESCRIBE inspections").fetchall()
        }
        assert inspection_types["inspection_date"] == "DATE"
        assert inspection_types["score"] == "INTEGER"
    finally:
        connection.close()


def test_primary_candidate_and_foreign_key_constraints_are_enforced() -> None:
    connection = _database()
    try:
        _insert_restaurant(connection)
        _insert_inspection(connection)
        connection.execute(
            """
            INSERT INTO violations (
                snapshot_id,
                violation_id,
                inspection_id,
                violation_code,
                source_row_hash,
                source_row_count
            ) VALUES (?, ?, ?, '02B', ?, 1)
            """,
            [SNAPSHOT_ID, VIOLATION_ID, INSPECTION_ID, ROW_HASH],
        )

        with pytest.raises(duckdb.ConstraintException):
            _insert_restaurant(connection)
        with pytest.raises(duckdb.ConstraintException):
            _insert_inspection(
                connection,
                inspection_identifier="insp_ffffffffffffffffffffffffffffffff",
            )
        with pytest.raises(duckdb.ConstraintException):
            connection.execute(
                """
                INSERT INTO violations (
                    snapshot_id, violation_id, inspection_id, violation_code,
                    source_row_hash, source_row_count
                ) VALUES (?, 'viol_eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee',
                          ?, '02B', ?, 1)
                """,
                [SNAPSHOT_ID, INSPECTION_ID, "b" * 64],
            )
        with pytest.raises(duckdb.ConstraintException):
            _insert_inspection(
                connection,
                inspection_identifier="insp_eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
                camis="99999999",
            )
        with pytest.raises(duckdb.ConstraintException):
            connection.execute(
                """
                INSERT INTO violations (
                    snapshot_id, violation_id, inspection_id, violation_code,
                    source_row_hash, source_row_count
                ) VALUES (?, 'viol_ffffffffffffffffffffffffffffffff',
                          'insp_missing', '10F', ?, 1)
                """,
                [SNAPSHOT_ID, ROW_HASH],
            )
    finally:
        connection.close()


def test_no_violation_inspection_requires_no_fake_violation_row() -> None:
    connection = _database()
    try:
        _insert_restaurant(connection)
        _insert_inspection(
            connection,
            status="no_violations",
            has_violations=False,
        )

        inspection_count = connection.execute("SELECT COUNT(*) FROM inspections").fetchone()[0]
        violation_count = connection.execute("SELECT COUNT(*) FROM violations").fetchone()[0]

        assert inspection_count == 1
        assert violation_count == 0
    finally:
        connection.close()


def test_placeholder_date_is_rejected_from_inspections() -> None:
    connection = _database()
    try:
        _insert_restaurant(connection)
        with pytest.raises(duckdb.ConstraintException):
            connection.execute(
                """
                INSERT INTO inspections (
                    snapshot_id, inspection_id, camis, inspection_date,
                    inspection_type, inspection_status, has_violations,
                    source_row_count
                ) VALUES (?, ?, ?, DATE '1900-01-01',
                          'Cycle Inspection / Initial Inspection',
                          'no_violations', FALSE, 1)
                """,
                [SNAPSHOT_ID, INSPECTION_ID, CAMIS],
            )
    finally:
        connection.close()
