"""Gradient-boosted model of critical violations at a restaurant's next routine inspection.

This sits beside the rules-based Inspection Risk Score v2; it does not replace it. v2 stays
the explainable triage index shown first. The model is a second opinion that learns from the
same inspection history plus violation families, inspection cadence, cuisine, borough and
neighborhood context, and it is explained per restaurant with SHAP values.

Outcome. A sample is every "Cycle Inspection / Initial Inspection" that has at least one
earlier scored inspection. The label is ``3 or more critical violations cited at that
inspection`` (the top ~28% of routine inspections). A second label, ``score >= 28`` (the C
range), is fitted the same way so the model can be compared with v2 on v2's own outcome.

Features are computed only from inspections strictly before each sample's date (as-of), so a
sample never sees its own result. Neighborhood context is static ACS and density data, not
inspection-derived NTA rates, which would include the outcome.

Validation is time based: train on samples before 2025-07-01, early-stop on 2025-07-01 to
2025-12-31, and report on 2026-01-01 onward. v2 is scored on exactly the same test samples.
The final model is refit on every sample and scores each restaurant as of the snapshot date.

SHAP values are XGBoost's exact TreeSHAP contributions (``pred_contribs``), in log-odds.

Usage::

    python -m src.risk_model --snapshot data/staging/<snapshot_id> \
        --enrichment data/enrichment/staging/<enrichment_id>
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.risk_backtest import auc

MODEL_VERSION = "risk_model_xgb_v1_2026_11"
REPORT_PATH = Path("reports/risk_model_xgb.json")
OUTPUT_ROOT = Path("output/risk_model")
ROUTINE_TYPES = (
    "Cycle Inspection / Initial Inspection",
    "Pre-permit (Operational) / Initial Inspection",
)
TARGET_TYPE = "Cycle Inspection / Initial Inspection"
CRITICAL_THRESHOLD = 3
C_THRESHOLD = 28
TRAIN_END = date(2025, 7, 1)
VALID_END = date(2026, 1, 1)
PEST_CODES = ("04K", "04L", "04M", "04N", "04O")
FAMILIES = {
    "02": "fam_temperature_3",
    "04": "fam_contamination_3",
    "05": "fam_facility_critical_3",
    "06": "fam_hygiene_3",
    "08": "fam_pest_proofing_3",
    "10": "fam_maintenance_3",
}
TOP_CUISINES = 25
NTA_CONTEXT = (
    "restaurants_per_1000_population",
    "poverty_rate",
    "renter_share",
    "bachelors_or_higher_share",
    "public_transit_share",
)
BOROUGHS = ("Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island")
BOOTSTRAP_RESAMPLES = 500
PARAMS = {
    "objective": "binary:logistic",
    "eval_metric": "auc",
    "eta": 0.05,
    "max_depth": 4,
    "min_child_weight": 50,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "lambda": 1.0,
    "tree_method": "hist",
    "max_cat_to_onehot": 1,
    "seed": 20261128,
    "nthread": 4,
}
LIMITATIONS = (
    "One snapshot of restaurants open in 2026: closed ones are missing (survivor bias).",
    "History is thin before 2022: most samples have one to three earlier inspections.",
    "The outcome is violations cited at an inspection, not illness or a safety event.",
    "The model orders restaurants for review. It does not say a restaurant is unsafe.",
    "Cuisine and length of inspection history are among the strongest drivers; both partly "
    "reflect how DOHMH schedules inspections, not only kitchen practice.",
)
MAX_ROUNDS = 2000
EARLY_STOPPING = 50

# Labels shown next to each SHAP driver. Keys are stable; the frontend translates them.
FEATURE_LABELS = {
    "n_prior_scored": "Scored inspections on record",
    "n_prior_routine": "Routine inspections on record",
    "days_since_last": "Days since the last scored inspection",
    "days_since_first": "Days since the first inspection on record",
    "last_score": "Latest inspection score",
    "last_critical": "Critical violations at the latest inspection",
    "last_was_reinspection": "Latest inspection was a re-inspection",
    "last_closed": "Latest inspection closed the restaurant",
    "routine_avg_3": "Average of the last 3 routine scores",
    "routine_last": "Latest routine score",
    "routine_delta": "Change between the last two routine scores",
    "max_score_3": "Highest of the last 3 scores",
    "non_a_share": "Share of B or C grades",
    "n_closures": "DOHMH closures on record",
    "critical_avg_3": "Average critical violations, last 3 inspections",
    "critical_max_3": "Most critical violations in one of the last 3 inspections",
    "critical_rate_all": "Average critical violations per inspection, all history",
    "repeats_3": "Violation codes repeated in the last 3 inspections",
    "pest_ever": "Pest violation (mice, rats, roaches, flies) on record",
    "fam_temperature_3": "Food temperature violations, last 3 inspections",
    "fam_contamination_3": "Contamination and pest violations, last 3 inspections",
    "fam_facility_critical_3": "Critical facility violations, last 3 inspections",
    "fam_hygiene_3": "Hygiene and sanitation violations, last 3 inspections",
    "fam_pest_proofing_3": "Pest-proofing and waste violations, last 3 inspections",
    "fam_maintenance_3": "Facility maintenance violations, last 3 inspections",
    "boro": "Borough",
    "cuisine": "Cuisine",
    "has_outdoor_license": "Holds a Dining Out NYC license",
    "restaurants_per_1000_population": "Restaurants per 1,000 residents in the neighborhood",
    "poverty_rate": "Neighborhood poverty rate",
    "renter_share": "Neighborhood renter share",
    "bachelors_or_higher_share": "Neighborhood bachelor's degree share",
    "public_transit_share": "Neighborhood transit commute share",
}
FEATURES = tuple(FEATURE_LABELS)


def _connect(snapshot_dir: Path, enrichment_dir: Path | None) -> duckdb.DuckDBPyConnection:
    inspections = (snapshot_dir / "inspections.parquet").as_posix()
    violations = (snapshot_dir / "violations.parquet").as_posix()
    restaurants = (snapshot_dir / "restaurants.parquet").as_posix()
    routine = ", ".join(f"'{value}'" for value in ROUTINE_TYPES)
    pests = ", ".join(f"'{code}'" for code in PEST_CODES)
    family_columns = ",\n".join(
        f"count(v.violation_code) filter (where left(v.violation_code, 2) = '{prefix}') as {name}"
        for prefix, name in FAMILIES.items()
    )
    connection = duckdb.connect()
    connection.execute(
        f"""
        create table scored as
        select
            i.camis, i.inspection_id, i.inspection_date::date as inspection_date,
            i.inspection_type, i.score, i.grade,
            i.inspection_type in ({routine}) as is_routine,
            i.inspection_type like '%Re-inspection%' as is_reinspection,
            coalesce(i.action, '') like '%Closed by DOHMH%'
                or coalesce(i.action, '') like '%re-closed%' as is_closure,
            count(v.violation_code) filter (where lower(v.critical_flag) = 'critical')
                as critical_count,
            coalesce(bool_or(v.violation_code in ({pests})), false) as has_pest,
            {family_columns}
        from '{inspections}' i
        left join '{violations}' v using (inspection_id)
        where i.score is not null
          and i.inspection_type not like 'Inter-Agency Task Force%'
        group by all
        """
    )
    connection.execute(
        f"""
        create table restaurant_context as
        select r.camis, r.boro, r.cuisine_description
        from '{restaurants}' r
        """
    )
    if enrichment_dir is not None:
        bridge = (enrichment_dir / "bridge_restaurant_nta2020.parquet").as_posix()
        kpi = (enrichment_dir / "mart_nta_restaurant_kpi.parquet").as_posix()
        matches = (enrichment_dir / "restaurant_dining_out_matches.parquet").as_posix()
        context = ", ".join(f"k.{column}" for column in NTA_CONTEXT)
        connection.execute(
            f"""
            create or replace table restaurant_context as
            select
                r.camis, r.boro, r.cuisine_description, {context},
                m.camis is not null as has_outdoor_license
            from restaurant_context r
            left join '{bridge}' b using (camis)
            left join '{kpi}' k on k.nta_code = b.nta_code
            left join (
                select distinct camis from '{matches}' where review_status = 'auto_accepted'
            ) m using (camis)
            """
        )
    return connection


def _features_for(connection: duckdb.DuckDBPyConnection, targets_sql: str) -> pd.DataFrame:
    """Compute as-of features for every (camis, target_date) row of ``targets_sql``."""

    families = ", ".join(
        f"sum({name}) filter (where recency <= 3) as {name}" for name in FAMILIES.values()
    )
    connection.execute(f"create or replace table targets as {targets_sql}")
    connection.execute(
        """
        create or replace table prior as
        select
            s.*, t.sample_id, t.target_date,
            row_number() over (
                partition by t.sample_id order by s.inspection_date desc, s.inspection_id desc
            ) as recency
        from targets t
        join scored s on s.camis = t.camis and s.inspection_date < t.target_date
        """
    )
    connection.execute(
        """
        create or replace table prior_routine as
        select sample_id, score, row_number() over (
            partition by sample_id order by inspection_date desc, inspection_id desc
        ) as routine_recency
        from prior
        where is_routine
        """
    )
    frame = connection.execute(
        f"""
        with base as (
            select
                sample_id,
                count(*) as n_prior_scored,
                count(*) filter (where is_routine) as n_prior_routine,
                max(target_date) - max(inspection_date) as days_since_last,
                max(target_date) - min(inspection_date) as days_since_first,
                max(score) filter (where recency = 1) as last_score,
                max(critical_count) filter (where recency = 1) as last_critical,
                bool_or(is_reinspection) filter (where recency = 1) as last_was_reinspection,
                bool_or(is_closure) filter (where recency = 1) as last_closed,
                max(score) filter (where recency <= 3) as max_score_3,
                avg((grade in ('B', 'C'))::int) filter (where grade in ('A', 'B', 'C'))
                    as non_a_share,
                count(*) filter (where is_closure) as n_closures,
                avg(critical_count) filter (where recency <= 3) as critical_avg_3,
                max(critical_count) filter (where recency <= 3) as critical_max_3,
                avg(critical_count) as critical_rate_all,
                bool_or(has_pest) as pest_ever,
                {families}
            from prior
            group by sample_id
        ),
        routine as (
            select
                sample_id,
                avg(score) filter (where routine_recency <= 3) as routine_avg_3,
                max(score) filter (where routine_recency = 1) as routine_last,
                max(score) filter (where routine_recency = 1)
                    - max(score) filter (where routine_recency = 2) as routine_delta
            from prior_routine
            group by sample_id
        ),
        repeats as (
            select sample_id, count(*) as repeats_3
            from (
                select p.sample_id, v.violation_code
                from prior p
                join violations_slim v using (inspection_id)
                where p.recency <= 3
                group by 1, 2
                having count(distinct p.inspection_id) >= 2
            )
            group by sample_id
        )
        select
            t.*, b.* exclude (sample_id), r.* exclude (sample_id),
            coalesce(rp.repeats_3, 0) as repeats_3,
            month(t.target_date) as target_month,
            c.* exclude (camis)
        from targets t
        join base b using (sample_id)
        left join routine r using (sample_id)
        left join repeats rp using (sample_id)
        left join restaurant_context c using (camis)
        order by t.sample_id
        """
    ).fetchdf()
    return frame


def build_samples(
    snapshot_dir: Path, enrichment_dir: Path | None
) -> tuple[pd.DataFrame, pd.DataFrame, date]:
    """Return (historical samples with labels, current as-of rows, snapshot cutoff date)."""

    connection = _connect(snapshot_dir, enrichment_dir)
    violations = (snapshot_dir / "violations.parquet").as_posix()
    connection.execute(
        f"create table violations_slim as select inspection_id, violation_code from '{violations}'"
    )
    samples = _features_for(
        connection,
        f"""
        select
            inspection_id as sample_id, camis, inspection_date as target_date,
            critical_count as target_critical, score as target_score
        from scored
        where inspection_type = '{TARGET_TYPE}'
        """,
    )
    cutoff = connection.execute("select max(inspection_date) + 1 from scored").fetchone()[0]
    current = _features_for(
        connection,
        f"""
        select camis as sample_id, camis, date '{cutoff}' as target_date
        from scored group by camis
        """,
    )
    samples["y_critical"] = (samples["target_critical"] >= CRITICAL_THRESHOLD).astype(int)
    samples["y_c_range"] = (samples["target_score"] >= C_THRESHOLD).astype(int)
    return samples, current, cutoff


def prepare(frame: pd.DataFrame, cuisines: list[str]) -> pd.DataFrame:
    """Return the model matrix with stable dtypes and categories."""

    matrix = pd.DataFrame(index=frame.index)
    for column in FEATURES:
        if column == "cuisine":
            values = frame["cuisine_description"].where(
                frame["cuisine_description"].isin(cuisines), "Other"
            )
            matrix[column] = pd.Categorical(values.fillna("Other"), categories=[*cuisines, "Other"])
        elif column == "boro":
            matrix[column] = pd.Categorical(
                frame["boro"].where(frame["boro"].isin(BOROUGHS)), categories=list(BOROUGHS)
            )
        elif column in frame.columns:
            matrix[column] = pd.to_numeric(frame[column], errors="coerce").astype("float64")
        else:
            matrix[column] = np.nan
    return matrix


def _train(
    xgb: Any,
    train: pd.DataFrame,
    valid: pd.DataFrame | None,
    label: str,
    cuisines: list[str],
    rounds: int | None = None,
):
    dtrain = xgb.DMatrix(prepare(train, cuisines), label=train[label], enable_categorical=True)
    if valid is None:
        return xgb.train(PARAMS, dtrain, num_boost_round=rounds or 300)
    dvalid = xgb.DMatrix(prepare(valid, cuisines), label=valid[label], enable_categorical=True)
    return xgb.train(
        PARAMS,
        dtrain,
        num_boost_round=MAX_ROUNDS,
        evals=[(dvalid, "valid")],
        early_stopping_rounds=EARLY_STOPPING,
        verbose_eval=False,
    )


def _predict(
    xgb: Any, booster: Any, frame: pd.DataFrame, cuisines: list[str], contribs: bool = False
):
    matrix = xgb.DMatrix(prepare(frame, cuisines), enable_categorical=True)
    limit = (0, booster.best_iteration + 1) if _has_best(booster) else (0, 0)
    return booster.predict(matrix, pred_contribs=contribs, iteration_range=limit)


def _has_best(booster: Any) -> bool:
    try:
        return booster.best_iteration is not None
    except AttributeError:
        return False


def v2_score(frame: pd.DataFrame) -> pd.Series:
    """The v2 rules formula on the same as-of features (matches src.risk_backtest.v2_score)."""

    def scaled(series: pd.Series, weight: int) -> pd.Series:
        return (series.clip(upper=C_THRESHOLD) / C_THRESHOLD * weight).round(1)

    points = pd.DataFrame(
        {
            "routine_average": scaled(frame["routine_avg_3"].astype(float), 45),
            "latest_scored": scaled(frame["last_score"].astype(float), 25),
            "non_a_share": (frame["non_a_share"].astype(float) * 20).round(1),
            "recent_repeats": (frame["repeats_3"].astype(float).clip(upper=3) / 3 * 10).round(1),
        }
    )
    weights = {"routine_average": 45, "latest_scored": 25, "non_a_share": 20, "recent_repeats": 10}
    available = sum(points[key].notna() * weight for key, weight in weights.items())
    raw = sum(points[key].fillna(0) for key in weights)
    return (raw * 100 / available).round()


def average_precision(scores: np.ndarray, labels: np.ndarray) -> float:
    order = np.argsort(-scores, kind="mergesort")
    hits = labels[order]
    precision = np.cumsum(hits) / np.arange(1, len(hits) + 1)
    return float((precision * hits).sum() / max(hits.sum(), 1))


def _fast_auc(scores: np.ndarray, labels: np.ndarray) -> float:
    ranks = pd.Series(scores).rank().to_numpy()
    positives = labels.sum()
    negatives = len(labels) - positives
    return float(
        (ranks[labels == 1].sum() - positives * (positives + 1) / 2) / (positives * negatives)
    )


def bootstrap_auc_difference(
    model: np.ndarray,
    baseline: np.ndarray,
    labels: np.ndarray,
    resamples: int = BOOTSTRAP_RESAMPLES,
) -> dict[str, float]:
    """Paired bootstrap of AUC(model) - AUC(baseline) on the same samples."""

    generator = np.random.default_rng(20261128)
    differences = []
    for _ in range(resamples):
        index = generator.integers(0, len(labels), len(labels))
        sample_labels = labels[index]
        if sample_labels.min() == sample_labels.max():
            continue
        differences.append(
            _fast_auc(model[index], sample_labels) - _fast_auc(baseline[index], sample_labels)
        )
    low, high = np.percentile(differences, [2.5, 97.5])
    return {
        "auc_difference": round(_fast_auc(model, labels) - _fast_auc(baseline, labels), 4),
        "ci95_low": round(float(low), 4),
        "ci95_high": round(float(high), 4),
        "resamples": len(differences),
    }


def decile_table(scores: np.ndarray, labels: np.ndarray) -> list[dict[str, Any]]:
    ranks = pd.Series(scores).rank(method="first", pct=True)
    deciles = np.minimum((ranks * 10).astype(int), 9)
    table = (
        pd.DataFrame({"decile": deciles + 1, "score": scores, "label": labels})
        .groupby("decile")
        .agg(
            samples=("label", "size"),
            mean_prediction=("score", "mean"),
            observed_rate=("label", "mean"),
        )
        .reset_index()
    )
    return [
        {
            "decile": int(row.decile),
            "samples": int(row.samples),
            "mean_prediction": round(float(row.mean_prediction), 4),
            "observed_rate": round(float(row.observed_rate), 4),
        }
        for row in table.itertuples()
    ]


def evaluate(samples: pd.DataFrame, cuisines: list[str]) -> tuple[dict[str, Any], dict[str, int]]:
    """Time-split evaluation for both labels. Returns the report section and best rounds."""

    import xgboost as xgb

    dates = pd.to_datetime(samples["target_date"]).dt.date
    train = samples[dates < TRAIN_END]
    valid = samples[(dates >= TRAIN_END) & (dates < VALID_END)]
    test = samples[dates >= VALID_END].copy()
    test["v2"] = v2_score(test)
    v2_comparable = test["n_prior_scored"] >= 2
    section: dict[str, Any] = {
        "split": {
            "train": {"samples": len(train), "until": TRAIN_END.isoformat()},
            "validation": {
                "samples": len(valid),
                "from": TRAIN_END.isoformat(),
                "until": VALID_END.isoformat(),
            },
            "test": {"samples": len(test), "from": VALID_END.isoformat()},
        },
        "labels": {},
    }
    best_rounds: dict[str, int] = {}
    for label in ("y_critical", "y_c_range"):
        booster = _train(xgb, train, valid, label, cuisines)
        best_rounds[label] = int(booster.best_iteration) + 1
        predicted = _predict(xgb, booster, test, cuisines)
        labels = test[label].to_numpy()
        test_scores = pd.Series(predicted, index=test.index)
        mask = v2_comparable.to_numpy()
        section["labels"][label] = {
            "base_rate_train": round(float(train[label].mean()), 4),
            "base_rate_test": round(float(labels.mean()), 4),
            "best_rounds": best_rounds[label],
            "test_auc": round(auc(test_scores, test[label]), 4),
            "test_average_precision": round(average_precision(predicted, labels), 4),
            "test_brier": round(float(np.mean((predicted - labels) ** 2)), 4),
            "test_deciles": decile_table(predicted, labels),
            "comparison_with_v2": {
                "samples": int(mask.sum()),
                "note": "Test samples with at least two earlier scored inspections (v2 needs two).",
                "model_auc": round(auc(test_scores[mask], test[label][mask]), 4),
                "v2_auc": round(auc(test["v2"][mask], test[label][mask]), 4),
                "model_average_precision": round(
                    average_precision(predicted[mask], labels[mask]), 4
                ),
                "v2_average_precision": round(
                    average_precision(test["v2"][mask].fillna(-1).to_numpy(), labels[mask]), 4
                ),
                "paired_bootstrap": bootstrap_auc_difference(
                    predicted[mask], test["v2"][mask].fillna(-1).to_numpy(), labels[mask]
                ),
            },
        }
        top_decile = test_scores.rank(pct=True, method="first") > 0.9
        lift = test[label][top_decile].mean() / labels.mean() if labels.mean() > 0 else np.nan
        section["labels"][label]["top_decile_lift"] = (
            None if np.isnan(lift) else round(float(lift), 3)
        )
        if label == "y_critical":
            contributions = _predict(xgb, booster, test, cuisines, contribs=True)
            importance = np.abs(contributions[:, :-1]).mean(axis=0)
            ranking = sorted(zip(FEATURES, importance, strict=True), key=lambda item: -item[1])
            section["shap_global_importance"] = [
                {
                    "feature": name,
                    "label": FEATURE_LABELS[name],
                    "mean_abs_shap": round(float(value), 4),
                }
                for name, value in ranking
            ]
    return section, best_rounds


def _display_value(name: str, value: Any) -> Any:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        if name.endswith("_share") or name.endswith("_rate"):
            return round(float(value), 3)
        return round(float(value), 2)
    return str(value)


def score_current(
    samples: pd.DataFrame, current: pd.DataFrame, cuisines: list[str], rounds: int
) -> tuple[pd.DataFrame, Any]:
    """Refit on every sample and score each restaurant as of the snapshot cutoff."""

    import xgboost as xgb

    booster = _train(xgb, samples, None, "y_critical", cuisines, rounds=rounds)
    probability = _predict(xgb, booster, current, cuisines)
    contributions = _predict(xgb, booster, current, cuisines, contribs=True)
    baseline = float(contributions[0, -1])
    raw = prepare(current, cuisines)
    drivers: list[str] = []
    for row_index in range(len(current)):
        row = contributions[row_index, :-1]
        order = np.argsort(-np.abs(row))[:5]
        drivers.append(
            json.dumps(
                [
                    {
                        "feature": FEATURES[index],
                        "value": _display_value(FEATURES[index], raw.iloc[row_index, index]),
                        "shap": round(float(row[index]), 4),
                        "direction": "raises" if row[index] > 0 else "lowers",
                    }
                    for index in order
                    if abs(row[index]) >= 0.01
                ],
                separators=(",", ":"),
            )
        )
    scores = pd.DataFrame(
        {
            "camis": current["camis"].astype(str),
            "model_version": MODEL_VERSION,
            "as_of_date": pd.to_datetime(current["target_date"]).dt.date,
            "probability": np.round(probability.astype(float), 4),
            "percentile": np.round(pd.Series(probability).rank(pct=True).to_numpy() * 100, 1),
            "prior_scored_inspections": current["n_prior_scored"].astype(int).to_numpy(),
            "base_log_odds": round(baseline, 4),
            "drivers": drivers,
        }
    )
    return scores, booster


def write_parquet(frame: pd.DataFrame, path: Path) -> None:
    """Write a DataFrame to Parquet through DuckDB (no pyarrow dependency)."""

    connection = duckdb.connect()
    connection.register("frame", frame)
    connection.execute(f"copy frame to '{path.as_posix()}' (format parquet)")
    connection.close()


def read_parquet(path: Path) -> pd.DataFrame:
    return duckdb.connect().execute(f"select * from '{path.as_posix()}'").fetchdf()


def build_report(
    snapshot_dir: Path, enrichment_dir: Path | None, output_root: Path
) -> dict[str, Any]:
    samples, current, cutoff = build_samples(snapshot_dir, enrichment_dir)
    dates = pd.to_datetime(samples["target_date"]).dt.date
    train_cuisines = (
        samples.loc[dates < TRAIN_END, "cuisine_description"]
        .value_counts()
        .head(TOP_CUISINES)
        .index.tolist()
    )
    evaluation, best_rounds = evaluate(samples, train_cuisines)
    scores, booster = score_current(
        samples, current, train_cuisines, rounds=best_rounds["y_critical"]
    )
    out_dir = output_root / snapshot_dir.name
    out_dir.mkdir(parents=True, exist_ok=True)
    write_parquet(scores, out_dir / "risk_model_scores.parquet")
    booster.save_model(out_dir / "risk_model_xgb.json")
    scores_hash = hashlib.sha256((out_dir / "risk_model_scores.parquet").read_bytes()).hexdigest()
    manifest = {
        "model_version": MODEL_VERSION,
        "restaurant_snapshot_id": snapshot_dir.name,
        "enrichment_id": enrichment_dir.name if enrichment_dir else None,
        "as_of_date": cutoff.isoformat(),
        "rows": len(scores),
        "scores_sha256": scores_hash,
        "cuisine_categories": train_cuisines,
        "feature_labels": FEATURE_LABELS,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return _json_safe(
        {
            "model_version": MODEL_VERSION,
            "restaurant_snapshot_id": snapshot_dir.name,
            "enrichment_id": enrichment_dir.name if enrichment_dir else None,
            "outcome": {
                "y_critical": f"{CRITICAL_THRESHOLD}+ critical violations, routine initial visit",
                "y_c_range": f"score of {C_THRESHOLD} or more (C range) at the same inspection",
            },
            "samples": len(samples),
            "features": [{"feature": name, "label": FEATURE_LABELS[name]} for name in FEATURES],
            "evaluation": evaluation,
            "scored_restaurants": len(scores),
            "as_of_date": cutoff.isoformat(),
            "scores_sha256": scores_hash,
            "limitations": list(LIMITATIONS),
        }
    )


def _json_safe(value: Any) -> Any:
    """Replace NaN and infinities with None so the report is strict JSON (Postgres jsonb)."""

    if isinstance(value, float) and not np.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--enrichment", type=Path)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    parser.add_argument("--output-root", type=Path, default=OUTPUT_ROOT)
    args = parser.parse_args()
    report = build_report(args.snapshot, args.enrichment, args.output_root)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    summary = {
        label: {
            key: values[key]
            for key in (
                "test_auc",
                "test_average_precision",
                "top_decile_lift",
                "comparison_with_v2",
            )
        }
        for label, values in report["evaluation"]["labels"].items()
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
