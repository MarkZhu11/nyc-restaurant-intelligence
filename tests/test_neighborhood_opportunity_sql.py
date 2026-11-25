"""Executable check of the Neighborhood Opportunity migration and publisher.

Runs every Supabase migration on an embedded PostgreSQL (``pgserver``), publishes a small
artifact, and reads it back as ``anon``. Skipped when ``pgserver`` is not installed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg = pytest.importorskip("psycopg")

from src.neighborhood_opportunity import build_report  # noqa: E402
from src.publish_neighborhood_opportunity import write_report  # noqa: E402
from tests.test_neighborhood_opportunity import _config, _inputs  # noqa: E402

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    server = pgserver.get_server(str(tmp_path_factory.mktemp("pg")), cleanup_mode="stop")
    with psycopg.connect(server.get_uri(), autocommit=True) as connection:
        for role in ("anon", "authenticated", "service_role"):
            connection.execute(
                f"do $$ begin create role {role}; exception when duplicate_object then null; end $$"
            )
        for migration in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
            connection.execute(migration.read_text(encoding="utf-8"))
    yield server.get_uri()


def test_publish_is_idempotent_and_readable_by_anon(database: str) -> None:
    report = build_report(_inputs(), _config(), datetime(2026, 11, 24, tzinfo=UTC))
    report = json.loads(json.dumps(report, default=str))
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        first = write_report(cursor, report)
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        second = write_report(cursor, report)
    assert not first.already_published and second.already_published
    assert first.run_id == second.run_id

    with psycopg.connect(database, autocommit=True) as connection:
        connection.execute("set role anon")
        ranking = connection.execute(
            "select nta_code, default_rank from public.neighborhood_opportunity_ranking_api "
            "order by default_rank"
        ).fetchall()
        assert [rank for _, rank in ranking] == list(range(1, 7))
        gaps = connection.execute(
            "select nta_code, cuisine from public.nta_cuisine_gap_api"
        ).fetchall()
        assert ("QN0101", "Thai") in gaps
        artifact = connection.execute(
            "select artifact from public.neighborhood_opportunity_latest_api"
        ).fetchone()[0]
        assert artifact["summary"]["nta_eligible"] == 6
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "delete from private_neighborhood_opportunity.runs where run_id = %s",
                (first.run_id,),
            )
