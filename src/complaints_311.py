"""Extract NYC 311 food-establishment complaints and match them to restaurants.

Source: NYC 311 Service Requests from 2010 to Present (``erm2-nwe9``), limited to the two
complaint types that DOHMH routes to restaurant inspectors:

* ``Food Establishment``: hygiene, pests, temperature, permits, letter grading, and similar.
* ``Food Poisoning``: a resident reports illness after eating at a named establishment.

A complaint is attributed to a restaurant by its geocoded address. Matching tiers, in order:

1. ``address``: house number + normalized street + ZIP equal to the restaurant's address.
2. ``bbl_unique``: same tax lot (BBL) and exactly one restaurant on that lot.

Anything else stays unmatched. When several restaurants share the matched address (food halls,
hotels), the complaint is kept for each of them with ``candidate_count > 1`` so the ambiguity
stays visible; the risk back-test only counts unambiguous matches.

A 311 complaint is an unverified report by a resident. It is shown as context and evaluated as
a back-test feature; it is never treated as a confirmed violation.

Usage::

    python -m src.complaints_311 --extract --start 2021-01-01
    python -m src.complaints_311 --build --snapshot data/staging/<snapshot_id> \
        [--enrichment data/enrichment/staging/<enrichment_id>] [--raw <raw run dir>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import requests

from src.config import Settings, get_settings

DATASET_ID = "erm2-nwe9"
RESOURCE_URL = f"https://data.cityofnewyork.us/resource/{DATASET_ID}.json"
COMPLAINT_TYPES = ("Food Establishment", "Food Poisoning")
FIELDS = (
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "complaint_type",
    "descriptor",
    "location_type",
    "incident_zip",
    "incident_address",
    "street_name",
    "address_type",
    "bbl",
    "borough",
    "latitude",
    "longitude",
    "status",
    "resolution_description",
)
PAGE_SIZE = 50_000
METHODOLOGY_VERSION = "complaints_311_v1_2026_11"
USER_AGENT = "nyc-restaurant-intelligence/1.0"

# Descriptor keywords that describe the sanitary condition of the premises. Everything else
# under "Food Establishment" (permits, letter grade posting, smoking, calorie or allergen
# signage, ...) is kept as "other". The full descriptor is always stored.
HYGIENE_PATTERN = re.compile(
    r"RODENT|INSECT|MICE|MOUSE|RAT\b|RATS|ROACH|VERMIN|PEST|GARBAGE|CONTAMIN|SPOIL|"
    r"TEMPERATURE|KITCHEN|FOOD PREP|HYGIENE|TOILET|SANIT|DIRTY|UNCLEAN|ANIMAL|PET\b|"
    r"WORKER|BARE HAND|GLOVE|ODOR|MOLD|SEWAGE|WATER|SPIT|HAIR|FOREIGN|OBJECT",
    re.IGNORECASE,
)

STREET_TOKENS = {
    "ST": "STREET",
    "STR": "STREET",
    "AVE": "AVENUE",
    "AV": "AVENUE",
    "AVENU": "AVENUE",
    "BLVD": "BOULEVARD",
    "BL": "BOULEVARD",
    "RD": "ROAD",
    "PL": "PLACE",
    "PKWY": "PARKWAY",
    "PKY": "PARKWAY",
    "DR": "DRIVE",
    "LN": "LANE",
    "CT": "COURT",
    "TER": "TERRACE",
    "TERR": "TERRACE",
    "HWY": "HIGHWAY",
    "EXPY": "EXPRESSWAY",
    "TPKE": "TURNPIKE",
    "SQ": "SQUARE",
    "PLZ": "PLAZA",
    "BCH": "BEACH",
    "E": "EAST",
    "W": "WEST",
    "N": "NORTH",
    "S": "SOUTH",
    "FT": "FORT",
    "MT": "MOUNT",
}
ORDINAL = re.compile(r"\b(\d+)(ST|ND|RD|TH)\b")


class ComplaintsError(RuntimeError):
    """Raised when the 311 extract or build cannot be completed safely."""


def write_parquet(frame: pd.DataFrame, path: Path) -> None:
    """Write through DuckDB (the project does not depend on pyarrow)."""

    connection = duckdb.connect()
    try:
        connection.register("artifact", frame)
        escaped = str(path).replace("'", "''")
        connection.execute(f"COPY artifact TO '{escaped}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    finally:
        connection.close()


def read_parquet(path: Path) -> pd.DataFrame:
    connection = duckdb.connect()
    try:
        escaped = str(path).replace("'", "''")
        return connection.execute(f"select * from read_parquet('{escaped}')").fetchdf()
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# Address normalization
# ---------------------------------------------------------------------------


def normalize_street(value: Any) -> str:
    """Return a comparable street name: upper case, ordinals and abbreviations expanded."""

    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = str(value).upper().replace(".", " ").replace(",", " ")
    text = ORDINAL.sub(r"\1", text)
    tokens = [STREET_TOKENS.get(token, token) for token in re.split(r"\s+", text) if token]
    return re.sub(r"[^A-Z0-9]", "", "".join(tokens))


def normalize_house(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return re.sub(r"[^0-9A-Z]", "", str(value).upper().replace("-", ""))


def split_incident_address(value: Any) -> tuple[str, str]:
    """Split ``"130 1 AVENUE"`` or ``"21-05 31 STREET"`` into house number and street."""

    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "", ""
    text = str(value).strip()
    match = re.match(r"^([0-9]+(?:-[0-9]+)?[A-Z]?)\s+(.+)$", text, flags=re.IGNORECASE)
    if not match:
        return "", normalize_street(text)
    return normalize_house(match.group(1)), normalize_street(match.group(2))


def address_key(house: Any, street: Any, zipcode: Any) -> str | None:
    house_key = normalize_house(house)
    street_key = normalize_street(street)
    zip_key = re.sub(r"[^0-9]", "", str(zipcode or ""))[:5]
    if not house_key or not street_key or len(zip_key) != 5:
        return None
    return f"{house_key}|{street_key}|{zip_key}"


def normalize_bbl(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    digits = re.sub(r"[^0-9]", "", str(value).split(".")[0])
    # Borough digit 1-5, then a non-zero block. 311 uses 0/blank BBLs for ungeocoded rows.
    if len(digits) != 10 or digits[0] not in "12345" or digits[1:6] == "00000":
        return None
    return digits


def complaint_category(complaint_type: Any, descriptor: Any) -> str:
    if complaint_type == "Food Poisoning":
        return "illness"
    if descriptor and HYGIENE_PATTERN.search(str(descriptor)):
        return "hygiene"
    return "other"


# ---------------------------------------------------------------------------
# Extract
# ---------------------------------------------------------------------------


def _where_clause(start: date, end: date) -> str:
    types = ", ".join(f"'{value}'" for value in COMPLAINT_TYPES)
    return (
        f"created_date >= '{start.isoformat()}T00:00:00' "
        f"AND created_date < '{end.isoformat()}T00:00:00' "
        f"AND complaint_type in ({types})"
    )


def _get(session: requests.Session, params: dict[str, str], attempts: int = 4) -> Any:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            response = session.get(RESOURCE_URL, params=params, timeout=120)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(2**attempt)
    raise ComplaintsError(f"311 request failed after {attempts} attempts") from last_error


def extract_complaints(
    *,
    start: date,
    end: date,
    settings: Settings | None = None,
    session: requests.Session | None = None,
    output_root: Path | None = None,
) -> Path:
    """Download all matching 311 rows for ``[start, end)`` into an immutable run directory."""

    settings = settings or get_settings()
    http = session or requests.Session()
    http.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    if settings.app_token:
        http.headers["X-App-Token"] = settings.app_token
    where = _where_clause(start, end)
    expected = int(_get(http, {"$select": "count(*)", "$where": where})[0]["count"])

    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = _get(
            http,
            {
                "$select": ",".join(FIELDS),
                "$where": where,
                "$order": "unique_key",
                "$limit": str(PAGE_SIZE),
                "$offset": str(offset),
            },
        )
        rows.extend(page)
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
    if len(rows) != expected:
        raise ComplaintsError(f"311 extract returned {len(rows)} rows but count(*) was {expected}")
    if len({row.get("unique_key") for row in rows}) != len(rows):
        raise ComplaintsError("311 extract contains duplicate unique_key values")

    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    root = output_root or settings.enrichment_raw_data_dir / "complaints_311"
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    data_path = run_dir / "complaints.json"
    data_path.write_text(json.dumps(rows, ensure_ascii=False) + "\n", encoding="utf-8")
    metadata = {
        "run_id": run_id,
        "dataset_id": DATASET_ID,
        "resource_url": RESOURCE_URL,
        "complaint_types": list(COMPLAINT_TYPES),
        "window_start": start.isoformat(),
        "window_end_exclusive": end.isoformat(),
        "where": where,
        "row_count": len(rows),
        "sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        "extracted_at_utc": datetime.now(UTC).isoformat(),
    }
    (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return run_dir


# ---------------------------------------------------------------------------
# Build (typed complaints, restaurant matches, summaries)
# ---------------------------------------------------------------------------


def typed_complaints(rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=list(FIELDS))
    frame["unique_key"] = frame["unique_key"].astype(str)
    frame["created_date"] = pd.to_datetime(frame["created_date"], errors="coerce")
    frame["closed_date"] = pd.to_datetime(frame["closed_date"], errors="coerce")
    frame["created_day"] = frame["created_date"].dt.date
    frame["latitude"] = pd.to_numeric(frame["latitude"], errors="coerce")
    frame["longitude"] = pd.to_numeric(frame["longitude"], errors="coerce")
    frame["category"] = [
        complaint_category(kind, descriptor)
        for kind, descriptor in zip(frame["complaint_type"], frame["descriptor"], strict=True)
    ]
    parts = [split_incident_address(value) for value in frame["incident_address"]]
    frame["house_key"] = [house for house, _ in parts]
    frame["street_key"] = [street for _, street in parts]
    frame["zip_key"] = frame["incident_zip"].astype("string").str.extract(r"(\d{5})")[0]
    frame["address_key"] = [
        f"{house}|{street}|{zipcode}" if house and street and isinstance(zipcode, str) else None
        for house, street, zipcode in zip(
            frame["house_key"], frame["street_key"], frame["zip_key"], strict=True
        )
    ]
    frame["bbl_key"] = [normalize_bbl(value) for value in frame["bbl"]]
    return frame.drop(columns=["house_key", "street_key", "zip_key"])


def restaurant_keys(restaurants: pd.DataFrame) -> pd.DataFrame:
    frame = restaurants[["camis", "building", "street", "zipcode", "bbl"]].copy()
    frame["camis"] = frame["camis"].astype(str)
    frame["address_key"] = [
        address_key(building, street, zipcode)
        for building, street, zipcode in zip(
            frame["building"], frame["street"], frame["zipcode"], strict=True
        )
    ]
    frame["bbl_key"] = [normalize_bbl(value) for value in frame["bbl"]]
    return frame[["camis", "address_key", "bbl_key"]]


def match_complaints(complaints: pd.DataFrame, restaurants: pd.DataFrame) -> pd.DataFrame:
    """Return one row per (complaint, restaurant) attribution."""

    keys = restaurant_keys(restaurants)
    by_address = keys.dropna(subset=["address_key"])
    address_counts = by_address.groupby("address_key")["camis"].transform("size")
    by_address = by_address.assign(candidate_count=address_counts)
    address_matches = complaints[["unique_key", "address_key"]].merge(
        by_address[["address_key", "camis", "candidate_count"]], on="address_key"
    )
    address_matches["match_method"] = "address"

    matched_keys = set(address_matches["unique_key"])
    by_bbl = keys.dropna(subset=["bbl_key"])
    unique_bbl = by_bbl.groupby("bbl_key").filter(lambda group: len(group) == 1)
    remaining = complaints[~complaints["unique_key"].isin(matched_keys)]
    bbl_matches = remaining[["unique_key", "bbl_key"]].merge(
        unique_bbl[["bbl_key", "camis"]], on="bbl_key"
    )
    bbl_matches["candidate_count"] = 1
    bbl_matches["match_method"] = "bbl_unique"

    columns = ["unique_key", "camis", "match_method", "candidate_count"]
    matches = pd.concat([address_matches[columns], bbl_matches[columns]], ignore_index=True)
    matches["candidate_count"] = matches["candidate_count"].astype(int)
    return matches.drop_duplicates(["unique_key", "camis"]).reset_index(drop=True)


def restaurant_summary(
    complaints: pd.DataFrame,
    matches: pd.DataFrame,
    *,
    as_of: date,
    first_seen: pd.Series | None = None,
) -> pd.DataFrame:
    """Per-restaurant counts in trailing windows ending at ``as_of`` (exclusive).

    ``first_seen`` (CAMIS -> first inspection date) drops complaints filed before the current
    operator appears in the inspection data, since an address can change hands.
    """

    joined = matches.merge(
        complaints[["unique_key", "created_day", "category", "descriptor"]], on="unique_key"
    )
    joined = joined[joined["created_day"] < as_of]
    if first_seen is not None:
        floor = joined["camis"].map(first_seen)
        joined = joined[floor.isna() | (joined["created_day"] >= floor)]
    rows = []
    for camis, group in joined.groupby("camis"):
        days = (pd.Timestamp(as_of) - pd.to_datetime(group["created_day"])).dt.days
        last_365 = group[days <= 365]
        rows.append(
            {
                "camis": camis,
                "complaints_90d": int((days <= 90).sum()),
                "complaints_365d": len(last_365),
                "hygiene_365d": int((last_365["category"] == "hygiene").sum()),
                "illness_365d": int((last_365["category"] == "illness").sum()),
                "other_365d": int((last_365["category"] == "other").sum()),
                "complaints_total": len(group),
                "last_complaint_date": group["created_day"].max(),
                "shared_address": bool((group["candidate_count"] > 1).any()),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "camis",
            "complaints_90d",
            "complaints_365d",
            "hygiene_365d",
            "illness_365d",
            "other_365d",
            "complaints_total",
            "last_complaint_date",
            "shared_address",
        ],
    )


def latest_raw_run(settings: Settings) -> Path:
    root = settings.enrichment_raw_data_dir / "complaints_311"
    runs = sorted(path for path in root.glob("*") if (path / "metadata.json").exists())
    if not runs:
        raise ComplaintsError(f"No 311 extract found under {root}; run --extract first")
    return runs[-1]


def build(
    *,
    raw_dir: Path,
    snapshot_dir: Path,
    enrichment_dir: Path | None,
    settings: Settings | None = None,
) -> Path:
    settings = settings or get_settings()
    metadata = json.loads((raw_dir / "metadata.json").read_text())
    data_path = raw_dir / "complaints.json"
    if hashlib.sha256(data_path.read_bytes()).hexdigest() != metadata["sha256"]:
        raise ComplaintsError("311 raw file hash does not match its metadata")
    complaints = typed_complaints(json.loads(data_path.read_text()))

    connection = duckdb.connect()
    restaurants = connection.execute(
        f"select * from '{(snapshot_dir / 'restaurants.parquet').as_posix()}'"
    ).fetchdf()
    first_seen = connection.execute(
        f"""select camis::varchar camis, min(inspection_date) first_seen
            from '{(snapshot_dir / "inspections.parquet").as_posix()}' group by 1"""
    ).fetchdf()
    first_seen_map = pd.Series(
        pd.to_datetime(first_seen["first_seen"]).dt.date.to_numpy(), index=first_seen["camis"]
    )
    matches = match_complaints(complaints, restaurants)

    as_of = date.fromisoformat(metadata["window_end_exclusive"])
    summary = restaurant_summary(complaints, matches, as_of=as_of, first_seen=first_seen_map)

    out_dir = (
        settings.enrichment_staging_data_dir
        / "complaints_311"
        / f"{metadata['run_id']}__{snapshot_dir.name}"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    write_parquet(complaints, out_dir / "complaints_311.parquet")
    write_parquet(matches, out_dir / "restaurant_311_matches.parquet")
    write_parquet(summary, out_dir / "restaurant_311_summary.parquet")

    nta_summary = None
    if enrichment_dir is not None:
        bridge = read_parquet(enrichment_dir / "bridge_restaurant_nta2020.parquet")
        bridge = bridge[bridge["match_status"] == "matched"][["camis", "nta_code"]]
        bridge["camis"] = bridge["camis"].astype(str)
        kpi = read_parquet(enrichment_dir / "mart_nta_restaurant_kpi.parquet")
        merged = bridge.merge(summary, on="camis", how="left").fillna(
            {"complaints_365d": 0, "hygiene_365d": 0, "illness_365d": 0}
        )
        nta_summary = (
            merged.groupby("nta_code")
            .agg(
                restaurants=("camis", "size"),
                restaurants_with_complaint_365d=("complaints_365d", lambda s: int((s > 0).sum())),
                complaints_365d=("complaints_365d", "sum"),
                hygiene_365d=("hygiene_365d", "sum"),
                illness_365d=("illness_365d", "sum"),
            )
            .reset_index()
            .merge(kpi[["nta_code", "nta_name"]], on="nta_code", how="left")
        )
        nta_summary["complaints_per_100_restaurants"] = (
            100 * nta_summary["complaints_365d"] / nta_summary["restaurants"]
        ).round(2)
        write_parquet(nta_summary, out_dir / "nta_311_summary.parquet")

    unique_matched = matches["unique_key"].nunique()
    method_counts = matches.drop_duplicates("unique_key")["match_method"].value_counts().to_dict()
    report = {
        "methodology_version": METHODOLOGY_VERSION,
        "raw_run_id": metadata["run_id"],
        "restaurant_snapshot_id": snapshot_dir.name,
        "enrichment_id": enrichment_dir.name if enrichment_dir else None,
        "window_start": metadata["window_start"],
        "window_end_exclusive": metadata["window_end_exclusive"],
        "complaints": len(complaints),
        "by_complaint_type": complaints["complaint_type"].value_counts().to_dict(),
        "by_category": complaints["category"].value_counts().to_dict(),
        "top_descriptors": complaints["descriptor"].value_counts().head(25).to_dict(),
        "with_address_key": int(complaints["address_key"].notna().sum()),
        "with_bbl": int(complaints["bbl_key"].notna().sum()),
        "matched_complaints": int(unique_matched),
        "match_rate": round(unique_matched / max(len(complaints), 1), 4),
        "match_method_counts": method_counts,
        "ambiguous_matched_complaints": int(
            matches.loc[matches["candidate_count"] > 1, "unique_key"].nunique()
        ),
        "restaurants_with_any_match": int(matches["camis"].nunique()),
        "restaurants_with_complaint_365d": int((summary["complaints_365d"] > 0).sum()),
        "restaurants_in_snapshot": len(restaurants),
        "limitations": [
            "311 complaints are unverified resident reports, not confirmed violations.",
            "Matching uses geocoded address and tax lot; complaints at shared addresses "
            "are flagged and excluded from back-test features.",
            "Complaints filed before a restaurant's first inspection are ignored because "
            "the address may have had a different operator.",
        ],
    }
    (out_dir / "match_report.json").write_text(
        json.dumps(report, indent=2, default=str, ensure_ascii=False) + "\n"
    )
    return out_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2021, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=None)
    parser.add_argument("--raw", type=Path, default=None)
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--enrichment", type=Path, default=None)
    args = parser.parse_args()
    settings = get_settings()
    raw_dir = args.raw
    if args.extract:
        end = args.end or (datetime.now(UTC).date() + timedelta(days=1))
        raw_dir = extract_complaints(start=args.start, end=end, settings=settings)
        print(f"extracted {raw_dir}")
    if args.build:
        if args.snapshot is None:
            raise SystemExit("--build requires --snapshot")
        out_dir = build(
            raw_dir=raw_dir or latest_raw_run(settings),
            snapshot_dir=args.snapshot,
            enrichment_dir=args.enrichment,
            settings=settings,
        )
        print(out_dir)
        print((out_dir / "match_report.json").read_text())


if __name__ == "__main__":
    main()
