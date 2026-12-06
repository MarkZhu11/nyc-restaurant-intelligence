"""Executable checks of the trend news store and the merged violations key on Postgres.

Runs every Supabase migration on a throwaway database: an embedded PostgreSQL
(``pgserver``) or, when set, the server at ``TEST_DATABASE_URL`` (a fresh database is
created there and dropped afterwards). Skipped when neither is available.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

ROOT = Path(__file__).parents[1]


def _server_uri(tmp_path_factory: pytest.TempPathFactory) -> tuple[str, object | None]:
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url, None
    pgserver = pytest.importorskip("pgserver")
    server = pgserver.get_server(str(tmp_path_factory.mktemp("pg")), cleanup_mode="stop")
    return server.get_uri(), server


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    base, _server = _server_uri(tmp_path_factory)
    name = f"trend_news_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f'create database "{name}"')
    uri = psycopg.conninfo.make_conninfo(base, dbname=name)
    try:
        with psycopg.connect(uri, autocommit=True) as connection:
            for role in ("anon", "authenticated", "service_role"):
                connection.execute(
                    f"do $$ begin create role {role}; "
                    "exception when duplicate_object then null; end $$"
                )
            # As on Supabase, the service_role key bypasses row level security.
            connection.execute("alter role service_role bypassrls")
            for migration in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
                connection.execute(migration.read_text(encoding="utf-8"))
        yield uri
    finally:
        with psycopg.connect(base, autocommit=True) as admin:
            admin.execute(f'drop database if exists "{name}" with (force)')


def _row(article_id: str, **extra: object) -> dict[str, object]:
    return {
        "article_id": article_id,
        "title": f"Headline {article_id[:6]}",
        "publisher": "Eater NY",
        "url": f"https://example.com/{article_id[:6]}",
        "published_at": "2026-12-01T12:00:00+00:00",
        "source_feed": "eater_ny",
        "discover_topics": [],
        "watch_topics": [],
        **extra,
    }


def _ingest(cursor, run_id: str, rows: list[dict[str, object]], keep_days: int = 365) -> dict:
    cursor.execute("set local role service_role")
    cursor.execute(
        "select public.ingest_trend_news(%s, %s::jsonb, %s)",
        (run_id, json.dumps(rows), keep_days),
    )
    result = cursor.fetchone()[0]
    cursor.execute("reset role")
    return result


def test_ingest_inserts_merges_tags_and_prunes(database: str) -> None:
    a, b, old = "a" * 64, "b" * 64, "c" * 64
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        first = _ingest(
            cursor,
            "run1",
            [
                _row(a, discover_topics=["matcha bar"]),
                _row(b, watch_topics=["thai"]),
                _row(old, published_at="2020-01-01T00:00:00+00:00"),
            ],
        )
        assert first["inserted"] == 3
        assert first["pruned"] == 1  # older than the retention window
        second = _ingest(
            cursor,
            "run2",
            [_row(a, discover_topics=["dubai chocolate"], watch_topics=["dessert"])],
        )
        assert (second["inserted"], second["updated"], second["total"]) == (0, 1, 2)
        cursor.execute(
            "select discover_topics, watch_topics, first_seen_run, last_seen_run "
            "from public.trend_news_articles where article_id = %s",
            (a,),
        )
        assert cursor.fetchone() == (["dubai chocolate", "matcha bar"], ["dessert"], "run1", "run2")


def test_ingest_rejects_bad_input(database: str) -> None:
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        with pytest.raises(psycopg.errors.CheckViolation):
            _ingest(cursor, "run", [_row("not-a-hash")])
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        with pytest.raises(psycopg.errors.RaiseException):
            _ingest(cursor, "run", [], keep_days=3)
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        with pytest.raises(psycopg.errors.CheckViolation):
            _ingest(cursor, "run", [_row("d" * 64, url="javascript:alert(1)")])


def test_only_signed_in_users_read_and_only_service_role_writes(database: str) -> None:
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        _ingest(cursor, "run-rls", [_row("e" * 64)])
        connection.commit()

    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        cursor.execute("set local role authenticated")
        cursor.execute("select count(*) from public.trend_news_articles")
        assert cursor.fetchone()[0] >= 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cursor.execute("delete from public.trend_news_articles")

    for role in ("anon", "authenticated"):
        with psycopg.connect(database) as connection, connection.cursor() as cursor:
            cursor.execute(f"set local role {role}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cursor.execute("select public.ingest_trend_news('x', '[]'::jsonb, 30)")

    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        cursor.execute("set local role anon")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cursor.execute("select count(*) from public.trend_news_articles")


def test_violations_have_one_covering_candidate_key(database: str) -> None:
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        cursor.execute(
            "select indexname, indexdef from pg_indexes "
            "where schemaname = 'public' and tablename = 'violations'"
        )
        indexes = dict(cursor.fetchall())
    assert "violations_inspection_cover_idx" not in indexes
    definition = indexes["violations_candidate_key"]
    assert "UNIQUE" in definition
    assert "(snapshot_id, inspection_id, violation_code)" in definition
    assert "INCLUDE (critical_flag, violation_description)" in definition


def test_default_retention_is_a_rolling_three_months(database: str) -> None:
    from datetime import UTC, datetime, timedelta

    def day(days_ago: int) -> str:
        return (datetime.now(UTC) - timedelta(days=days_ago)).isoformat()

    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        cursor.execute("set local role service_role")
        cursor.execute(
            "select public.ingest_trend_news(%s, %s::jsonb)",
            (
                "run-retention",
                json.dumps(
                    [
                        _row("1" * 64, published_at=day(80)),
                        _row("2" * 64, published_at=day(100)),
                    ]
                ),
            ),
        )
        assert cursor.fetchone()[0]["inserted"] == 2
        cursor.execute(
            "select article_id from public.trend_news_articles where article_id in (%s, %s)",
            ("1" * 64, "2" * 64),
        )
        assert [row[0] for row in cursor.fetchall()] == ["1" * 64]
