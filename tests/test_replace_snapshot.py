"""Replace-snapshot mode: table coverage on the real migrations, guards and step order.

Database tests run every Supabase migration on a throwaway database: an embedded PostgreSQL
(``pgserver``) or, when set, the server at ``TEST_DATABASE_URL``.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from src import replace_snapshot as rs

psycopg = pytest.importorskip("psycopg")

ROOT = Path(__file__).parents[1]
OLD, NEW = "20261104T160158Z", "20261210T120000Z"


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    base = os.environ.get("TEST_DATABASE_URL")
    if not base:
        pgserver = pytest.importorskip("pgserver")
        server = pgserver.get_server(str(tmp_path_factory.mktemp("pg")), cleanup_mode="stop")
        base = server.get_uri()
    name = f"replace_{uuid.uuid4().hex[:8]}"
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
            for migration in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
                connection.execute(migration.read_text(encoding="utf-8"))
        yield uri
    finally:
        with psycopg.connect(base, autocommit=True) as admin:
            admin.execute(f'drop database if exists "{name}" with (force)')


def _seed_snapshot(uri: str, snapshot_id: str) -> None:
    with psycopg.connect(uri) as connection:
        connection.execute(
            "insert into public.loaded_snapshots (snapshot_id, source_sha256, transform_version, "
            "transform_fingerprint, transform_manifest_sha256, restaurants_rows, "
            "inspections_rows, violations_rows) values (%s, %s, 1, %s, %s, 0, 0, 0)",
            (snapshot_id, "a" * 64, uuid.uuid4().hex * 2, "c" * 64),
        )


def _plan(rows: int = 100) -> rs.Plan:
    return rs.Plan(
        snapshot_id=NEW,
        core_rows={"restaurants": rows, "inspections": rows, "violations": rows},
        enrichment_dir=Path("enrichment"),
        enrichment_id="20261210T130000Z",
        complaints_build=None,
        complaints_raw=None,
    )


def test_replace_tables_cover_every_table_that_references_the_snapshot(database: str) -> None:
    with psycopg.connect(database) as connection:
        reachable = {
            row[0]
            for row in connection.execute(
                """
                with recursive dep(child, parent) as (
                    select conrelid::regclass::text, confrelid::regclass::text
                    from pg_constraint where contype = 'f'
                ), reach(t) as (
                    values ('restaurants'), ('loaded_snapshots')
                    union select d.child from dep d join reach r on d.parent = r.t
                )
                select t from reach
                """
            )
        }
    listed = {name.removeprefix("public.") for name in rs.REPLACE_TABLES}
    assert reachable <= listed, f"add to REPLACE_TABLES: {sorted(reachable - listed)}"


def test_clear_truncates_everything_listed_in_one_statement(database: str) -> None:
    _seed_snapshot(database, OLD)
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        state = rs.read_state(cursor)
        assert state.loaded_snapshots == [OLD]
        assert state.missing_tables == []
        with pytest.raises(rs.ReplaceSnapshotError):
            rs.clear_tables(cursor, ["something else"])
        connection.rollback()
        cleared = rs.clear_tables(cursor, [OLD])
        connection.commit()
    assert cleared == list(rs.REPLACE_TABLES)
    with psycopg.connect(database) as connection:
        assert connection.execute("select count(*) from public.loaded_snapshots").fetchone() == (0,)


def test_check_swap_guards() -> None:
    state = rs.DatabaseState([OLD], 400, {}, {"restaurants": 1})
    rs.check_swap(state, _plan(), OLD, resume=False)
    with pytest.raises(rs.ReplaceSnapshotError, match="--confirm-replace"):
        rs.check_swap(state, _plan(), None, resume=False)
    with pytest.raises(rs.ReplaceSnapshotError, match="already loaded"):
        rs.check_swap(rs.DatabaseState([NEW], 1, {}, {}), _plan(), NEW, resume=False)
    with pytest.raises(rs.ReplaceSnapshotError, match="older"):
        rs.check_swap(rs.DatabaseState(["20991231T000000Z"], 1, {}, {}), _plan(), "x", resume=False)
    rs.check_swap(rs.DatabaseState([], 1, {}, {}), _plan(), None, resume=True)
    rs.check_swap(rs.DatabaseState([NEW], 1, {}, {}), _plan(), None, resume=True)
    with pytest.raises(rs.ReplaceSnapshotError, match="--resume"):
        rs.check_swap(state, _plan(), None, resume=True)


def test_projection_scales_cleared_space_by_row_growth() -> None:
    mb = 2**20
    state = rs.DatabaseState(
        [OLD],
        415 * mb,
        {"public.violations": 300 * mb, "public.restaurants": 100 * mb},
        {"restaurants": 100, "inspections": 100, "violations": 100},
    )
    assert rs.project_bytes(state, _plan(110)) == 15 * mb + 440 * mb
    assert rs.project_bytes(state, _plan(90)) == 415 * mb  # never assumes it shrinks


class _Steps:
    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[str] = []
        self.fail_on = fail_on

    def _step(self, name: str):
        def run(*args, **kwargs):
            self.calls.append(name)
            if name == self.fail_on:
                raise RuntimeError("network down")
            return {"step": name}

        return run

    def steps(self) -> rs.Steps:
        return rs.Steps(
            self._step("core"),
            self._step("enrichment"),
            self._step("complaints"),
            self._step("marts"),
        )


def test_dry_run_changes_nothing(database: str) -> None:
    _seed_snapshot(database, "20261105T000000Z")
    recorder = _Steps()
    # Confirmation is checked even on a dry run, so a wrong id fails before anything else.
    with pytest.raises(rs.ReplaceSnapshotError, match="--confirm-replace"):
        rs.replace_snapshot(
            Path("transform"),
            _plan(),
            database_url=database,
            confirm=None,
            dry_run=True,
            connect=psycopg.connect,
            steps=recorder.steps(),
            log=lambda _: None,
        )
    report = rs.replace_snapshot(
        Path("transform"),
        _plan(),
        database_url=database,
        confirm="20261105T000000Z",
        dry_run=True,
        connect=psycopg.connect,
        steps=recorder.steps(),
        log=lambda _: None,
    )
    assert report["dry_run"] is True
    assert recorder.calls == []
    with psycopg.connect(database) as connection:
        assert connection.execute("select count(*) from public.loaded_snapshots").fetchone() == (1,)


def test_swap_clears_then_loads_in_order_and_resume_hint_on_failure(database: str) -> None:
    with psycopg.connect(database) as connection:
        current = [r[0] for r in connection.execute("select snapshot_id from loaded_snapshots")]
    if not current:
        _seed_snapshot(database, "20261105T000000Z")
        current = ["20261105T000000Z"]
    recorder = _Steps(fail_on="enrichment")
    with pytest.raises(rs.ReplaceSnapshotError, match="--resume"):
        rs.replace_snapshot(
            Path("transform"),
            _plan(),
            database_url=database,
            confirm=current[0],
            connect=psycopg.connect,
            steps=recorder.steps(),
            log=lambda _: None,
        )
    assert recorder.calls == ["core", "enrichment"]
    # Core was faked, so nothing is loaded: --resume skips clearing and runs every loader.
    recorder = _Steps()
    report = rs.replace_snapshot(
        Path("transform"),
        _plan(),
        database_url=database,
        confirm=None,
        resume=True,
        connect=psycopg.connect,
        steps=recorder.steps(),
        log=lambda _: None,
    )
    assert recorder.calls == ["core", "enrichment", "marts"]
    assert "cleared_tables" not in report and report["database_mb_after"] > 0


def test_limit_stops_before_anything_changes(database: str) -> None:
    with pytest.raises(rs.ReplaceSnapshotError, match="over the"):
        rs.replace_snapshot(
            Path("transform"),
            _plan(),
            database_url=database,
            confirm=None,
            resume=True,
            limit_bytes=1,
            connect=psycopg.connect,
            steps=_Steps().steps(),
            log=lambda _: None,
        )
