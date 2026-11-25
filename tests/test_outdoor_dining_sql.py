"""Executable checks of the outdoor dining opportunity views on a throwaway Postgres.

The real Supabase migrations run against an embedded PostgreSQL (``pgserver``) and a
small hand-built dataset. Skipped when ``pgserver`` is not installed.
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
# Base point for the dense NTA; 0.0009 degrees of latitude is about 100 m.
LAT, LON = 40.7300, -73.9900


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


def _nta(connection, code: str, name: str, borough: str) -> None:
    connection.execute(
        "insert into public.ref_nta2020 (enrichment_id, nta_code, nta_name, borough, "
        "geometry_geojson) values (%s, %s, %s, %s, %s)",
        (ENRICHMENT, code, name, borough, POLYGON),
    )


def _restaurant(
    connection,
    camis: str,
    nta: str,
    *,
    lat: float | None,
    lon: float | None,
    cuisine: str = "Pizza",
    status: str = "matched",
    outdoor: str | None = None,
    license_type: str = "Sidewalk",
    building: str | None = None,
    inspections: tuple[tuple[str, str | None], ...] = (("2026-06-01", "A"),),
) -> None:
    connection.execute(
        "insert into public.restaurants (snapshot_id, camis, dba, boro, building, street, "
        "cuisine_description, record_date, source_row_count) "
        "values (%s, %s, %s, 'Manhattan', %s, 'MAIN STREET', %s, '2026-10-30', 1)",
        (SNAPSHOT, camis, f"R{camis}", building or camis, cuisine),
    )
    connection.execute(
        "insert into public.bridge_restaurant_nta2020 values (%s, %s, %s, %s, %s, %s, %s)",
        (SNAPSHOT, ENRICHMENT, camis, nta, status, lat, lon),
    )
    for day, grade in inspections:
        connection.execute(
            "insert into public.inspections (snapshot_id, inspection_id, camis, "
            "inspection_date, inspection_type, score, grade, inspection_status, "
            "has_violations, source_row_count) values (%s, %s, %s, %s, "
            "'Cycle Inspection / Initial Inspection', 10, %s, 'no_violations', false, 1)",
            (SNAPSHOT, f"insp_{camis}_{day}", camis, day, grade),
        )
    if outdoor:
        location_id = (camis * 8)[:64]
        connection.execute(
            "insert into public.dining_out_locations (enrichment_id, location_id, license_type, "
            "is_active, nta_code, nta_match_status) values (%s, %s, %s, true, %s, 'matched')",
            (ENRICHMENT, location_id, license_type, nta),
        )
        connection.execute(
            "insert into public.restaurant_dining_out_matches values "
            "(%s, %s, %s, %s, 'bin_exact', 0.9, 0.9, 5, %s)",
            (SNAPSHOT, ENRICHMENT, camis, location_id, outdoor),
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
    _nta(connection, "MN0301", "Dense Outdoor", "Manhattan")
    _nta(connection, "QN0101", "Few Outdoor", "Queens")
    _nta(connection, "BK0101", "Tiny", "Brooklyn")

    # MN0301: 40 restaurants, 20 outdoor (50%), 1 pending review, 19 candidates.
    for index in range(20):
        _restaurant(
            connection,
            f"1000{index:04d}",
            "MN0301",
            lat=LAT + index * 0.00001,
            lon=LON,
            cuisine="Italian" if index < 15 else "Pizza",
            outdoor="auto_accepted",
            license_type="Sidewalk" if index < 12 else "Roadway",
        )
    _restaurant(connection, "10010000", "MN0301", lat=LAT, lon=LON, outdoor="needs_review")
    # Candidate right next to the outdoor cluster, Italian, latest grade B after an A.
    _restaurant(
        connection,
        "10020000",
        "MN0301",
        lat=LAT + 0.0002,
        lon=LON,
        cuisine="Italian",
        inspections=(("2025-05-01", "A"), ("2026-09-01", "B"), ("2026-10-01", None)),
    )
    # Candidate about 330 m away: no outdoor peer within 100 m.
    _restaurant(connection, "10030000", "MN0301", lat=LAT + 0.003, lon=LON)
    # Candidate without coordinates and without inspections.
    _restaurant(connection, "10040000", "MN0301", lat=None, lon=None, inspections=())
    for index in range(16):
        _restaurant(connection, f"1005{index:04d}", "MN0301", lat=LAT + 0.004, lon=LON + 0.004)
    # A restaurant whose bridge row is unmatched is excluded everywhere.
    _restaurant(connection, "10060000", "MN0301", lat=LAT, lon=LON, status="unmatched")

    # QN0101: 60 restaurants, 1 outdoor.
    _restaurant(connection, "20000000", "QN0101", lat=40.75, lon=-73.85, outdoor="auto_accepted")
    for index in range(59):
        _restaurant(connection, f"2001{index:04d}", "QN0101", lat=40.75, lon=-73.86)

    # BK0101: 5 restaurants only.
    for index in range(5):
        _restaurant(
            connection, f"3000{index:04d}", "BK0101", lat=40.70, lon=-73.95, building="FOOD HALL"
        )

    # One compliance result for one candidate.
    connection.execute(
        "insert into public.fact_outdoor_dining_compliance (restaurant_snapshot_id, camis, "
        "check_id, result, source_version) values (%s, '10030000', 'zoning_district', 'fail', "
        "'test')",
        (SNAPSHOT,),
    )
    for code, restaurants, outdoor in (("MN0301", 40, 20), ("QN0101", 60, 1), ("BK0101", 5, 0)):
        connection.execute(
            "insert into public.mart_nta_restaurant_kpi (restaurant_snapshot_id, enrichment_id, "
            "nta_code, restaurant_count, inspection_count, outdoor_restaurant_count) "
            "values (%s, %s, %s, %s, 0, %s)",
            (SNAPSHOT, ENRICHMENT, code, restaurants, outdoor),
        )
    connection.execute("set session_replication_role = origin")


def _rows(database: str, query: str, params: tuple | None = None) -> list[dict]:
    with psycopg.connect(database) as connection:
        cursor = connection.execute(query, params)
        names = [column.name for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def test_nta_counts_and_tiers(database: str) -> None:
    rows = {
        row["nta_code"]: row
        for row in _rows(database, "select * from public.api_outdoor_dining_nta")
    }
    dense = rows["MN0301"]
    assert (dense["restaurant_count"], dense["outdoor_count"]) == (40, 20)
    assert (dense["pending_review_count"], dense["candidate_count"]) == (1, 19)
    assert float(dense["penetration"]) == 0.5
    assert (dense["sidewalk_outdoor_count"], dense["roadway_outdoor_count"]) == (12, 8)
    # City: 21 outdoor of 105 matched restaurants.
    assert float(dense["city_penetration"]) == pytest.approx(21 / 105, abs=1e-4)
    assert dense["penetration_tier"] == "high"
    assert float(dense["penetration_lower_95"]) < 0.5 < float(dense["penetration_upper_95"])
    assert rows["QN0101"]["penetration_tier"] == "low"
    assert rows["BK0101"]["penetration_tier"] == "insufficient_sample"
    assert rows["MN0301"]["borough"] == "Manhattan"


def test_counts_match_kpi_definition(database: str) -> None:
    totals = _rows(
        database,
        "select sum(restaurant_count) n, sum(outdoor_count) k from public.api_outdoor_dining_nta",
    )[0]
    assert (totals["n"], totals["k"]) == (105, 21)


def test_candidates_exclude_outdoor_pending_and_unmatched(database: str) -> None:
    candidates = _rows(
        database,
        "select camis from public.api_outdoor_dining_candidates where nta_code = 'MN0301'",
    )
    ids = {row["camis"] for row in candidates}
    assert len(ids) == 19
    assert "10010000" not in ids  # needs_review only
    assert "10060000" not in ids  # unmatched bridge
    assert not any(camis.startswith("1000") for camis in ids)  # outdoor


def test_candidate_peer_evidence(database: str) -> None:
    rows = {
        row["camis"]: row
        for row in _rows(
            database,
            "select * from public.api_outdoor_dining_candidates where nta_code = 'MN0301'",
        )
    }
    near = rows["10020000"]
    assert near["nearby_outdoor_count_100m"] == 20
    assert near["nearest_outdoor_meters"] is not None
    assert near["latest_grade"] == "B"
    assert str(near["latest_inspection_date"]) == "2026-10-01"
    assert near["days_since_last_inspection"] == 29
    # Italian in MN0301: 15 outdoor + this candidate = 16 restaurants.
    assert (near["same_cuisine_nta_restaurant_count"], near["same_cuisine_nta_outdoor_count"]) == (
        16,
        15,
    )
    assert near["nta_penetration_tier"] == "high"
    assert near["compliance_status"] == "not_assessed"
    assert near["compliance_checks_total"] == 6

    far = rows["10030000"]
    assert far["nearby_outdoor_count_100m"] == 0
    assert far["nearest_outdoor_meters"] > 100
    assert far["compliance_status"] == "likely_ineligible"

    missing = rows["10040000"]
    assert missing["nearby_outdoor_count_100m"] == 0
    assert missing["nearest_outdoor_meters"] is None
    assert missing["latest_inspection_date"] is None


def test_compliance_catalogue_marks_data_gaps(database: str) -> None:
    checks = _rows(
        database,
        "select check_id, data_status from public.ref_outdoor_dining_compliance_checks "
        "order by display_order",
    )
    assert [row["check_id"] for row in checks][0] == "sidewalk_clear_path"
    assert {row["data_status"] for row in checks} == {"data_not_loaded", "manual_only"}


def test_views_are_service_role_only(database: str) -> None:
    grants = _rows(
        database,
        "select table_name, grantee from information_schema.role_table_grants "
        "where table_name like '%outdoor_dining%' and privilege_type = 'SELECT'",
    )
    assert grants
    assert {row["grantee"] for row in grants} <= {"service_role", "postgres"}


def test_local_runner_summary(database: str, tmp_path: Path) -> None:
    from src.outdoor_dining_opportunity import summarize

    report = summarize(database, {"snapshot_id": SNAPSHOT}, tmp_path)
    assert report["city"]["restaurant_count"] == 105
    assert report["city"]["tiers"] == {"high": 1, "low": 1, "insufficient_sample": 1}
    assert report["consistency_with_mart_nta_restaurant_kpi"]["mismatch_count"] == 0
    assert report["high_penetration"]["candidate_count"] == 19
    top = report["top_high_penetration_ntas"][0]
    assert top["nta_code"] == "MN0301"
    assert top["top_candidates"][0]["camis"] == "10020000"
    assert (tmp_path / "candidates_high_penetration_ntas.csv").read_text().count("\n") == 20


def test_edge_function_validates_outdoor_actions() -> None:
    source = (ROOT / "supabase" / "functions" / "restaurant-comparison" / "index.ts").read_text(
        encoding="utf-8"
    )

    assert 'if (action === "outdoor")' in source
    assert 'if (action === "outdoor_candidates")' in source
    assert "NTA_CODE_PATTERN.test(nta)" in source
    assert 'fetchView("api_outdoor_dining_nta"' in source
    assert '"api_outdoor_dining_candidates",' in source
    assert '"mart_outdoor_dining_candidates",' in source
    assert "martMatchesNta(ntaRow, precomputed)" in source
    assert 'fetchView("ref_outdoor_dining_compliance_checks"' in source


def test_adoption_score_components_and_gate(database: str) -> None:
    rows = {
        row["camis"]: row
        for row in _rows(database, "select * from public.api_outdoor_dining_candidates")
    }
    near = rows["10020000"]
    others = [row for camis, row in rows.items() if row["nta_code"] == "MN0301"]
    assert near["adoption_score"] == max(row["adoption_score"] for row in others)
    assert near["adoption_band"] in {"high", "very_high"}
    assert [item["id"] for item in near["score_components"]] != []
    assert {item["id"] for item in near["score_components"]} == {
        "street_cluster",
        "cuisine_fit",
        "neighborhood_cuisine_fit",
        "neighborhood_rate",
    }
    assert sum(item["maxPoints"] for item in near["score_components"]) == 100
    points = sum(item["points"] for item in near["score_components"])
    assert float(near["adoption_score"]) == pytest.approx(points, abs=0.3)
    assert near["shared_address_venue"] is False
    assert near["score_version"] == "outdoor_adoption_v1_2026_11"

    hall = rows["30000000"]
    assert hall["restaurants_at_address"] == 5
    assert hall["shared_address_venue"] is True
    hall_points = sum(item["points"] for item in hall["score_components"])
    assert float(hall["adoption_score"]) == pytest.approx(hall_points * 0.5, abs=0.3)

    # Within 10 m of an outdoor restaurant: flagged as a possible shared site.
    assert near["possible_same_site"] is True  # about 1 m from an outdoor point
    assert rows["10030000"]["possible_same_site"] is False


def test_candidates_mart_matches_live_view(database: str) -> None:
    from src.refresh_serving_marts import refresh

    live = _rows(database, "select * from public.api_outdoor_dining_candidates order by camis")
    result = refresh(database, ["outdoor"], connect=psycopg.connect)
    assert result["outdoor"]["rows"] == len(live) > 0
    mart = _rows(database, "select * from public.mart_outdoor_dining_candidates order by camis")
    assert all(row.pop("refreshed_at_utc") is not None for row in mart)
    assert mart == live

    # A second refresh replaces rather than appends.
    assert refresh(database, ["outdoor"], connect=psycopg.connect)["outdoor"]["rows"] == len(live)
    count = _rows(database, "select count(*) n from public.mart_outdoor_dining_candidates")
    assert count[0]["n"] == len(live)


def test_candidates_mart_is_service_role_only(database: str) -> None:
    privileges = _rows(
        database,
        "select grantee, privilege_type from information_schema.role_table_grants "
        "where table_name = 'mart_outdoor_dining_candidates' "
        "and grantee in ('anon', 'authenticated', 'public', 'service_role')",
    )
    assert {(row["grantee"], row["privilege_type"]) for row in privileges} == {
        ("service_role", "SELECT")
    }
    executable = _rows(
        database,
        "select has_function_privilege('anon', 'public.refresh_outdoor_dining_candidates()', "
        "'execute') anon, has_function_privilege('service_role', "
        "'public.refresh_outdoor_dining_candidates()', 'execute') service",
    )[0]
    assert (executable["anon"], executable["service"]) == (False, True)
