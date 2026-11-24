"""Neighborhood (2020 NTA) triage lists for the inspection risk score, with 311 context.

Produces, for one core snapshot + enrichment (+ optional 311 build):

* ``restaurant_rank_by_nta.csv``: every restaurant with a displayable risk band, ranked
  inside its NTA (risk score desc, then evidence, then recent routine average), with the
  score components and 311 complaint counts as context columns.
* ``nta_summary.csv``: one row per NTA, ranked by the expected share of restaurants whose
  next routine inspection lands in the C range (from the v2 back-test band outcome rates),
  plus 311 complaint density.

The risk score mirrors ``supabase/migrations/20261119180000_risk_rules_v2.sql`` exactly; 311
counts are displayed next to it and are not part of the score.

Usage::

    python -m src.neighborhood_triage --snapshot data/staging/<snapshot_id> \
        --enrichment data/enrichment/staging/<enrichment_id> \
        [--complaints data/enrichment/staging/complaints_311/<run>__<snapshot_id>]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.complaints_311 import read_parquet

ROUTINE = (
    "'Cycle Inspection / Initial Inspection'",
    "'Pre-permit (Operational) / Initial Inspection'",
)
WEIGHTS = {
    "routine_average_points": 45,
    "latest_scored_points": 25,
    "non_a_share_points": 20,
    "recent_repeat_points": 10,
}
RATED_BANDS = ("low", "watch", "elevated", "high")
EVIDENCE_ORDER = {"high": 0, "moderate": 1, "limited": 2}
BACKTEST_PATH = Path("reports/risk_backtest_v2.json")
MIN_RATED_FOR_NTA_RANK = 20
DEFAULT_BUDGET = 25


def current_risk_scores(snapshot_dir: Path, enrichment_dir: Path) -> pd.DataFrame:
    """Score every restaurant in the snapshot with rules v2 (same as the SQL view)."""

    con = duckdb.connect()
    for name, path in {
        "i": snapshot_dir / "inspections.parquet",
        "v": snapshot_dir / "violations.parquet",
        "r": snapshot_dir / "restaurants.parquet",
        "b": enrichment_dir / "bridge_restaurant_nta2020.parquet",
        "k": enrichment_dir / "mart_nta_restaurant_kpi.parquet",
    }.items():
        con.execute(f"create view {name} as select * from '{path.as_posix()}'")
    routine = ", ".join(ROUTINE)
    frame = con.execute(
        f"""
        with scored as (
          select *, row_number() over (
            partition by camis order by inspection_date desc, inspection_id desc) rk
          from i
          where score is not null and inspection_type not like 'Inter-Agency Task Force%'),
        routine as (
          select *, row_number() over (
            partition by camis order by inspection_date desc, inspection_id desc) rk
          from i where score is not null and inspection_type in ({routine})),
        latest_scored as (
          select camis, score latest_scored_score, inspection_date latest_scored_date,
                 grade latest_scored_grade from scored where rk = 1),
        routine_avg as (
          select camis, avg(score) filter (where rk <= 3) recent_routine_mean_score,
                 count(*) filter (where rk <= 3) recent_routine_count from routine group by camis),
        rollup as (
          select camis, count(score) scored_inspection_count,
                 count(*) filter (where grade in ('A','B','C')) graded_count,
                 count(*) filter (where grade in ('B','C'))::double
                   / nullif(count(*) filter (where grade in ('A','B','C')), 0) non_a_rate
          from i group by camis),
        repeats as (
          select camis, count(*) recent_repeated_code_count from (
            select s.camis, v.violation_code
            from scored s join v using (inspection_id) where s.rk <= 3
            group by 1, 2 having count(distinct s.inspection_id) >= 2) group by camis)
        select r.camis::varchar camis, r.dba, r.boro,
               concat_ws(' ', r.building, r.street) address,
               r.zipcode, r.cuisine_description, b.nta_code, k.nta_name,
               ls.latest_scored_score, ls.latest_scored_date, ls.latest_scored_grade,
               ra.recent_routine_mean_score,
               coalesce(ra.recent_routine_count, 0) recent_routine_count,
               coalesce(ro.scored_inspection_count, 0) scored_inspection_count,
               ro.graded_count, ro.non_a_rate,
               coalesce(rp.recent_repeated_code_count, 0) recent_repeated_code_count
        from r
        left join b on b.camis = r.camis and b.match_status = 'matched'
        left join k on k.nta_code = b.nta_code
        left join latest_scored ls on ls.camis = r.camis
        left join routine_avg ra on ra.camis = r.camis
        left join rollup ro on ro.camis = r.camis
        left join repeats rp on rp.camis = r.camis
        """
    ).fetchdf()

    def scaled(series: pd.Series, weight: int) -> pd.Series:
        return (series.clip(upper=28) * weight / 28).round(1)

    frame["routine_average_points"] = np.where(
        frame.recent_routine_count > 0, scaled(frame.recent_routine_mean_score, 45), np.nan
    )
    frame["latest_scored_points"] = scaled(frame.latest_scored_score, 25)
    frame["non_a_share_points"] = np.where(
        frame.graded_count.fillna(0) > 0, (20 * frame.non_a_rate).round(1), np.nan
    )
    frame["recent_repeat_points"] = np.where(
        frame.scored_inspection_count >= 2,
        (10 * frame.recent_repeated_code_count.clip(upper=3) / 3).round(1),
        np.nan,
    )
    frame["available_weight"] = sum(frame[c].notna() * w for c, w in WEIGHTS.items())
    frame["raw_points"] = sum(frame[c].fillna(0) for c in WEIGHTS)
    frame["risk_score"] = np.where(
        frame.available_weight > 0,
        np.round(frame.raw_points * 100 / frame.available_weight.replace(0, np.nan)),
        np.nan,
    )
    frame["evidence"] = np.select(
        [
            (frame.available_weight == 100) & (frame.recent_routine_count >= 2),
            (frame.available_weight >= 70) & (frame.scored_inspection_count >= 2),
        ],
        ["high", "moderate"],
        "limited",
    )
    frame["band"] = np.select(
        [
            frame.risk_score.isna(),
            frame.evidence == "limited",
            frame.risk_score < 25,
            frame.risk_score < 50,
            frame.risk_score < 75,
        ],
        ["unavailable", "insufficient_evidence", "low", "watch", "elevated"],
        "high",
    )
    return frame


def rank_within_nta(scores: pd.DataFrame, complaints: pd.DataFrame | None) -> pd.DataFrame:
    rated = scores[scores.band.isin(RATED_BANDS) & scores.nta_code.notna()].copy()
    if complaints is not None:
        rated = rated.merge(complaints, on="camis", how="left")
        for column in (
            "complaints_90d",
            "complaints_365d",
            "hygiene_365d",
            "illness_365d",
            "other_365d",
            "complaints_total",
        ):
            rated[column] = rated[column].fillna(0).astype(int)
        rated["shared_address"] = rated["shared_address"].astype("boolean").fillna(False)
    rated["evidence_rank"] = rated.evidence.map(EVIDENCE_ORDER)
    rated = rated.sort_values(
        ["nta_code", "risk_score", "evidence_rank", "recent_routine_mean_score", "camis"],
        ascending=[True, False, True, False, True],
        kind="mergesort",
    )
    rated["nta_rank"] = rated.groupby("nta_code").cumcount() + 1
    rated["nta_rated_restaurants"] = rated.groupby("nta_code")["camis"].transform("size")
    return rated.drop(columns=["evidence_rank"])


def nta_summary(
    scores: pd.DataFrame,
    ranked: pd.DataFrame,
    band_rates: dict[str, dict[str, float]],
    nta_311: pd.DataFrame | None,
    budget: int = DEFAULT_BUDGET,
) -> pd.DataFrame:
    mapped = scores[scores.nta_code.notna()]
    ranked = ranked.copy()
    ranked["expected_c"] = ranked.band.map(
        {band: rates["next_routine_c_range_rate"] for band, rates in band_rates.items()}
    )
    rows = []
    for nta_code, group in ranked.groupby("nta_code"):
        top = group.nsmallest(budget, "nta_rank")
        row = {
            "nta_code": nta_code,
            "nta_name": group.nta_name.iloc[0],
            "restaurants": int((mapped.nta_code == nta_code).sum()),
            "rated_restaurants": len(group),
            "high": int((group.band == "high").sum()),
            "elevated": int((group.band == "elevated").sum()),
            "watch": int((group.band == "watch").sum()),
            "low": int((group.band == "low").sum()),
            "high_or_elevated_share": round(float(group.band.isin(["high", "elevated"]).mean()), 4),
            "median_risk_score": float(group.risk_score.median()),
            "expected_c_range_rate": round(float(group.expected_c.mean()), 4),
            # Workload view: how many C-range next inspections to expect in the NTA.
            "expected_c_range_restaurants": round(float(group.expected_c.sum()), 1),
            "top_budget": len(top),
            "expected_c_range_in_top_budget": round(float(top.expected_c.sum()), 1),
            "expected_c_range_random_budget": round(float(group.expected_c.mean() * len(top)), 1),
        }
        if "complaints_365d" in group:
            row["restaurants_with_311_365d"] = int((group.complaints_365d > 0).sum())
            row["top_budget_with_311_365d"] = int((top.complaints_365d > 0).sum())
        rows.append(row)
    summary = pd.DataFrame(rows)
    if nta_311 is not None:
        summary = summary.merge(
            nta_311[
                [
                    "nta_code",
                    "complaints_365d",
                    "hygiene_365d",
                    "illness_365d",
                    "complaints_per_100_restaurants",
                ]
            ].rename(
                columns={
                    "complaints_365d": "nta_311_complaints_365d",
                    "hygiene_365d": "nta_311_hygiene_365d",
                    "illness_365d": "nta_311_illness_365d",
                    "complaints_per_100_restaurants": "nta_311_per_100_restaurants",
                }
            ),
            on="nta_code",
            how="left",
        )
    eligible = summary.rated_restaurants >= MIN_RATED_FOR_NTA_RANK
    summary["nta_risk_rank"] = (
        summary["expected_c_range_rate"].where(eligible).rank(ascending=False, method="min")
    ).astype("Int64")
    return summary.sort_values(["nta_risk_rank", "nta_code"], na_position="last")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--enrichment", type=Path, required=True)
    parser.add_argument("--complaints", type=Path, default=None)
    parser.add_argument("--budget", type=int, default=DEFAULT_BUDGET)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    out_dir = args.output or Path("output/neighborhood_triage") / args.snapshot.name
    out_dir.mkdir(parents=True, exist_ok=True)

    scores = current_risk_scores(args.snapshot, args.enrichment)
    complaints = nta_311 = None
    if args.complaints is not None:
        complaints = read_parquet(args.complaints / "restaurant_311_summary.parquet")
        complaints["camis"] = complaints["camis"].astype(str)
        nta_path = args.complaints / "nta_311_summary.parquet"
        nta_311 = read_parquet(nta_path) if nta_path.exists() else None
    ranked = rank_within_nta(scores, complaints)
    band_rates = json.loads(BACKTEST_PATH.read_text())["v2_band_outcomes"]
    summary = nta_summary(scores, ranked, band_rates, nta_311, args.budget)

    ranked.to_csv(out_dir / "restaurant_rank_by_nta.csv", index=False)
    summary.to_csv(out_dir / "nta_summary.csv", index=False)
    meta = {
        "snapshot": args.snapshot.name,
        "enrichment": args.enrichment.name,
        "complaints": args.complaints.name if args.complaints else None,
        "restaurants_scored": len(scores),
        "restaurants_ranked": len(ranked),
        "ntas": len(summary),
        "ntas_ranked": int(summary.nta_risk_rank.notna().sum()),
        "band_counts": scores.band.value_counts().to_dict(),
        "budget": args.budget,
    }
    (out_dir / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps(meta, indent=2))
    print(summary.head(15).to_string())


if __name__ == "__main__":
    main()
