"""Executable checks of the 311 summary and neighborhood triage views (embedded Postgres)."""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest

from tests.test_risk_rules_sql import ROOT, SNAPSHOT, _inspection, _restaurant, _seed

pgserver = pytest.importorskip("pgserver")
psycopg = pytest.importorskip("psycopg")

RUN = "20261124T000000Z__" + SNAPSHOT


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    server = pgserver.get_server(str(tmp_path_factory.mktemp("pg311")), cleanup_mode="stop")
    with psycopg.connect(server.get_uri(), autocommit=True) as connection:
        for role in ("anon", "authenticated", "service_role"):
            connection.execute(
                f"do $$ begin create role {role}; exception when duplicate_object then null; end $$"
            )
        for migration in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
            connection.execute(migration.read_text(encoding="utf-8"))
        _seed(connection)
        # A second high-risk restaurant in the same NTA, with a worse history.
        routine = "Cycle Inspection / Initial Inspection"
        _restaurant(connection, "10000003")
        _inspection(connection, "10000003", "2025-01-10", routine, 40, None, ("04L", "08A"))
        _inspection(
            connection,
            "10000003",
            "2025-02-10",
            "Cycle Inspection / Re-inspection",
            30,
            "C",
            ("04L", "08A"),
        )
        _inspection(connection, "10000003", "2026-03-01", routine, 35, None, ("04L",))
        _seed_complaints(connection)
        assert (
            connection.execute("select public.refresh_restaurant_risk_current()").fetchone()[0] >= 8
        )
    yield server.get_uri()


def _seed_complaints(connection) -> None:
    connection.execute(
        "insert into public.loaded_complaint_runs (complaint_run_id, raw_run_id, "
        "restaurant_snapshot_id, methodology_version, window_start, window_end_exclusive, "
        "complaint_rows, match_rows, match_report, raw_sha256) values "
        "(%s, '20261124T000000Z', %s, 'complaints_311_v1_2026_11', '2021-01-01', '2026-11-01', "
        "4, 5, %s, repeat('f', 64))",
        (RUN, SNAPSHOT, json.dumps({"match_rate": 0.5})),
    )
    rows = [
        ("k1", "2026-10-01", "Food Establishment", "Rodents/Insects/Garbage", "hygiene"),
        ("k2", "2026-02-01", "Food Poisoning", "1 or 2", "illness"),
        ("k3", "2024-06-01", "Food Establishment", "Food Temperature", "hygiene"),  # pre-operator
        ("k4", "2026-09-15", "Food Establishment", "Letter Grading", "other"),
    ]
    for key, day, kind, descriptor, category in rows:
        connection.execute(
            "insert into public.complaints_311 (complaint_run_id, unique_key, created_date, "
            "created_day, complaint_type, descriptor, category) "
            "values (%s, %s, %s, %s, %s, %s, %s)",
            (RUN, key, day, day, kind, descriptor, category),
        )
    for key, camis, candidates in (
        ("k1", "10000003", 1),
        ("k2", "10000003", 1),
        ("k3", "10000003", 1),
        ("k4", "10000001", 2),
        ("k4", "20000000", 2),
    ):
        connection.execute(
            "insert into public.restaurant_311_matches values (%s, %s, %s, 'address', %s)",
            (RUN, key, camis, candidates),
        )


def _rows(database: str, query: str, params=()) -> list[dict]:
    with psycopg.connect(database) as connection:
        cursor = connection.execute(query, params)
        columns = [column.name for column in cursor.description]
        return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def test_311_summary_windows_and_operator_floor(database: str) -> None:
    summary = {
        row["camis"]: row
        for row in _rows(database, "select * from public.api_restaurant_311_summary")
    }
    worst = summary["10000003"]
    assert worst["complaints_90d"] == 1
    assert worst["complaints_365d"] == 2
    assert worst["hygiene_365d"] == 1
    assert worst["illness_365d"] == 1
    assert worst["complaints_total"] == 2  # k3 predates the first inspection (2025-01-10)
    assert worst["shared_address"] is False
    assert [item["date"] for item in worst["recent_complaints"]] == ["2026-10-01", "2026-02-01"]
    assert summary["10000001"]["shared_address"] is True
    assert worst["is_verified_violation"] is False


def test_nta_triage_ranks_by_score_and_carries_311(database: str) -> None:
    triage = _rows(
        database,
        "select * from public.api_nta_risk_triage where nta_code = 'QN0101' order by nta_rank",
    )
    assert triage[0]["camis"] == "10000003"
    assert triage[0]["risk_band"] == "high"
    assert triage[0]["complaints_365d"] == 2
    assert [row["nta_rank"] for row in triage] == list(range(1, len(triage) + 1))
    assert "10000002" not in {row["camis"] for row in triage}  # insufficient evidence
    scores = [row["risk_score"] for row in triage]
    assert scores == sorted(scores, reverse=True)


def test_nta_summary(database: str) -> None:
    (summary,) = _rows(database, "select * from public.api_nta_risk_summary")
    assert summary["nta_code"] == "QN0101"
    assert summary["restaurants"] == 8
    assert summary["rated_restaurants"] == 7
    assert summary["high"] == 1
    assert summary["complaints_311_365d"] == 4  # 2 + shared k4 counted for each candidate
    assert summary["nta_risk_rank"] is None  # fewer than 20 rated restaurants


def test_client_roles_have_no_access(database: str) -> None:
    with psycopg.connect(database) as connection:
        for role in ("anon", "authenticated"):
            for relation in (
                "api_nta_risk_triage",
                "api_nta_risk_summary",
                "api_restaurant_311_summary",
                "complaints_311",
                "mart_restaurant_risk_current",
            ):
                allowed = connection.execute(
                    "select has_table_privilege(%s, %s, 'select')", (role, f"public.{relation}")
                ).fetchone()[0]
                assert allowed is False, (role, relation)


def test_publish_build_round_trip(database: str, tmp_path, monkeypatch) -> None:
    import pandas as pd

    from src import publish_complaints_311 as publish
    from src.complaints_311 import match_complaints, typed_complaints, write_parquet

    complaints = typed_complaints(
        [
            {
                "unique_key": "p1",
                "created_date": "2026-10-20T08:30:00.000",
                "complaint_type": "Food Poisoning",
                "descriptor": "1 or 2",
                "incident_address": "1 MAIN STREET",
                "incident_zip": "11101",
                "bbl": "4000010001",
                "latitude": "40.7",
                "longitude": "-73.9",
            }
        ]
    )
    restaurants = pd.DataFrame(
        [
            {
                "camis": "10000003",
                "building": "1",
                "street": "MAIN ST",
                "zipcode": "11101",
                "bbl": None,
            }
        ]
    )
    matches = match_complaints(complaints, restaurants)
    build_dir = tmp_path / f"20261125T000000Z__{SNAPSHOT}"
    raw_dir = tmp_path / "raw"
    build_dir.mkdir()
    raw_dir.mkdir()
    write_parquet(complaints, build_dir / "complaints_311.parquet")
    write_parquet(matches, build_dir / "restaurant_311_matches.parquet")
    (build_dir / "match_report.json").write_text(
        json.dumps(
            {
                "raw_run_id": "20261125T000000Z",
                "restaurant_snapshot_id": SNAPSHOT,
                "methodology_version": "complaints_311_v1_2026_11",
                "window_start": "2021-01-01",
                "window_end_exclusive": "2026-11-25",
            }
        )
    )
    (raw_dir / "metadata.json").write_text(json.dumps({"sha256": "a" * 64}))
    monkeypatch.setattr(publish, "_connect", lambda _url: psycopg.connect(database))
    first = publish.publish_build(build_dir, raw_dir, database_url="unused")
    assert first["complaint_rows"] == 1 and first["match_rows"] == 1
    again = publish.publish_build(build_dir, raw_dir, database_url="unused")
    assert again["already_published"] is True
    assert publish.refresh_triage_mart(database_url="unused") >= 8
    with psycopg.connect(database) as connection:
        connection.execute(
            "delete from public.loaded_complaint_runs where complaint_run_id = %s",
            (build_dir.name,),
        )
        connection.commit()
