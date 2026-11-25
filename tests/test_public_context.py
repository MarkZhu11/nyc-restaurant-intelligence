from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from src.public_context import (
    PublicContextError,
    address_key,
    build_policy_documents,
    build_public_context,
    build_taxable_sales,
    classify_policy_text,
    extract_public_context,
    load_config,
    load_source_snapshot,
    match_licenses_to_restaurants,
    normalize_street,
    sales_tax_period,
    split_address,
    validate_public_context_output,
)

NOW = datetime(2026, 11, 22, 21, 0, tzinfo=UTC)

SLA_LICENSES = [
    {
        "licensepermitid": "0340-23-100001",
        "premisescounty": "New York",
        "type": "OP",
        "class": "0340",
        "description": "Restaurant",
        "legalname": "Heights Kitchen LLC",
        "dba": "Heights Kitchen",
        "actualaddressofpremises": "592 Fort Washington Ave",
        "zipcode": "10033",
        "originalissuedate": "2026-02-01T00:00:00.000",
        "effectivedate": "2026-02-01T00:00:00.000",
        "expirationdate": "2028-01-31T00:00:00.000",
    },
    {
        "licensepermitid": "0081-23-100002",
        "premisescounty": "Kings",
        "type": "A",
        "class": "0081",
        "description": "Grocery Store",
        "legalname": "Corner Market Inc",
        "actualaddressofpremises": "10 Bedford Avenue",
        "zipcode": "11211",
        "expirationdate": "2027-01-31T00:00:00.000",
    },
    {
        "licensepermitid": "0240-23-100003",
        "premisescounty": "Kings",
        "type": "RW",
        "class": "0240",
        "description": "Restaurant",
        "legalname": "Expired Bistro Corp",
        "actualaddressofpremises": "5 Old Street",
        "zipcode": "11211",
        "expirationdate": "2025-01-31T00:00:00.000",
    },
]
TAXABLE_SALES = [
    {
        "status": "P",
        "sales_tax_year": "2026 - 2027",
        "selling_period": "June - August",
        "sales_tax_quarter": "2",
        "jurisdiction": "NY CITY",
        "naics_industry_group": "7225",
        "description": "Restaurants and Other Eating Places",
        "taxable_sales_and_purchases": "7779505323",
    },
    {
        "status": "F",
        "sales_tax_year": "2025 - 2026",
        "selling_period": "June - August",
        "sales_tax_quarter": "2",
        "jurisdiction": "NY CITY",
        "naics_industry_group": "7225",
        "description": "Restaurants and Other Eating Places",
        "taxable_sales_and_purchases": "7400000000",
    },
    {
        "status": "P",
        "sales_tax_year": "2026 - 2027",
        "selling_period": "June - August",
        "sales_tax_quarter": "2",
        "jurisdiction": "NY STATE",
        "naics_industry_group": "7225",
        "description": "Restaurants and Other Eating Places",
        "taxable_sales_and_purchases": "14892986204",
    },
]
CITY_RECORD = [
    {
        "request_id": "20260616001",
        "start_date": "2026-06-16T00:00:00.000",
        "agency_name": "Consumer and Worker Protection",
        "type_of_notice_description": "Public Hearings",
        "short_title": "DCWP NOH Recordkeeping Requirements for Third-Party Food Delivery Services",
        "section_name": "Agency Rules",
        "event_date": "2026-07-20T00:00:00.000",
    },
    {
        "request_id": "20260320001",
        "start_date": "2026-03-20T00:00:00.000",
        "agency_name": "Consumer and Worker Protection",
        "type_of_notice_description": "Notice",
        "short_title": "DCWP NOA Rules Relating to Restaurant Surcharges",
        "section_name": "Agency Rules",
    },
    {
        "request_id": "20260929001",
        "start_date": "2026-10-05T00:00:00.000",
        "agency_name": "Health and Mental Hygiene",
        "type_of_notice_description": "Notice",
        "short_title": "Amendment of Rules Relating to Lead Dust",
        "section_name": "Agency Rules",
    },
]
FEDERAL_REGISTER = {
    "count": 2,
    "total_pages": 1,
    "next_page_url": None,
    "results": [
        {
            "document_number": "2026-11111",
            "title": "Food Labeling; Nutrition Labeling of Standard Menu Items in Restaurants",
            "type": "Proposed Rule",
            "abstract": "FDA proposes to amend menu labeling requirements.",
            "publication_date": "2026-09-01",
            "comments_close_on": "2026-11-30",
            "html_url": "https://www.federalregister.gov/documents/2026/09/01/2026-11111/x",
            "agencies": [{"name": "Food and Drug Administration", "raw_name": "FDA"}],
        },
        {
            "document_number": "2026-22222",
            "title": "Air Plan Approval; California",
            "type": "Rule",
            "abstract": "EPA revises the format for materials incorporated by reference.",
            "publication_date": "2026-11-06",
            "html_url": "https://www.federalregister.gov/documents/2026/11/06/2026-22222/y",
            "agencies": [{"name": "Environmental Protection Agency"}],
        },
    ],
}
LEGISTAR = [
    {
        "MatterId": 70001,
        "MatterGuid": "ABC-123",
        "MatterFile": "Int 0101-2026",
        "MatterName": "Outdoor dining program amendments",
        "MatterTitle": (
            "A Local Law to amend the administrative code, in relation to outdoor dining"
        ),
        "MatterTypeName": "Introduction",
        "MatterStatusName": "Committee",
        "MatterBodyName": "Committee on Consumer and Worker Protection",
        "MatterIntroDate": "2026-05-01T00:00:00",
    }
]
RESTAURANTS = [
    {
        "camis": "50000001",
        "dba": "HEIGHTS KITCHEN",
        "building": "592",
        "street": "FORT WASHINGTON AVENUE",
        "zipcode": "10033",
        "bbl": "1021800044",
    },
    {
        "camis": "50000002",
        "dba": "BEDFORD DINER",
        "building": "10",
        "street": "BEDFORD AVENUE",
        "zipcode": "11211",
        "bbl": "3000010001",
    },
    {
        "camis": "50000003",
        "dba": "STALL ONE",
        "building": "1",
        "street": "FOOD HALL PLAZA",
        "zipcode": "10001",
        "bbl": "1000990001",
    },
    {
        "camis": "50000004",
        "dba": "STALL TWO",
        "building": "1",
        "street": "FOOD HALL PLAZA",
        "zipcode": "10001",
        "bbl": "1000990001",
    },
]


class FakeResponse:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> Any:
        return self._payload


class FakeSession:
    """Routes requests by URL so extract runs offline and deterministically."""

    def __init__(self, datasets: dict[str, list[dict[str, Any]]]) -> None:
        self.headers: dict[str, str] = {}
        self.datasets = datasets
        self.calls: list[tuple[str, Any]] = []

    def get(self, url: str, params: Any = None, timeout: int | None = None) -> FakeResponse:
        self.calls.append((url, params))
        if "federalregister.gov" in url:
            return FakeResponse(FEDERAL_REGISTER)
        if "legistar.com" in url:
            return FakeResponse(LEGISTAR)
        dataset_id = url.rsplit("/", 1)[-1].removesuffix(".json")
        rows = self.datasets[dataset_id]
        if params.get("$select", "").startswith("count(*)"):
            return FakeResponse([{"row_count": str(len(rows))}])
        offset = int(params["$offset"])
        limit = int(params["$limit"])
        return FakeResponse(rows[offset : offset + limit])


def _datasets() -> dict[str, list[dict[str, Any]]]:
    return {
        "9s3h-dpkz": SLA_LICENSES,
        "ny73-2j3u": TAXABLE_SALES,
        "dg92-zbpx": CITY_RECORD,
    }


def _small_page_config() -> dict[str, Any]:
    config = load_config()
    config["sources"]["sla_active_licenses"]["page_size"] = 2
    return config


def test_address_normalization_aligns_dohmh_and_sla_spellings() -> None:
    assert normalize_street("Fort Washington Ave") == "FORT WASHINGTON AVENUE"
    assert normalize_street("W 4th St") == "WEST 4 STREET"
    assert split_address("592 FORT WASHINGTON AVE") == ("592", "FORT WASHINGTON AVE")
    assert split_address("37-10 Main St") == ("37-10", "MAIN ST")
    assert address_key("592", "FORT WASHINGTON AVENUE", "10033-1234") == address_key(
        "592", "Fort Washington Ave", "10033"
    )
    assert address_key(None, "MAIN STREET", "10001") is None


def test_policy_relevance_is_explainable_and_rejects_unrelated_rules() -> None:
    config = load_config()
    delivery = classify_policy_text(
        "DCWP NOH Recordkeeping Requirements for Third-Party Food Delivery Services",
        None,
        "Consumer and Worker Protection",
        config,
    )
    assert delivery["is_restaurant_relevant"] is True
    assert delivery["relevance_tier"] == "high"
    assert "delivery_and_apps" in delivery["topics"]
    assert "food delivery" in delivery["anchor_terms"]

    lead = classify_policy_text(
        "Amendment of Rules Relating to Lead Dust", None, "Health and Mental Hygiene", config
    )
    assert lead["is_restaurant_relevant"] is False
    assert lead["relevance_tier"] == "none"


def test_policy_documents_unify_city_record_federal_register_and_council() -> None:
    config = load_config()
    payloads = {
        "city_record_rules": CITY_RECORD,
        "federal_register": FEDERAL_REGISTER["results"],
        "nyc_council_legislation": LEGISTAR,
    }

    documents = build_policy_documents(payloads, config, "20261122T210000Z")
    by_id = {item["policy_id"]: item for item in documents}

    assert len(documents) == 6
    surcharge = by_id["city_record:20260320001"]
    assert surcharge["policy_stage"] == "adopted"
    assert surcharge["document_type"] == "notice_of_adoption"
    assert surcharge["url"].endswith("/RequestDetail/20260320001")
    assert "pricing_fees_disclosure" in surcharge["topics"]

    hearing = by_id["city_record:20260616001"]
    assert hearing["policy_stage"] == "proposed"
    assert hearing["event_date"] == date(2026, 7, 20)

    menu = by_id["federal_register:2026-11111"]
    assert menu["jurisdiction"] == "federal"
    assert menu["policy_stage"] == "proposed"
    assert menu["comment_deadline"] == date(2026, 11, 30)
    assert menu["is_restaurant_relevant"] is True
    assert by_id["federal_register:2026-22222"]["is_restaurant_relevant"] is False

    council = by_id["nyc_council:70001"]
    assert council["policy_stage"] == "in_committee"
    assert council["source_record_id"] == "Int 0101-2026"
    assert "outdoor_dining_sidewalk" in council["topics"]
    assert council["url"].endswith("ID=70001&GUID=ABC-123")
    # Newest first so the portal can render the list without re-sorting.
    assert documents[0]["published_date"] >= documents[-1]["published_date"]


def test_liquor_licenses_match_on_address_and_name_and_skip_non_food_service() -> None:
    from src.public_context import build_sla_licenses, build_sla_zip_summary

    config = load_config()
    licenses = build_sla_licenses(SLA_LICENSES, config, "run", date(2026, 11, 22))
    by_id = {item["license_id"]: item for item in licenses}
    assert by_id["0340-23-100001"]["is_food_service"] is True
    assert by_id["0340-23-100001"]["borough"] == "Manhattan"
    assert by_id["0081-23-100002"]["is_food_service"] is False
    assert by_id["0240-23-100003"]["is_active_as_of_run"] is False

    matches, audit = match_licenses_to_restaurants(
        licenses, RESTAURANTS, run_id="run", restaurant_snapshot_id="snap"
    )
    assert [(item["license_id"], item["camis"], item["review_status"]) for item in matches] == [
        ("0340-23-100001", "50000001", "auto_accepted")
    ]
    assert matches[0]["name_score"] == 1.0
    assert audit == {"auto_accepted": 1}

    zip_summary = build_sla_zip_summary(licenses, "run", date(2026, 11, 22))
    assert zip_summary == [
        {
            "run_id": "run",
            "zipcode": "10033",
            "borough": "Manhattan",
            "active_food_service_licenses": 1,
            "new_food_service_licenses_365d": 1,
        }
    ]


def test_sales_tax_periods_and_yoy_preserve_preliminary_status() -> None:
    assert sales_tax_period("2026 - 2027", 1) == (date(2026, 3, 1), date(2026, 5, 31))
    assert sales_tax_period("2026 - 2027", 2) == (date(2026, 6, 1), date(2026, 8, 31))
    assert sales_tax_period("2026 - 2027", 4) == (date(2026, 12, 1), date(2027, 2, 28))
    with pytest.raises(PublicContextError):
        sales_tax_period("unknown", 2)

    rows = build_taxable_sales(TAXABLE_SALES, "run")
    current = next(
        item
        for item in rows
        if item["jurisdiction"] == "NY CITY" and item["period_start"] == date(2026, 6, 1)
    )
    assert current["data_status"] == "preliminary"
    assert current["taxable_sales_prior_year"] == 7_400_000_000
    assert current["yoy_change"] == pytest.approx(7779505323 / 7.4e9 - 1, abs=1e-6)
    assert current["nyc_share_of_state"] == pytest.approx(7779505323 / 14892986204, abs=1e-6)


def test_extract_pages_hashes_and_skips_token_gated_council_source(tmp_path: Path) -> None:
    session = FakeSession(_datasets())

    snapshot = extract_public_context(
        output_root=tmp_path / "raw",
        config=_small_page_config(),
        session=session,  # type: ignore[arg-type]
        now=NOW,
    )

    manifest, payloads = load_source_snapshot(snapshot)
    assert snapshot.name == "20261122T210000Z"
    assert manifest["sources"]["nyc_council_legislation"]["status"] == "skipped_missing_token"
    assert manifest["sources"]["sla_active_licenses"]["row_count"] == 3
    assert len(payloads["sla_active_licenses"]) == 3
    assert len(payloads["federal_register"]) == 2
    license_pages = [
        params
        for url, params in session.calls
        if url.endswith("9s3h-dpkz.json") and "$offset" in params
    ]
    assert [params["$offset"] for params in license_pages] == ["0", "2"]
    assert (
        "premisescounty in('New York','Kings','Queens','Bronx','Richmond')"
        in (license_pages[0]["$where"])
    )
    rules_where = next(
        params["$where"]
        for url, params in session.calls
        if url.endswith("dg92-zbpx.json") and "$offset" in params
    )
    assert "start_date < '2026-11-22T21:00:00'" in rules_where
    assert "start_date >= '2023-11-23T00:00:00'" in rules_where
    assert not list((tmp_path / "raw").glob("*/.*.incomplete"))


def test_extract_includes_council_when_token_present_without_storing_it(tmp_path: Path) -> None:
    session = FakeSession(_datasets())

    snapshot = extract_public_context(
        output_root=tmp_path / "raw",
        legistar_token="secret-token",
        session=session,  # type: ignore[arg-type]
        now=NOW,
    )

    manifest_text = (snapshot / "source_manifest.json").read_text(encoding="utf-8")
    assert "secret-token" not in manifest_text
    manifest = json.loads(manifest_text)
    assert manifest["sources"]["nyc_council_legislation"]["status"] == "loaded"
    legistar_call = next(params for url, params in session.calls if "legistar" in url)
    assert legistar_call["token"] == "secret-token"
    assert "substringof('restaurant',MatterTitle)" in legistar_call["$filter"]


def test_extract_fails_closed_and_cleans_up_when_source_is_truncated(tmp_path: Path) -> None:
    class TruncatingSession(FakeSession):
        def get(self, url: str, params: Any = None, timeout: int | None = None) -> FakeResponse:
            response = super().get(url, params, timeout)
            if url.endswith("9s3h-dpkz.json") and "$offset" in params:
                return FakeResponse(response.json()[:1])
            return response

    with pytest.raises(PublicContextError, match="changed or was truncated"):
        extract_public_context(
            output_root=tmp_path / "raw",
            session=TruncatingSession(_datasets()),  # type: ignore[arg-type]
            now=NOW,
        )
    assert not any((tmp_path / "raw").rglob("*.json"))


def test_build_writes_verifiable_artifacts_and_detects_tampering(tmp_path: Path) -> None:
    snapshot = extract_public_context(
        output_root=tmp_path / "raw",
        session=FakeSession(_datasets()),  # type: ignore[arg-type]
        now=NOW,
    )

    result = build_public_context(source_snapshot_dir=snapshot, output_root=tmp_path / "staging")

    assert result.restaurant_snapshot_id is None
    assert result.counts["sla_licenses"] == 3
    assert result.counts["restaurant_liquor_license_matches"] == 0
    assert result.counts["policy_documents"] == 5
    assert result.coverage["restaurant_relevant_policy_documents"] == 3
    assert result.source_status["nyc_council_legislation"] == "skipped_missing_token"
    manifest = validate_public_context_output(result.output_dir)
    assert manifest["relevance_tiers"]["none"] == 2

    connection = duckdb.connect()
    try:
        path = str(result.output_dir / "policy_documents.parquet")
        stages = connection.execute(
            f"select policy_stage, count(*) from read_parquet('{path}') group by 1 order by 1"
        ).fetchall()
        published_type = connection.execute(
            f"select typeof(published_date) from read_parquet('{path}') limit 1"
        ).fetchone()[0]
    finally:
        connection.close()
    assert dict(stages) == {"adopted": 2, "notice": 1, "proposed": 2}
    assert published_type == "DATE"

    with pytest.raises(FileExistsError):
        build_public_context(source_snapshot_dir=snapshot, output_root=tmp_path / "staging")

    (snapshot / "sla_active_licenses.json").write_text("[]", encoding="utf-8")
    with pytest.raises(PublicContextError, match="integrity"):
        load_source_snapshot(snapshot)


def test_build_refuses_bundle_missing_a_required_source(tmp_path: Path) -> None:
    snapshot = extract_public_context(
        output_root=tmp_path / "raw",
        only={"city_record_rules"},
        session=FakeSession(_datasets()),  # type: ignore[arg-type]
        now=NOW,
    )

    with pytest.raises(PublicContextError, match="Required public source"):
        build_public_context(source_snapshot_dir=snapshot, output_root=tmp_path / "staging")
    assert not (tmp_path / "staging").exists() or not any((tmp_path / "staging").iterdir())


def test_build_links_licenses_with_a_validated_transform(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import src.public_context as public_context

    class Validated:
        snapshot_id = "20261104T160158Z"

    monkeypatch.setattr(public_context, "validate_transform_output", lambda path: Validated())
    monkeypatch.setattr(public_context, "_read_restaurants", lambda path: RESTAURANTS)
    snapshot = extract_public_context(
        output_root=tmp_path / "raw",
        session=FakeSession(_datasets()),  # type: ignore[arg-type]
        now=NOW,
    )

    result = build_public_context(
        source_snapshot_dir=snapshot,
        output_root=tmp_path / "staging",
        restaurant_transform_dir=tmp_path / "transform",
    )

    assert result.restaurant_snapshot_id == "20261104T160158Z"
    assert result.counts["restaurant_liquor_license_matches"] == 1
    assert result.coverage["license_match_rate"] == 1.0
    manifest = validate_public_context_output(result.output_dir)
    assert manifest["match_audit"]["sla_licenses"] == {"auto_accepted": 1}
