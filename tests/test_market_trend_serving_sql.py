from pathlib import Path


def test_serving_migration_enforces_private_raw_data_and_safe_card_gate() -> None:
    sql = Path("sql/052_create_market_trend_serving.sql").read_text(encoding="utf-8").lower()
    assert "create schema if not exists private_market_trends" in sql
    assert "with (security_invoker = true)" in sql
    assert "where published_at is not null" in sql
    assert "enable row level security" in sql
    assert "business_inference_confidence <= 0.25" in sql
    assert "market_opportunity_status = 'insufficient_evidence'" in sql


def test_follow_up_migration_restricts_browser_view_to_select() -> None:
    sql = Path("sql/053_restrict_market_trend_serving_view.sql").read_text(encoding="utf-8").lower()
    assert "revoke all" in sql
    assert "from public, anon, authenticated" in sql
    assert "grant select" in sql
    assert "grant insert" not in sql
    assert "grant update" not in sql
    assert "grant delete" not in sql


def test_weekly_platform_has_registry_history_and_security_invoker_views() -> None:
    sql = Path("sql/055_create_weekly_multi_trend_platform.sql").read_text(encoding="utf-8").lower()
    assert "trend_definitions" in sql
    assert "market_trend_weekly_runs" in sql
    assert "market_trend_catalog_api" in sql
    assert "market_trend_latest_api" in sql
    assert "market_trend_history_api" in sql
    assert "market_trend_evidence_api" in sql
    assert sql.count("security_invoker = true") == 4


def test_weekly_api_views_are_select_only() -> None:
    sql = Path("sql/056_restrict_weekly_trend_api_views.sql").read_text(encoding="utf-8").lower()
    assert sql.count("revoke all") == 4
    assert sql.count("grant select") == 4
    assert "grant insert" not in sql


def test_discovery_schema_is_backend_only_and_separates_scores() -> None:
    sql = (
        Path("supabase/migrations/20261116213647_create_trend_discovery_platform.sql")
        .read_text(encoding="utf-8")
        .lower()
    )
    for table in (
        "candidate_topics",
        "candidate_topic_aliases",
        "document_candidate_mentions",
        "business_event_clusters",
        "candidate_weekly_metrics",
        "trend_evaluations",
        "trend_promotion_log",
    ):
        assert table in sql
    assert "discovery_score" in sql
    assert "trend_confidence" in sql
    assert "enable row level security" in sql
    assert "revoke all" in sql
    assert "grant select" not in sql


def test_discovery_serving_views_are_security_invoker_and_select_only() -> None:
    sql = (
        Path("supabase/migrations/20261117022734_create_trend_discovery_serving.sql")
        .read_text(encoding="utf-8")
        .lower()
    )
    assert sql.count("security_invoker = true") == 2
    assert "trend_discovery_latest_api" in sql
    assert "trend_discovery_history_api" in sql
    assert "grant select" in sql
    assert "grant insert" not in sql
    assert "grant update" not in sql
    assert "grant delete" not in sql
