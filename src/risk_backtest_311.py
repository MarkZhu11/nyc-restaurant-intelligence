"""Does adding NYC 311 food complaints improve the inspection risk triage score?

Reuses the as-of design of ``src.risk_backtest``: for each restaurant the outcome is its
latest Cycle initial inspection, and every feature is computed from information dated
strictly before that inspection. 311 features count complaints matched to the restaurant
(unambiguous address/BBL matches only, filed on or after the restaurant's first inspection)
in the 365 and 730 days before the outcome inspection.

Comparisons, all on the same restaurants:

* single-feature AUC of each 311 count;
* outcome rates with and without a recent complaint, overall and within each v2 band;
* 5-fold cross-validated logistic models: v2 alone versus v2 + 311 features, with a paired
  bootstrap confidence interval for the AUC difference;
* an out-of-time check: fit on earlier outcome inspections, evaluate on later ones;
* simple additive rule candidates (v2 plus up to k points for recent complaints).

Usage::

    python -m src.risk_backtest_311 --snapshot data/staging/<snapshot_id> \
        --complaints data/enrichment/staging/complaints_311/<run>__<snapshot_id>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.risk_backtest import (
    A_THRESHOLD,
    BAND_EDGES,
    BAND_LABELS,
    C_THRESHOLD,
    auc,
    build_features,
    v2_score,
)

OUTPUT_PATH = Path("reports/risk_backtest_311.json")
FOLDS = 5
BOOTSTRAP_REPS = 500
SEED = 20261124
# A score change is only proposed when the cross-validated gain is at least this large and
# its bootstrap 95% interval excludes zero.
MIN_USEFUL_GAIN = 0.005
COMPLAINT_FEATURES = (
    "complaints_365d",
    "hygiene_365d",
    "illness_365d",
    "complaints_730d",
)


def complaint_features(
    features: pd.DataFrame, snapshot_dir: Path, complaints_dir: Path
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Attach as-of 311 counts to the back-test features."""

    connection = duckdb.connect()
    connection.register("targets", features[["camis", "target_date"]])
    complaints = (complaints_dir / "complaints_311.parquet").as_posix()
    matches = (complaints_dir / "restaurant_311_matches.parquet").as_posix()
    inspections = (snapshot_dir / "inspections.parquet").as_posix()
    window = connection.execute(
        f"select min(created_day), max(created_day) from '{complaints}'"
    ).fetchone()
    counts = connection.execute(
        f"""
        with first_seen as (
            select camis::varchar camis, min(inspection_date) first_seen
            from '{inspections}' group by 1
        ),
        attributed as (
            select t.camis, t.target_date::date target_date, c.created_day::date created_day,
                   c.category
            from targets t
            join '{matches}' m on m.camis = t.camis and m.candidate_count = 1
            join '{complaints}' c using (unique_key)
            left join first_seen f on f.camis = t.camis
            where c.created_day::date < t.target_date::date
              and (f.first_seen is null or c.created_day::date >= f.first_seen::date)
        )
        select
            camis,
            count(*) filter (where created_day >= target_date - 365) complaints_365d,
            count(*) filter (where created_day >= target_date - 365 and category = 'hygiene')
                hygiene_365d,
            count(*) filter (where created_day >= target_date - 365 and category = 'illness')
                illness_365d,
            count(*) filter (where created_day >= target_date - 730) complaints_730d
        from attributed
        group by camis
        """
    ).fetchdf()
    merged = features.merge(counts, on="camis", how="left")
    for column in COMPLAINT_FEATURES:
        merged[column] = merged[column].fillna(0).astype(float)
    # Only evaluate outcomes whose full 730-day look-back is inside the 311 extract.
    first_day = pd.Timestamp(window[0])
    merged["covered"] = pd.to_datetime(merged["target_date"]) - pd.Timedelta(days=730) >= first_day
    return merged, {"complaints_first_day": str(window[0]), "complaints_last_day": str(window[1])}


def _standardize(matrix: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    return np.column_stack([np.ones(len(matrix)), (matrix - mean) / std])


def fit_logistic(x: np.ndarray, y: np.ndarray, ridge: float = 1e-3, steps: int = 50):
    """Ridge-regularized logistic regression by Newton/IRLS; returns a predict function."""

    mean = x.mean(axis=0)
    std = x.std(axis=0)
    std[std == 0] = 1.0
    design = _standardize(x, mean, std)
    beta = np.zeros(design.shape[1])
    penalty = ridge * np.eye(design.shape[1])
    penalty[0, 0] = 0.0
    for _ in range(steps):
        p = 1.0 / (1.0 + np.exp(-design @ beta))
        gradient = design.T @ (y - p) - penalty @ beta
        hessian = design.T @ (design * (p * (1 - p))[:, None]) + penalty
        step = np.linalg.solve(hessian, gradient)
        beta += step
        if np.abs(step).max() < 1e-8:
            break

    def predict(new_x: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-_standardize(new_x, mean, std) @ beta))

    coefficients = dict(zip(["intercept", *range(x.shape[1])], beta.round(4).tolist(), strict=True))
    return predict, coefficients


def fast_auc(scores: np.ndarray, labels: np.ndarray) -> float:
    ranks = pd.Series(scores).rank().to_numpy()
    positives = labels.sum()
    negatives = len(labels) - positives
    return float(
        (ranks[labels == 1].sum() - positives * (positives + 1) / 2) / (positives * negatives)
    )


def model_matrix(frame: pd.DataFrame, names: list[str]) -> np.ndarray:
    columns = []
    for name in names:
        if name == "v2":
            columns.append(frame["v2"].to_numpy(float))
        else:
            columns.append(np.log1p(frame[name].to_numpy(float)))
    return np.column_stack(columns)


MODELS = {
    "v2_only": ["v2"],
    "v2_plus_311": ["v2", "complaints_365d", "complaints_730d"],
    "v2_plus_311_categories": ["v2", "hygiene_365d", "illness_365d", "complaints_730d"],
}


def cross_validated(frame: pd.DataFrame, outcome: np.ndarray) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(SEED)
    folds = rng.integers(0, FOLDS, len(frame))
    predictions = {name: np.zeros(len(frame)) for name in MODELS}
    for fold in range(FOLDS):
        train, test = folds != fold, folds == fold
        for name, columns in MODELS.items():
            x = model_matrix(frame, columns)
            predict, _ = fit_logistic(x[train], outcome[train])
            predictions[name][test] = predict(x[test])
    return predictions


def paired_bootstrap(
    base: np.ndarray, candidate: np.ndarray, outcome: np.ndarray
) -> dict[str, float]:
    rng = np.random.default_rng(SEED)
    differences = []
    for _ in range(BOOTSTRAP_REPS):
        index = rng.integers(0, len(outcome), len(outcome))
        labels = outcome[index]
        if labels.min() == labels.max():
            continue
        differences.append(fast_auc(candidate[index], labels) - fast_auc(base[index], labels))
    values = np.array(differences)
    return {
        "mean_gain": round(float(values.mean()), 4),
        "ci95_low": round(float(np.percentile(values, 2.5)), 4),
        "ci95_high": round(float(np.percentile(values, 97.5)), 4),
        "share_positive": round(float((values > 0).mean()), 4),
    }


def evaluate(frame: pd.DataFrame) -> dict[str, Any]:
    frame = frame.copy()
    frame["v2"] = v2_score(frame)
    frame = frame[frame["v2"].notna()].reset_index(drop=True)
    results: dict[str, Any] = {"evaluable_restaurants": len(frame)}
    outcomes = {
        "c_range": (frame["target_score"] >= C_THRESHOLD).to_numpy(int),
        "non_a": (frame["target_score"] >= A_THRESHOLD).to_numpy(int),
    }
    has_complaint = frame["complaints_365d"] > 0
    results["coverage"] = {
        "share_with_complaint_365d": round(float(has_complaint.mean()), 4),
        "restaurants_with_complaint_365d": int(has_complaint.sum()),
        "share_with_complaint_730d": round(float((frame["complaints_730d"] > 0).mean()), 4),
        "mean_complaints_365d_among_complained": round(
            float(frame.loc[has_complaint, "complaints_365d"].mean()), 3
        )
        if has_complaint.any()
        else None,
    }
    results["single_feature_auc"] = {
        name: {
            key: round(auc(frame[name], pd.Series(outcome)), 4) for key, outcome in outcomes.items()
        }
        for name in ("v2", *COMPLAINT_FEATURES)
    }

    bands = pd.cut(frame["v2"], BAND_EDGES, labels=BAND_LABELS)
    by_band = {}
    for band in BAND_LABELS:
        in_band = bands == band
        row = {}
        for label, mask in (
            ("with_complaint", in_band & has_complaint),
            ("without", in_band & ~has_complaint),
        ):
            row[label] = {
                "restaurants": int(mask.sum()),
                "c_range_rate": round(float(outcomes["c_range"][mask].mean()), 4)
                if mask.any()
                else None,
                "non_a_rate": round(float(outcomes["non_a"][mask].mean()), 4)
                if mask.any()
                else None,
            }
        by_band[band] = row
    results["outcome_rates"] = {
        "all": {
            label: {
                "restaurants": int(mask.sum()),
                "c_range_rate": round(float(outcomes["c_range"][mask].mean()), 4),
                "non_a_rate": round(float(outcomes["non_a"][mask].mean()), 4),
            }
            for label, mask in (("with_complaint", has_complaint), ("without", ~has_complaint))
        },
        "within_v2_band": by_band,
    }

    cv: dict[str, Any] = {}
    for key, outcome in outcomes.items():
        predictions = cross_validated(frame, outcome)
        cv[key] = {
            "auc": {name: round(fast_auc(pred, outcome), 4) for name, pred in predictions.items()},
            "gain_vs_v2_only": {
                name: paired_bootstrap(predictions["v2_only"], predictions[name], outcome)
                for name in MODELS
                if name != "v2_only"
            },
        }
    results["cross_validated_logistic"] = cv

    dates = pd.to_datetime(frame["target_date"])
    cutoff = dates.quantile(0.6)
    train, test = (dates < cutoff).to_numpy(), (dates >= cutoff).to_numpy()
    out_of_time: dict[str, Any] = {
        "cutoff_target_date": str(cutoff.date()),
        "train_restaurants": int(train.sum()),
        "test_restaurants": int(test.sum()),
    }
    for key, outcome in outcomes.items():
        aucs, coefficients = {}, {}
        for name, columns in MODELS.items():
            x = model_matrix(frame, columns)
            predict, coefficient = fit_logistic(x[train], outcome[train])
            aucs[name] = round(fast_auc(predict(x[test]), outcome[test]), 4)
            coefficients[name] = dict(
                zip(["intercept", *columns], coefficient.values(), strict=True)
            )
        out_of_time[key] = {"auc": aucs, "standardized_coefficients": coefficients}
    results["out_of_time"] = out_of_time

    rules = {}
    capped = frame["complaints_365d"].clip(upper=2) / 2
    for points in (5, 10, 15):
        candidate = frame["v2"] * 100 / (100 + points) + capped * points * 100 / (100 + points)
        rules[f"v2_plus_{points}_points"] = {
            key: round(fast_auc(candidate.to_numpy(), outcome), 4)
            for key, outcome in outcomes.items()
        }
    results["additive_rule_candidates"] = rules

    gain = cv["c_range"]["gain_vs_v2_only"]["v2_plus_311"]
    useful = gain["mean_gain"] >= MIN_USEFUL_GAIN and gain["ci95_low"] > 0
    results["decision"] = {
        "rule": f"add to score only if CV AUC gain >= {MIN_USEFUL_GAIN} and bootstrap 95% CI > 0",
        "c_range_gain": gain,
        "add_311_to_score": bool(useful),
        "recommendation": (
            "311 adds measurable signal; propose a v3 component and re-check out of time."
            if useful
            else "Keep 311 as a displayed context layer; it does not justify a score change."
        ),
    }
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--complaints", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    features = build_features(args.snapshot)
    merged, window = complaint_features(features, args.snapshot, args.complaints)
    covered = merged[merged["covered"]].reset_index(drop=True)
    report = {
        "methodology_version": "risk_backtest_311_v1_2026_11",
        "snapshot": args.snapshot.name,
        "complaints_run": args.complaints.name,
        **window,
        "restaurants_in_v2_backtest": len(merged),
        "restaurants_with_full_311_lookback": len(covered),
        "full_sample_v2_auc_c_range": round(
            auc(v2_score(merged), merged["target_score"] >= C_THRESHOLD), 4
        ),
        **evaluate(covered),
        "limitations": [
            "Same single-snapshot, survivor-biased sample as the v2 back-test.",
            "311 complaints are unverified reports; matching drops shared addresses.",
            "Additive rule weights were chosen on the same data and are optimistic.",
        ],
    }
    args.output.write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(
        json.dumps(
            {key: report[key] for key in ("coverage", "cross_validated_logistic", "decision")},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
