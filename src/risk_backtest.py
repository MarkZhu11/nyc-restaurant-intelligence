"""As-of back-test for the inspection risk triage score.

For every restaurant whose latest routine inspection ("Cycle Inspection / Initial
Inspection") has at least two scored inspections before it, features are computed
from the earlier inspections only, and the outcome is the score of that latest
routine inspection. This is the evidence used to choose the v2 components and weights
in ``supabase/migrations/20261119180000_risk_rules_v2.sql``.

Limitations: one snapshot, active restaurants only (survivor bias), history limited to
about three years, and the outcome is an inspection score, not a food-safety event.

Usage::

    python -m src.risk_backtest --snapshot data/staging/<snapshot_id>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

OUTPUT_PATH = Path("reports/risk_backtest_v2.json")
ROUTINE_TYPES = (
    "Cycle Inspection / Initial Inspection",
    "Pre-permit (Operational) / Initial Inspection",
)
C_THRESHOLD = 28
A_THRESHOLD = 14
V2_WEIGHTS = {"routine_average": 45, "latest_scored": 25, "non_a_share": 20, "recent_repeats": 10}
BAND_EDGES = [-1, 24.5, 49.5, 74.5, 101]
BAND_LABELS = ["low", "watch", "elevated", "high"]


def build_features(snapshot_dir: Path) -> pd.DataFrame:
    """Return one row per evaluable restaurant with as-of features and the outcome."""

    inspections = (snapshot_dir / "inspections.parquet").as_posix()
    violations = (snapshot_dir / "violations.parquet").as_posix()
    routine = ", ".join(f"'{value}'" for value in ROUTINE_TYPES)
    connection = duckdb.connect()
    connection.execute(
        f"""
        create table scored as
        select
            i.camis, i.inspection_id, i.inspection_date, i.inspection_type, i.score, i.grade,
            i.inspection_type in ({routine}) as is_routine,
            coalesce(max((lower(v.critical_flag) = 'critical')::int), 0) as has_critical
        from '{inspections}' i
        left join '{violations}' v using (inspection_id)
        where i.score is not null
          and i.inspection_type not like 'Inter-Agency Task Force%'
        group by all
        """
    )
    connection.execute(
        """
        create table target as
        select camis, inspection_date as target_date, score as target_score
        from (
            select *, row_number() over (
                partition by camis order by inspection_date desc, inspection_id desc
            ) as rank
            from scored
            where inspection_type = 'Cycle Inspection / Initial Inspection'
        )
        where rank = 1
        """
    )
    connection.execute(
        """
        create table prior as
        select
            s.*, t.target_date, t.target_score,
            row_number() over (
                partition by s.camis order by s.inspection_date desc, s.inspection_id desc
            ) as recency
        from scored s
        join target t on t.camis = s.camis and s.inspection_date < t.target_date
        """
    )
    connection.execute(
        """
        create table prior_routine as
        select *, row_number() over (
            partition by camis order by inspection_date desc, inspection_id desc
        ) as routine_recency
        from prior
        where is_routine
        """
    )
    features = connection.execute(
        f"""
        with base as (
            select
                camis,
                count(*) as prior_scored_count,
                max(score) filter (where recency = 1) as latest_scored,
                max(target_date) - max(inspection_date) as gap_days,
                avg(has_critical) as critical_rate,
                sum(has_critical) as critical_count,
                avg((grade in ('B', 'C'))::int) filter (
                    where grade in ('A', 'B', 'C')
                ) as non_a_share
            from prior
            group by camis
        ),
        routine as (
            select
                camis,
                avg(score) filter (where routine_recency <= 3) as routine_average,
                max(score) filter (where routine_recency = 1)
                    - max(score) filter (where routine_recency = 2) as routine_change
            from prior_routine
            group by camis
        ),
        repeats as (
            select camis, count(*) as recent_repeats
            from (
                select p.camis, v.violation_code
                from prior p
                join '{violations}' v using (inspection_id)
                where p.recency <= 3
                group by 1, 2
                having count(distinct p.inspection_id) >= 2
            )
            group by camis
        )
        select
            t.camis, t.target_date, t.target_score, b.prior_scored_count, b.latest_scored,
            b.gap_days,
            b.critical_rate, b.critical_count, b.non_a_share,
            r.routine_average, r.routine_change,
            coalesce(rp.recent_repeats, 0) as recent_repeats
        from target t
        join base b using (camis)
        left join routine r using (camis)
        left join repeats rp using (camis)
        where b.prior_scored_count >= 2
        order by t.camis
        """
    ).fetchdf()
    numeric = [column for column in features.columns if column not in ("camis", "target_date")]
    features[numeric] = features[numeric].astype("float64")
    return features


def auc(values: pd.Series, outcome: pd.Series) -> float | None:
    """Rank-based ROC AUC that ignores missing values."""

    mask = values.notna()
    scores = values[mask].astype(float)
    labels = outcome[mask].astype(int)
    positives = int(labels.sum())
    negatives = len(labels) - positives
    if positives == 0 or negatives == 0:
        return None
    ranks = scores.rank().to_numpy()
    rank_sum = ranks[labels.to_numpy() == 1].sum()
    return float((rank_sum - positives * (positives + 1) / 2) / (positives * negatives))


def v1_score(features: pd.DataFrame) -> pd.Series:
    """Approximate v1 (without the peer component, which needs enrichment data)."""

    latest = features["latest_scored"]
    points = pd.DataFrame(
        {
            "latest": np.select([latest <= 13, latest <= 27], [0, 15], 30),
            "trend": np.where(
                features["routine_change"].isna(),
                np.nan,
                np.where(features["routine_change"] > 0, 10, 0),
            ),
            "critical": np.select(
                [
                    features["critical_count"] == 0,
                    features["critical_count"] == 1,
                    features["critical_count"] == 2,
                ],
                [0, 7, 13],
                20,
            ),
            "repeats": np.minimum(features["recent_repeats"], 3) * 5,
            "non_a": (features["non_a_share"] * 10).round(),
            "recency": np.select(
                [features["gap_days"] <= 180, features["gap_days"] <= 365], [0, 2], 5
            ),
        }
    )
    weights = {"latest": 30, "trend": 10, "critical": 20, "repeats": 15, "non_a": 10, "recency": 5}
    available = sum(points[key].notna() * weight for key, weight in weights.items())
    raw = sum(points[key].fillna(0) for key in weights)
    return raw * 100 / available


def v2_score(features: pd.DataFrame) -> pd.Series:
    """The v2 formula, identical to the SQL view."""

    def scaled(series: pd.Series, weight: int) -> pd.Series:
        return (series.clip(upper=C_THRESHOLD) / C_THRESHOLD * weight).round(1)

    points = pd.DataFrame(
        {
            "routine_average": scaled(features["routine_average"], 45),
            "latest_scored": scaled(features["latest_scored"], 25),
            "non_a_share": (features["non_a_share"] * 20).round(1),
            "recent_repeats": (features["recent_repeats"].clip(upper=3) / 3 * 10).round(1),
        }
    )
    available = sum(points[key].notna() * weight for key, weight in V2_WEIGHTS.items())
    raw = sum(points[key].fillna(0) for key in V2_WEIGHTS)
    return (raw * 100 / available).round()


def build_report(features: pd.DataFrame) -> dict[str, Any]:
    c_range = features["target_score"] >= C_THRESHOLD
    non_a = features["target_score"] >= A_THRESHOLD
    single = {
        name: {
            "auc_c_range": auc(features[column], c_range),
            "auc_non_a": auc(features[column], non_a),
            "coverage": round(float(features[column].notna().mean()), 4),
        }
        for name, column in (
            ("routine_average", "routine_average"),
            ("latest_scored", "latest_scored"),
            ("non_a_share", "non_a_share"),
            ("recent_repeats", "recent_repeats"),
            ("critical_rate", "critical_rate"),
            ("critical_count", "critical_count"),
            ("routine_change", "routine_change"),
            ("days_since_previous_inspection", "gap_days"),
        )
    }
    scores = {"v1_without_peer": v1_score(features), "v2": v2_score(features)}
    bands = pd.cut(scores["v2"], BAND_EDGES, labels=BAND_LABELS)
    band_table = (
        pd.DataFrame({"band": bands, "c_range": c_range, "non_a": non_a})
        .groupby("band", observed=True)
        .agg(
            restaurants=("c_range", "size"),
            next_routine_c_range_rate=("c_range", "mean"),
            next_routine_non_a_rate=("non_a", "mean"),
        )
        .round(4)
    )
    return {
        "methodology_version": "risk_rules_v2_2026_11",
        "evaluable_restaurants": len(features),
        "outcome": "score of the latest Cycle Inspection / Initial Inspection",
        "base_rates": {
            "c_range": round(float(c_range.mean()), 4),
            "non_a": round(float(non_a.mean()), 4),
        },
        "single_feature_auc": single,
        "score_auc": {
            name: {"auc_c_range": auc(score, c_range), "auc_non_a": auc(score, non_a)}
            for name, score in scores.items()
        },
        "v2_band_outcomes": {
            str(band): {
                key: (int(value) if key == "restaurants" else float(value))
                for key, value in row.items()
            }
            for band, row in band_table.iterrows()
        },
        "limitations": [
            "Single snapshot of active restaurants: closed ones are missing (survivor bias).",
            "History covers roughly three years before each restaurant's latest inspection.",
            "The outcome is an inspection score, not an illness or food-safety event.",
            "AUC around 0.68-0.70 supports triage ordering, not individual prediction.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot",
        type=Path,
        required=True,
        help="Transform staging directory with inspections/violations parquet",
    )
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    report = build_report(build_features(args.snapshot))
    report["snapshot"] = args.snapshot.name

    def rounded(value: Any) -> Any:
        if isinstance(value, float):
            return round(value, 4)
        if isinstance(value, dict):
            return {key: rounded(item) for key, item in value.items()}
        return value

    args.output.write_text(json.dumps(rounded(report), indent=2, sort_keys=True) + "\n")
    print(json.dumps(rounded(report["score_auc"]), indent=2))


if __name__ == "__main__":
    main()
