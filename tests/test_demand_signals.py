import pytest

from src.demand_signals import (
    M_PER_DEG_LON,
    DemandSignalError,
    jobs_by_nta,
    load_demand_files,
    ridership_by_nta,
    stations_near_ntas,
)
from src.neighborhood_opportunity import add_demand_fields


def _square(x0: float, y0: float, size: float) -> dict:
    ring = [[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]
    return {"type": "Polygon", "coordinates": [ring]}


def _station(station_id: str, lon: float, lat: float, riders: int) -> dict:
    return {
        "station_complex_id": station_id,
        "station_complex": f"Station {station_id}",
        "latitude": lat,
        "longitude": lon,
        "ridership_12m": riders,
    }


def test_jobs_sum_to_ntas_and_reject_unknown_tracts() -> None:
    crosswalk = {"36061000100": "MN0101", "36061000200": "MN0101", "36047000100": "BK0101"}
    jobs = {"36061000100": 10, "36061000200": 5, "36047000100": 7}
    assert jobs_by_nta(jobs, crosswalk) == {"MN0101": 15, "BK0101": 7}
    with pytest.raises(DemandSignalError):
        jobs_by_nta({"36081999999": 1}, crosswalk)


def test_station_inside_one_nta_and_near_boundary_is_shared() -> None:
    # Two adjacent squares of about 840 m (0.01 degrees of longitude) side.
    geometries = {"A": _square(-74.00, 40.70, 0.01), "B": _square(-73.99, 40.70, 0.01)}
    metres = 200 / M_PER_DEG_LON
    stations = [
        _station("deep", -73.997, 40.705, 365_000),  # well inside A
        _station("edge", -73.99 - metres, 40.705, 730_000),  # inside A, 200 m from B
        _station("far", -73.90, 40.705, 365_000),  # nowhere near either
    ]
    near = stations_near_ntas(stations, geometries, radius_m=400)
    assert near == {"deep": ["A"], "edge": ["A", "B"], "far": []}
    daily, counts = ridership_by_nta(stations, near, days=365)
    assert daily == pytest.approx({"A": 1000 + 1000, "B": 1000})
    assert counts == {"A": 2, "B": 1}
    # Shares add back up to the matched total.
    assert sum(daily.values()) == pytest.approx((365_000 + 730_000) / 365)


def test_station_in_a_hole_does_not_count_as_inside() -> None:
    outer = [[-74.0, 40.7], [-73.9, 40.7], [-73.9, 40.8], [-74.0, 40.8], [-74.0, 40.7]]
    hole = [[-73.96, 40.74], [-73.94, 40.74], [-73.94, 40.76], [-73.96, 40.76], [-73.96, 40.74]]
    geometries = {"A": {"type": "MultiPolygon", "coordinates": [[outer, hole]]}}
    stations = [_station("hole", -73.95, 40.75, 1)]
    assert stations_near_ntas(stations, geometries, radius_m=100) == {"hole": []}


def test_density_uses_residents_plus_workers() -> None:
    row = {"population": 1000, "restaurant_count": 6}
    add_demand_fields(row, daytime_workers=2000, subway_riders_daily=50.0, stations=1)
    assert row["restaurants_per_1000_daytime"] == pytest.approx(2.0)
    empty = {"population": 0, "restaurant_count": 0}
    add_demand_fields(empty, daytime_workers=0, subway_riders_daily=0.0, stations=0)
    assert empty["restaurants_per_1000_daytime"] is None


def test_load_demand_files_validates_inputs(tmp_path) -> None:
    (tmp_path / "lodes_wac_tract_2024.csv").write_text(
        "tract_geoid,jobs_total,jobs_food_accommodation,jobs_retail,lodes_year\n"
        "36061000100,10,1,2,2024\n",
        encoding="utf-8",
    )
    ridership = tmp_path / "mta_station_ridership_12m.csv"
    header = (
        "station_complex_id,station_complex,borough,latitude,longitude,ridership_12m,"
        "window_start,window_end,dataset_id\n"
    )
    row = '1,"Astoria (N,W)",Queens,40.77,-73.91,100,2025-11-01,2026-10-31,5wq4-mkjj\n'
    ridership.write_text(header + row, encoding="utf-8")
    files = load_demand_files(tmp_path)
    assert files.lodes_year == 2024
    assert files.jobs_by_tract == {"36061000100": 10}
    assert files.ridership_window == ("2025-11-01", "2026-10-31")
    assert set(files.hashes) == {"lodes_wac_tract", "mta_station_ridership_12m"}
    ridership.write_text(header + row + row, encoding="utf-8")
    with pytest.raises(DemandSignalError):
        load_demand_files(tmp_path)
