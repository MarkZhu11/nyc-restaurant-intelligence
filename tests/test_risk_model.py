"""Inspection Risk Model (XGBoost): as-of features, time-split evaluation, scores and SQL."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("xgboost")

from src import risk_model  # noqa: E402
from src.publish_risk_model import (  # noqa: E402
    RiskModelArtifactError,
    load_artifact,
    run_id_for,
    write_run,
)
from src.risk_model import read_parquet, write_parquet  # noqa: E402

ROOT = Path(__file__).parents[1]
SNAPSHOT = "20261104T160158Z"
ROUTINE = "Cycle Inspection / Initial Inspection"


def _write_snapshot(directory: Path, restaurants: int = 240) -> None:
    """A small synthetic snapshot where a hidden 'messy' trait drives critical counts."""

    generator = np.random.default_rng(7)
    rows_r, rows_i, rows_v = [], [], []
    boroughs = ["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"]
    for index in range(restaurants):
        camis = f"{40000000 + index}"
        messy = index % 3 == 0
        rows_r.append(
            {
                "camis": camis,
                "boro": boroughs[index % 5],
                "cuisine_description": "Pizza" if index % 2 else "Chinese",
            }
        )
        day = date(2022, 6, 1) + timedelta(days=int(generator.integers(0, 120)))
        while day < date(2026, 10, 1):
            inspection_id = f"{camis}-{day.isoformat()}"
            critical = int(generator.poisson(3.2 if messy else 1.0))
            score = int(min(60, 4 + critical * 6 + generator.integers(0, 6)))
            grade = "A" if score < 14 else ("B" if score < 28 else "C")
            rows_i.append(
                {
                    "inspection_id": inspection_id,
                    "camis": camis,
                    "inspection_date": day,
                    "inspection_type": ROUTINE,
                    "action": "Violations were cited in the following area(s).",
                    "score": score,
                    "grade": grade,
                }
            )
            for number in range(critical):
                code = "04L" if (messy and number == 0) else "02G"
                rows_v.append(
                    {
                        "inspection_id": inspection_id,
                        "violation_code": code,
                        "critical_flag": "Critical",
                    }
                )
            rows_v.append(
                {
                    "inspection_id": inspection_id,
                    "violation_code": "10F",
                    "critical_flag": "Not Critical",
                }
            )
            day += timedelta(days=int(generator.integers(150, 260)))
    directory.mkdir(parents=True)
    write_parquet(pd.DataFrame(rows_r), directory / "restaurants.parquet")
    inspections = pd.DataFrame(rows_i)
    inspections["inspection_date"] = pd.to_datetime(inspections["inspection_date"]).dt.date
    write_parquet(inspections, directory / "inspections.parquet")
    write_parquet(pd.DataFrame(rows_v), directory / "violations.parquet")


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict, Path]:
    root = tmp_path_factory.mktemp("risk_model")
    snapshot = root / SNAPSHOT
    _write_snapshot(snapshot)
    report = risk_model.build_report(snapshot, None, root / "output")
    report_path = root / "report.json"
    report_path.write_text(json.dumps(report))
    return report, root / "output" / SNAPSHOT


def test_features_are_as_of_and_never_see_the_outcome(tmp_path: Path) -> None:
    snapshot = tmp_path / SNAPSHOT
    _write_snapshot(snapshot, restaurants=6)
    samples, current, cutoff = risk_model.build_samples(snapshot, None)
    inspections = read_parquet(snapshot / "inspections.parquet")
    for row in samples.itertuples():
        earlier = inspections[
            (inspections.camis == row.camis) & (inspections.inspection_date < row.target_date)
        ]
        assert row.n_prior_scored == len(earlier)
        assert row.last_score == earlier.sort_values("inspection_date").iloc[-1].score
    # The first inspection of a restaurant has no history, so it is never a sample.
    firsts = inspections.groupby("camis").inspection_date.min()
    for camis, first in firsts.items():
        assert not ((samples.camis == camis) & (samples.target_date == first)).any()
    assert cutoff == inspections.inspection_date.max().date() + timedelta(days=1)
    assert set(current.camis) == set(inspections.camis)


def test_time_split_report_and_learned_signal(built: tuple[dict, Path]) -> None:
    report, _ = built
    split = report["evaluation"]["split"]
    assert split["train"]["samples"] > 0 and split["test"]["samples"] > 0
    critical = report["evaluation"]["labels"]["y_critical"]
    # The synthetic 'messy' restaurants are learnable from their history.
    assert critical["test_auc"] > 0.75
    comparison = critical["comparison_with_v2"]
    assert {"model_auc", "v2_auc", "paired_bootstrap"} <= comparison.keys()
    assert comparison["paired_bootstrap"]["ci95_low"] <= comparison["paired_bootstrap"]["ci95_high"]
    assert len(critical["test_deciles"]) == 10
    features = {item["feature"] for item in report["evaluation"]["shap_global_importance"]}
    assert features == set(risk_model.FEATURES)


def test_scores_have_bounded_values_and_shap_drivers(built: tuple[dict, Path]) -> None:
    _, out_dir = built
    scores = read_parquet(out_dir / "risk_model_scores.parquet")
    assert scores.camis.is_unique and len(scores) == 240
    assert scores.probability.between(0, 1).all()
    assert scores.percentile.between(0, 100).all()
    drivers = json.loads(scores.drivers.iloc[0])
    assert drivers and {"feature", "value", "shap", "direction"} <= drivers[0].keys()
    assert all(driver["feature"] in risk_model.FEATURE_LABELS for driver in drivers)
    is_messy = (scores.camis.astype(int) - 40000000) % 3 == 0
    messy = scores[is_messy].probability.mean()
    tidy = scores[~is_messy].probability.mean()
    assert messy > tidy


def test_publisher_rejects_tampered_scores(built: tuple[dict, Path], tmp_path: Path) -> None:
    report, out_dir = built
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report))
    manifest, _, scores = load_artifact(out_dir, report_path)
    assert len(run_id_for(manifest)) == 64 and len(scores) == manifest["rows"]
    bad = dict(report, scores_sha256="0" * 64)
    report_path.write_text(json.dumps(bad))
    with pytest.raises(RiskModelArtifactError):
        load_artifact(out_dir, report_path)


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    pgserver = pytest.importorskip("pgserver")
    server = pgserver.get_server(str(tmp_path_factory.mktemp("pgmodel")), cleanup_mode="stop")
    import psycopg

    with psycopg.connect(server.get_uri(), autocommit=True) as connection:
        for role in ("anon", "authenticated", "service_role"):
            connection.execute(
                f"do $$ begin create role {role}; exception when duplicate_object then null; end $$"
            )
        for migration in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
            connection.execute(migration.read_text(encoding="utf-8"))
    yield server.get_uri()


def test_publish_is_idempotent_and_only_service_role_reads(
    built: tuple[dict, Path], database: str, tmp_path: Path
) -> None:
    psycopg = pytest.importorskip("psycopg")
    report, out_dir = built
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report))
    manifest, report_loaded, scores = load_artifact(out_dir, report_path)
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        first = write_run(cursor, manifest, report_loaded, scores)
    with psycopg.connect(database) as connection, connection.cursor() as cursor:
        second = write_run(cursor, manifest, report_loaded, scores)
    assert not first.already_published and second.already_published
    assert first.scored_restaurants == 240

    with psycopg.connect(database, autocommit=True) as connection:
        connection.execute("set role service_role")
        row = connection.execute(
            "select probability, percentile, jsonb_typeof(drivers), base_rate, test_auc "
            "from public.api_restaurant_risk_model where camis = '40000000'"
        ).fetchone()
        assert row is not None and 0 <= row[0] <= 1 and row[2] == "array"
        assert row[3] == report["evaluation"]["labels"]["y_critical"]["base_rate_test"]
        for role in ("anon", "authenticated"):
            connection.execute("reset role")
            connection.execute(f"set role {role}")
            for relation in ("public.api_restaurant_risk_model", "private_risk_model.scores"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    connection.execute(f"select 1 from {relation} limit 1")
