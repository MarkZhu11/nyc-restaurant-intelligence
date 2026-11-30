"""Demand-side signals per 2020 NTA: daytime workers (LODES) and subway ridership (MTA).

Both inputs are small, pre-aggregated public files under ``data/demand``:

- ``lodes_wac_tract_<year>.csv``: LEHD LODES 8 Workplace Area Characteristics summed from
  census blocks to 2020 tracts (columns tract_geoid, jobs_total, jobs_food_accommodation,
  jobs_retail, lodes_year). Jobs are counted where people work, which is the daytime
  population that residential ACS figures miss.
- ``mta_station_ridership_12m.csv``: 12 complete months of MTA subway ridership per station
  complex (dataset 5wq4-mkjj), with the complex's latitude and longitude.

A station serves the blocks around it, not only the NTA that contains its entrance point, so
each station's ridership is shared equally among every NTA that contains the station or lies
within ``radius_m`` of it. Shares sum back to the citywide total.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from src.snapshot import sha256_file

DEFAULT_DEMAND_DIR = Path("data/demand")
RIDERSHIP_FILE = "mta_station_ridership_12m.csv"
LODES_PATTERN = "lodes_wac_tract_*.csv"
STATION_RADIUS_M = 400.0
# Local equirectangular projection around NYC (lat 40.7): metres per degree.
M_PER_DEG_LAT = 111_045.0
M_PER_DEG_LON = 111_320.0 * math.cos(math.radians(40.7))


class DemandSignalError(ValueError):
    """Raised when the demand files are missing or malformed."""


@dataclass(frozen=True)
class DemandFiles:
    jobs_by_tract: dict[str, int]
    lodes_year: int
    stations: list[dict[str, Any]]
    ridership_window: tuple[str, str]
    ridership_dataset: str
    hashes: dict[str, str]


def _lodes_path(demand_dir: Path) -> Path:
    candidates = sorted(demand_dir.glob(LODES_PATTERN))
    if not candidates:
        raise DemandSignalError(f"No {LODES_PATTERN} under {demand_dir}")
    return candidates[-1]


def load_demand_files(demand_dir: Path = DEFAULT_DEMAND_DIR) -> DemandFiles:
    lodes_path = _lodes_path(demand_dir)
    ridership_path = demand_dir / RIDERSHIP_FILE
    if not ridership_path.is_file():
        raise DemandSignalError(f"Missing {ridership_path}")

    jobs: dict[str, int] = {}
    years: set[str] = set()
    with lodes_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            geoid = row["tract_geoid"].strip()
            if len(geoid) != 11 or geoid in jobs:
                raise DemandSignalError(f"Bad or duplicate tract id in LODES file: {geoid!r}")
            jobs[geoid] = int(row["jobs_total"])
            years.add(row["lodes_year"])
    if len(years) != 1:
        raise DemandSignalError(f"LODES file mixes years: {sorted(years)}")

    stations: list[dict[str, Any]] = []
    windows: set[tuple[str, str]] = set()
    datasets: set[str] = set()
    with ridership_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            stations.append(
                {
                    "station_complex_id": row["station_complex_id"],
                    "station_complex": row["station_complex"],
                    "latitude": float(row["latitude"]),
                    "longitude": float(row["longitude"]),
                    "ridership_12m": int(row["ridership_12m"]),
                }
            )
            windows.add((row["window_start"], row["window_end"]))
            datasets.add(row["dataset_id"])
    ids = [s["station_complex_id"] for s in stations]
    if not stations or len(ids) != len(set(ids)):
        raise DemandSignalError("Ridership file is empty or repeats a station complex")
    if len(windows) != 1 or len(datasets) != 1:
        raise DemandSignalError("Ridership file mixes windows or datasets")

    return DemandFiles(
        jobs_by_tract=jobs,
        lodes_year=int(years.pop()),
        stations=stations,
        ridership_window=windows.pop(),
        ridership_dataset=datasets.pop(),
        hashes={
            "lodes_wac_tract": sha256_file(lodes_path),
            "mta_station_ridership_12m": sha256_file(ridership_path),
        },
    )


def jobs_by_nta(jobs_by_tract: dict[str, int], tract_to_nta: dict[str, str]) -> dict[str, int]:
    """Sum tract jobs to NTAs. Tracts missing from the crosswalk are an error."""

    missing = sorted(set(jobs_by_tract) - set(tract_to_nta))
    if missing:
        raise DemandSignalError(f"{len(missing)} LODES tracts are not in the crosswalk")
    totals: dict[str, int] = defaultdict(int)
    for geoid, jobs in jobs_by_tract.items():
        totals[tract_to_nta[geoid]] += jobs
    return dict(totals)


def _polygons(geometry: dict[str, Any]) -> list[list[list[list[float]]]]:
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    if geometry["type"] == "MultiPolygon":
        return geometry["coordinates"]
    raise DemandSignalError(f"Unsupported geometry type: {geometry['type']}")


def _project(lon: np.ndarray, lat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return lon * M_PER_DEG_LON, lat * M_PER_DEG_LAT


def _point_in_ring(x: np.ndarray, y: np.ndarray, ring: np.ndarray) -> np.ndarray:
    xi, yi = ring[:, 0], ring[:, 1]
    xj, yj = np.roll(xi, 1), np.roll(yi, 1)
    crosses = (yi[None, :] > y[:, None]) != (yj[None, :] > y[:, None])
    with np.errstate(divide="ignore", invalid="ignore"):
        x_at = (xj - xi)[None, :] * (y[:, None] - yi[None, :]) / (yj - yi)[None, :] + xi[None, :]
    return (crosses & (x[:, None] < x_at)).sum(axis=1) % 2 == 1


def _distance_to_ring(x: np.ndarray, y: np.ndarray, ring: np.ndarray) -> np.ndarray:
    ax, ay = ring[:-1, 0], ring[:-1, 1]
    bx, by = ring[1:, 0], ring[1:, 1]
    dx, dy = bx - ax, by - ay
    length2 = np.where(dx * dx + dy * dy == 0, 1.0, dx * dx + dy * dy)
    t = ((x[:, None] - ax) * dx + (y[:, None] - ay) * dy) / length2
    t = np.clip(t, 0.0, 1.0)
    px, py = ax + t * dx, ay + t * dy
    return np.sqrt((x[:, None] - px) ** 2 + (y[:, None] - py) ** 2).min(axis=1)


def stations_near_ntas(
    stations: list[dict[str, Any]],
    geometries: dict[str, dict[str, Any]],
    radius_m: float = STATION_RADIUS_M,
) -> dict[str, list[str]]:
    """Map each station complex id to the NTAs that contain it or lie within radius_m."""

    sx, sy = _project(
        np.array([s["longitude"] for s in stations], dtype=float),
        np.array([s["latitude"] for s in stations], dtype=float),
    )
    near: dict[str, list[str]] = {s["station_complex_id"]: [] for s in stations}
    for code in sorted(geometries):
        inside = np.zeros(len(stations), dtype=bool)
        distance = np.full(len(stations), np.inf)
        for polygon in _polygons(geometries[code]):
            rings = []
            for raw in polygon:
                ring = np.array([point[:2] for point in raw], dtype=float)
                rx, ry = _project(ring[:, 0], ring[:, 1])
                rings.append(np.column_stack([rx, ry]))
            in_outer = _point_in_ring(sx, sy, rings[0])
            in_hole = np.zeros(len(stations), dtype=bool)
            for hole in rings[1:]:
                in_hole |= _point_in_ring(sx, sy, hole)
            inside |= in_outer & ~in_hole
            for ring in rings:
                distance = np.minimum(distance, _distance_to_ring(sx, sy, ring))
        hits = inside | (distance <= radius_m)
        for index in np.flatnonzero(hits):
            near[stations[index]["station_complex_id"]].append(code)
    return near


def ridership_by_nta(
    stations: list[dict[str, Any]], near: dict[str, list[str]], days: int
) -> tuple[dict[str, float], dict[str, int]]:
    """Average daily entries per NTA (equal split across nearby NTAs) and station counts."""

    if days <= 0:
        raise DemandSignalError("Ridership window must cover at least one day")
    daily: dict[str, float] = defaultdict(float)
    counts: dict[str, int] = defaultdict(int)
    for station in stations:
        codes = near[station["station_complex_id"]]
        if not codes:
            continue
        share = station["ridership_12m"] / days / len(codes)
        for code in codes:
            daily[code] += share
            counts[code] += 1
    return dict(daily), dict(counts)
