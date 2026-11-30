from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from src.neighborhood_opportunity import (
    Inputs,
    NeighborhoodOpportunityError,
    build_report,
    cuisine_gaps,
    find_peers,
    geojson_area_km2,
    load_config,
    percentile_ranks,
    poisson_cdf,
    split_eligible,
    validate_config,
    validate_report,
    weighted_score,
)
from src.publish_neighborhood_opportunity import cuisine_cells, run_id_for

ROOT = Path(__file__).parents[1]


def _nta(code: str, population: float, income: float, density: float, **extra) -> dict:
    row = {
        "nta_code": code,
        "nta_name": f"Name {code}",
        "borough": "Queens" if code.startswith("QN") else "Brooklyn",
        "nta_type": "0",
        "acs_vintage": 2024,
        "population": population,
        "restaurant_count": int(density * population / 1000),
        "restaurants_per_1000": density,
        "poverty_rate": 0.1,
        "renter_share": 0.5,
        "public_transit_share": 0.5,
        "walk_share": 0.1,
        "bachelors_or_higher_share": 0.4,
        "cuisine_hhi": 0.1,
        "outdoor_dining_penetration": 0.05,
        "median_income_approx": income,
        "income_coverage": 1.0,
        "walk_transit_share": 0.6,
        "land_area_km2": 2.0,
        "population_density": population / 2.0,
        "daytime_workers": int(population / 4),
        "subway_riders_daily": population / 10,
        "subway_stations_nearby": 1,
        "restaurants_per_1000_daytime": density * 0.8,
    }
    row.update(extra)
    return row


def _inputs() -> Inputs:
    neighborhoods = [
        _nta("QN0101", 40000, 90000, 1.0),
        _nta("QN0102", 50000, 80000, 2.0, poverty_rate=0.12),
        _nta("QN0103", 45000, 85000, 1.5, renter_share=0.55),
        _nta("QN0104", 42000, 70000, 3.0, walk_share=0.15),
        _nta("QN0105", 48000, 95000, 2.5, bachelors_or_higher_share=0.45),
        _nta("BK0101", 44000, 60000, 2.2, poverty_rate=0.2),
        _nta("BK9901", 100, 0, 0, nta_type="9"),
        _nta("BK0199", 3000, 50000, 2.0),
    ]
    restaurants = []
    serial = 0

    def add(code: str, cuisine: str, n: int, first: date = date(2020, 1, 1)) -> None:
        nonlocal serial
        for _ in range(n):
            serial += 1
            restaurants.append(
                {
                    "camis": str(serial),
                    "nta_code": code,
                    "cuisine": cuisine,
                    "first_inspection_date": first,
                }
            )

    for code in ("QN0102", "QN0103", "QN0104", "QN0105", "BK0101"):
        add(code, "Thai", 6)
        add(code, "Pizza", 8)
    add("QN0101", "Pizza", 8)  # no Thai at all, peers all have it
    add("QN0101", "Thai", 1, date(2026, 6, 1))  # one recent opening into the gap
    add("QN0104", "Pizza", 3, date(2026, 6, 1))
    add("QN0102", "Other", 5)
    add("QN0103", None, 4)
    return Inputs(
        restaurant_snapshot_id="20261104T160158Z",
        enrichment_id="20261110T031004Z",
        acs_vintage=2024,
        neighborhoods=neighborhoods,
        restaurants=restaurants,
        input_hashes={"restaurants": "0" * 64},
    )


def _config() -> dict:
    config = load_config(ROOT / "config" / "neighborhood_opportunity.json")
    config["peers"]["k"] = 4
    return config


def test_repository_config_is_valid() -> None:
    config = load_config(ROOT / "config" / "neighborhood_opportunity.json")
    assert {f["id"] for f in config["factors"]} >= {
        "population",
        "median_income_approx",
        "restaurants_per_1000",
    }
    assert sum(f["default_weight"] for f in config["factors"]) == 100


def test_config_rejects_bad_weights() -> None:
    config = _config()
    bad = copy.deepcopy(config)
    bad["factors"][0]["default_weight"] = -1
    with pytest.raises(NeighborhoodOpportunityError):
        validate_config(bad)
    zero = copy.deepcopy(config)
    for factor in zero["factors"]:
        factor["default_weight"] = 0
    with pytest.raises(NeighborhoodOpportunityError):
        validate_config(zero)


def test_percentile_ranks_ties_direction_and_missing() -> None:
    assert percentile_ranks([3, 1, 2]) == [1.0, 0.0, 0.5]
    assert percentile_ranks([3, 1, 2], higher_is_better=False) == [0.0, 1.0, 0.5]
    assert percentile_ranks([1, 1, 2]) == [0.25, 0.25, 1.0]
    assert percentile_ranks([None, 4]) == [0.0, 1.0]


def test_weighted_score_rounds_half_up_and_ignores_zero_weights() -> None:
    assert weighted_score({"a": 1.0, "b": 0.0}, {"a": 1, "b": 1}) == 50.0
    assert weighted_score({"a": 0.3255, "b": 0.9}, {"a": 100, "b": 0}) == 32.6
    assert weighted_score({"a": 1.0}, {"a": 0}) is None


def test_poisson_cdf() -> None:
    assert poisson_cdf(0, 2.0) == pytest.approx(0.135335, rel=1e-4)
    assert poisson_cdf(3, 0) == 1.0


def test_geojson_area_of_a_small_square() -> None:
    # ~0.01 degree square at NYC latitude: 1.112 km x 0.843 km.
    ring = [[-74.0, 40.7], [-73.99, 40.7], [-73.99, 40.71], [-74.0, 40.71], [-74.0, 40.7]]
    area = geojson_area_km2({"type": "MultiPolygon", "coordinates": [[ring]]})
    assert area == pytest.approx(0.937, rel=0.01)
    hole = [[-73.998, 40.702], [-73.992, 40.702], [-73.992, 40.708], [-73.998, 40.702]]
    assert geojson_area_km2({"type": "Polygon", "coordinates": [ring, hole]}) < area


def test_eligibility_excludes_non_residential_and_small_ntas() -> None:
    eligible, excluded = split_eligible(_inputs().neighborhoods, _config()["eligibility"])
    assert {row["nta_code"] for row in eligible} == {
        "QN0101",
        "QN0102",
        "QN0103",
        "QN0104",
        "QN0105",
        "BK0101",
    }
    assert {row["nta_code"]: row["reason"] for row in excluded} == {
        "BK9901": "non_residential_nta",
        "BK0199": "population_below_minimum",
    }


def test_peers_exclude_self_and_use_k() -> None:
    eligible, _ = split_eligible(_inputs().neighborhoods, _config()["eligibility"])
    peers = find_peers(eligible, _config()["peers"]["features"], 3)
    for code, codes in peers.items():
        assert code not in codes
        assert len(codes) == 3


def test_gap_flags_cuisine_that_every_peer_has() -> None:
    counts = {"A": {"Pizza": 8}, **{p: {"Thai": 6, "Pizza": 8} for p in ("B", "C", "D")}}
    population = dict.fromkeys(("A", "B", "C", "D"), 40000.0)
    peers = {"A": ["B", "C", "D"], "B": ["A", "C", "D"], "C": ["A", "B", "D"], "D": ["A", "B", "C"]}
    cells = cuisine_gaps(counts, population, peers, ["Pizza", "Thai"], _config()["gaps"])
    thai = cells["A"]["Thai"]
    assert thai["observed"] == 0 and thai["expected"] == 6.0
    assert thai["peer_presence"] == 1.0 and thai["is_gap"]
    assert thai["headroom"] == pytest.approx(6 / 8, abs=1e-3)
    assert not cells["A"]["Pizza"]["is_gap"]
    # B has Thai but only 2 of its 3 peers do: comparable, yet not a gap.
    assert not cells["B"]["Thai"]["is_gap"]


def test_build_report_end_to_end() -> None:
    report = build_report(_inputs(), _config(), datetime(2026, 11, 24, tzinfo=UTC))
    validate_report(report)
    assert report["summary"]["nta_eligible"] == 6
    assert report["summary"]["nta_excluded"] == 2
    assert "Other" not in report["cuisines"]
    assert report["cuisines"] == ["Pizza", "Thai"]
    by_code = {row["nta_code"]: row for row in report["neighborhoods"]}
    # Lowest restaurant density, so best on the "lower is better" factor.
    assert by_code["QN0101"]["percentiles"]["restaurants_per_1000"] == 1.0
    assert by_code["QN0101"]["percentiles"]["population"] == 0.0
    ranks = [row["default_rank"] for row in report["neighborhoods"]]
    assert ranks == sorted(ranks)
    assert [g["cuisine"] for g in by_code["QN0101"]["top_gaps"]] == ["Thai"]
    assert by_code["QN0101"]["recent_openings_per_1000"] == round(1000 / 40000, 2)
    assert report["backtest"]["status"] == "ok"
    assert report["backtest"]["openings_in_eligible_ntas"] == 4
    assert set(report["backtest"]["factor_vs_recent_openings_count_spearman"]) >= {
        "daytime_workers",
        "subway_riders_daily",
        "restaurants_per_1000_daytime",
    }
    assert by_code["QN0101"]["daytime_workers"] == 10000
    # The artifact is JSON-serializable and its publish rows line up.
    json.dumps(report, default=str)
    assert len(run_id_for(json.loads(json.dumps(report, default=str)))) == 64
    assert {cell[1] for cell in cuisine_cells(report)} == {"Pizza", "Thai"}


def test_validate_report_rejects_tampering() -> None:
    report = build_report(_inputs(), _config(), datetime(2026, 11, 24, tzinfo=UTC))
    broken = copy.deepcopy(report)
    broken["neighborhoods"][0]["percentiles"]["population"] = 1.5
    with pytest.raises(NeighborhoodOpportunityError):
        validate_report(broken)
    broken = copy.deepcopy(report)
    broken["cuisine_matrix"]["Thai"]["observed"].pop()
    with pytest.raises(NeighborhoodOpportunityError):
        validate_report(broken)
    broken = copy.deepcopy(report)
    broken["neighborhoods"][0]["peers"].append({"nta_code": broken["neighborhoods"][0]["nta_code"]})
    with pytest.raises(NeighborhoodOpportunityError):
        validate_report(broken)


def test_committed_artifact_is_valid() -> None:
    path = ROOT / "reports" / "neighborhood_opportunity.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    validate_report(report)
    assert report["summary"]["nta_total"] == 262
