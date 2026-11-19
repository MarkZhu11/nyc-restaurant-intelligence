from pathlib import Path

ROOT = Path(__file__).parents[1]
MIGRATION = ROOT / "supabase" / "migrations" / "20261115075019_create_comparison_serving_layer.sql"
OPTIMIZATION_MIGRATION = (
    ROOT / "supabase" / "migrations" / "20261115185021_optimize_comparison_serving_queries.sql"
)
HISTORY_OPTIMIZATION_MIGRATION = (
    ROOT / "supabase" / "migrations" / "20261116025454_optimize_comparison_history_scope.sql"
)
RISK_MIGRATION = (
    ROOT / "supabase" / "migrations" / "20261116173606_create_inspection_risk_analyzer.sql"
)
RISK_V2_MIGRATION = ROOT / "supabase" / "migrations" / "20261119180000_risk_rules_v2.sql"
EDGE_FUNCTION = ROOT / "supabase" / "functions" / "restaurant-comparison" / "index.ts"
FRONTEND_CONFIG = ROOT / "web" / "config.js"


def _migration_sql() -> str:
    return MIGRATION.read_text(encoding="utf-8").lower()


def test_serving_views_are_security_invoker_and_service_role_only() -> None:
    sql = _migration_sql()
    views = (
        "api_data_version",
        "api_restaurant_search",
        "api_restaurant_comparison",
        "api_restaurant_inspection_history",
        "api_restaurant_violation_patterns",
    )

    assert sql.count("with (security_invoker = true)") == len(views)
    for view in views:
        assert f"create or replace view public.{view}" in sql
        assert f"revoke all on table public.{view} from public, anon, authenticated" in sql
        assert f"grant select on table public.{view} to service_role" in sql


def test_metric_contract_uses_inspection_grain_and_current_versions() -> None:
    sql = _migration_sql()

    assert "status = 'full_analytics_ready'" in sql
    assert "count(*) filter (where i.critical_violation_count > 0)" in sql
    assert "count(distinct i.inspection_id) >= 2" in sql
    assert "data_version.data_as_of_date - latest.inspection_date" in sql
    assert "where recency_rank <= 5" in sql
    assert "median_household_income" not in sql


def test_serving_indexes_cover_search_history_and_violation_access_paths() -> None:
    sql = _migration_sql() + OPTIMIZATION_MIGRATION.read_text(encoding="utf-8").lower()

    assert "restaurants_snapshot_dba_search_idx" in sql
    assert "inspections_restaurant_history_idx" in sql
    assert "violations_inspection_cover_idx" in sql
    assert "include (score, grade, inspection_type" in sql


def test_comparison_optimization_scopes_aggregates_to_selected_restaurants() -> None:
    sql = OPTIMIZATION_MIGRATION.read_text(encoding="utf-8").lower()

    assert "left join lateral" in sql
    assert "i.camis = r.camis" in sql
    assert "matches.camis = r.camis" in sql
    assert "peer_bridge.nta_code = bridge.nta_code" in sql
    assert "minimal indexed restaurant picker contract" in sql


def test_history_optimization_uses_bounded_indexed_lateral_lookups() -> None:
    sql = HISTORY_OPTIMIZATION_MIGRATION.read_text(encoding="utf-8").lower()

    assert "with (security_invoker = true)" in sql
    assert "cross join lateral" in sql
    assert "limit 6" in sql
    assert "lead(score)" in sql
    assert "recency_rank <= 5" in sql
    assert "violation_by_inspection" not in sql
    assert "revoke all on table public.api_restaurant_inspection_history" in sql
    assert "grant select on table public.api_restaurant_inspection_history to service_role" in sql


def test_public_edge_function_keeps_service_credentials_server_side() -> None:
    source = EDGE_FUNCTION.read_text(encoding="utf-8")
    frontend = FRONTEND_CONFIG.read_text(encoding="utf-8")

    assert 'Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")' in source
    assert "SUPABASE_SERVICE_ROLE_KEY" not in frontend
    assert "service_role" not in frontend.lower()
    assert "camis.length < 2 || camis.length > 4" in source
    assert "Every CAMIS must contain exactly eight digits" in source
    assert 'response.headers.set("Server-Timing"' in source
    assert 'response.headers.set("X-Request-ID"' in source


def test_risk_profile_is_security_invoker_and_service_role_only() -> None:
    sql = RISK_MIGRATION.read_text(encoding="utf-8").lower()

    assert "create or replace view public.api_restaurant_risk_profile" in sql
    assert "with (security_invoker = true)" in sql
    assert "revoke all on table public.api_restaurant_risk_profile" in sql
    assert "from public, anon, authenticated" in sql
    assert "grant select on table public.api_restaurant_risk_profile to service_role" in sql


def test_risk_rules_normalize_only_available_evidence_and_remain_non_predictive() -> None:
    sql = RISK_MIGRATION.read_text(encoding="utf-8").lower()

    assert "when latest_score <= 13 then 0" in sql
    assert "when recent_score_change > 0 then 10" in sql
    assert "when critical_inspection_count = 2 then 13" in sql
    assert "least(repeated_violation_code_count, 3) * 5" in sql
    assert "round(historical_non_a_rate * 10)::integer" in sql
    assert "when days_since_last_inspection <= 365 then 2" in sql
    assert "peer_restaurant_count < 5" in sql
    assert "round(raw_risk_points * 100.0 / available_weight)" in sql
    assert "false as is_predictive" in sql
    assert "'risk_rules_v1_2026_11'::text" in sql


def test_risk_peer_group_excludes_the_target_restaurant() -> None:
    sql = RISK_MIGRATION.read_text(encoding="utf-8").lower()

    assert "peer_restaurant.camis <> comparison.camis" in sql
    assert "peer_bridge.nta_code = comparison.nta_code" in sql
    assert "peer_restaurant.cuisine_description = comparison.cuisine_description" in sql


def test_edge_function_validates_and_serves_one_risk_profile() -> None:
    source = EDGE_FUNCTION.read_text(encoding="utf-8")

    assert 'if (action === "risk")' in source
    assert "camis.length !== 1" in source
    assert "Risk analysis requires one eight-digit CAMIS" in source
    assert 'fetchView("api_restaurant_risk_profile"' in source
    assert 'event: "restaurant_intelligence_request"' in source
    assert "components: riskComponents(profile)" in source
    assert "Array.isArray(profile.risk_components)" in source


def test_edge_function_serves_customer_report_profile_contract() -> None:
    source = EDGE_FUNCTION.read_text(encoding="utf-8")

    assert 'if (action === "profile")' in source
    assert "Restaurant profile requires one eight-digit CAMIS" in source
    assert 'fetchView("api_restaurant_comparison"' in source
    assert 'fetchView("api_restaurant_risk_profile"' in source
    assert 'fetchView("api_restaurant_inspection_history"' in source
    assert 'fetchView("api_restaurant_violation_patterns"' in source
    assert "riskProfile," in source
    assert "components: riskComponents(riskProfile)" in source


def test_risk_rules_v2_replaces_unsupported_v1_components() -> None:
    sql = RISK_V2_MIGRATION.read_text(encoding="utf-8").lower()

    assert "create view public.api_restaurant_risk_profile" in sql
    assert "with (security_invoker = true)" in sql
    assert "grant select on table public.api_restaurant_risk_profile to service_role" in sql
    assert "revoke all on table public.api_restaurant_risk_profile" in sql
    assert "'risk_rules_v2_2026_11'::text" in sql
    assert "false as is_predictive" in sql
    # Latest score comes from the latest *scored* inspection.
    assert "comparison.latest_scored_score as latest_score" in sql
    # Components without back-test support are context only, never scored.
    for removed in ("score_trend_points", "inspection_recency_points", "peer_benchmark_points"):
        assert removed not in sql
    assert "when evidence_confidence = 'limited' then 'insufficient_evidence'" in sql
    assert "'maxpoints', 45" in sql and "'maxpoints', 25" in sql
    assert "'maxpoints', 20" in sql and "'maxpoints', 10" in sql
