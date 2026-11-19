"""Executable checks of the risk and comparison views on a throwaway Postgres.

These run the real Supabase migrations against an embedded PostgreSQL (``pgserver``)
and a small hand-built dataset. They are skipped when ``pgserver`` is not installed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg = pytest.importorskip("psycopg")

ROOT = Path(__file__).parents[1]
SNAPSHOT = "20261104T160158Z"
ENRICHMENT = "20261110T031004Z"
POLYGON = json.dumps({"type": "Polygon", "coordinates": []})


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    server = pgserver.get_server(str(tmp_path_factory.mktemp("pg")), cleanup_mode="stop")
    with psycopg.connect(server.get_uri(), autocommit=True) as connection:
        for role in ("anon", "authenticated", "service_role"):
            connection.execute(
                f"do $$ begin create role {role}; exception when duplicate_object then null; end $$"
            )
        for migration in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
            connection.execute(migration.read_text(encoding="utf-8"))
        _seed(connection)
    yield server.get_uri()


def _restaurant(connection, camis: str, cuisine: str = "Pizza") -> None:
    connection.execute(
        "insert into public.restaurants (snapshot_id, camis, dba, boro, cuisine_description, "
        "record_date, source_row_count) values (%s, %s, %s, 'Queens', %s, '2026-10-30', 1)",
        (SNAPSHOT, camis, f"R{camis}", cuisine),
    )
    connection.execute(
        "insert into public.bridge_restaurant_nta2020 "
        "values (%s, %s, %s, 'QN0101', 'matched', null, null)",
        (SNAPSHOT, ENRICHMENT, camis),
    )


def _inspection(connection, camis, day, kind, score, grade=None, codes=()) -> None:
    inspection_id = f"insp_{camis}_{day}_{kind[:5]}"
    connection.execute(
        "insert into public.inspections (snapshot_id, inspection_id, camis, inspection_date, "
        "inspection_type, score, grade, inspection_status, has_violations, source_row_count) "
        "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1)",
        (
            SNAPSHOT,
            inspection_id,
            camis,
            day,
            kind,
            score,
            grade,
            "violations_cited" if codes else "no_violations",
            bool(codes),
        ),
    )
    for code in codes:
        connection.execute(
            "insert into public.violations (snapshot_id, violation_id, inspection_id, "
            "violation_code, critical_flag, source_row_hash, source_row_count) "
            "values (%s, %s, %s, %s, 'Critical', repeat('h', 64), 1)",
            (SNAPSHOT, f"viol_{inspection_id}_{code}", inspection_id, code),
        )


def _seed(connection) -> None:
    connection.execute("set session_replication_role = replica")
    connection.execute(
        "insert into public.loaded_snapshots values (%s, repeat('a', 64), 1, repeat('b', 64), "
        "repeat('c', 64), 0, 0, 0, now())",
        (SNAPSHOT,),
    )
    connection.execute(
        "insert into public.loaded_enrichments values (%s, %s, repeat('d', 64), repeat('e', 64), "
        "2024, 'full_analytics_ready', 0, 0, 0, 0, 0, 0, 0, now())",
        (ENRICHMENT, SNAPSHOT),
    )
    connection.execute(
        "insert into public.ref_nta2020 (enrichment_id, nta_code, nta_name, geometry_geojson) "
        "values (%s, 'QN0101', 'Test NTA', %s)",
        (ENRICHMENT, POLYGON),
    )
    routine = "Cycle Inspection / Initial Inspection"
    reinspection = "Cycle Inspection / Re-inspection"
    # 10000001: latest visit is an unscored administrative inspection.
    _restaurant(connection, "10000001")
    _inspection(connection, "10000001", "2024-01-10", routine, 30, None, ("04L", "06C"))
    _inspection(connection, "10000001", "2024-02-10", reinspection, 12, "A", ("04L",))
    _inspection(connection, "10000001", "2025-03-01", routine, 20, None, ("06C",))
    _inspection(connection, "10000001", "2025-04-01", reinspection, 10, "B", ("04L", "06C"))
    administrative = "Administrative Miscellaneous / Initial Inspection"
    _inspection(connection, "10000001", "2026-09-01", administrative, None)
    # 10000002: a single scored inspection is not enough for a band.
    _restaurant(connection, "10000002")
    _inspection(connection, "10000002", "2026-06-01", routine, 9, "A")
    # Five clean peers with the same cuisine and NTA.
    for index in range(5):
        camis = f"2000000{index}"
        _restaurant(connection, camis)
        _inspection(connection, camis, "2025-06-01", routine, 5 + index, "A")
        _inspection(connection, camis, "2026-06-01", routine, 7, "A")


def _profile(database: str, camis: str) -> dict:
    with psycopg.connect(database) as connection:
        cursor = connection.execute(
            "select * from public.api_restaurant_risk_profile where camis = %s", (camis,)
        )
        columns = [column.name for column in cursor.description]
        return dict(zip(columns, cursor.fetchone(), strict=True))


def test_latest_score_skips_unscored_inspections(database: str) -> None:
    profile = _profile(database, "10000001")
    assert profile["latest_inspection_type"].startswith("Administrative")
    assert profile["latest_score"] == 10
    assert profile["latest_scored_inspection_type"] == "Cycle Inspection / Re-inspection"


def test_v2_components_and_score(database: str) -> None:
    profile = _profile(database, "10000001")
    assert float(profile["recent_routine_mean_score"]) == 25.0
    assert float(profile["routine_average_points"]) == 40.2  # 45 * 25 / 28
    assert float(profile["latest_scored_points"]) == 8.9  # 25 * 10 / 28
    assert float(profile["non_a_share_points"]) == 10.0  # one B of two grades
    # 04L and 06C each appear in two of the last three scored inspections.
    assert profile["recent_repeated_code_count"] == 2
    assert float(profile["recent_repeat_points"]) == 6.7
    assert profile["available_weight"] == 100
    assert profile["risk_score"] == 66
    assert profile["risk_band"] == "elevated"
    assert profile["evidence_confidence"] == "high"
    assert [component["id"] for component in profile["risk_components"]] == [
        "routine_average",
        "latest_scored",
        "non_a_share",
        "recent_repeats",
    ]
    assert profile["methodology_version"] == "risk_rules_v2_2026_11"
    assert profile["is_predictive"] is False


def test_peer_context_is_restaurant_weighted_and_excludes_self(database: str) -> None:
    profile = _profile(database, "10000001")
    assert profile["peer_restaurant_count"] == 6  # five clean peers plus 10000002
    assert float(profile["peer_share_with_better_average"]) == 1.0
    assert profile["routine_score_change"] == -10


def test_thin_history_gets_no_band(database: str) -> None:
    profile = _profile(database, "10000002")
    assert profile["risk_score"] is not None
    assert profile["evidence_confidence"] == "limited"
    assert profile["risk_band"] == "insufficient_evidence"


def test_comparison_peer_count_excludes_the_restaurant(database: str) -> None:
    with psycopg.connect(database) as connection:
        size, routine_count = connection.execute(
            "select peer_group_size, recent_routine_count from public.api_restaurant_comparison "
            "where camis = '10000001'"
        ).fetchone()
    assert size == 6
    assert routine_count == 2
