from pathlib import Path

import pytest

from src.config import Settings
from src.publish_supabase import SupabasePublishError, validate_database_url

SCHEMA_SQL = Path("sql/030_create_supabase_schema.sql")
MIGRATION_GLOB = "*_create_restaurant_intelligence_schema.sql"


def test_supabase_settings_read_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_PROJECT_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://postgres@example:5432/postgres")

    settings = Settings()

    assert settings.supabase_project_url == "https://example.supabase.co"
    assert settings.supabase_publishable_key == "sb_publishable_example"
    assert settings.supabase_db_url == "postgresql://postgres@example:5432/postgres"


@pytest.mark.parametrize("value", [None, "", "https://example.com", "not-a-url"])
def test_validate_database_url_rejects_missing_or_non_postgres_values(value: str | None) -> None:
    with pytest.raises(SupabasePublishError) as error:
        validate_database_url(value)

    assert not value or value not in str(error.value)


def test_validate_database_url_accepts_postgres_schemes() -> None:
    for value in (
        "postgres://postgres@example:5432/postgres",
        "postgresql://postgres@example:5432/postgres?sslmode=require",
    ):
        assert validate_database_url(value) == value


def test_supabase_schema_is_secure_and_matches_core_tables() -> None:
    schema = SCHEMA_SQL.read_text(encoding="utf-8").lower()

    for table in ("restaurants", "inspections", "violations", "loaded_snapshots"):
        assert f"create table if not exists public.{table}" in schema
        assert f"alter table public.{table} enable row level security" in schema
        assert f"revoke all on table public.{table} from anon, authenticated" in schema

    assert "references public.restaurants (snapshot_id, camis)" in schema
    assert "references public.inspections (snapshot_id, inspection_id)" in schema


def test_supabase_migration_matches_documented_schema() -> None:
    migrations = list(Path("supabase/migrations").glob(MIGRATION_GLOB))

    assert len(migrations) == 1
    assert migrations[0].read_text(encoding="utf-8") == SCHEMA_SQL.read_text(encoding="utf-8")
