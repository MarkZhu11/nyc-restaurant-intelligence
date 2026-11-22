"""Ingest free public complaint, licensing, sales and restaurant-policy sources.

Stage 17 adds a versioned "public context" layer next to the core inspection mart and the
Stage 12 enrichment. It reaches every source through an official API:

* NYC 311 food-establishment and food-poisoning complaints (NYC Open Data ``erm2-nwe9``)
* NYS Liquor Authority active licenses (NY Open Data ``9s3h-dpkz``)
* NYS taxable sales for restaurants and other eating places (NY Open Data ``ny73-2j3u``)
* City Record Online agency-rule notices (NYC Open Data ``dg92-zbpx``)
* Federal Register documents API (rules, proposed rules and notices)
* NYC Council Legistar Web API (token-gated; skipped explicitly without a token)

Extract writes an immutable bundle with per-file hashes; build re-verifies the hashes and
writes normalized Parquet artifacts. Complaint and license links to restaurants keep their
method and review status, and policy documents keep the keyword evidence that made them
restaurant-relevant, so every derived number stays traceable to an official record.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import requests

from src.config import PROJECT_ROOT, get_settings
from src.load import find_latest_transform_output, validate_transform_output
from src.snapshot import sha256_file

PUBLIC_CONTEXT_VERSION = 1
CONFIG_PATH = PROJECT_ROOT / "config" / "public_context_sources.json"
USER_AGENT = "nyc-restaurant-intelligence/1.0 (public-context)"
NYC_COUNTY_TO_BOROUGH = {
    "NEW YORK": "Manhattan",
    "KINGS": "Brooklyn",
    "QUEENS": "Queens",
    "BRONX": "Bronx",
    "RICHMOND": "Staten Island",
}
STREET_SUFFIXES = {
    "AVE": "AVENUE",
    "AV": "AVENUE",
    "ST": "STREET",
    "STR": "STREET",
    "RD": "ROAD",
    "BLVD": "BOULEVARD",
    "PL": "PLACE",
    "PKWY": "PARKWAY",
    "DR": "DRIVE",
    "LN": "LANE",
    "CT": "COURT",
    "TER": "TERRACE",
    "HWY": "HIGHWAY",
    "SQ": "SQUARE",
    "EXPY": "EXPRESSWAY",
    "TPKE": "TURNPIKE",
}
STREET_DIRECTIONS = {"E": "EAST", "W": "WEST", "N": "NORTH", "S": "SOUTH"}
COMPLAINT_CATEGORIES = {
    "Rodents/Insects/Garbage": "pest_sanitation",
    "Pet/Animal": "pest_sanitation",
    "Sewage": "pest_sanitation",
    "Odor": "pest_sanitation",
    "Pesticide": "pest_sanitation",
    "Toxic Chemical/Material": "pest_sanitation",
    "Food Spoiled": "food_handling",
    "Food Contaminated": "food_handling",
    "Bare Hands in Contact w/ Food": "food_handling",
    "Food Contains Foreign Object": "food_handling",
    "Food Temperature": "food_handling",
    "Food Protection": "food_handling",
    "Food Worker Hygiene": "food_handling",
    "Food Worker Activity": "food_handling",
    "Food Worker Illness": "food_handling",
    "Food Preparation Location": "food_handling",
    "Milk Not Pasteurized": "food_handling",
    "Kitchen/Food Prep Area": "facility",
    "Toilet Facility": "facility",
    "Dishwashing/Utensils": "facility",
    "Handwashing": "facility",
    "Facility Construction": "facility",
    "Ventilation": "facility",
    "Plumbing": "facility",
    "Water": "facility",
    "Lighting": "facility",
    "No Permit or License": "permit_license",
    "Permit/License/Certificate": "permit_license",
    "Letter Grading": "letter_grade_or_signage",
    "Sign": "letter_grade_or_signage",
    "Sodium Warning": "letter_grade_or_signage",
    "Allergy Information": "letter_grade_or_signage",
}
ARTIFACTS = (
    "policy_documents",
    "food_complaints_311",
    "food_complaints_zip_month",
    "restaurant_311_complaint_links",
    "restaurant_311_summary",
    "sla_licenses",
    "sla_food_service_zip_summary",
    "restaurant_liquor_license_matches",
    "restaurant_taxable_sales",
)
POLICY_COLUMNS = (
    "run_id",
    "policy_id",
    "source",
    "source_record_id",
    "jurisdiction",
    "agency",
    "title",
    "summary",
    "document_type",
    "policy_stage",
    "published_date",
    "effective_date",
    "comment_deadline",
    "event_date",
    "url",
    "topics",
    "anchor_terms",
    "relevance_score",
    "relevance_tier",
    "is_restaurant_relevant",
)
COMPLAINT_COLUMNS = (
    "run_id",
    "unique_key",
    "created_at",
    "closed_at",
    "created_month",
    "complaint_type",
    "descriptor",
    "complaint_category",
    "location_type",
    "zipcode",
    "borough",
    "bbl",
    "building",
    "street",
    "address_key",
    "latitude",
    "longitude",
    "status",
    "community_board",
    "council_district",
    "resolution_description",
)
COMPLAINT_ZIP_MONTH_COLUMNS = (
    "run_id",
    "zipcode",
    "created_month",
    "complaint_category",
    "complaint_count",
)
COMPLAINT_LINK_COLUMNS = (
    "run_id",
    "restaurant_snapshot_id",
    "unique_key",
    "camis",
    "match_method",
    "review_status",
    "candidate_count",
)
RESTAURANT_311_SUMMARY_COLUMNS = (
    "run_id",
    "restaurant_snapshot_id",
    "camis",
    "as_of_date",
    "complaints_365d",
    "food_poisoning_365d",
    "pest_sanitation_365d",
    "food_handling_365d",
    "complaints_window",
    "window_days",
    "last_complaint_date",
)
SLA_COLUMNS = (
    "run_id",
    "license_id",
    "license_type",
    "license_class",
    "license_description",
    "is_food_service",
    "legal_name",
    "dba",
    "borough",
    "building",
    "street",
    "zipcode",
    "address_key",
    "original_issue_date",
    "last_issue_date",
    "effective_date",
    "expiration_date",
    "is_active_as_of_run",
)
SLA_ZIP_COLUMNS = (
    "run_id",
    "zipcode",
    "borough",
    "active_food_service_licenses",
    "new_food_service_licenses_365d",
)
SLA_MATCH_COLUMNS = (
    "run_id",
    "restaurant_snapshot_id",
    "license_id",
    "camis",
    "match_method",
    "name_score",
    "candidate_count",
    "review_status",
)
SALES_COLUMNS = (
    "run_id",
    "jurisdiction",
    "naics_industry_group",
    "industry_description",
    "sales_tax_year",
    "sales_tax_quarter",
    "selling_period",
    "period_start",
    "period_end",
    "data_status",
    "taxable_sales",
    "taxable_sales_prior_year",
    "yoy_change",
    "nyc_share_of_state",
)


class PublicContextError(RuntimeError):
    """Raised when a public-context run cannot be built safely."""


@dataclass(frozen=True)
class PublicContextResult:
    run_id: str
    source_snapshot_dir: Path
    output_dir: Path
    restaurant_snapshot_id: str | None
    source_status: dict[str, str]
    counts: dict[str, int]
    coverage: dict[str, float | int | None]

    def as_json(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["source_snapshot_dir"] = str(self.source_snapshot_dir)
        payload["output_dir"] = str(self.output_dir)
        return payload


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("version") != 1 or not isinstance(config.get("sources"), dict):
        raise PublicContextError(f"Unsupported public context config: {path}")
    return config


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    result = re.sub(r"\s+", " ", str(value).strip())
    if not result or result.upper() in {"N/A", "NA", "NULL", "UNSPECIFIED"}:
        return None
    return result


def _date(value: Any) -> date | None:
    text = _text(value)
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _timestamp(value: Any) -> str | None:
    text = _text(value)
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
    except ValueError:
        return None


def _float(value: Any) -> float | None:
    try:
        result = float(str(value))
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _int(value: Any) -> int | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def _alnum(value: Any) -> str:
    text = _text(value)
    return re.sub(r"[^A-Z0-9]", "", text.upper()) if text else ""


def normalize_street(value: Any) -> str:
    """Canonical street text so DOHMH, 311 and SLA spellings compare equal."""

    text = _text(value)
    if not text:
        return ""
    tokens = re.sub(r"[^A-Z0-9 ]", " ", text.upper()).split()
    normalized: list[str] = []
    for index, token in enumerate(tokens):
        if index == 0 and token in STREET_DIRECTIONS and len(tokens) > 1:
            token = STREET_DIRECTIONS[token]
        elif index == len(tokens) - 1 and token in STREET_SUFFIXES:
            token = STREET_SUFFIXES[token]
        token = re.sub(r"^(\d+)(ST|ND|RD|TH)$", r"\1", token)
        normalized.append(token)
    return " ".join(normalized)


def split_address(value: Any) -> tuple[str | None, str | None]:
    """Split ``"592 FORT WASHINGTON AVENUE"`` into building and street."""

    text = _text(value)
    if not text:
        return None, None
    match = re.match(r"^\s*([0-9]+[A-Z]?(?:-[0-9]+[A-Z]?)?)\s+(.+)$", text.upper())
    if not match:
        return None, text.upper()
    return match.group(1), match.group(2)


def address_key(building: Any, street: Any, zipcode: Any) -> str | None:
    building_key = _alnum(building)
    street_key = normalize_street(street)
    zip_key = (_alnum(zipcode) or "")[:5]
    if not building_key or not street_key or len(zip_key) != 5:
        return None
    return f"{building_key}|{street_key}|{zip_key}"


def _normalize_bbl(value: Any) -> str | None:
    digits = re.sub(r"\D", "", str(value)) if value not in (None, "") else ""
    if len(digits) != 10 or digits[1:] == "0" * 9:
        return None
    return digits


def _normalize_name(value: Any) -> str:
    result = _alnum(value)
    for suffix in ("INCORPORATED", "CORPORATION", "RESTAURANT", "COMPANY", "LLC", "INC", "CORP"):
        if result.endswith(suffix) and len(result) > len(suffix) + 2:
            result = result[: -len(suffix)]
    return result


def _name_score(left: Any, right: Any) -> float:
    a, b = _normalize_name(left), _normalize_name(right)
    if not a or not b:
        return 0.0
    if a == b or (min(len(a), len(b)) >= 5 and (a in b or b in a)):
        return 1.0
    return round(SequenceMatcher(None, a, b).ratio(), 4)


def _write_parquet(records: list[dict[str, Any]], columns: tuple[str, ...], path: Path) -> None:
    frame = pd.DataFrame(records, columns=list(columns))
    connection = duckdb.connect()
    try:
        connection.register("artifact", frame)
        escaped = str(path).replace("'", "''")
        connection.execute(f"COPY artifact TO '{escaped}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# HTTP clients
# ---------------------------------------------------------------------------


def _get_json(
    session: requests.Session,
    url: str,
    *,
    params: dict[str, Any] | list[tuple[str, Any]] | None = None,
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
    raise PublicContextError(f"Public API request failed after {attempts} attempts: {url}") from (
        last_error
    )


def _socrata_where(spec: dict[str, Any], moment: datetime) -> str:
    clauses = [f"({spec['where']})"] if spec.get("where") else []
    date_field = spec.get("date_field")
    if date_field:
        upper = moment.strftime("%Y-%m-%dT%H:%M:%S")
        clauses.append(f"{date_field} < '{upper}'")
        if spec.get("lookback_days"):
            lower = (moment - timedelta(days=int(spec["lookback_days"]))).strftime(
                "%Y-%m-%dT00:00:00"
            )
            clauses.append(f"{date_field} >= '{lower}'")
    return " AND ".join(clauses)


def extract_socrata(
    session: requests.Session, spec: dict[str, Any], moment: datetime
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Page a Socrata resource with a stable order and fail closed on truncation."""

    url = f"https://{spec['domain']}/resource/{spec['dataset_id']}.json"
    where = _socrata_where(spec, moment)
    count_params = {"$select": "count(*) AS row_count"}
    if where:
        count_params["$where"] = where

    def count() -> int:
        payload = _get_json(session, url, params=count_params)
        try:
            return int(payload[0]["row_count"])
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            raise PublicContextError(f"Unexpected count response for {spec['dataset_id']}") from exc

    before = count()
    max_rows = int(spec.get("max_rows", 500_000))
    if before > max_rows:
        raise PublicContextError(
            f"{spec['dataset_id']} returned {before} rows, above max_rows={max_rows}; "
            "narrow the filter or raise the limit deliberately"
        )
    page_size = int(spec.get("page_size", 50_000))
    rows: list[dict[str, Any]] = []
    offset = 0
    while offset < before:
        params = {
            "$select": ",".join(spec["select"]),
            "$order": spec["order"],
            "$limit": str(page_size),
            "$offset": str(offset),
        }
        if where:
            params["$where"] = where
        page = _get_json(session, url, params=params)
        if not isinstance(page, list):
            raise PublicContextError(f"Unexpected page response for {spec['dataset_id']}")
        rows.extend(page)
        if len(page) < page_size:
            break
        offset += page_size
    after = count()
    if not before == len(rows) == after:
        raise PublicContextError(
            f"{spec['dataset_id']} changed or was truncated during extract; "
            f"before={before}, actual={len(rows)}, after={after}"
        )
    request = {"url": url, "where": where, "order": spec["order"], "select": spec["select"]}
    return rows, {"request": request, "expected_row_count": before}


def extract_federal_register(
    session: requests.Session, spec: dict[str, Any], moment: datetime
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Query each configured term and de-duplicate documents by document number."""

    since = (moment - timedelta(days=int(spec["lookback_days"]))).date().isoformat()
    fields = (
        "abstract",
        "action",
        "agencies",
        "comments_close_on",
        "document_number",
        "effective_on",
        "html_url",
        "publication_date",
        "title",
        "type",
    )
    documents: dict[str, dict[str, Any]] = {}
    term_stats: dict[str, dict[str, Any]] = {}
    for term in spec["terms"]:
        pages_read = 0
        total_count = 0
        matched_ids: list[str] = []
        page = 1
        while page <= int(spec.get("max_pages_per_term", 5)):
            params: list[tuple[str, Any]] = [
                ("conditions[term]", term),
                ("conditions[publication_date][gte]", since),
                ("conditions[publication_date][lte]", moment.date().isoformat()),
                ("order", "newest"),
                ("per_page", str(spec.get("per_page", 100))),
                ("page", str(page)),
            ]
            params.extend(("conditions[type][]", value) for value in spec["document_types"])
            params.extend(("fields[]", field) for field in fields)
            payload = _get_json(session, spec["base_url"], params=params)
            if not isinstance(payload, dict):
                raise PublicContextError("Unexpected Federal Register response")
            pages_read += 1
            total_count = int(payload.get("count") or 0)
            for document in payload.get("results") or []:
                number = _text(document.get("document_number"))
                if not number:
                    continue
                matched_ids.append(number)
                record = documents.setdefault(number, {**document, "matched_terms": []})
                if term not in record["matched_terms"]:
                    record["matched_terms"].append(term)
            total_pages = int(payload.get("total_pages") or 0)
            if not payload.get("next_page_url") or page >= total_pages:
                break
            page += 1
        term_stats[term] = {
            "reported_count": total_count,
            "pages_read": pages_read,
            "documents_returned": len(matched_ids),
            "truncated": len(matched_ids) < total_count,
        }
    rows = sorted(documents.values(), key=lambda item: item["document_number"])
    return rows, {
        "request": {"url": spec["base_url"], "since": since, "terms": spec["terms"]},
        "term_stats": term_stats,
    }


def extract_legistar(
    session: requests.Session, spec: dict[str, Any], moment: datetime, token: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read NYC Council matters whose titles mention restaurant-policy terms."""

    since = (moment - timedelta(days=int(spec["lookback_days"]))).strftime("%Y-%m-%dT00:00:00")
    term_filters = " or ".join(
        f"substringof('{term.replace(chr(39), chr(39) * 2)}',MatterTitle)"
        for term in spec["title_terms"]
    )
    odata_filter = f"MatterIntroDate ge datetime'{since}' and ({term_filters})"
    page_size = int(spec.get("page_size", 1000))
    rows: list[dict[str, Any]] = []
    skip = 0
    while True:
        params = {
            "token": token,
            "$filter": odata_filter,
            "$orderby": "MatterId",
            "$top": str(page_size),
            "$skip": str(skip),
        }
        page = _get_json(session, spec["base_url"], params=params)
        if not isinstance(page, list):
            raise PublicContextError("Unexpected Legistar response")
        rows.extend(page)
        if len(page) < page_size:
            break
        skip += page_size
    # The token is a credential: it is never written to the manifest.
    return rows, {"request": {"url": spec["base_url"], "filter": odata_filter}}


# ---------------------------------------------------------------------------
# Extract
# ---------------------------------------------------------------------------


def extract_public_context(
    *,
    output_root: Path,
    config: dict[str, Any] | None = None,
    app_token: str | None = None,
    legistar_token: str | None = None,
    only: set[str] | None = None,
    session: requests.Session | None = None,
    now: datetime | None = None,
) -> Path:
    """Atomically snapshot every configured public source into one hashed bundle."""

    config = config or load_config()
    moment = (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    run_id = moment.strftime("%Y%m%dT%H%M%SZ")
    parent = output_root / moment.strftime("%Y-%m-%d")
    final_dir = parent / run_id
    incomplete_dir = parent / f".{run_id}.incomplete"
    if final_dir.exists() or incomplete_dir.exists():
        raise FileExistsError(f"Public context snapshot already exists: {final_dir}")
    incomplete_dir.mkdir(parents=True)

    owned_session = session is None
    http = session or requests.Session()
    http.headers.update({"User-Agent": USER_AGENT})

    sources: dict[str, Any] = {}
    try:
        for name, spec in config["sources"].items():
            if only and name not in only:
                continue
            kind = spec["kind"]
            entry: dict[str, Any] = {
                "kind": kind,
                "title": spec.get("title"),
                "publisher": spec.get("publisher"),
                "landing_page": spec.get("landing_page"),
                "dataset_id": spec.get("dataset_id"),
                "required": bool(spec.get("required", True)),
            }
            if kind == "socrata":
                headers = {"X-App-Token": app_token} if app_token else {}
                http.headers.update(headers)
                rows, facts = extract_socrata(http, spec, moment)
                http.headers.pop("X-App-Token", None)
            elif kind == "federal_register":
                rows, facts = extract_federal_register(http, spec, moment)
            elif kind == "legistar":
                if not legistar_token:
                    entry.update(
                        status="skipped_missing_token",
                        note=f"Set {spec.get('token_env')} to enable this source",
                    )
                    sources[name] = entry
                    continue
                rows, facts = extract_legistar(http, spec, moment, legistar_token)
            else:
                raise PublicContextError(f"Unknown source kind for {name}: {kind}")
            path = incomplete_dir / f"{name}.json"
            _write_json(path, rows)
            entry.update(
                facts,
                status="loaded",
                file_name=path.name,
                sha256=sha256_file(path),
                size_bytes=path.stat().st_size,
                row_count=len(rows),
            )
            sources[name] = entry
        manifest = {
            "public_context_version": PUBLIC_CONTEXT_VERSION,
            "run_id": run_id,
            "extracted_at_utc": moment.isoformat(),
            "sources": sources,
        }
        _write_json(incomplete_dir / "source_manifest.json", manifest)
        incomplete_dir.rename(final_dir)
        return final_dir
    except Exception:
        shutil.rmtree(incomplete_dir, ignore_errors=True)
        raise
    finally:
        if owned_session:
            http.close()


def load_source_snapshot(snapshot_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    manifest_path = snapshot_dir / "source_manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PublicContextError(f"Cannot read source manifest: {manifest_path}") from exc
    if manifest.get("public_context_version") != PUBLIC_CONTEXT_VERSION:
        raise PublicContextError("Unsupported public context source version")
    if manifest.get("run_id") != snapshot_dir.name:
        raise PublicContextError("Public context directory does not match its manifest")
    payloads: dict[str, Any] = {}
    for name, facts in manifest.get("sources", {}).items():
        if facts.get("status") != "loaded":
            continue
        path = snapshot_dir / facts["file_name"]
        if not path.is_file() or sha256_file(path) != facts["sha256"]:
            raise PublicContextError(f"Source file integrity check failed: {name}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if len(payload) != facts["row_count"]:
            raise PublicContextError(f"Source row count does not match manifest: {name}")
        payloads[name] = payload
    return manifest, payloads


def latest_source_snapshot(root: Path) -> Path:
    candidates = sorted(path for path in root.glob("????-??-??/*") if path.is_dir())
    if not candidates:
        raise FileNotFoundError(f"No public context source snapshot found under {root}")
    return candidates[-1]


# ---------------------------------------------------------------------------
# Policy documents
# ---------------------------------------------------------------------------


def _term_hits(text: str, terms: list[str]) -> list[str]:
    lowered = text.lower()
    hits = []
    for term in terms:
        # Allow simple plurals ("surcharges", "permits") but not arbitrary suffixes.
        pattern = r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?:s|es)?(?![a-z0-9])"
        if re.search(pattern, lowered):
            hits.append(term)
    return hits


def classify_policy_text(
    title: str, summary: str | None, agency: str | None, config: dict[str, Any]
) -> dict[str, Any]:
    """Explainable keyword relevance: which topic and anchor terms matched, and where."""

    body = " ".join(part for part in (title, summary or "") if part)
    topics = sorted(
        topic for topic, terms in config["policy_topics"].items() if _term_hits(body, terms)
    )
    anchors = config["restaurant_anchor_terms"]
    title_anchors = _term_hits(title, anchors)
    summary_anchors = _term_hits(summary or "", anchors)
    anchor_terms = sorted(set(title_anchors) | set(summary_anchors))
    food_agency = bool(
        agency
        and re.search(
            r"health and mental hygiene|consumer and worker protection|food and drug|"
            r"food safety and inspection",
            agency.lower(),
        )
    )
    score = 3 * len(title_anchors) + len(summary_anchors) + len(topics) + (1 if food_agency else 0)
    if title_anchors:
        tier = "high"
    elif summary_anchors or (food_agency and topics):
        tier = "medium"
    elif topics:
        tier = "low"
    else:
        tier = "none"
    return {
        "topics": "|".join(topics) or None,
        "anchor_terms": "|".join(anchor_terms) or None,
        "relevance_score": score,
        "relevance_tier": tier,
        "is_restaurant_relevant": tier in {"high", "medium"},
    }


def _city_record_stage(title: str, notice_type: str | None) -> tuple[str, str]:
    upper = title.upper()
    notice = (notice_type or "").lower()
    if re.search(r"\bNOA\b|NOTICE OF ADOPTION|ADOPTED RULE|FINAL RULE", upper):
        return "notice_of_adoption", "adopted"
    if "REGULATORY AGENDA" in upper:
        return "regulatory_agenda", "planned"
    if re.search(r"\bNOH\b|NOTICE OF (PUBLIC )?HEARING|PROPOSED", upper) or "hearing" in notice:
        return "notice_of_hearing", "proposed"
    if re.search(r"EFFECTIVE DATE|EXTENSION|EXTENDED", upper):
        return "schedule_change", "schedule_change"
    return "notice", "notice"


def _legistar_stage(row: dict[str, Any]) -> str:
    status = (_text(row.get("MatterStatusName")) or "").lower()
    if _text(row.get("MatterEnactmentDate")) or status in {"enacted", "adopted", "approved"}:
        return "enacted"
    if status in {"filed", "withdrawn", "filed (end of session)"}:
        return "filed"
    if "committee" in status or status in {"laid over in committee", "introduced"}:
        return "in_committee"
    return status.replace(" ", "_") or "introduced"


def build_policy_documents(
    payloads: dict[str, Any], config: dict[str, Any], run_id: str
) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []

    for row in payloads.get("city_record_rules", []):
        record_id = _text(row.get("request_id"))
        title = _text(row.get("short_title"))
        if not record_id or not title:
            continue
        agency = _text(row.get("agency_name"))
        summary = _text(row.get("additional_description_1"))
        document_type, stage = _city_record_stage(
            title, _text(row.get("type_of_notice_description"))
        )
        documents.append(
            {
                "policy_id": f"city_record:{record_id}",
                "source": "city_record_rules",
                "source_record_id": record_id,
                "jurisdiction": "nyc",
                "agency": agency,
                "title": title,
                "summary": summary,
                "document_type": document_type,
                "policy_stage": stage,
                "published_date": _date(row.get("start_date")),
                "effective_date": None,
                "comment_deadline": None,
                "event_date": _date(row.get("event_date")),
                "url": f"https://a856-cityrecord.nyc.gov/RequestDetail/{record_id}",
                **classify_policy_text(title, summary, agency, config),
            }
        )

    fr_types = {"Rule": "final_rule", "Proposed Rule": "proposed_rule", "Notice": "notice"}
    fr_stages = {"Rule": "adopted", "Proposed Rule": "proposed", "Notice": "notice"}
    for row in payloads.get("federal_register", []):
        number = _text(row.get("document_number"))
        title = _text(row.get("title"))
        if not number or not title:
            continue
        agencies = [
            _text(item.get("name") or item.get("raw_name"))
            for item in row.get("agencies") or []
            if isinstance(item, dict)
        ]
        agency = "; ".join(name for name in agencies if name) or None
        summary = _text(row.get("abstract"))
        raw_type = _text(row.get("type")) or ""
        documents.append(
            {
                "policy_id": f"federal_register:{number}",
                "source": "federal_register",
                "source_record_id": number,
                "jurisdiction": "federal",
                "agency": agency,
                "title": title,
                "summary": summary,
                "document_type": fr_types.get(raw_type, raw_type.lower() or None),
                "policy_stage": fr_stages.get(raw_type, "notice"),
                "published_date": _date(row.get("publication_date")),
                "effective_date": _date(row.get("effective_on")),
                "comment_deadline": _date(row.get("comments_close_on")),
                "event_date": None,
                "url": _text(row.get("html_url")),
                **classify_policy_text(title, summary, agency, config),
            }
        )

    for row in payloads.get("nyc_council_legislation", []):
        matter_id = _text(row.get("MatterId"))
        title = _text(row.get("MatterTitle")) or _text(row.get("MatterName"))
        if not matter_id or not title:
            continue
        file_number = _text(row.get("MatterFile"))
        guid = _text(row.get("MatterGuid"))
        url = f"https://legistar.council.nyc.gov/LegislationDetail.aspx?ID={matter_id}"
        if guid:
            url += f"&GUID={guid}"
        documents.append(
            {
                "policy_id": f"nyc_council:{matter_id}",
                "source": "nyc_council_legislation",
                "source_record_id": file_number or matter_id,
                "jurisdiction": "nyc",
                "agency": _text(row.get("MatterBodyName")) or "New York City Council",
                "title": title,
                "summary": _text(row.get("MatterName")),
                "document_type": (_text(row.get("MatterTypeName")) or "matter").lower(),
                "policy_stage": _legistar_stage(row),
                "published_date": _date(row.get("MatterIntroDate")),
                "effective_date": _date(row.get("MatterEnactmentDate")),
                "comment_deadline": None,
                "event_date": _date(row.get("MatterAgendaDate")),
                "url": url,
                **classify_policy_text(
                    title, _text(row.get("MatterName")), "New York City Council", config
                ),
            }
        )

    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for document in sorted(
        documents,
        key=lambda item: (item["published_date"] or date.min, item["policy_id"]),
        reverse=True,
    ):
        if document["policy_id"] in seen:
            continue
        seen.add(document["policy_id"])
        unique.append({"run_id": run_id, **document})
    return unique


# ---------------------------------------------------------------------------
# 311 complaints
# ---------------------------------------------------------------------------


def complaint_category(complaint_type: str | None, descriptor: str | None) -> str:
    if complaint_type == "Food Poisoning":
        return "food_poisoning"
    return COMPLAINT_CATEGORIES.get(descriptor or "", "other")


def build_complaints(rows: list[dict[str, Any]], run_id: str) -> list[dict[str, Any]]:
    complaints: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        key = _text(row.get("unique_key"))
        created = _timestamp(row.get("created_date"))
        if not key or not created:
            raise PublicContextError("311 row is missing unique_key or created_date")
        if key in seen:
            raise PublicContextError(f"Duplicate 311 unique_key: {key}")
        seen.add(key)
        building, street = split_address(row.get("incident_address"))
        if not street:
            street = _text(row.get("street_name"))
        zipcode = (_alnum(row.get("incident_zip")) or "")[:5] or None
        complaint_type = _text(row.get("complaint_type"))
        descriptor = _text(row.get("descriptor"))
        complaints.append(
            {
                "run_id": run_id,
                "unique_key": key,
                "created_at": created,
                "closed_at": _timestamp(row.get("closed_date")),
                "created_month": created[:7],
                "complaint_type": complaint_type,
                "descriptor": descriptor,
                "complaint_category": complaint_category(complaint_type, descriptor),
                "location_type": _text(row.get("location_type")),
                "zipcode": zipcode,
                "borough": (_text(row.get("borough")) or "").title() or None,
                "bbl": _normalize_bbl(row.get("bbl")),
                "building": building,
                "street": normalize_street(street) or None,
                "address_key": address_key(building, street, zipcode),
                "latitude": _float(row.get("latitude")),
                "longitude": _float(row.get("longitude")),
                "status": _text(row.get("status")),
                "community_board": _text(row.get("community_board")),
                "council_district": _text(row.get("council_district")),
                "resolution_description": _text(row.get("resolution_description")),
            }
        )
    return complaints


def build_complaint_zip_month(
    complaints: list[dict[str, Any]], run_id: str
) -> list[dict[str, Any]]:
    counts = Counter(
        (item["zipcode"], item["created_month"], item["complaint_category"])
        for item in complaints
        if item["zipcode"]
    )
    return [
        {
            "run_id": run_id,
            "zipcode": zipcode,
            "created_month": month,
            "complaint_category": category,
            "complaint_count": count,
        }
        for (zipcode, month, category), count in sorted(counts.items())
    ]


def _restaurant_indexes(
    restaurants: list[dict[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    by_address: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_bbl: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for restaurant in restaurants:
        key = address_key(
            restaurant.get("building"), restaurant.get("street"), restaurant.get("zipcode")
        )
        if key:
            by_address[key].append(restaurant)
        bbl = _normalize_bbl(restaurant.get("bbl"))
        if bbl:
            by_bbl[bbl].append(restaurant)
    return by_address, by_bbl


def link_complaints_to_restaurants(
    complaints: list[dict[str, Any]],
    restaurants: list[dict[str, Any]],
    *,
    run_id: str,
    restaurant_snapshot_id: str,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Attribute a complaint to a CAMIS only when the address or BBL is unambiguous."""

    by_address, by_bbl = _restaurant_indexes(restaurants)
    links: list[dict[str, Any]] = []
    audit: Counter[str] = Counter()
    for complaint in complaints:
        candidates = by_address.get(complaint["address_key"] or "", [])
        method = "address_exact"
        if not candidates and complaint["bbl"]:
            candidates = by_bbl.get(complaint["bbl"], [])
            method = "bbl_unique"
        if not candidates:
            audit["unmatched"] += 1
            continue
        unique_camis = sorted({str(item["camis"]) for item in candidates})
        if len(unique_camis) > 1:
            audit[f"{method.split('_')[0]}_ambiguous"] += 1
            continue
        audit[method] += 1
        links.append(
            {
                "run_id": run_id,
                "restaurant_snapshot_id": restaurant_snapshot_id,
                "unique_key": complaint["unique_key"],
                "camis": unique_camis[0],
                "match_method": method,
                "review_status": "auto_accepted",
                "candidate_count": 1,
            }
        )
    return links, dict(sorted(audit.items()))


def build_restaurant_complaint_summary(
    complaints: list[dict[str, Any]],
    links: list[dict[str, Any]],
    *,
    run_id: str,
    restaurant_snapshot_id: str,
    as_of: date,
    window_days: int,
) -> list[dict[str, Any]]:
    by_key = {item["unique_key"]: item for item in complaints}
    recent_cutoff = as_of - timedelta(days=365)
    summary: dict[str, dict[str, Any]] = {}
    for link in links:
        complaint = by_key[link["unique_key"]]
        created = date.fromisoformat(complaint["created_at"][:10])
        row = summary.setdefault(
            link["camis"],
            {
                "run_id": run_id,
                "restaurant_snapshot_id": restaurant_snapshot_id,
                "camis": link["camis"],
                "as_of_date": as_of,
                "complaints_365d": 0,
                "food_poisoning_365d": 0,
                "pest_sanitation_365d": 0,
                "food_handling_365d": 0,
                "complaints_window": 0,
                "window_days": window_days,
                "last_complaint_date": None,
            },
        )
        row["complaints_window"] += 1
        if created >= recent_cutoff:
            row["complaints_365d"] += 1
            category = complaint["complaint_category"]
            if category in {"food_poisoning", "pest_sanitation", "food_handling"}:
                row[f"{category}_365d"] += 1
        if row["last_complaint_date"] is None or created > row["last_complaint_date"]:
            row["last_complaint_date"] = created
    return [summary[camis] for camis in sorted(summary)]


# ---------------------------------------------------------------------------
# Liquor licenses
# ---------------------------------------------------------------------------


def build_sla_licenses(
    rows: list[dict[str, Any]], config: dict[str, Any], run_id: str, as_of: date
) -> list[dict[str, Any]]:
    food_service = {value.lower() for value in config["sla_food_service_descriptions"]}
    licenses: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        license_id = _text(row.get("licensepermitid"))
        if not license_id:
            raise PublicContextError("SLA row is missing licensepermitid")
        if license_id in seen:
            continue
        seen.add(license_id)
        building, street = split_address(row.get("actualaddressofpremises"))
        zipcode = (_alnum(row.get("zipcode")) or "")[:5] or None
        description = _text(row.get("description"))
        expiration = _date(row.get("expirationdate"))
        effective = _date(row.get("effectivedate"))
        county = (_text(row.get("premisescounty")) or "").upper()
        licenses.append(
            {
                "run_id": run_id,
                "license_id": license_id,
                "license_type": _text(row.get("type")),
                "license_class": _text(row.get("class")),
                "license_description": description,
                "is_food_service": bool(description and description.lower() in food_service),
                "legal_name": _text(row.get("legalname")),
                "dba": _text(row.get("dba")),
                "borough": NYC_COUNTY_TO_BOROUGH.get(county),
                "building": building,
                "street": normalize_street(street) or None,
                "zipcode": zipcode,
                "address_key": address_key(building, street, zipcode),
                "original_issue_date": _date(row.get("originalissuedate")),
                "last_issue_date": _date(row.get("lastissuedate")),
                "effective_date": effective,
                "expiration_date": expiration,
                "is_active_as_of_run": bool(
                    (expiration is None or expiration >= as_of)
                    and (effective is None or effective <= as_of)
                ),
            }
        )
    return licenses


def build_sla_zip_summary(
    licenses: list[dict[str, Any]], run_id: str, as_of: date
) -> list[dict[str, Any]]:
    cutoff = as_of - timedelta(days=365)
    summary: dict[tuple[str, str | None], dict[str, Any]] = {}
    for item in licenses:
        if not item["is_food_service"] or not item["is_active_as_of_run"] or not item["zipcode"]:
            continue
        key = (item["zipcode"], item["borough"])
        row = summary.setdefault(
            key,
            {
                "run_id": run_id,
                "zipcode": item["zipcode"],
                "borough": item["borough"],
                "active_food_service_licenses": 0,
                "new_food_service_licenses_365d": 0,
            },
        )
        row["active_food_service_licenses"] += 1
        issued = item["original_issue_date"]
        if issued and issued >= cutoff:
            row["new_food_service_licenses_365d"] += 1
    return [summary[key] for key in sorted(summary, key=lambda item: (item[0], item[1] or ""))]


def match_licenses_to_restaurants(
    licenses: list[dict[str, Any]],
    restaurants: list[dict[str, Any]],
    *,
    run_id: str,
    restaurant_snapshot_id: str,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Match food-service licenses on exact address, then confirm with the trade name."""

    by_address, _ = _restaurant_indexes(restaurants)
    matches: list[dict[str, Any]] = []
    audit: Counter[str] = Counter()
    for item in licenses:
        if not item["is_food_service"] or not item["is_active_as_of_run"]:
            continue
        candidates = by_address.get(item["address_key"] or "", [])
        if not candidates:
            audit["unmatched"] += 1
            continue
        scored = sorted(
            (
                max(
                    _name_score(restaurant.get("dba"), item["dba"]),
                    _name_score(restaurant.get("dba"), item["legal_name"]),
                ),
                str(restaurant["camis"]),
            )
            for restaurant in candidates
        )
        best_score, best_camis = scored[-1]
        runner_up = scored[-2][0] if len(scored) > 1 else 0.0
        if len(scored) == 1:
            status = "auto_accepted" if best_score >= 0.5 else "needs_review"
        else:
            status = (
                "auto_accepted"
                if best_score >= 0.8 and best_score - runner_up >= 0.1
                else "needs_review"
            )
        audit[status] += 1
        matches.append(
            {
                "run_id": run_id,
                "restaurant_snapshot_id": restaurant_snapshot_id,
                "license_id": item["license_id"],
                "camis": best_camis,
                "match_method": "address_exact_name_confirmed",
                "name_score": best_score,
                "candidate_count": len(scored),
                "review_status": status,
            }
        )
    return matches, dict(sorted(audit.items()))


# ---------------------------------------------------------------------------
# Taxable sales
# ---------------------------------------------------------------------------


def sales_tax_period(sales_tax_year: str, quarter: int) -> tuple[date, date]:
    """NYS sales-tax years start on March 1; quarter 4 is December through February."""

    match = re.match(r"^\s*(\d{4})", sales_tax_year or "")
    if not match or quarter not in {1, 2, 3, 4}:
        raise PublicContextError(f"Unrecognised sales tax period: {sales_tax_year} Q{quarter}")
    start_year = int(match.group(1))
    start_month = 3 + 3 * (quarter - 1)
    start = date(start_year + (start_month - 1) // 12, (start_month - 1) % 12 + 1, 1)
    end_month = start.month + 3
    end_year = start.year + (end_month - 1) // 12
    end = date(end_year, (end_month - 1) % 12 + 1, 1) - timedelta(days=1)
    return start, end


def build_taxable_sales(rows: list[dict[str, Any]], run_id: str) -> list[dict[str, Any]]:
    records: dict[tuple[str, str, date], dict[str, Any]] = {}
    for row in rows:
        jurisdiction = _text(row.get("jurisdiction"))
        naics = _text(row.get("naics_industry_group"))
        year = _text(row.get("sales_tax_year"))
        quarter = _int(row.get("sales_tax_quarter"))
        amount = _float(row.get("taxable_sales_and_purchases"))
        if not jurisdiction or not naics or not year or quarter is None:
            continue
        start, end = sales_tax_period(year, quarter)
        records[(jurisdiction, naics, start)] = {
            "run_id": run_id,
            "jurisdiction": jurisdiction,
            "naics_industry_group": naics,
            "industry_description": _text(row.get("description")),
            "sales_tax_year": year,
            "sales_tax_quarter": quarter,
            "selling_period": _text(row.get("selling_period")),
            "period_start": start,
            "period_end": end,
            "data_status": {"P": "preliminary", "F": "final"}.get(
                (_text(row.get("status")) or "").upper(), _text(row.get("status"))
            ),
            "taxable_sales": amount,
            "taxable_sales_prior_year": None,
            "yoy_change": None,
            "nyc_share_of_state": None,
        }
    for (jurisdiction, naics, start), record in records.items():
        prior = records.get((jurisdiction, naics, start.replace(year=start.year - 1)))
        if prior and prior["taxable_sales"] and record["taxable_sales"] is not None:
            record["taxable_sales_prior_year"] = prior["taxable_sales"]
            record["yoy_change"] = round(record["taxable_sales"] / prior["taxable_sales"] - 1, 6)
        if jurisdiction == "NY CITY":
            state = records.get(("NY STATE", naics, start))
            if state and state["taxable_sales"] and record["taxable_sales"] is not None:
                record["nyc_share_of_state"] = round(
                    record["taxable_sales"] / state["taxable_sales"], 6
                )
    return [records[key] for key in sorted(records, key=lambda item: (item[0], item[1], item[2]))]


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def _read_restaurants(transform_dir: Path) -> list[dict[str, Any]]:
    path = str(transform_dir / "restaurants.parquet").replace("'", "''")
    connection = duckdb.connect()
    try:
        return (
            connection.execute(
                f"""select camis, dba, building, street, zipcode, bbl
                    from read_parquet('{path}') order by camis"""
            )
            .df()
            .to_dict("records")
        )
    finally:
        connection.close()


def build_public_context(
    *,
    source_snapshot_dir: Path,
    output_root: Path,
    restaurant_transform_dir: Path | None = None,
    config: dict[str, Any] | None = None,
) -> PublicContextResult:
    """Validate one source bundle and write normalized, traceable Parquet artifacts."""

    config = config or load_config()
    manifest, payloads = load_source_snapshot(source_snapshot_dir)
    for name, spec in config["sources"].items():
        status = manifest["sources"].get(name, {}).get("status")
        if spec.get("required", True) and status != "loaded":
            raise PublicContextError(f"Required public source was not loaded: {name} ({status})")
    run_id = manifest["run_id"]
    as_of = date.fromisoformat(manifest["extracted_at_utc"][:10])
    final_dir = output_root / run_id
    incomplete_dir = output_root / f".{run_id}.incomplete"
    if final_dir.exists() or incomplete_dir.exists():
        raise FileExistsError(f"Public context build already exists: {final_dir}")
    incomplete_dir.mkdir(parents=True)

    restaurant_snapshot_id: str | None = None
    restaurants: list[dict[str, Any]] = []
    if restaurant_transform_dir is not None:
        validated = validate_transform_output(restaurant_transform_dir)
        restaurant_snapshot_id = validated.snapshot_id
        restaurants = _read_restaurants(restaurant_transform_dir)

    try:
        policies = build_policy_documents(payloads, config, run_id)
        complaints = build_complaints(payloads.get("food_complaints_311", []), run_id)
        complaint_zip_month = build_complaint_zip_month(complaints, run_id)
        licenses = build_sla_licenses(
            payloads.get("sla_active_licenses", []), config, run_id, as_of
        )
        sla_zip = build_sla_zip_summary(licenses, run_id, as_of)
        sales = build_taxable_sales(payloads.get("nys_taxable_sales", []), run_id)

        complaint_links: list[dict[str, Any]] = []
        complaint_summary: list[dict[str, Any]] = []
        license_matches: list[dict[str, Any]] = []
        complaint_audit: dict[str, int] = {}
        license_audit: dict[str, int] = {}
        if restaurant_snapshot_id is not None:
            complaint_links, complaint_audit = link_complaints_to_restaurants(
                complaints,
                restaurants,
                run_id=run_id,
                restaurant_snapshot_id=restaurant_snapshot_id,
            )
            complaint_summary = build_restaurant_complaint_summary(
                complaints,
                complaint_links,
                run_id=run_id,
                restaurant_snapshot_id=restaurant_snapshot_id,
                as_of=as_of,
                window_days=int(config["sources"]["food_complaints_311"].get("lookback_days", 730)),
            )
            license_matches, license_audit = match_licenses_to_restaurants(
                licenses,
                restaurants,
                run_id=run_id,
                restaurant_snapshot_id=restaurant_snapshot_id,
            )

        artifacts = {
            "policy_documents": (policies, POLICY_COLUMNS),
            "food_complaints_311": (complaints, COMPLAINT_COLUMNS),
            "food_complaints_zip_month": (complaint_zip_month, COMPLAINT_ZIP_MONTH_COLUMNS),
            "restaurant_311_complaint_links": (complaint_links, COMPLAINT_LINK_COLUMNS),
            "restaurant_311_summary": (complaint_summary, RESTAURANT_311_SUMMARY_COLUMNS),
            "sla_licenses": (licenses, SLA_COLUMNS),
            "sla_food_service_zip_summary": (sla_zip, SLA_ZIP_COLUMNS),
            "restaurant_liquor_license_matches": (license_matches, SLA_MATCH_COLUMNS),
            "restaurant_taxable_sales": (sales, SALES_COLUMNS),
        }
        files: dict[str, Any] = {}
        for name, (records, columns) in artifacts.items():
            path = incomplete_dir / f"{name}.parquet"
            _write_parquet(records, columns, path)
            files[name] = {
                "file_name": path.name,
                "sha256": sha256_file(path),
                "row_count": len(records),
            }

        relevant = [item for item in policies if item["is_restaurant_relevant"]]
        complaint_count = len(complaints)
        active_food_service = sum(
            1 for item in licenses if item["is_food_service"] and item["is_active_as_of_run"]
        )
        coverage: dict[str, float | int | None] = {
            "policy_documents": len(policies),
            "restaurant_relevant_policy_documents": len(relevant),
            "complaints_with_address_key": sum(1 for item in complaints if item["address_key"]),
            "complaints_linked_to_restaurant": len(complaint_links),
            "complaint_link_rate": (
                round(len(complaint_links) / complaint_count, 6) if complaint_count else None
            ),
            "active_food_service_licenses": active_food_service,
            "licenses_auto_accepted": sum(
                1 for item in license_matches if item["review_status"] == "auto_accepted"
            ),
            "license_match_rate": (
                round(
                    sum(1 for item in license_matches if item["review_status"] == "auto_accepted")
                    / active_food_service,
                    6,
                )
                if active_food_service and restaurant_snapshot_id
                else None
            ),
            "taxable_sales_quarters_nyc": sum(
                1 for item in sales if item["jurisdiction"] == "NY CITY"
            ),
        }
        source_status = {name: facts["status"] for name, facts in manifest["sources"].items()}
        output_manifest = {
            "public_context_version": PUBLIC_CONTEXT_VERSION,
            "run_id": run_id,
            "as_of_date": as_of.isoformat(),
            "source_snapshot_dir": str(source_snapshot_dir),
            "source_manifest_sha256": sha256_file(source_snapshot_dir / "source_manifest.json"),
            "restaurant_snapshot_id": restaurant_snapshot_id,
            "source_status": source_status,
            "artifacts": files,
            "coverage": coverage,
            "match_audit": {"complaints_311": complaint_audit, "sla_licenses": license_audit},
            "relevance_tiers": dict(Counter(item["relevance_tier"] for item in policies)),
        }
        _write_json(incomplete_dir / "public_context_manifest.json", output_manifest)
        incomplete_dir.rename(final_dir)
    except Exception:
        shutil.rmtree(incomplete_dir, ignore_errors=True)
        raise
    return PublicContextResult(
        run_id=run_id,
        source_snapshot_dir=source_snapshot_dir,
        output_dir=final_dir,
        restaurant_snapshot_id=restaurant_snapshot_id,
        source_status=source_status,
        counts={name: facts["row_count"] for name, facts in files.items()},
        coverage=coverage,
    )


def validate_public_context_output(output_dir: Path) -> dict[str, Any]:
    """Re-check every artifact hash and row count against the build manifest."""

    manifest = json.loads((output_dir / "public_context_manifest.json").read_text(encoding="utf-8"))
    connection = duckdb.connect()
    try:
        for name in ARTIFACTS:
            facts = manifest["artifacts"][name]
            path = output_dir / facts["file_name"]
            if sha256_file(path) != facts["sha256"]:
                raise PublicContextError(f"Artifact hash mismatch: {name}")
            escaped = str(path).replace("'", "''")
            rows = connection.execute(f"select count(*) from read_parquet('{escaped}')").fetchone()
            if int(rows[0]) != facts["row_count"]:
                raise PublicContextError(f"Artifact row count mismatch: {name}")
    finally:
        connection.close()
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--extract", action="store_true", help="Download a new source bundle")
    parser.add_argument(
        "--only",
        action="append",
        help="Extract only this source (repeatable); build still requires required sources",
    )
    parser.add_argument("--source-snapshot", type=Path)
    parser.add_argument("--restaurant-transform", type=Path)
    parser.add_argument(
        "--skip-restaurant-links",
        action="store_true",
        help="Build area/policy artifacts without a validated restaurant transform",
    )
    parser.add_argument(
        "--report", type=Path, default=PROJECT_ROOT / "reports" / "public_context_report.json"
    )
    args = parser.parse_args()
    settings = get_settings()
    raw_root = settings.project_root / "data" / "public_context" / "raw"
    staging_root = settings.project_root / "data" / "public_context" / "staging"
    source = args.source_snapshot
    if args.extract:
        source = extract_public_context(
            output_root=raw_root,
            app_token=settings.app_token,
            legistar_token=os.getenv("NYC_COUNCIL_LEGISTAR_TOKEN") or None,
            only=set(args.only) if args.only else None,
        )
    if source is None:
        source = latest_source_snapshot(raw_root)
    transform = args.restaurant_transform
    if transform is None and not args.skip_restaurant_links:
        try:
            transform = find_latest_transform_output(settings.staging_data_dir)
        except FileNotFoundError as exc:
            raise SystemExit(
                f"{exc}. Run the core pipeline first, or pass --skip-restaurant-links to "
                "build only the area and policy artifacts."
            ) from exc
    result = build_public_context(
        source_snapshot_dir=source,
        output_root=staging_root,
        restaurant_transform_dir=transform,
    )
    payload = result.as_json()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    _write_json(args.report, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
