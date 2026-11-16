"""Build reproducible NYC geography, ACS, and Dining Out enrichment artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import time
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import requests

from src.config import Settings, get_settings
from src.load import find_latest_transform_output, validate_transform_output
from src.snapshot import sha256_file

ENRICHMENT_VERSION = 1
ACS_VINTAGE = 2024
NYC_COUNTY_FIPS = ("005", "047", "061", "081", "085")
SOURCE_FILES = {
    "nta": "nta2020.geojson",
    "crosswalk": "tract_nta_crosswalk.json",
    "dining_out": "dining_out.json",
    "acs": "acs_tract.json",
}
DATASET_IDS = {
    "nta": "9nt8-h7nd",
    "crosswalk": "hm78-6dwm",
    "dining_out": "fpeh-f7ci",
}
ACS_FIELDS = {
    "B01003_001": "population",
    "B19013_001": "median_household_income",
    "B17001_001": "poverty_universe",
    "B17001_002": "below_poverty",
    "B25003_001": "tenure_universe",
    "B25003_003": "renter_occupied",
    "B23025_003": "civilian_labor_force",
    "B23025_005": "unemployed",
    "B08301_001": "commute_workers",
    "B08301_010": "public_transit_commuters",
    "B08301_019": "walk_commuters",
    "B15003_001": "education_25_plus",
    "B15003_022": "bachelors_degree",
    "B15003_023": "masters_degree",
    "B15003_024": "professional_degree",
    "B15003_025": "doctorate_degree",
}
NYC_BOUNDS = (-74.3, -73.6, 40.4, 41.0)
USER_AGENT = "nyc-restaurant-intelligence/1.0"


class EnrichmentError(RuntimeError):
    """Raised when an enrichment run cannot be built safely."""


@dataclass(frozen=True)
class EnrichmentResult:
    enrichment_id: str
    source_snapshot_dir: Path
    output_dir: Path
    restaurant_snapshot_id: str
    acs_loaded: bool
    overall_pass: bool
    full_analytics_ready: bool
    counts: dict[str, int]
    coverage: dict[str, float | int | None]

    def as_json(self) -> dict[str, Any]:
        payload = asdict(self)
        for key in ("source_snapshot_dir", "output_dir"):
            payload[key] = str(getattr(self, key))
        return payload


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _get_json(
    session: requests.Session,
    url: str,
    *,
    params: dict[str, str] | None = None,
    timeout: int = 90,
    attempts: int = 3,
) -> Any:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            response = session.get(url, params=params, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(2 ** (attempt - 1))
    raise EnrichmentError(
        f"Official data request failed after {attempts} attempts: {url}"
    ) from last_error


def _socrata_count(session: requests.Session, dataset_id: str) -> int:
    payload = _get_json(
        session,
        f"https://data.cityofnewyork.us/resource/{dataset_id}.json",
        params={"$select": "count(*)"},
    )
    try:
        return int(payload[0]["count"])
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise EnrichmentError(f"Unexpected count response for NYC dataset {dataset_id}") from exc


def _socrata_metadata(session: requests.Session, dataset_id: str) -> dict[str, Any]:
    payload = _get_json(session, f"https://data.cityofnewyork.us/api/views/{dataset_id}")
    return {
        "dataset_id": dataset_id,
        "name": payload.get("name"),
        "rows_updated_at": payload.get("rowsUpdatedAt"),
        "view_last_modified": payload.get("viewLastModified"),
        "publication_date": payload.get("publicationDate"),
    }


def _extract_acs(session: requests.Session, api_key: str) -> list[dict[str, str]]:
    variables = ["NAME"]
    for code in ACS_FIELDS:
        variables.extend((f"{code}E", f"{code}M"))
    rows: list[dict[str, str]] = []
    for county in NYC_COUNTY_FIPS:
        payload = _get_json(
            session,
            f"https://api.census.gov/data/{ACS_VINTAGE}/acs/acs5",
            params={
                "get": ",".join(variables),
                "for": "tract:*",
                "in": f"state:36 county:{county}",
                "key": api_key,
            },
        )
        if not isinstance(payload, list) or len(payload) < 2:
            raise EnrichmentError(f"Unexpected ACS response for county {county}")
        header = payload[0]
        for values in payload[1:]:
            rows.append(dict(zip(header, values, strict=True)))
    return rows


def extract_enrichment_sources(
    *,
    output_root: Path,
    census_api_key: str | None,
    app_token: str | None = None,
    allow_missing_acs: bool = False,
    session: requests.Session | None = None,
    now: datetime | None = None,
) -> Path:
    """Atomically snapshot the official source bundle with before/after checks."""

    if not census_api_key and not allow_missing_acs:
        raise EnrichmentError(
            "CENSUS_API_KEY is required for the 2024 ACS extract; set it in .env or pass "
            "--allow-missing-acs to build the geography and Dining Out phase only"
        )
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    enrichment_id = moment.strftime("%Y%m%dT%H%M%SZ")
    parent = output_root / moment.strftime("%Y-%m-%d")
    final_dir = parent / enrichment_id
    incomplete_dir = parent / f".{enrichment_id}.incomplete"
    if final_dir.exists() or incomplete_dir.exists():
        raise FileExistsError(f"Enrichment snapshot already exists: {final_dir}")
    incomplete_dir.mkdir(parents=True)

    owned_session = session is None
    http = session or requests.Session()
    http.headers.update({"User-Agent": USER_AGENT})
    if app_token:
        http.headers.update({"X-App-Token": app_token})

    try:
        before_counts = {
            name: _socrata_count(http, dataset_id) for name, dataset_id in DATASET_IDS.items()
        }
        source_metadata = {
            name: _socrata_metadata(http, dataset_id) for name, dataset_id in DATASET_IDS.items()
        }
        nta = _get_json(
            http,
            "https://data.cityofnewyork.us/resource/9nt8-h7nd.geojson",
            params={"$limit": "5000", "$order": "nta2020"},
        )
        crosswalk = _get_json(
            http,
            "https://data.cityofnewyork.us/resource/hm78-6dwm.json",
            params={"$limit": "5000", "$order": "geoid"},
        )
        dining = _get_json(
            http,
            "https://data.cityofnewyork.us/resource/fpeh-f7ci.json",
            params={"$limit": "50000", "$order": "borough,postcode,street"},
        )
        acs = _extract_acs(http, census_api_key) if census_api_key else None

        payloads = {"nta": nta, "crosswalk": crosswalk, "dining_out": dining}
        if acs is not None:
            payloads["acs"] = acs
        for name, payload in payloads.items():
            _write_json(incomplete_dir / SOURCE_FILES[name], payload)

        after_counts = {
            name: _socrata_count(http, dataset_id) for name, dataset_id in DATASET_IDS.items()
        }
        actual_counts = {
            "nta": len(nta.get("features", [])),
            "crosswalk": len(crosswalk),
            "dining_out": len(dining),
        }
        for name in actual_counts:
            if (
                before_counts[name] != after_counts[name]
                or actual_counts[name] != before_counts[name]
            ):
                raise EnrichmentError(
                    f"NYC source changed or was truncated during extract: {name}; "
                    f"before={before_counts[name]}, actual={actual_counts[name]}, "
                    f"after={after_counts[name]}"
                )

        files: dict[str, Any] = {}
        for name in payloads:
            path = incomplete_dir / SOURCE_FILES[name]
            files[name] = {
                "file_name": path.name,
                "sha256": sha256_file(path),
                "size_bytes": path.stat().st_size,
                "row_count": len(nta["features"]) if name == "nta" else len(payloads[name]),
            }
        manifest = {
            "enrichment_version": ENRICHMENT_VERSION,
            "enrichment_id": enrichment_id,
            "extracted_at_utc": moment.isoformat(),
            "acs_vintage": ACS_VINTAGE if acs is not None else None,
            "acs_status": "loaded" if acs is not None else "missing_api_key",
            "sources": source_metadata,
            "files": files,
        }
        _write_json(incomplete_dir / "source_manifest.json", manifest)
        parent.mkdir(parents=True, exist_ok=True)
        incomplete_dir.rename(final_dir)
        return final_dir
    except Exception:
        shutil.rmtree(incomplete_dir, ignore_errors=True)
        raise
    finally:
        if owned_session:
            http.close()


def _load_source_snapshot(snapshot_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    manifest_path = snapshot_dir / "source_manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EnrichmentError(f"Cannot read source manifest: {manifest_path}") from exc
    if manifest.get("enrichment_version") != ENRICHMENT_VERSION:
        raise EnrichmentError("Unsupported enrichment source version")
    if manifest.get("enrichment_id") != snapshot_dir.name:
        raise EnrichmentError("Enrichment directory does not match source manifest")
    payloads: dict[str, Any] = {}
    for name, facts in manifest.get("files", {}).items():
        path = snapshot_dir / facts["file_name"]
        if not path.is_file() or sha256_file(path) != facts["sha256"]:
            raise EnrichmentError(f"Source file integrity check failed: {name}")
        payloads[name] = json.loads(path.read_text(encoding="utf-8"))
    for required in ("nta", "crosswalk", "dining_out"):
        if required not in payloads:
            raise EnrichmentError(f"Source snapshot is missing {required}")
    return manifest, payloads


def _text(value: Any) -> str | None:
    if value is None or (not isinstance(value, (dict, list)) and pd.isna(value)):
        return None
    result = re.sub(r"\s+", " ", str(value).strip())
    return result or None


def _integer(value: Any) -> int | None:
    try:
        return int(str(value)) if value not in (None, "") else None
    except ValueError:
        return None


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result) or result <= -999_999:
        return None
    return result


def _bbox(geometry: dict[str, Any]) -> tuple[float, float, float, float]:
    points: list[tuple[float, float]] = []

    def collect(node: Any) -> None:
        if (
            isinstance(node, list)
            and len(node) >= 2
            and all(isinstance(item, (int, float)) for item in node[:2])
        ):
            points.append((float(node[0]), float(node[1])))
        elif isinstance(node, list):
            for child in node:
                collect(child)

    collect(geometry.get("coordinates", []))
    if not points:
        raise EnrichmentError("NTA feature has empty geometry")
    xs, ys = zip(*points, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def _on_segment(x: float, y: float, x1: float, y1: float, x2: float, y2: float) -> bool:
    cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
    if abs(cross) > 1e-10:
        return False
    return (
        min(x1, x2) - 1e-10 <= x <= max(x1, x2) + 1e-10
        and min(y1, y2) - 1e-10 <= y <= max(y1, y2) + 1e-10
    )


def _ring_contains(ring: list[list[float]], x: float, y: float) -> bool:
    inside = False
    for index in range(len(ring)):
        x1, y1 = ring[index - 1][:2]
        x2, y2 = ring[index][:2]
        if _on_segment(x, y, x1, y1, x2, y2):
            return True
        if (y1 > y) != (y2 > y):
            crossing_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < crossing_x:
                inside = not inside
    return inside


def _polygon_contains(polygon: list[list[list[float]]], x: float, y: float) -> bool:
    if not polygon or not _ring_contains(polygon[0], x, y):
        return False
    return not any(_ring_contains(hole, x, y) for hole in polygon[1:])


def _geometry_contains(geometry: dict[str, Any], x: float, y: float) -> bool:
    if geometry.get("type") == "Polygon":
        return _polygon_contains(geometry["coordinates"], x, y)
    if geometry.get("type") == "MultiPolygon":
        return any(_polygon_contains(polygon, x, y) for polygon in geometry["coordinates"])
    raise EnrichmentError(f"Unsupported geometry type: {geometry.get('type')}")


def _spatial_match(
    longitude: float | None,
    latitude: float | None,
    features: list[dict[str, Any]],
) -> tuple[str | None, str]:
    if longitude is None or latitude is None:
        return None, "missing_coordinate"
    min_x, max_x, min_y, max_y = NYC_BOUNDS
    if not (min_x <= longitude <= max_x and min_y <= latitude <= max_y):
        return None, "invalid_coordinate"
    matches = []
    for feature in features:
        x1, y1, x2, y2 = feature["bbox"]
        if (
            x1 <= longitude <= x2
            and y1 <= latitude <= y2
            and _geometry_contains(feature["geometry"], longitude, latitude)
        ):
            matches.append(feature["nta_code"])
    if len(matches) == 1:
        return matches[0], "matched"
    if len(matches) > 1:
        return sorted(matches)[0], "ambiguous_boundary"
    return None, "unmatched"


def _normalize(value: Any) -> str:
    normalized = _text(value)
    if not normalized:
        return ""
    return re.sub(r"[^A-Z0-9]", "", normalized.upper())


def _normalize_name(value: str | None) -> str:
    result = _normalize(value)
    for suffix in ("INCORPORATED", "CORPORATION", "RESTAURANT", "COMPANY", "LLC", "INC", "CORP"):
        if result.endswith(suffix) and len(result) > len(suffix) + 2:
            result = result[: -len(suffix)]
    return result


def _address_key(building: str | None, street: str | None, postcode: str | None) -> str:
    return "|".join((_normalize(building), _normalize(street), _normalize(postcode)))


def _split_dining_street(street: str | None) -> tuple[str | None, str | None]:
    value = _text(street)
    if not value:
        return None, None
    match = re.match(r"^([0-9]+(?:-[0-9]+)?)\s+(.+)$", value)
    return (match.group(1), match.group(2)) if match else (None, value)


def _haversine(
    longitude_1: float | None,
    latitude_1: float | None,
    longitude_2: float | None,
    latitude_2: float | None,
) -> float | None:
    longitude_1 = _number(longitude_1)
    latitude_1 = _number(latitude_1)
    longitude_2 = _number(longitude_2)
    latitude_2 = _number(latitude_2)
    if None in (longitude_1, latitude_1, longitude_2, latitude_2):
        return None
    if (longitude_1 == 0 and latitude_1 == 0) or (longitude_2 == 0 and latitude_2 == 0):
        return None
    radius = 6_371_000.0
    phi_1, phi_2 = math.radians(latitude_1), math.radians(latitude_2)
    delta_phi = math.radians(latitude_2 - latitude_1)
    delta_lambda = math.radians(longitude_2 - longitude_1)
    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi_1) * math.cos(phi_2) * math.sin(delta_lambda / 2) ** 2
    )
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _name_score(restaurant_name: str | None, dining: dict[str, Any]) -> float:
    restaurant = _normalize_name(restaurant_name)
    if not restaurant:
        return 0.0
    candidates = (
        _normalize_name(_text(dining.get("assumed_name_s"))),
        _normalize_name(_text(dining.get("business_legal_name"))),
    )
    return max(
        (
            SequenceMatcher(None, restaurant, candidate).ratio()
            for candidate in candidates
            if candidate
        ),
        default=0.0,
    )


def _active_license(row: dict[str, Any], as_of: date) -> bool:
    if _normalize(_text(row.get("license_status"))) != "ISSUED":
        return False
    expiration = _text(row.get("license_expiration_date"))
    if not expiration:
        return False
    try:
        return date.fromisoformat(expiration[:10]) >= as_of
    except ValueError:
        return False


def _build_dining_matches(
    restaurants: list[dict[str, Any]], dining_rows: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    by_bin: dict[str, set[int]] = defaultdict(set)
    by_bbl: dict[str, set[int]] = defaultdict(set)
    by_address: dict[str, set[int]] = defaultdict(set)
    by_grid: dict[tuple[int, int], set[int]] = defaultdict(set)
    for index, restaurant in enumerate(restaurants):
        if restaurant.get("bin"):
            by_bin[_normalize(restaurant["bin"])].add(index)
        if restaurant.get("bbl"):
            by_bbl[_normalize(restaurant["bbl"])].add(index)
        key = _address_key(
            restaurant.get("building"), restaurant.get("street"), restaurant.get("zipcode")
        )
        if key != "||":
            by_address[key].add(index)
        latitude = _number(restaurant.get("latitude"))
        longitude = _number(restaurant.get("longitude"))
        if latitude is not None and longitude is not None:
            grid = (
                round(latitude * 1000),
                round(longitude * 1000),
            )
            by_grid[grid].add(index)

    matches: list[dict[str, Any]] = []
    audit = {"active_locations": 0, "auto_accepted": 0, "needs_review": 0, "unmatched": 0}
    for dining in dining_rows:
        if not dining["is_active"]:
            continue
        audit["active_locations"] += 1
        raw = dining["_raw"]
        building, street = _split_dining_street(dining.get("street"))
        address = _address_key(building, street, dining.get("postcode"))
        candidates: set[int] = set()
        methods: dict[int, set[str]] = defaultdict(set)
        for method, values in (
            ("bin", by_bin.get(_normalize(dining.get("bin")), set())),
            ("bbl", by_bbl.get(_normalize(dining.get("bbl")), set())),
            ("address", by_address.get(address, set())),
        ):
            for index in values:
                candidates.add(index)
                methods[index].add(method)
        if dining.get("latitude") is not None and dining.get("longitude") is not None:
            center = (
                round(float(dining["latitude"]) * 1000),
                round(float(dining["longitude"]) * 1000),
            )
            for delta_x in (-1, 0, 1):
                for delta_y in (-1, 0, 1):
                    for index in by_grid.get((center[0] + delta_x, center[1] + delta_y), set()):
                        candidates.add(index)
                        methods[index].add("proximity")

        ranked: list[tuple[float, int, float, float | None, str]] = []
        for index in candidates:
            restaurant = restaurants[index]
            name_score = _name_score(restaurant.get("dba"), raw)
            distance = _haversine(
                restaurant.get("longitude"),
                restaurant.get("latitude"),
                dining.get("longitude"),
                dining.get("latitude"),
            )
            exact = methods[index]
            eligible = (
                (
                    "bin" in exact
                    and (name_score >= 0.40 or (distance is not None and distance <= 30))
                )
                or ("bbl" in exact and name_score >= 0.55)
                or ("address" in exact and name_score >= 0.50)
                or (distance is not None and distance <= 25 and name_score >= 0.65)
            )
            if not eligible:
                continue
            method = (
                "bin_exact"
                if "bin" in exact
                else "bbl_exact"
                if "bbl" in exact
                else "address_exact"
                if "address" in exact
                else "proximity_name"
            )
            method_weight = {
                "bin_exact": 0.30,
                "bbl_exact": 0.22,
                "address_exact": 0.25,
                "proximity_name": 0.10,
            }[method]
            distance_score = 0.0 if distance is None else max(0.0, 1 - distance / 100)
            score = min(1.0, method_weight + 0.55 * name_score + 0.20 * distance_score)
            ranked.append((score, index, name_score, distance, method))

        ranked.sort(reverse=True)
        if not ranked:
            audit["unmatched"] += 1
            continue
        top = ranked[0]
        ambiguous = len(ranked) > 1 and top[0] - ranked[1][0] < 0.05
        review_status = "needs_review" if ambiguous or top[0] < 0.72 else "auto_accepted"
        audit[review_status] += 1
        restaurant = restaurants[top[1]]
        matches.append(
            {
                "restaurant_snapshot_id": restaurant["snapshot_id"],
                "enrichment_id": dining["enrichment_id"],
                "camis": restaurant["camis"],
                "location_id": dining["location_id"],
                "match_method": top[4],
                "match_score": round(top[0], 6),
                "name_score": round(top[2], 6),
                "distance_meters": None if top[3] is None else round(top[3], 3),
                "review_status": review_status,
            }
        )
    return matches, audit


def _write_parquet(records: list[dict[str, Any]], columns: tuple[str, ...], path: Path) -> None:
    frame = pd.DataFrame(records, columns=columns)
    connection = duckdb.connect()
    try:
        connection.register("artifact", frame)
        escaped = str(path).replace("'", "''")
        connection.execute(f"COPY artifact TO '{escaped}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    finally:
        connection.close()


def _latest_source_snapshot(root: Path) -> Path:
    candidates = sorted(path for path in root.glob("????-??-??/*") if path.is_dir())
    if not candidates:
        raise FileNotFoundError(f"No enrichment source snapshot found under {root}")
    return candidates[-1]


def _build_kpis(
    *,
    restaurant_transform_dir: Path,
    nta_rows: list[dict[str, Any]],
    bridge_rows: list[dict[str, Any]],
    acs_rows: list[dict[str, Any]],
    crosswalk_rows: list[dict[str, Any]],
    dining_matches: list[dict[str, Any]],
    enrichment_id: str,
    restaurant_snapshot_id: str,
    acs_loaded: bool,
) -> list[dict[str, Any]]:
    connection = duckdb.connect()
    try:
        for name, rows, columns in (
            ("bridge", bridge_rows, BRIDGE_COLUMNS),
            ("matches", dining_matches, MATCH_COLUMNS),
        ):
            connection.register(name, pd.DataFrame(rows, columns=columns))
        restaurants = str(restaurant_transform_dir / "restaurants.parquet").replace("'", "''")
        inspections = str(restaurant_transform_dir / "inspections.parquet").replace("'", "''")
        violations = str(restaurant_transform_dir / "violations.parquet").replace("'", "''")
        metrics = connection.execute(
            f"""
            with restaurant_geo as (
                select r.*, b.nta_code
                from read_parquet('{restaurants}') r
                join bridge b
                  on b.restaurant_snapshot_id = r.snapshot_id and b.camis = r.camis
                where b.match_status in ('matched', 'ambiguous_boundary')
            ), cuisine_counts as (
                select nta_code, cuisine_description, count(*)::double as n
                from restaurant_geo
                group by nta_code, cuisine_description
            ), cuisine_totals as (
                select nta_code, sum(n) as total
                from cuisine_counts
                group by nta_code
            ), cuisine_hhi as (
                select c.nta_code, sum(power(c.n / t.total, 2)) as hhi
                from cuisine_counts c
                join cuisine_totals t using (nta_code)
                group by c.nta_code
            ), latest_inspection as (
                select * exclude (rn) from (
                    select i.*, row_number() over (
                        partition by i.snapshot_id, i.camis
                        order by i.inspection_date desc, i.inspection_id desc
                    ) rn
                    from read_parquet('{inspections}') i
                ) where rn = 1
            ), critical_inspections as (
                select distinct snapshot_id, inspection_id
                from read_parquet('{violations}')
                where critical_flag = 'Critical'
            ), inspection_rollup as (
                select
                    g.nta_code,
                    count(distinct i.inspection_id) as inspection_count,
                    count(distinct case when c.inspection_id is not null then i.inspection_id end)
                        as critical_inspection_count
                from restaurant_geo g
                join read_parquet('{inspections}') i using (snapshot_id, camis)
                left join critical_inspections c using (snapshot_id, inspection_id)
                group by g.nta_code
            ), grade_rollup as (
                select
                    g.nta_code,
                    count(*) filter (where l.grade in ('A', 'B', 'C')) as graded_latest_count,
                    count(*) filter (where l.grade = 'A') as grade_a_latest_count
                from restaurant_geo g
                left join latest_inspection l using (snapshot_id, camis)
                group by g.nta_code
            ), outdoor as (
                select b.nta_code, count(distinct m.camis) as outdoor_restaurant_count
                from matches m
                join bridge b
                  on b.restaurant_snapshot_id = m.restaurant_snapshot_id and b.camis = m.camis
                where m.review_status = 'auto_accepted'
                group by b.nta_code
            )
            select
                g.nta_code,
                count(*) as restaurant_count,
                coalesce(i.inspection_count, 0) as inspection_count,
                coalesce(i.critical_inspection_count, 0) as critical_inspection_count,
                coalesce(gr.graded_latest_count, 0) as graded_latest_count,
                coalesce(gr.grade_a_latest_count, 0) as grade_a_latest_count,
                h.hhi as cuisine_hhi,
                coalesce(o.outdoor_restaurant_count, 0) as outdoor_restaurant_count
            from restaurant_geo g
            left join inspection_rollup i using (nta_code)
            left join grade_rollup gr using (nta_code)
            left join cuisine_hhi h using (nta_code)
            left join outdoor o using (nta_code)
            group by all
            """
        ).df()
    finally:
        connection.close()
    restaurant_metrics = {row["nta_code"]: row for row in metrics.to_dict("records")}

    crosswalk_by_geoid = {row["geoid"]: row["nta_code"] for row in crosswalk_rows}
    acs_by_nta: dict[str, dict[str, Any]] = defaultdict(dict)
    if acs_loaded:
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in acs_rows:
            nta_code = crosswalk_by_geoid.get(row["geoid"])
            if nta_code:
                grouped[nta_code].append(row)
        additive = [field for field in ACS_FIELDS.values() if field != "median_household_income"]
        for nta_code, rows in grouped.items():
            target: dict[str, Any] = {"tract_count": len(rows)}
            for field in additive:
                estimates = [row[field] for row in rows if row[field] is not None]
                margins = [row[f"{field}_moe"] for row in rows if row[f"{field}_moe"] is not None]
                target[field] = int(sum(estimates)) if estimates else None
                target[f"{field}_moe"] = (
                    round(math.sqrt(sum(value * value for value in margins)), 3)
                    if margins
                    else None
                )
            acs_by_nta[nta_code] = target

    def ratio(numerator: float | None, denominator: float | None) -> float | None:
        return None if numerator is None or not denominator else round(numerator / denominator, 8)

    result: list[dict[str, Any]] = []
    for nta in nta_rows:
        code = nta["nta_code"]
        restaurant = restaurant_metrics.get(code, {})
        acs = acs_by_nta.get(code, {})
        population = acs.get("population")
        restaurant_count = int(restaurant.get("restaurant_count", 0))
        inspection_count = int(restaurant.get("inspection_count", 0))
        critical_count = int(restaurant.get("critical_inspection_count", 0))
        graded_count = int(restaurant.get("graded_latest_count", 0))
        grade_a_count = int(restaurant.get("grade_a_latest_count", 0))
        outdoor_count = int(restaurant.get("outdoor_restaurant_count", 0))
        result.append(
            {
                "restaurant_snapshot_id": restaurant_snapshot_id,
                "enrichment_id": enrichment_id,
                "acs_vintage": ACS_VINTAGE if acs_loaded else None,
                "nta_code": code,
                "nta_name": nta["nta_name"],
                "nta_type": nta["nta_type"],
                "population": population,
                "population_moe": acs.get("population_moe"),
                "restaurant_count": restaurant_count,
                "restaurants_per_1000_population": None
                if not population
                else round(restaurant_count * 1000 / population, 8),
                "inspection_count": inspection_count,
                "critical_inspection_rate": ratio(critical_count, inspection_count),
                "grade_a_share_latest": ratio(grade_a_count, graded_count),
                "cuisine_hhi": None
                if pd.isna(restaurant.get("cuisine_hhi"))
                else round(float(restaurant["cuisine_hhi"]), 8),
                "outdoor_restaurant_count": outdoor_count,
                "outdoor_dining_penetration": ratio(outdoor_count, restaurant_count),
                "poverty_rate": ratio(acs.get("below_poverty"), acs.get("poverty_universe")),
                "renter_share": ratio(acs.get("renter_occupied"), acs.get("tenure_universe")),
                "unemployment_rate": ratio(acs.get("unemployed"), acs.get("civilian_labor_force")),
                "public_transit_share": ratio(
                    acs.get("public_transit_commuters"), acs.get("commute_workers")
                ),
                "walk_share": ratio(acs.get("walk_commuters"), acs.get("commute_workers")),
                "bachelors_or_higher_share": ratio(
                    sum(
                        acs.get(name) or 0
                        for name in (
                            "bachelors_degree",
                            "masters_degree",
                            "professional_degree",
                            "doctorate_degree",
                        )
                    )
                    if acs
                    else None,
                    acs.get("education_25_plus"),
                ),
            }
        )
    return result


NTA_COLUMNS = (
    "enrichment_id",
    "nta_code",
    "nta_name",
    "borough",
    "county_fips",
    "nta_type",
    "nta_abbrev",
    "cdta_code",
    "cdta_name",
    "geometry_geojson",
)
CROSSWALK_COLUMNS = (
    "enrichment_id",
    "geoid",
    "county_fips",
    "borough_code",
    "borough",
    "tract_code",
    "nta_code",
    "nta_type",
    "nta_name",
)
ACS_COLUMNS = (
    "enrichment_id",
    "acs_vintage",
    "geoid",
    "name",
    *tuple(item for field in ACS_FIELDS.values() for item in (field, f"{field}_moe")),
)
BRIDGE_COLUMNS = (
    "restaurant_snapshot_id",
    "enrichment_id",
    "camis",
    "nta_code",
    "match_status",
    "latitude",
    "longitude",
)
DINING_COLUMNS = (
    "enrichment_id",
    "location_id",
    "business_legal_name",
    "assumed_name",
    "street",
    "city",
    "borough",
    "postcode",
    "license_type",
    "license_status",
    "license_issue_date",
    "license_expiration_date",
    "is_active",
    "latitude",
    "longitude",
    "bin",
    "bbl",
    "nta_code",
    "nta_match_status",
)
MATCH_COLUMNS = (
    "restaurant_snapshot_id",
    "enrichment_id",
    "camis",
    "location_id",
    "match_method",
    "match_score",
    "name_score",
    "distance_meters",
    "review_status",
)
KPI_COLUMNS = (
    "restaurant_snapshot_id",
    "enrichment_id",
    "acs_vintage",
    "nta_code",
    "nta_name",
    "nta_type",
    "population",
    "population_moe",
    "restaurant_count",
    "restaurants_per_1000_population",
    "inspection_count",
    "critical_inspection_rate",
    "grade_a_share_latest",
    "cuisine_hhi",
    "outdoor_restaurant_count",
    "outdoor_dining_penetration",
    "poverty_rate",
    "renter_share",
    "unemployment_rate",
    "public_transit_share",
    "walk_share",
    "bachelors_or_higher_share",
)
ARTIFACTS = {
    "ref_nta2020": NTA_COLUMNS,
    "ref_census_tract_nta2020": CROSSWALK_COLUMNS,
    "fact_acs_tract": ACS_COLUMNS,
    "bridge_restaurant_nta2020": BRIDGE_COLUMNS,
    "dining_out_locations": DINING_COLUMNS,
    "restaurant_dining_out_matches": MATCH_COLUMNS,
    "mart_nta_restaurant_kpi": KPI_COLUMNS,
}


def build_enrichment(
    *,
    source_snapshot_dir: Path,
    restaurant_transform_dir: Path,
    output_root: Path,
    as_of: date | None = None,
) -> EnrichmentResult:
    """Validate and transform one source bundle into versioned analytical artifacts."""

    source_manifest, payloads = _load_source_snapshot(source_snapshot_dir)
    validated_restaurants = validate_transform_output(restaurant_transform_dir)
    enrichment_id = source_manifest["enrichment_id"]
    restaurant_snapshot_id = validated_restaurants.snapshot_id
    final_dir = output_root / enrichment_id
    incomplete_dir = output_root / f".{enrichment_id}.incomplete"
    if final_dir.exists() or incomplete_dir.exists():
        raise FileExistsError(f"Enrichment transform already exists: {final_dir}")
    incomplete_dir.mkdir(parents=True)
    run_date = as_of or date.fromisoformat(source_manifest["extracted_at_utc"][:10])

    try:
        features: list[dict[str, Any]] = []
        nta_rows: list[dict[str, Any]] = []
        seen_nta: set[str] = set()
        for feature in payloads["nta"].get("features", []):
            properties = feature.get("properties", {})
            code = _text(properties.get("nta2020"))
            geometry = feature.get("geometry")
            if not code or code in seen_nta or not geometry:
                raise EnrichmentError("NTA source contains a missing/duplicate code or geometry")
            seen_nta.add(code)
            features.append({"nta_code": code, "geometry": geometry, "bbox": _bbox(geometry)})
            nta_rows.append(
                {
                    "enrichment_id": enrichment_id,
                    "nta_code": code,
                    "nta_name": _text(properties.get("ntaname")),
                    "borough": _text(properties.get("boroname")),
                    "county_fips": _text(properties.get("countyfips")),
                    "nta_type": _text(properties.get("ntatype")),
                    "nta_abbrev": _text(properties.get("ntaabbrev")),
                    "cdta_code": _text(properties.get("cdta2020")),
                    "cdta_name": _text(properties.get("cdtaname")),
                    "geometry_geojson": _canonical_json(geometry),
                }
            )

        crosswalk_rows: list[dict[str, Any]] = []
        seen_geoid: set[str] = set()
        for row in payloads["crosswalk"]:
            geoid = _text(row.get("geoid"))
            nta_code = _text(row.get("ntacode"))
            if not geoid or not re.fullmatch(r"36\d{9}", geoid) or geoid in seen_geoid:
                raise EnrichmentError("Crosswalk contains a missing, malformed, or duplicate GEOID")
            if nta_code not in seen_nta:
                raise EnrichmentError(f"Crosswalk references unknown NTA: {nta_code}")
            seen_geoid.add(geoid)
            crosswalk_rows.append(
                {
                    "enrichment_id": enrichment_id,
                    "geoid": geoid,
                    "county_fips": _text(row.get("countyfips")),
                    "borough_code": _integer(row.get("borocode")),
                    "borough": _text(row.get("boroname")),
                    "tract_code": _text(row.get("ct2020")),
                    "nta_code": nta_code,
                    "nta_type": _text(row.get("ntatype")),
                    "nta_name": _text(row.get("ntaname")),
                }
            )

        connection = duckdb.connect()
        try:
            restaurant_path = str(restaurant_transform_dir / "restaurants.parquet").replace(
                "'", "''"
            )
            restaurants = (
                connection.execute(
                    f"""select snapshot_id, camis, dba, building, street, zipcode, latitude,
                           longitude, bin, bbl from read_parquet('{restaurant_path}')
                    order by camis"""
                )
                .df()
                .to_dict("records")
            )
        finally:
            connection.close()
        bridge_rows: list[dict[str, Any]] = []
        for restaurant in restaurants:
            nta_code, status = _spatial_match(
                _number(restaurant.get("longitude")), _number(restaurant.get("latitude")), features
            )
            bridge_rows.append(
                {
                    "restaurant_snapshot_id": restaurant_snapshot_id,
                    "enrichment_id": enrichment_id,
                    "camis": _text(restaurant["camis"]),
                    "nta_code": nta_code,
                    "match_status": status,
                    "latitude": _number(restaurant.get("latitude")),
                    "longitude": _number(restaurant.get("longitude")),
                }
            )

        dining_rows: list[dict[str, Any]] = []
        for raw in payloads["dining_out"]:
            longitude, latitude = _number(raw.get("longitude")), _number(raw.get("latitude"))
            source_nta = _text(raw.get("nta2020"))
            if source_nta in seen_nta:
                nta_code, nta_status = source_nta, "source_code"
            else:
                nta_code, nta_status = _spatial_match(longitude, latitude, features)
            location_id = hashlib.sha256(
                _canonical_json(
                    {
                        key: raw.get(key)
                        for key in (
                            "business_legal_name",
                            "assumed_name_s",
                            "street",
                            "postcode",
                            "license_type",
                            "license_issue_date",
                            "bin",
                            "bbl",
                        )
                    }
                ).encode()
            ).hexdigest()
            dining_rows.append(
                {
                    "enrichment_id": enrichment_id,
                    "location_id": location_id,
                    "business_legal_name": _text(raw.get("business_legal_name")),
                    "assumed_name": _text(raw.get("assumed_name_s")),
                    "street": _text(raw.get("street")),
                    "city": _text(raw.get("city")),
                    "borough": _text(raw.get("borough")),
                    "postcode": _text(raw.get("postcode")),
                    "license_type": _text(raw.get("license_type")),
                    "license_status": _text(raw.get("license_status")),
                    "license_issue_date": _text(raw.get("license_issue_date")),
                    "license_expiration_date": _text(raw.get("license_expiration_date")),
                    "is_active": _active_license(raw, run_date),
                    "latitude": latitude,
                    "longitude": longitude,
                    "bin": _text(raw.get("bin")),
                    "bbl": _text(raw.get("bbl")),
                    "nta_code": nta_code,
                    "nta_match_status": nta_status,
                    "_raw": raw,
                }
            )
        dining_matches, dining_audit = _build_dining_matches(restaurants, dining_rows)
        for row in dining_rows:
            row.pop("_raw", None)

        acs_loaded = "acs" in payloads
        acs_rows: list[dict[str, Any]] = []
        if acs_loaded:
            for raw in payloads["acs"]:
                geoid = f"{raw.get('state', '')}{raw.get('county', '')}{raw.get('tract', '')}"
                if geoid not in seen_geoid:
                    continue
                row: dict[str, Any] = {
                    "enrichment_id": enrichment_id,
                    "acs_vintage": ACS_VINTAGE,
                    "geoid": geoid,
                    "name": _text(raw.get("NAME")),
                }
                for code, name in ACS_FIELDS.items():
                    row[name] = _number(raw.get(f"{code}E"))
                    row[f"{name}_moe"] = _number(raw.get(f"{code}M"))
                acs_rows.append(row)

        kpi_rows = _build_kpis(
            restaurant_transform_dir=restaurant_transform_dir,
            nta_rows=nta_rows,
            bridge_rows=bridge_rows,
            acs_rows=acs_rows,
            crosswalk_rows=crosswalk_rows,
            dining_matches=dining_matches,
            enrichment_id=enrichment_id,
            restaurant_snapshot_id=restaurant_snapshot_id,
            acs_loaded=acs_loaded,
        )

        record_sets = {
            "ref_nta2020": nta_rows,
            "ref_census_tract_nta2020": crosswalk_rows,
            "fact_acs_tract": acs_rows,
            "bridge_restaurant_nta2020": bridge_rows,
            "dining_out_locations": dining_rows,
            "restaurant_dining_out_matches": dining_matches,
            "mart_nta_restaurant_kpi": kpi_rows,
        }
        artifacts: dict[str, Any] = {}
        for name, columns in ARTIFACTS.items():
            path = incomplete_dir / f"{name}.parquet"
            _write_parquet(record_sets[name], columns, path)
            artifacts[name] = {
                "file_name": path.name,
                "sha256": sha256_file(path),
                "row_count": len(record_sets[name]),
                "columns": list(columns),
            }

        valid_coordinates = sum(
            row["match_status"] not in ("missing_coordinate", "invalid_coordinate")
            for row in bridge_rows
        )
        matched_coordinates = sum(
            row["match_status"] in ("matched", "ambiguous_boundary") for row in bridge_rows
        )
        spatial_coverage = matched_coordinates / valid_coordinates if valid_coordinates else 0.0
        crosswalk_geoids = {row["geoid"] for row in crosswalk_rows}
        acs_geoids = {row["geoid"] for row in acs_rows}
        acs_crosswalk_coverage = (
            len(crosswalk_geoids & acs_geoids) / len(crosswalk_geoids)
            if acs_loaded and crosswalk_geoids
            else None
        )
        geography_pass = (
            spatial_coverage >= 0.98 and len(nta_rows) >= 250 and len(crosswalk_rows) >= 2300
        )
        acs_pass = (
            acs_loaded and acs_crosswalk_coverage is not None and acs_crosswalk_coverage >= 0.99
        )
        coverage: dict[str, float | int | None] = {
            "restaurant_valid_coordinate_count": valid_coordinates,
            "restaurant_spatial_match_count": matched_coordinates,
            "restaurant_spatial_match_rate": round(spatial_coverage, 8),
            "restaurant_ambiguous_boundary_count": sum(
                row["match_status"] == "ambiguous_boundary" for row in bridge_rows
            ),
            "acs_crosswalk_match_rate": None
            if acs_crosswalk_coverage is None
            else round(acs_crosswalk_coverage, 8),
            "dining_active_count": dining_audit["active_locations"],
            "dining_auto_accepted_count": dining_audit["auto_accepted"],
            "dining_needs_review_count": dining_audit["needs_review"],
            "dining_unmatched_count": dining_audit["unmatched"],
        }
        report = {
            "enrichment_version": ENRICHMENT_VERSION,
            "enrichment_id": enrichment_id,
            "restaurant_snapshot_id": restaurant_snapshot_id,
            "source_snapshot": str(source_snapshot_dir),
            "acs_loaded": acs_loaded,
            "geography_pass": geography_pass,
            "acs_pass": acs_pass,
            "overall_pass": geography_pass,
            "full_analytics_ready": geography_pass and acs_pass,
            "coverage": coverage,
            "counts": {name: len(rows) for name, rows in record_sets.items()},
            "dining_match_audit": dining_audit,
            "notes": [
                "The KPI mart is geography-ready but population/demographic fields "
                "remain null until ACS is loaded."
            ]
            if not acs_loaded
            else [],
        }
        _write_json(incomplete_dir / "validation_report.json", report)
        manifest = {
            "enrichment_version": ENRICHMENT_VERSION,
            "enrichment_id": enrichment_id,
            "restaurant_snapshot_id": restaurant_snapshot_id,
            "restaurant_transform_fingerprint": validated_restaurants.transform_fingerprint,
            "source_manifest_sha256": sha256_file(source_snapshot_dir / "source_manifest.json"),
            "acs_loaded": acs_loaded,
            "overall_pass": geography_pass,
            "full_analytics_ready": geography_pass and acs_pass,
            "artifacts": artifacts,
            "validation_report_sha256": sha256_file(incomplete_dir / "validation_report.json"),
        }
        _write_json(incomplete_dir / "enrichment_manifest.json", manifest)
        incomplete_dir.rename(final_dir)
        return EnrichmentResult(
            enrichment_id=enrichment_id,
            source_snapshot_dir=source_snapshot_dir,
            output_dir=final_dir,
            restaurant_snapshot_id=restaurant_snapshot_id,
            acs_loaded=acs_loaded,
            overall_pass=geography_pass,
            full_analytics_ready=geography_pass and acs_pass,
            counts=report["counts"],
            coverage=coverage,
        )
    except Exception:
        shutil.rmtree(incomplete_dir, ignore_errors=True)
        raise


def validate_enrichment_output(output_dir: Path) -> dict[str, Any]:
    """Fail closed unless an enrichment artifact bundle matches its manifest."""

    try:
        manifest = json.loads((output_dir / "enrichment_manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EnrichmentError(f"Cannot read enrichment manifest: {output_dir}") from exc
    if manifest.get("enrichment_id") != output_dir.name or not manifest.get("overall_pass"):
        raise EnrichmentError("Enrichment output is incomplete or failed validation")
    for name, facts in manifest.get("artifacts", {}).items():
        path = output_dir / facts["file_name"]
        if not path.is_file() or sha256_file(path) != facts["sha256"]:
            raise EnrichmentError(f"Enrichment artifact integrity check failed: {name}")
        connection = duckdb.connect()
        try:
            escaped = str(path).replace("'", "''")
            count = connection.execute(
                f"select count(*) from read_parquet('{escaped}')"
            ).fetchone()[0]
        finally:
            connection.close()
        if count != facts["row_count"]:
            raise EnrichmentError(f"Enrichment artifact row count failed: {name}")
    report_path = output_dir / "validation_report.json"
    if sha256_file(report_path) != manifest["validation_report_sha256"]:
        raise EnrichmentError("Enrichment validation report integrity check failed")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--extract", action="store_true", help="Download a new official source bundle"
    )
    parser.add_argument(
        "--allow-missing-acs",
        action="store_true",
        help="Build geography and Dining Out artifacts when CENSUS_API_KEY is unavailable",
    )
    parser.add_argument("--source-snapshot", type=Path)
    parser.add_argument("--restaurant-transform", type=Path)
    args = parser.parse_args()
    settings: Settings = get_settings()
    source = args.source_snapshot
    if args.extract:
        source = extract_enrichment_sources(
            output_root=settings.enrichment_raw_data_dir,
            census_api_key=settings.census_api_key,
            app_token=settings.app_token,
            allow_missing_acs=args.allow_missing_acs,
        )
    if source is None:
        source = _latest_source_snapshot(settings.enrichment_raw_data_dir)
    transform = args.restaurant_transform or find_latest_transform_output(settings.staging_data_dir)
    result = build_enrichment(
        source_snapshot_dir=source,
        restaurant_transform_dir=transform,
        output_root=settings.enrichment_staging_data_dir,
    )
    print(json.dumps(result.as_json(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
