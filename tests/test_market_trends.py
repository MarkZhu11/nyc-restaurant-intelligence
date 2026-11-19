import hashlib
import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest

import src.market_trends as market_trends
from src.market_trends import (
    DEFAULT_BENCHMARK_PATH,
    DEFAULT_PROFILE,
    build_trend_card,
    calculate_trend_snapshots,
    load_dining_out_evidence,
    load_market_trend_config,
    persist_market_trend_run,
    run_feasibility_benchmark,
    validate_trend_card,
)
from src.snapshot import sha256_file


def _observation(identifier: str, nta_code: str, observed_at: date) -> dict[str, object]:
    return {
        "observation_id": hashlib.sha256(identifier.encode("utf-8")).hexdigest(),
        "signal_type": "supply_license_issued",
        "entity_type": "outdoor_dining_license",
        "entity_key": identifier,
        "entity_name": f"Test {identifier}",
        "restaurant_snapshot_id": None,
        "restaurant_camis": None,
        "enrichment_id": "test-enrichment",
        "geography_type": "NTA2020",
        "geography_id": nta_code,
        "observed_at": observed_at,
        "signal_value": 1.0,
        "source_document_id": "d" * 64,
        "extraction_method": "structured_field_parse_v1",
        "extraction_confidence": 1.0,
        "entity_match_confidence": 1.0,
        "geography_match_confidence": 1.0,
        "supporting_evidence_span": {"source_row_key": identifier},
    }


def _document() -> dict[str, object]:
    return {
        "document_id": "d" * 64,
        "source_name": "NYC Open Data",
        "source_type": "official_dataset_snapshot",
        "title": "Dining Out NYC Locations",
        "url": "https://data.cityofnewyork.us/example",
        "published_at": "2026-11-09T00:00:00+00:00",
        "fetched_at": "2026-11-10T03:10:04+00:00",
        "content_hash": "c" * 64,
        "summary": "Test official snapshot.",
        "reliability_tier": "A_official",
    }


def _trend_inputs() -> tuple[list[dict[str, object]], date]:
    as_of = date(2026, 11, 9)
    observations = [_observation("old-history", "MN0201", date(2026, 1, 1))]
    observations.extend(
        _observation(f"baseline-{index}", "MN0201", as_of - timedelta(days=31 + index))
        for index in range(60)
    )
    observations.extend(
        _observation(f"current-{index}", "MN0201", as_of - timedelta(days=index * 5))
        for index in range(5)
    )
    observations.append(_observation("sparse-current", "BK0001", as_of))
    return observations, as_of


def test_benchmark_shows_tfidf_improves_duplicate_recall_without_paid_api(
    monkeypatch,
) -> None:
    monkeypatch.delenv("MARKET_TREND_LLM_MODEL", raising=False)
    result = run_feasibility_benchmark(DEFAULT_BENCHMARK_PATH, config=load_market_trend_config())

    method_a = result["method_a_deterministic"]
    method_b = result["method_b_tfidf"]
    assert method_a["event_accuracy"] >= 0.9
    assert method_a["entity_precision"] >= 0.8
    assert method_b["duplicate_detection"]["recall"] > method_a["duplicate_detection"]["recall"]
    assert result["method_c_llm"]["status"] == "not_run"
    assert result["fixture"]["production_evidence"] is False


def test_trend_windows_stage_confidence_and_insufficient_evidence() -> None:
    observations, as_of = _trend_inputs()
    snapshots = calculate_trend_snapshots(
        observations,
        nta_lookup={
            "MN0201": {"nta_name": "SoHo-Little Italy-Hudson Square"},
            "BK0001": {"nta_name": "Sparse Test NTA"},
        },
        competition_inputs={
            "MN0201": {"outdoor_dining_penetration": 0.4},
            "BK0001": {"outdoor_dining_penetration": 0.1},
        },
        as_of=as_of,
        config=load_market_trend_config(),
        run_id="r" * 64,
    )
    by_nta = {snapshot["geography_id"]: snapshot for snapshot in snapshots}

    assert by_nta["MN0201"]["current_value"] == 5
    assert by_nta["MN0201"]["baseline_observation_count"] == 60
    assert by_nta["MN0201"]["baseline_value"] == 20
    assert by_nta["MN0201"]["growth"] == -0.75
    assert by_nta["MN0201"]["trend_stage"] == "license_supply_activity_declining"
    assert by_nta["MN0201"]["data_confidence"] == 1.0
    assert by_nta["MN0201"]["metric_confidence"] <= 0.75
    assert by_nta["MN0201"]["business_inference_confidence"] == 0.15
    assert by_nta["MN0201"]["market_opportunity_status"] == "insufficient_evidence"
    assert by_nta["MN0201"]["demand_momentum"] is None
    assert by_nta["BK0001"]["trend_stage"] == "insufficient_evidence"
    assert by_nta["BK0001"]["metric_confidence"] < 0.5


def test_insufficient_history_precedes_stage_assignment() -> None:
    as_of = date(2026, 11, 9)
    observations = [
        _observation(f"recent-{index}", "MN0201", as_of - timedelta(days=index))
        for index in range(10)
    ]
    snapshot = calculate_trend_snapshots(
        observations,
        nta_lookup={"MN0201": {"nta_name": "Test NTA"}},
        competition_inputs={"MN0201": {"outdoor_dining_penetration": 0.2}},
        as_of=as_of,
        config=load_market_trend_config(),
        run_id="r" * 64,
    )[0]

    assert snapshot["trend_stage"] == "insufficient_history"
    assert "required=180d" in snapshot["insufficient_reason"]


def test_card_is_stable_traceable_and_keeps_unknown_demand_null() -> None:
    observations, as_of = _trend_inputs()
    snapshot = calculate_trend_snapshots(
        observations,
        nta_lookup={
            "MN0201": {"nta_name": "SoHo-Little Italy-Hudson Square"},
            "BK0001": {"nta_name": "Sparse Test NTA"},
        },
        competition_inputs={
            "MN0201": {"outdoor_dining_penetration": 0.4},
            "BK0001": {"outdoor_dining_penetration": 0.1},
        },
        as_of=as_of,
        config=load_market_trend_config(),
        run_id="r" * 64,
    )[1]
    if snapshot["geography_id"] != "MN0201":
        snapshot = calculate_trend_snapshots(
            observations,
            nta_lookup={
                "MN0201": {"nta_name": "SoHo-Little Italy-Hudson Square"},
                "BK0001": {"nta_name": "Sparse Test NTA"},
            },
            competition_inputs={
                "MN0201": {"outdoor_dining_penetration": 0.4},
                "BK0001": {"outdoor_dining_penetration": 0.1},
            },
            as_of=as_of,
            config=load_market_trend_config(),
            run_id="r" * 64,
        )[0]
    card_one = build_trend_card(snapshot, document=_document(), profile=DEFAULT_PROFILE)
    card_two = build_trend_card(snapshot, document=_document(), profile=DEFAULT_PROFILE)

    assert card_one == card_two
    assert card_one["demand_momentum"] is None
    assert card_one["market_opportunity_status"] == "insufficient_evidence"
    assert card_one["business_inference_confidence"] <= 0.25
    assert "competition_pressure" not in card_one
    assert "active_license_density_percentile" in card_one
    assert card_one["evidence"][0]["content_hash"] == "c" * 64
    assert card_one["limitations"]
    validate_trend_card(card_one)

    bar_card = build_trend_card(
        snapshot,
        document=_document(),
        profile=replace(DEFAULT_PROFILE, profile_id="bar", business_type="bar"),
    )
    delivery_card = build_trend_card(
        snapshot,
        document=_document(),
        profile=replace(
            DEFAULT_PROFILE,
            profile_id="delivery",
            business_type="delivery_first",
            outdoor_dining_interest=False,
        ),
    )
    assert any("酒牌" in action for action in bar_card["recommended_actions"])
    assert any("配送" in action for action in delivery_card["recommended_actions"])
    assert bar_card["recommended_actions"] != delivery_card["recommended_actions"]

    serialized = json.dumps(card_one, ensure_ascii=False).casefold()
    for unsupported_claim in (
        "市场正在衰退。",
        "不建议进入",
        "the overall restaurant market is declining.",
    ):
        assert unsupported_claim not in serialized


def _write_parquet(path: Path, statement: str) -> None:
    connection = duckdb.connect()
    try:
        escaped = str(path).replace("'", "''")
        connection.execute(f"copy ({statement}) to '{escaped}' (format parquet)")
    finally:
        connection.close()


def test_ingestion_validates_hashes_and_normalizes_entity_geography(
    tmp_path: Path, monkeypatch
) -> None:
    raw_root = tmp_path / "raw"
    source_dir = raw_root / "2026-11-10" / "run-1"
    source_dir.mkdir(parents=True)
    raw_path = source_dir / "dining_out.json"
    raw_path.write_text('[{"location_id":"location-1"}]\n', encoding="utf-8")
    source_manifest = {
        "extracted_at_utc": "2026-11-10T03:10:04+00:00",
        "sources": {
            "dining_out": {
                "name": "Dining Out NYC Locations",
                "rows_updated_at": 1794231056,
            }
        },
        "files": {
            "dining_out": {
                "file_name": "dining_out.json",
                "row_count": 1,
                "sha256": sha256_file(raw_path),
            }
        },
    }
    source_manifest_path = source_dir / "source_manifest.json"
    source_manifest_path.write_text(
        json.dumps(source_manifest, sort_keys=True) + "\n", encoding="utf-8"
    )
    enrichment_dir = tmp_path / "enrichment"
    enrichment_dir.mkdir()
    _write_parquet(
        enrichment_dir / "dining_out_locations.parquet",
        """
        select
            'location-1'::varchar location_id,
            'Test Cafe'::varchar assumed_name,
            'Test Cafe LLC'::varchar business_legal_name,
            'Sidewalk'::varchar license_type,
            'Issued'::varchar license_status,
            '2026-11-06T10:00:00.000'::varchar license_issue_date,
            true is_active,
            'MN0201'::varchar nta_code,
            'source_code'::varchar nta_match_status,
            'run-1'::varchar enrichment_id
        """,
    )
    _write_parquet(
        enrichment_dir / "restaurant_dining_out_matches.parquet",
        """
        select
            'run-1'::varchar enrichment_id,
            'location-1'::varchar location_id,
            'snapshot-1'::varchar restaurant_snapshot_id,
            '50000001'::varchar camis,
            0.91::double match_score,
            'auto_accepted'::varchar review_status
        """,
    )
    _write_parquet(
        enrichment_dir / "ref_nta2020.parquet",
        """
        select
            'MN0201'::varchar nta_code,
            'Test NTA'::varchar nta_name,
            'Manhattan'::varchar borough
        """,
    )
    manifest = {
        "enrichment_id": "run-1",
        "source_snapshot": str(source_dir),
        "source_manifest_sha256": sha256_file(source_manifest_path),
    }
    monkeypatch.setattr(market_trends, "validate_enrichment_output", lambda _: manifest)

    document, observations, nta_lookup, as_of = load_dining_out_evidence(
        enrichment_dir, enrichment_raw_root=raw_root
    )

    assert document["content_hash"] == sha256_file(raw_path)
    assert len(observations) == 1
    assert observations[0]["restaurant_camis"] == "50000001"
    assert observations[0]["entity_match_confidence"] == 0.91
    assert observations[0]["geography_id"] == "MN0201"
    assert observations[0]["cuisine"] is None
    assert observations[0]["supporting_evidence_span"]["fields"]["license_status"] == "Issued"
    assert nta_lookup["MN0201"]["nta_name"] == "Test NTA"
    assert as_of == date(2026, 11, 9)


def test_local_persistence_is_idempotent(tmp_path: Path) -> None:
    observations, as_of = _trend_inputs()
    snapshots = calculate_trend_snapshots(
        observations,
        nta_lookup={
            "MN0201": {"nta_name": "SoHo-Little Italy-Hudson Square"},
            "BK0001": {"nta_name": "Sparse Test NTA"},
        },
        competition_inputs={
            "MN0201": {"outdoor_dining_penetration": 0.4},
            "BK0001": {"outdoor_dining_penetration": 0.1},
        },
        as_of=as_of,
        config=load_market_trend_config(),
        run_id="r" * 64,
    )
    cards = [
        build_trend_card(snapshot, document=_document(), profile=DEFAULT_PROFILE)
        for snapshot in snapshots
    ]

    database_path = tmp_path / "market_trends.duckdb"
    first = persist_market_trend_run(
        database_path,
        document=_document(),
        observations=observations,
        snapshots=snapshots,
        cards=cards,
    )
    second = persist_market_trend_run(
        database_path,
        document=_document(),
        observations=observations,
        snapshots=snapshots,
        cards=cards,
    )

    assert first == second
    assert first["source_documents"] == 1
    assert first["market_signal_observations"] == len(observations)
    assert first["trend_snapshots"] == len(snapshots)
    assert first["trend_cards"] == len(cards)


def test_market_trend_schema_and_migration_are_backend_only_and_in_sync() -> None:
    schema_path = Path("sql/050_create_market_trend_schema.sql")
    migration_path = Path("supabase/migrations/20261115062716_create_market_trend_mvp.sql")
    schema = schema_path.read_text(encoding="utf-8")

    assert migration_path.read_text(encoding="utf-8") == schema
    for table in (
        "source_documents",
        "market_signal_observations",
        "trend_snapshots",
        "trend_snapshot_evidence",
    ):
        assert f"alter table public.{table} enable row level security" in schema
        assert f"revoke all on table public.{table} from anon, authenticated" in schema

    validity_schema = Path("sql/051_refine_market_trend_validity.sql").read_text(encoding="utf-8")
    validity_migration = Path(
        "supabase/migrations/20261115073853_refine_market_trend_validity.sql"
    ).read_text(encoding="utf-8")
    assert validity_migration == validity_schema
    assert "active_license_density_percentile" in validity_schema
    assert "business_inference_confidence" in validity_schema
    assert "market_opportunity_status = 'insufficient_evidence'" in validity_schema


@pytest.mark.skipif(
    not any(Path("data/enrichment/staging").glob("*/enrichment_manifest.json")),
    reason="needs a local enrichment snapshot (data/ is not committed)",
)
def test_eight_reviewed_ntas_match_raw_counts_and_safe_card_contract() -> None:
    review = json.loads(
        Path("tests/fixtures/market_trends/nta_validity_review.json").read_text(encoding="utf-8")
    )
    settings = market_trends.get_settings()
    enrichment_dir = market_trends.find_latest_enrichment_output(
        settings.enrichment_staging_data_dir
    )
    document, observations, nta_lookup, as_of = load_dining_out_evidence(
        enrichment_dir,
        enrichment_raw_root=settings.enrichment_raw_data_dir,
        as_of=date.fromisoformat(review["as_of"]),
    )
    snapshots = calculate_trend_snapshots(
        observations,
        nta_lookup=nta_lookup,
        competition_inputs=market_trends._load_competition_inputs(enrichment_dir),
        as_of=as_of,
        config=load_market_trend_config(),
        run_id="v" * 64,
    )
    by_nta = {row["geography_id"]: row for row in snapshots}
    current_start, current_end = map(date.fromisoformat, review["current_window"])
    baseline_start, baseline_end = map(date.fromisoformat, review["baseline_window"])

    assert len(review["rows"]) == 8
    for reviewed in review["rows"]:
        nta_code = reviewed["nta_code"]
        raw_dates = [row["observed_at"] for row in observations if row["geography_id"] == nta_code]
        assert (
            sum(current_start <= value <= current_end for value in raw_dates)
            == reviewed["expected_current_count"]
        )
        assert (
            sum(baseline_start <= value <= baseline_end for value in raw_dates)
            == reviewed["expected_baseline_count"]
        )
        snapshot = by_nta[nta_code]
        assert snapshot["baseline_value"] == reviewed["expected_baseline_30d"]
        assert snapshot["trend_stage"] == reviewed["expected_stage"]
        card = build_trend_card(snapshot, document=document, profile=DEFAULT_PROFILE)
        assert card["market_opportunity_status"] == "insufficient_evidence"
        assert card["demand_momentum"] is None
        assert all(
            reviewed[key]
            for key in (
                "arithmetic_verified",
                "stage_rule_verified",
                "semantic_safety_verified",
            )
        )
