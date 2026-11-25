"""Synthetic checks of the outdoor dining adoption back-test."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

from src.outdoor_dining_backtest import (
    _connect,
    build_features,
    evaluate,
    points_from_coefficients,
)


def _write(frame: pd.DataFrame, path: Path) -> None:
    connection = duckdb.connect()
    connection.register("frame", frame)
    connection.execute(f"copy frame to '{path}' (format parquet)")
    connection.close()


@pytest.fixture()
def bundle(tmp_path: Path) -> tuple[Path, Path]:
    rng = np.random.default_rng(7)
    snapshot = tmp_path / "snapshot"
    enrichment = tmp_path / "enrichment"
    snapshot.mkdir()
    enrichment.mkdir()
    n = 600
    camis = [f"{40000000 + index}" for index in range(n)]
    # Two clusters: a dense outdoor street and a quiet area.
    cluster = rng.random(n) < 0.5
    lat = np.where(cluster, 40.73, 40.80) + rng.normal(0, 0.0004, n)
    lon = np.where(cluster, -73.99, -73.95) + rng.normal(0, 0.0004, n)
    cuisine = np.where(rng.random(n) < 0.5, "Italian", "Coffee/Tea")
    _write(
        pd.DataFrame(
            {
                "camis": camis,
                "cuisine_description": cuisine,
                "bin": None,
                "building": [str(index) for index in range(n)],
                "street": "MAIN ST",
                "zipcode": "10001",
            }
        ),
        snapshot / "restaurants.parquet",
    )
    _write(
        pd.DataFrame(
            {
                "camis": camis,
                "inspection_id": [f"i{c}" for c in camis],
                "inspection_date": pd.to_datetime("2024-01-15").date(),
                "grade": "A",
            }
        ),
        snapshot / "inspections.parquet",
    )
    _write(
        pd.DataFrame(
            {
                "camis": camis,
                "nta_code": np.where(cluster, "MN0301", "MN1001"),
                "match_status": "matched",
                "latitude": lat,
                "longitude": lon,
            }
        ),
        enrichment / "bridge_restaurant_nta2020.parquet",
    )
    # Early adopters, then later adopters concentrated in the dense Italian cluster.
    early = rng.random(n) < np.where(cluster, 0.25, 0.02)
    late_p = np.where(cluster & (cuisine == "Italian"), 0.4, 0.03)
    late = ~early & (rng.random(n) < late_p)
    issue = np.where(early, "2025-03-01", np.where(late, "2025-12-01", None))
    adopted = [index for index in range(n) if issue[index] is not None]
    _write(
        pd.DataFrame(
            {
                "enrichment_id": "e",
                "location_id": [f"loc{index}" for index in adopted],
                "license_type": "Sidewalk",
                "license_status": "Issued",
                "is_active": True,
                "license_issue_date": pd.to_datetime([issue[index] for index in adopted]),
            }
        ),
        enrichment / "dining_out_locations.parquet",
    )
    _write(
        pd.DataFrame(
            {
                "enrichment_id": "e",
                "camis": [camis[index] for index in adopted],
                "location_id": [f"loc{index}" for index in adopted],
                "review_status": "auto_accepted",
            }
        ),
        enrichment / "restaurant_dining_out_matches.parquet",
    )
    return snapshot, enrichment


def test_features_exclude_prior_adopters_and_label_later_ones(bundle) -> None:
    connection = _connect(*bundle)
    features = build_features(connection, date(2025, 10, 1), 180)
    assert features["adopted"].sum() > 20
    # No early adopter remains in the universe.
    early = connection.execute(
        "select count(*) from adoption where adopted_on < date '2025-10-01'"
    ).fetchone()[0]
    assert len(features) == 600 - early
    assert features["peers_100m"].max() > 0
    assert set(features["grade_a"].unique()) == {1.0}


def test_evaluate_recovers_cluster_signal(bundle) -> None:
    connection = _connect(*bundle)
    report = evaluate(connection, [date(2025, 10, 1), date(2025, 11, 1)], 90)
    fit = report["results"][0]
    assert fit["feature_auc"]["peers_100m"] > 0.6
    assert fit["schemes"]["fitted"]["score_auc"] > 0.6
    assert sum(report["schemes"]["fitted"].values()) == 100
    assert set(report["schemes"]) == {"fitted", "fixed_equal", "fixed_local"}


def test_points_normalization_drops_negative_coefficients() -> None:
    points = points_from_coefficients({"a": 2.0, "b": 1.0, "c": -1.0, "d": 1.0})
    assert points == {"a": 50, "b": 25, "c": 0, "d": 25}
