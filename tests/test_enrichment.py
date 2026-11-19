from pathlib import Path

import pytest

from src.enrichment import (
    ARTIFACTS,
    EnrichmentError,
    _build_dining_matches,
    _geometry_contains,
    _spatial_match,
    extract_enrichment_sources,
)


def test_polygon_matching_respects_holes_and_reports_missing_coordinates() -> None:
    geometry = {
        "type": "Polygon",
        "coordinates": [
            [[-74.1, 40.5], [-73.7, 40.5], [-73.7, 40.9], [-74.1, 40.9], [-74.1, 40.5]],
            [[-73.95, 40.65], [-73.85, 40.65], [-73.85, 40.75], [-73.95, 40.75], [-73.95, 40.65]],
        ],
    }
    feature = {
        "nta_code": "MN0101",
        "geometry": geometry,
        "bbox": (-74.1, 40.5, -73.7, 40.9),
    }

    assert _geometry_contains(geometry, -74.0, 40.6) is True
    assert _geometry_contains(geometry, -73.9, 40.7) is False
    assert _spatial_match(-74.0, 40.6, [feature]) == ("MN0101", "matched")
    assert _spatial_match(-73.9, 40.7, [feature]) == (None, "unmatched")
    assert _spatial_match(None, 40.7, [feature]) == (None, "missing_coordinate")


def test_dining_match_keeps_method_score_distance_and_review_status() -> None:
    restaurants = [
        {
            "snapshot_id": "20261104T160158Z",
            "camis": "50000001",
            "dba": "TEST KITCHEN",
            "building": "10",
            "street": "MAIN STREET",
            "zipcode": "10001",
            "latitude": 40.75,
            "longitude": -73.99,
            "bin": "1000001",
            "bbl": "1000010001",
        }
    ]
    raw = {
        "business_legal_name": "TEST KITCHEN LLC",
        "assumed_name_s": "TEST KITCHEN",
    }
    dining = [
        {
            "_raw": raw,
            "enrichment_id": "20261109T214341Z",
            "location_id": "a" * 64,
            "street": "10 MAIN STREET",
            "postcode": "10001",
            "bin": "1000001",
            "bbl": "1000010001",
            "latitude": 40.75,
            "longitude": -73.99,
            "is_active": True,
        }
    ]

    matches, audit = _build_dining_matches(restaurants, dining)

    assert len(matches) == 1
    assert matches[0]["match_method"] == "bin_exact"
    assert matches[0]["match_score"] == 1.0
    assert matches[0]["distance_meters"] == 0.0
    assert matches[0]["review_status"] == "auto_accepted"
    assert audit == {
        "active_locations": 1,
        "auto_accepted": 1,
        "needs_review": 0,
        "unmatched": 0,
    }


def test_extract_requires_census_key_unless_partial_phase_is_explicit(tmp_path: Path) -> None:
    with pytest.raises(EnrichmentError, match="CENSUS_API_KEY"):
        extract_enrichment_sources(
            output_root=tmp_path,
            census_api_key=None,
            allow_missing_acs=False,
        )


def test_enrichment_schema_and_migration_are_secure_and_in_sync() -> None:
    schema_path = Path("sql/040_create_enrichment_schema.sql")
    migrations = list(
        Path("supabase/migrations").glob("*_create_geography_demographic_enrichment.sql")
    )
    schema = schema_path.read_text(encoding="utf-8").lower()

    assert len(migrations) == 1
    assert migrations[0].read_text(encoding="utf-8") == schema_path.read_text(encoding="utf-8")
    for table in (*ARTIFACTS, "loaded_enrichments"):
        assert f"create table if not exists public.{table}" in schema
        assert f"alter table public.{table} enable row level security" in schema
        assert f"revoke all on table public.{table} from anon, authenticated" in schema
