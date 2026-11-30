"""Neighborhood Opportunity v1.1: location ranking plus cuisine supply gaps per NTA.

The tool answers two questions for someone planning a new restaurant:

1. Location: which residential NTAs combine a large resident and daytime market (residents,
   workers, subway riders), higher household income, and fewer restaurants per resident
   plus worker? Every factor is a percentile among eligible NTAs, and the weights are
   configurable (config file and the portal sliders). Demand inputs come from
   ``src.demand_signals``.
2. Gap: within one NTA, which cuisines do demographically similar NTAs have that this one
   under-indexes on? "Similar" is k nearest neighbors on standardized ACS features.

Demand is observed only through proxies (jobs and subway entries). A gap means "less supply
than peers", not "proven demand".
A light back-test checks whether restaurants that opened in the last year landed in
flagged gaps more often than the peer baseline would expect.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from src.demand_signals import (
    DEFAULT_DEMAND_DIR,
    STATION_RADIUS_M,
    jobs_by_nta,
    load_demand_files,
    ridership_by_nta,
    stations_near_ntas,
)
from src.snapshot import sha256_file

ARTIFACT_NAME = "neighborhood_opportunity"
ARTIFACT_VERSION = 1
DEFAULT_CONFIG_PATH = Path("config/neighborhood_opportunity.json")
DEFAULT_OUTPUT = Path("reports/neighborhood_opportunity.json")
DEFAULT_SNAPSHOT_ROOT = Path("data/staging")
DEFAULT_ENRICHMENT_ROOT = Path("data/enrichment/staging")
DIRECTIONS = {"higher_is_better", "lower_is_better"}

LIMITATIONS = [
    "Demand is measured only through proxies: daytime workers (LODES 2024) and subway entries "
    "near the NTA. There is no rent, foot traffic count, review or search demand data. A gap "
    "means fewer restaurants than similar neighborhoods, not proven demand.",
    "LODES counts jobs where employers report them (2024), so remote and hybrid work can "
    "overstate how many workers are present on a given day.",
    "Subway ridership counts entries only, at station complexes within 400 m. Bus riders, "
    "drivers and pedestrians are not counted, so areas far from the subway score low.",
    "Income is the population-weighted mean of tract median incomes, not a true NTA median; "
    "ACS top-codes tract medians at 250,001 USD.",
    "Peers are matched on income, poverty, renting, education, commuting and population "
    "density. Ethnic composition is not used, so gaps for cuisines tied to specific "
    "communities (for example Caribbean or Bangladeshi) are less reliable.",
    "Land use is not modeled. A large residential complex such as Stuyvesant Town has little "
    "commercial space, so its low density reflects zoning, not an opening.",
    "DOHMH covers permitted, inspected food service establishments. Cuisine is the DOHMH "
    "category, so coffee shops and dessert shops count as categories too.",
    "Back-test supply uses restaurants still in the current dataset; restaurants that closed "
    "during the year are missing.",
]


class NeighborhoodOpportunityError(RuntimeError):
    """Raised when inputs or the artifact fail validation."""


@dataclass(frozen=True)
class Inputs:
    restaurant_snapshot_id: str
    enrichment_id: str
    acs_vintage: int | None
    neighborhoods: list[dict[str, Any]]
    restaurants: list[dict[str, Any]]
    input_hashes: dict[str, str]
    demand_sources: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- config and inputs


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    validate_config(config)
    return config


def validate_config(config: dict[str, Any]) -> None:
    factors = config.get("factors") or []
    if not factors:
        raise NeighborhoodOpportunityError("Config needs at least one factor")
    ids = [factor["id"] for factor in factors]
    if len(ids) != len(set(ids)):
        raise NeighborhoodOpportunityError("Factor ids must be unique")
    for factor in factors:
        if factor.get("direction") not in DIRECTIONS:
            raise NeighborhoodOpportunityError(f"Bad direction for factor {factor['id']}")
        weight = factor.get("default_weight")
        if not isinstance(weight, int | float) or weight < 0:
            raise NeighborhoodOpportunityError(f"Bad weight for factor {factor['id']}")
    if sum(factor["default_weight"] for factor in factors) <= 0:
        raise NeighborhoodOpportunityError("Default weights must not all be zero")
    if int(config["peers"]["k"]) < 3:
        raise NeighborhoodOpportunityError("Peer set needs k >= 3")
    if not 0 < float(config["gaps"]["min_peer_presence"]) <= 1:
        raise NeighborhoodOpportunityError("min_peer_presence must be in (0, 1]")


def _verify(path: Path, manifest_entry: dict[str, Any], label: str) -> str:
    if not path.is_file():
        raise NeighborhoodOpportunityError(f"Missing input: {path}")
    digest = sha256_file(path)
    if digest != manifest_entry["sha256"]:
        raise NeighborhoodOpportunityError(f"Input hash does not match its manifest: {label}")
    return digest


def _latest_dir(root: Path) -> Path:
    candidates = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))
    if not candidates:
        raise NeighborhoodOpportunityError(f"No snapshot directories under {root}")
    return candidates[-1]


def load_inputs(
    snapshot_dir: Path, enrichment_dir: Path, demand_dir: Path = DEFAULT_DEMAND_DIR
) -> Inputs:
    """Read the restaurant snapshot, enrichment bundle and demand files (hash-checked)."""

    transform = json.loads((snapshot_dir / "transform_manifest.json").read_text("utf-8"))
    enrichment = json.loads((enrichment_dir / "enrichment_manifest.json").read_text("utf-8"))
    if not transform.get("load_eligible"):
        raise NeighborhoodOpportunityError("Restaurant snapshot is not load eligible")
    if not enrichment.get("overall_pass") or not enrichment.get("acs_loaded"):
        raise NeighborhoodOpportunityError("Enrichment bundle failed or has no ACS data")
    if enrichment["restaurant_snapshot_id"] != transform["snapshot_id"]:
        raise NeighborhoodOpportunityError("Enrichment was built from a different snapshot")

    paths = {
        "restaurants": snapshot_dir / "restaurants.parquet",
        "inspections": snapshot_dir / "inspections.parquet",
    }
    hashes = {
        name: _verify(path, transform["artifacts"][f"{name}.parquet"], name)
        for name, path in paths.items()
    }
    for name in (
        "mart_nta_restaurant_kpi",
        "fact_acs_tract",
        "ref_census_tract_nta2020",
        "ref_nta2020",
        "bridge_restaurant_nta2020",
    ):
        entry = enrichment["artifacts"][name]
        paths[name] = enrichment_dir / entry["file_name"]
        hashes[name] = _verify(paths[name], entry, name)

    sql_paths = {name: str(path).replace("'", "''") for name, path in paths.items()}
    con = duckdb.connect()
    try:
        for name, path in sql_paths.items():
            con.execute(f"create view {name} as select * from read_parquet('{path}')")
        neighborhoods = _rows(
            con,
            """
            with income as (
                select x.nta_code,
                       sum(a.population * a.median_household_income)
                           / nullif(sum(a.population), 0) as median_income_approx,
                       sum(a.population) as income_population
                from fact_acs_tract a
                join ref_census_tract_nta2020 x using (geoid)
                where a.median_household_income > 0 and a.population > 0
                group by 1
            ),
            commute as (
                select x.nta_code,
                       sum(a.walk_commuters + a.public_transit_commuters)
                           / nullif(sum(a.commute_workers), 0) as walk_transit_share
                from fact_acs_tract a
                join ref_census_tract_nta2020 x using (geoid)
                group by 1
            )
            select k.nta_code, k.nta_name, n.borough, k.nta_type::varchar as nta_type,
                   k.acs_vintage, k.population::double as population,
                   k.restaurant_count, k.restaurants_per_1000_population as restaurants_per_1000,
                   k.poverty_rate, k.renter_share, k.public_transit_share, k.walk_share,
                   k.bachelors_or_higher_share, k.cuisine_hhi, k.outdoor_dining_penetration,
                   i.median_income_approx,
                   i.income_population / nullif(k.population, 0) as income_coverage,
                   c.walk_transit_share, n.geometry_geojson
            from mart_nta_restaurant_kpi k
            join ref_nta2020 n using (nta_code)
            left join income i using (nta_code)
            left join commute c using (nta_code)
            order by k.nta_code
            """,
        )
        restaurants = _rows(
            con,
            """
            with first_seen as (
                select camis, min(inspection_date) as first_inspection_date
                from inspections
                where inspection_date > date '1900-01-01'
                group by 1
            )
            select r.camis, b.nta_code, r.cuisine_description as cuisine,
                   f.first_inspection_date
            from restaurants r
            join bridge_restaurant_nta2020 b using (camis)
            left join first_seen f using (camis)
            where b.nta_code is not null
            """,
        )
        tract_to_nta = dict(
            con.execute("select geoid, nta_code from ref_census_tract_nta2020").fetchall()
        )
        geometries = {
            code: json.loads(geometry)
            for code, geometry in con.execute(
                "select nta_code, geometry_geojson from ref_nta2020 "
                "where geometry_geojson is not null"
            ).fetchall()
        }
    finally:
        con.close()

    demand = load_demand_files(demand_dir)
    hashes.update(demand.hashes)
    jobs = jobs_by_nta(demand.jobs_by_tract, tract_to_nta)
    window_start, window_end = demand.ridership_window
    days = (date.fromisoformat(window_end) - date.fromisoformat(window_start)).days + 1
    near = stations_near_ntas(demand.stations, geometries)
    riders, station_counts = ridership_by_nta(demand.stations, near, days)

    for row in neighborhoods:
        geometry = row.pop("geometry_geojson")
        row["land_area_km2"] = geojson_area_km2(json.loads(geometry)) if geometry else None
        area = row["land_area_km2"]
        row["population_density"] = row["population"] / area if area else None
        add_demand_fields(
            row,
            jobs.get(row["nta_code"], 0),
            riders.get(row["nta_code"], 0.0),
            station_counts.get(row["nta_code"], 0),
        )
    vintages = {row["acs_vintage"] for row in neighborhoods if row["acs_vintage"] is not None}
    return Inputs(
        restaurant_snapshot_id=transform["snapshot_id"],
        enrichment_id=enrichment["enrichment_id"],
        acs_vintage=int(vintages.pop()) if len(vintages) == 1 else None,
        neighborhoods=neighborhoods,
        restaurants=restaurants,
        input_hashes=hashes,
        demand_sources={
            "lodes_year": demand.lodes_year,
            "lodes_jobs_total": sum(demand.jobs_by_tract.values()),
            "ridership_dataset": demand.ridership_dataset,
            "ridership_window_start": window_start,
            "ridership_window_end": window_end,
            "ridership_days": days,
            "station_complexes": len(demand.stations),
            "station_complexes_matched": sum(1 for codes in near.values() if codes),
            "station_radius_m": STATION_RADIUS_M,
        },
    )


def add_demand_fields(
    row: dict[str, Any], daytime_workers: int, subway_riders_daily: float, stations: int
) -> None:
    """Attach demand signals and the residents-plus-workers restaurant density to one NTA."""

    row["daytime_workers"] = daytime_workers
    row["subway_riders_daily"] = subway_riders_daily
    row["subway_stations_nearby"] = stations
    market = (row["population"] or 0) + daytime_workers
    row["restaurants_per_1000_daytime"] = (
        row["restaurant_count"] * 1000 / market if market > 0 else None
    )


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cursor = con.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


# ---------------------------------------------------------------- pure analytics


def _ring_area_m2(ring: list[list[float]]) -> float:
    """Shoelace area of a lon/lat ring on a local equirectangular projection."""

    if len(ring) < 3:
        return 0.0
    lat0 = math.radians(statistics.fmean(point[1] for point in ring))
    radius = 6_371_008.8
    xy = [
        (math.radians(lon) * radius * math.cos(lat0), math.radians(lat) * radius)
        for lon, lat, *_ in ring
    ]
    total = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1], strict=True))
    return abs(total) / 2


def geojson_area_km2(geometry: dict[str, Any]) -> float:
    """Area of a GeoJSON Polygon or MultiPolygon (holes subtracted), in km2."""

    kind = geometry.get("type")
    polygons = geometry.get("coordinates") or []
    if kind == "Polygon" or (kind is None and polygons and isinstance(polygons[0][0][0], float)):
        polygons = [polygons]
    area = 0.0
    for polygon in polygons:
        if not polygon:
            continue
        area += _ring_area_m2(polygon[0]) - sum(_ring_area_m2(hole) for hole in polygon[1:])
    return area / 1_000_000


def percentile_ranks(values: list[float | None], higher_is_better: bool = True) -> list[float]:
    """Mid-rank percentile in [0, 1]; ties share a rank; missing values get 0."""

    present = sorted(v for v in values if v is not None)
    n = len(present)
    out: list[float] = []
    for value in values:
        if value is None or n == 0:
            out.append(0.0)
            continue
        below = _bisect_left(present, value)
        equal = _bisect_right(present, value) - below
        rank = (below + (equal - 1) / 2) / (n - 1) if n > 1 else 1.0
        out.append(rank if higher_is_better else 1 - rank)
    return out


def _bisect_left(values: list[float], x: float) -> int:
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _bisect_right(values: list[float], x: float) -> int:
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] <= x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def weighted_score(percentiles: dict[str, float], weights: dict[str, float]) -> float | None:
    total = sum(w for w in weights.values() if w > 0)
    if total <= 0:
        return None
    raw = sum(percentiles[key] * w for key, w in weights.items() if w > 0)
    # Round half up (as JavaScript Math.round does) so the portal reproduces the artifact.
    return math.floor(1000 * raw / total + 0.5) / 10


def split_eligible(
    neighborhoods: list[dict[str, Any]], eligibility: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    eligible, excluded = [], []
    for row in neighborhoods:
        reason = None
        if str(row["nta_type"]) != str(eligibility["residential_nta_type"]):
            reason = "non_residential_nta"
        elif (row["population"] or 0) < eligibility["min_population"]:
            reason = "population_below_minimum"
        elif (
            row["median_income_approx"] is None
            or (row["income_coverage"] or 0) < eligibility["min_income_population_coverage"]
        ):
            reason = "insufficient_income_coverage"
        if reason:
            excluded.append(
                {"nta_code": row["nta_code"], "nta_name": row["nta_name"], "reason": reason}
            )
        else:
            eligible.append(row)
    return eligible, excluded


def peer_features(row: dict[str, Any], names: list[str]) -> list[float]:
    values = []
    for name in names:
        if name.startswith("log_"):
            raw = row[name.removeprefix("log_")]
            values.append(math.log(raw) if raw and raw > 0 else 0.0)
        else:
            values.append(float(row[name] or 0.0))
    return values


def find_peers(rows: list[dict[str, Any]], features: list[str], k: int) -> dict[str, list[str]]:
    """k nearest NTAs on z-scored features (Euclidean), excluding the NTA itself."""

    matrix = [peer_features(row, features) for row in rows]
    columns = list(zip(*matrix, strict=True))
    means = [statistics.fmean(col) for col in columns]
    sds = [statistics.pstdev(col) or 1.0 for col in columns]
    z = [[(v - m) / s for v, m, s in zip(vec, means, sds, strict=True)] for vec in matrix]
    peers: dict[str, list[str]] = {}
    for i, row in enumerate(rows):
        distances = sorted(
            (math.dist(z[i], z[j]), rows[j]["nta_code"]) for j in range(len(rows)) if j != i
        )
        peers[row["nta_code"]] = [code for _, code in distances[:k]]
    return peers


def spearman(a: list[float], b: list[float]) -> float | None:
    """Spearman rank correlation (average ranks for ties)."""

    if len(a) != len(b) or len(a) < 3:
        return None
    ra, rb = percentile_ranks(list(a)), percentile_ranks(list(b))
    try:
        return round(statistics.correlation(ra, rb), 3)
    except statistics.StatisticsError:
        return None


def poisson_cdf(observed: int, expected: float) -> float:
    """P(X <= observed) for X ~ Poisson(expected)."""

    if expected <= 0:
        return 1.0
    term = math.exp(-expected)
    total = term
    for i in range(1, observed + 1):
        term *= expected / i
        total += term
    return min(total, 1.0)


def cuisine_gaps(
    counts: dict[str, dict[str, int]],
    population: dict[str, float],
    peers: dict[str, list[str]],
    cuisines: list[str],
    gap_config: dict[str, Any],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Per NTA and cuisine: observed, peer-expected, peer presence and gap flags.

    expected = median over peers of (peer count / peer population) x this NTA's population.
    A cell is *comparable* when at least ``min_peer_presence`` of peers have the cuisine.
    It is a *gap* when comparable, expected >= ``min_expected`` and observed is at most
    ``max_observed_ratio`` x expected.
    """

    min_presence = float(gap_config["min_peer_presence"])
    min_expected = float(gap_config["min_expected"])
    max_ratio = float(gap_config.get("max_observed_ratio", 1.0))
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for code, peer_codes in peers.items():
        cells: dict[str, dict[str, Any]] = {}
        for cuisine in cuisines:
            peer_counts = [counts.get(p, {}).get(cuisine, 0) for p in peer_codes]
            presence = sum(1 for c in peer_counts if c > 0) / len(peer_codes)
            rates = [c / population[p] for c, p in zip(peer_counts, peer_codes, strict=True)]
            expected = statistics.median(rates) * population[code]
            observed = counts.get(code, {}).get(cuisine, 0)
            if observed == 0 and expected == 0:
                continue
            comparable = presence >= min_presence
            shortfall = expected - observed
            is_gap = (
                comparable
                and expected >= min_expected
                and shortfall > 0
                and observed <= max_ratio * expected
            )
            cells[cuisine] = {
                "observed": observed,
                "expected": round(expected, 2),
                "peer_presence": round(presence, 3),
                "shortfall": round(shortfall, 2),
                # Shrunk toward 0 by min_expected so a tiny expected count cannot claim
                # full headroom: 0 of 0.75 expected -> 0.27, 0 of 3 expected -> 0.6.
                "headroom": round(max(-1.0, min(1.0, shortfall / (expected + min_expected))), 3)
                if comparable and expected > 0
                else None,
                "p_value": round(poisson_cdf(observed, expected), 4) if is_gap else None,
                "is_gap": is_gap,
            }
        result[code] = cells
    return result


def top_gaps(cells: dict[str, dict[str, Any]], n: int) -> list[dict[str, Any]]:
    gaps = [{"cuisine": cuisine, **cell} for cuisine, cell in cells.items() if cell["is_gap"]]
    gaps.sort(key=lambda g: (-g["shortfall"], g["p_value"], g["cuisine"]))
    return gaps[:n]


def count_by_nta_cuisine(
    restaurants: list[dict[str, Any]], excluded: set[str]
) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in restaurants:
        cuisine = row["cuisine"]
        if cuisine and cuisine not in excluded:
            counts[row["nta_code"]][cuisine] += 1
    return counts


def recent_openings_per_1000(
    restaurants: list[dict[str, Any]], population: dict[str, float], days: int
) -> dict[str, float]:
    """Restaurants first inspected in the last ``days`` per 1,000 residents, by NTA."""

    dated = [r["first_inspection_date"] for r in restaurants if r["first_inspection_date"]]
    if not dated:
        return {}
    cutoff = max(dated) - timedelta(days=days)
    counts: dict[str, int] = defaultdict(int)
    for row in restaurants:
        first = row["first_inspection_date"]
        if first is not None and first >= cutoff and row["nta_code"] in population:
            counts[row["nta_code"]] += 1
    return {code: 1000 * counts.get(code, 0) / pop for code, pop in population.items()}


def backtest_openings(
    restaurants: list[dict[str, Any]],
    eligible: list[dict[str, Any]],
    peers: dict[str, list[str]],
    cuisines: list[str],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Did last year's openings land in flagged gaps more than the peer baseline expects?

    Existing supply = restaurants first inspected before the cut-off. Openings = restaurants
    whose first inspection is on or after it. Gaps are recomputed on existing supply only.
    Lift = (openings / expected supply) in gap cells, over the same ratio in all comparable
    cells. Lift > 1 means new restaurants went to under-supplied cells more than their size
    alone predicts. It measures where operators open, not whether they succeed.
    """

    excluded = set(config["gaps"]["excluded_cuisines"])
    dated = [r for r in restaurants if r["first_inspection_date"] is not None and r["cuisine"]]
    if not dated:
        return {"status": "no_dated_restaurants"}
    latest = max(r["first_inspection_date"] for r in dated)
    cutoff = latest - timedelta(days=int(config["backtest"]["holdout_days"]))
    eligible_codes = {row["nta_code"] for row in eligible}
    before = [r for r in dated if r["first_inspection_date"] < cutoff]
    after = [
        r
        for r in dated
        if r["first_inspection_date"] >= cutoff
        and r["nta_code"] in eligible_codes
        and r["cuisine"] not in excluded
    ]
    counts = count_by_nta_cuisine(before, excluded)
    population = {row["nta_code"]: row["population"] for row in eligible}
    cells = cuisine_gaps(counts, population, peers, cuisines, config["gaps"])
    openings: dict[tuple[str, str], int] = defaultdict(int)
    for row in after:
        openings[(row["nta_code"], row["cuisine"])] += 1

    def bucket(predicate) -> dict[str, float]:
        cell_count, expected_sum, opened = 0, 0.0, 0
        for code, by_cuisine in cells.items():
            for cuisine, cell in by_cuisine.items():
                if cell["headroom"] is None or not predicate(cell):
                    continue
                cell_count += 1
                expected_sum += cell["expected"]
                opened += openings.get((code, cuisine), 0)
        return {
            "cells": cell_count,
            "expected_supply": round(expected_sum, 1),
            "openings": opened,
            "openings_per_100_expected": round(100 * opened / expected_sum, 2)
            if expected_sum
            else None,
        }

    comparable = bucket(lambda cell: True)
    gap = bucket(lambda cell: cell["is_gap"])
    oversupplied = bucket(lambda cell: cell["shortfall"] < 0)
    base = comparable["openings_per_100_expected"]
    return {
        "status": "ok",
        "cutoff_date": cutoff.isoformat(),
        "latest_first_inspection": latest.isoformat(),
        "existing_restaurants": len(before),
        "openings_in_eligible_ntas": len(after),
        "openings_in_comparable_cells": comparable["openings"],
        "comparable_cells": comparable,
        "gap_cells": gap,
        "oversupplied_cells": oversupplied,
        "gap_lift": round(gap["openings_per_100_expected"] / base, 2)
        if base and gap["openings_per_100_expected"] is not None
        else None,
        "oversupplied_lift": round(oversupplied["openings_per_100_expected"] / base, 2)
        if base and oversupplied["openings_per_100_expected"] is not None
        else None,
        "reading": "lift > 1: openings landed in these cells more than their peer-expected "
        "size predicts. Survivorship: restaurants that closed before the snapshot are absent.",
    }


# ---------------------------------------------------------------- artifact


def build_report(inputs: Inputs, config: dict[str, Any], generated_at: datetime) -> dict[str, Any]:
    validate_config(config)
    eligible, excluded = split_eligible(inputs.neighborhoods, config["eligibility"])
    excluded_cuisines = set(config["gaps"]["excluded_cuisines"])
    counts = count_by_nta_cuisine(inputs.restaurants, excluded_cuisines)
    cuisines = sorted({c for by_cuisine in counts.values() for c in by_cuisine})
    peers = find_peers(eligible, config["peers"]["features"], int(config["peers"]["k"]))
    population = {row["nta_code"]: row["population"] for row in eligible}
    cells = cuisine_gaps(counts, population, peers, cuisines, config["gaps"])

    opening_rates = recent_openings_per_1000(
        inputs.restaurants, population, int(config["backtest"]["holdout_days"])
    )
    for row in eligible:
        row["recent_openings_per_1000"] = opening_rates.get(row["nta_code"], 0.0)

    factors = config["factors"]
    percentiles = {
        f["id"]: percentile_ranks(
            [row[f["id"]] for row in eligible], f["direction"] == "higher_is_better"
        )
        for f in factors
    }
    weights = {f["id"]: float(f["default_weight"]) for f in factors}
    names = {row["nta_code"]: row["nta_name"] for row in eligible}

    neighborhoods = []
    for i, row in enumerate(eligible):
        code = row["nta_code"]
        pct = {f["id"]: round(percentiles[f["id"]][i], 4) for f in factors}
        cuisine_cells = cells[code]
        neighborhoods.append(
            {
                "nta_code": code,
                "nta_name": row["nta_name"],
                "borough": row["borough"],
                "population": int(row["population"]),
                "restaurant_count": int(row["restaurant_count"]),
                "restaurants_per_1000": _round(row["restaurants_per_1000"], 2),
                "median_income_approx": _round(row["median_income_approx"], 0),
                "income_coverage": _round(row["income_coverage"], 3),
                "walk_transit_share": _round(row["walk_transit_share"], 3),
                "land_area_km2": _round(row["land_area_km2"], 2),
                "population_density": _round(row["population_density"], 0),
                "recent_openings_per_1000": _round(row["recent_openings_per_1000"], 2),
                "cuisine_hhi": _round(row["cuisine_hhi"], 3),
                "daytime_workers": int(row["daytime_workers"]),
                "subway_riders_daily": _round(row["subway_riders_daily"], 0),
                "subway_stations_nearby": int(row["subway_stations_nearby"]),
                "restaurants_per_1000_daytime": _round(row["restaurants_per_1000_daytime"], 2),
                "percentiles": pct,
                "default_score": weighted_score(pct, weights),
                "peers": [{"nta_code": p, "nta_name": names[p]} for p in peers[code]],
                "top_gaps": top_gaps(cuisine_cells, int(config["gaps"]["top_n"])),
                "gap_count": sum(1 for cell in cuisine_cells.values() if cell["is_gap"]),
            }
        )
    neighborhoods.sort(key=lambda n: (-n["default_score"], n["nta_code"]))
    for rank, row in enumerate(neighborhoods, start=1):
        row["default_rank"] = rank

    backtest = backtest_openings(inputs.restaurants, eligible, peers, cuisines, config)
    backtest["score_vs_recent_openings_spearman"] = spearman(
        [row["default_score"] for row in neighborhoods],
        [row["recent_openings_per_1000"] for row in neighborhoods],
    )
    backtest["density_vs_recent_openings_spearman"] = spearman(
        [row["restaurants_per_1000"] for row in neighborhoods],
        [row["recent_openings_per_1000"] for row in neighborhoods],
    )

    # Where did operators actually open last year? Count, not a per-resident rate, so job
    # centres are not inflated by their small resident base.
    openings = [row["recent_openings_per_1000"] * row["population"] / 1000 for row in neighborhoods]
    backtest["factor_vs_recent_openings_count_spearman"] = {
        f["id"]: spearman([row[f["id"]] for row in neighborhoods], openings)
        for f in factors
        if all(row.get(f["id"]) is not None for row in neighborhoods)
    }
    backtest["score_vs_recent_openings_count_spearman"] = spearman(
        [row["default_score"] for row in neighborhoods], openings
    )

    codes = [row["nta_code"] for row in neighborhoods]
    cuisine_matrix = {
        cuisine: {
            "observed": [cells[c].get(cuisine, {}).get("observed", 0) for c in codes],
            "expected": [cells[c].get(cuisine, {}).get("expected", 0) for c in codes],
            "headroom": [cells[c].get(cuisine, {}).get("headroom") for c in codes],
            "is_gap": [bool(cells[c].get(cuisine, {}).get("is_gap")) for c in codes],
        }
        for cuisine in cuisines
    }
    report = {
        "artifact": ARTIFACT_NAME,
        "artifact_version": ARTIFACT_VERSION,
        "generated_at_utc": generated_at.astimezone(UTC).isoformat(),
        "restaurant_snapshot_id": inputs.restaurant_snapshot_id,
        "enrichment_id": inputs.enrichment_id,
        "acs_vintage": inputs.acs_vintage,
        "input_sha256": inputs.input_hashes,
        "demand_sources": inputs.demand_sources,
        "config": config,
        "summary": {
            "nta_total": len(inputs.neighborhoods),
            "nta_eligible": len(eligible),
            "nta_excluded": len(excluded),
            "restaurants_counted": sum(sum(v.values()) for v in counts.values()),
            "cuisines": len(cuisines),
            "gap_cells": sum(n["gap_count"] for n in neighborhoods),
        },
        "factors": factors,
        "nta_order": codes,
        "neighborhoods": neighborhoods,
        "cuisines": cuisines,
        "cuisine_matrix": cuisine_matrix,
        "excluded": excluded,
        "backtest": backtest,
        "limitations": LIMITATIONS,
    }
    validate_report(report)
    return report


def _round(value: Any, digits: int) -> float | None:
    if value is None:
        return None
    return round(float(value), digits) if digits else float(round(float(value)))


def validate_report(report: dict[str, Any]) -> None:
    """Fail closed on structural problems before the artifact is written or published."""

    if (
        report.get("artifact") != ARTIFACT_NAME
        or report.get("artifact_version") != ARTIFACT_VERSION
    ):
        raise NeighborhoodOpportunityError("Not a neighborhood opportunity artifact")
    rows = report["neighborhoods"]
    if not rows:
        raise NeighborhoodOpportunityError("No eligible neighborhoods")
    codes = [row["nta_code"] for row in rows]
    if codes != report["nta_order"] or len(set(codes)) != len(codes):
        raise NeighborhoodOpportunityError("nta_order does not match neighborhoods")
    factor_ids = {f["id"] for f in report["factors"]}
    for row in rows:
        if set(row["percentiles"]) != factor_ids:
            raise NeighborhoodOpportunityError(f"Percentiles incomplete: {row['nta_code']}")
        if any(not 0 <= v <= 1 for v in row["percentiles"].values()):
            raise NeighborhoodOpportunityError(f"Percentile out of range: {row['nta_code']}")
        if row["default_score"] is None or not 0 <= row["default_score"] <= 100:
            raise NeighborhoodOpportunityError(f"Score out of range: {row['nta_code']}")
        if row["nta_code"] in {p["nta_code"] for p in row["peers"]}:
            raise NeighborhoodOpportunityError(f"NTA is its own peer: {row['nta_code']}")
    if [row["default_rank"] for row in rows] != list(range(1, len(rows) + 1)):
        raise NeighborhoodOpportunityError("Ranks are not contiguous")
    for cuisine, arrays in report["cuisine_matrix"].items():
        if any(len(values) != len(rows) for values in arrays.values()):
            raise NeighborhoodOpportunityError(f"Cuisine matrix misaligned: {cuisine}")
    summary = report["summary"]
    if summary["nta_eligible"] + summary["nta_excluded"] != summary["nta_total"]:
        raise NeighborhoodOpportunityError("Eligible + excluded must equal all NTAs")


def write_report(report: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, separators=(",", ":"), default=str) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="data/staging/<snapshot_id>")
    parser.add_argument("--enrichment", type=Path, help="data/enrichment/staging/<id>")
    parser.add_argument("--demand", type=Path, default=DEFAULT_DEMAND_DIR, help="data/demand")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    enrichment_dir = args.enrichment or _latest_dir(DEFAULT_ENRICHMENT_ROOT)
    manifest = json.loads((enrichment_dir / "enrichment_manifest.json").read_text("utf-8"))
    snapshot_dir = args.snapshot or DEFAULT_SNAPSHOT_ROOT / manifest["restaurant_snapshot_id"]
    report = build_report(
        load_inputs(snapshot_dir, enrichment_dir, args.demand),
        load_config(args.config),
        datetime.now(UTC),
    )
    write_report(report, args.output)
    top = report["neighborhoods"][:5]
    print(
        json.dumps(
            {
                "output": str(args.output),
                "summary": report["summary"],
                "top5": [
                    f"{n['default_rank']}. {n['nta_name']} ({n['default_score']})" for n in top
                ],
                "backtest_gap_lift": report["backtest"].get("gap_lift"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
