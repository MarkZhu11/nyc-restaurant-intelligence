"""As-of back-test for the outdoor dining adoption score.

Question: among restaurants without an outdoor dining license at a cutoff date T, which
signals measured at T identify the ones that obtain a Dining Out NYC license during the
next ``horizon`` days? Licenses are dated by ``license_issue_date`` of their auto-accepted
restaurant match; a restaurant's adoption date is its earliest such issue date.

Features are computed only from licenses issued before T and inspections before T:

* ``peers_100m``       outdoor restaurants (at T) within 100 m;
* ``cuisine_rate``     citywide outdoor share of the restaurant's cuisine at T, shrunk
                       toward the city rate with a prior of ``CUISINE_PRIOR`` restaurants;
* ``nta_rate``         outdoor share of the restaurant's NTA at T;
* ``nta_cuisine_rate`` outdoor share of the same cuisine in the same NTA at T (self
                       excluded), shrunk the same way;
* ``grade_a``          latest A/B/C grade before T is A;
* ``tenure_years``     years since the first inspection on record before T;
* ``peers_250m``       outdoor restaurants (at T) within 250 m;
* ``shared_address``   five or more restaurants share the address (food hall, mall,
                       airport), a proxy for no street frontage of its own;
* ``same_site``        an outdoor restaurant at T within 10 m or in the same BIN (a shared
                       building or a probable license-matching error).

Limitations: one license snapshot (expired licenses are not matched, so earlier
adopters that lapsed look like non-adopters), survivor bias (restaurants that closed are
absent), and an issue date may be a renewal rather than a first license. The diagnostics
block reports the issue-date distribution so the last point can be judged.

Usage::

    python -m src.outdoor_dining_backtest --snapshot data/staging/<snapshot_id> \
        --enrichment data/enrichment/staging/<enrichment_id>
"""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.risk_backtest import auc

OUTPUT_PATH = Path("reports/outdoor_dining_backtest.json")
CUISINE_PRIOR = 20.0
SHARED_ADDRESS_MIN = 5
INDEX_CAP = 3.0
HORIZON_DAYS = 180
FEATURES = (
    "peers_100m",
    "peers_250m",
    "closeness",
    "shared_address",
    "cuisine_rate",
    "nta_rate",
    "nta_cuisine_rate",
    "grade_a",
    "tenure_years",
    "same_site",
)
# Components of the candidate score, each scaled to 0..1 before weighting.
COMPONENTS = (
    "street_cluster",
    "cuisine_fit",
    "neighborhood_cuisine_fit",
    "neighborhood_rate",
)
SHARED_ADDRESS_FACTOR = 0.5
PEER_CAP = 5


def _path(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


def _connect(snapshot_dir: Path, enrichment_dir: Path) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    for view, path in (
        ("restaurants", snapshot_dir / "restaurants.parquet"),
        ("inspections", snapshot_dir / "inspections.parquet"),
        ("bridge", enrichment_dir / "bridge_restaurant_nta2020.parquet"),
        ("licenses", enrichment_dir / "dining_out_locations.parquet"),
        ("matches", enrichment_dir / "restaurant_dining_out_matches.parquet"),
    ):
        connection.execute(f"create view {view} as select * from read_parquet('{_path(path)}')")
    connection.execute(
        """
        create table adoption as
        select
            m.camis,
            min(cast(l.license_issue_date as date)) as adopted_on,
            bool_or(m.review_status = 'auto_accepted') as accepted,
            bool_or(m.review_status = 'needs_review') as pending
        from matches m
        join licenses l using (enrichment_id, location_id)
        group by m.camis
        """
    )
    connection.execute(
        """
        create table base as
        select
            r.camis,
            coalesce(nullif(trim(r.cuisine_description), ''), 'Unknown') as cuisine,
            nullif(trim(r.bin), '') as bin,
            upper(concat_ws('|', trim(r.building), trim(r.street), trim(r.zipcode))) as address_key,
            b.nta_code,
            b.latitude,
            b.longitude,
            first.first_inspection,
            a.adopted_on,
            coalesce(a.accepted, false) as accepted,
            coalesce(a.pending, false) and not coalesce(a.accepted, false) as pending_only
        from restaurants r
        join bridge b on b.camis = r.camis
        left join adoption a on a.camis = r.camis
        left join (
            select camis, min(inspection_date) as first_inspection
            from inspections
            where inspection_date > date '1901-01-01'
            group by camis
        ) first on first.camis = r.camis
        where b.match_status in ('matched', 'ambiguous_boundary') and b.nta_code is not null
        """
    )
    return connection


def diagnostics(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    by_month = connection.execute(
        """
        select strftime(cast(l.license_issue_date as date), '%Y-%m') as month,
               l.license_type, count(*) as licenses
        from matches m join licenses l using (enrichment_id, location_id)
        where m.review_status = 'auto_accepted'
        group by all order by month, license_type
        """
    ).fetchall()
    licenses = connection.execute(
        """
        select license_type, license_status, is_active, count(*)
        from licenses group by all order by 4 desc
        """
    ).fetchall()
    data_as_of = connection.execute(
        "select max(cast(license_issue_date as date)) from licenses"
    ).fetchone()[0]
    return {
        "accepted_matches_by_issue_month": [
            {"month": month, "license_type": kind, "licenses": count}
            for month, kind, count in by_month
        ],
        "licenses_by_type_status": [
            {"license_type": a, "license_status": b, "is_active": c, "count": d}
            for a, b, c, d in licenses
        ],
        "latest_issue_date": data_as_of.isoformat() if data_as_of else None,
    }


def build_features(
    connection: duckdb.DuckDBPyConnection, cutoff: date, horizon_days: int = HORIZON_DAYS
) -> pd.DataFrame:
    """One row per restaurant that existed at ``cutoff`` without an outdoor license."""

    end = cutoff + timedelta(days=horizon_days)
    connection.execute(
        f"""
        create or replace table at_t as
        select
            *,
            accepted and adopted_on < date '{cutoff}' as outdoor_t
        from base
        where first_inspection < date '{cutoff}'
        """
    )
    return connection.execute(
        f"""
        with city as (
            select avg(outdoor_t::int) as rate from at_t
        ),
        cuisine as (
            select cuisine, count(*) as n, sum(outdoor_t::int) as k from at_t group by cuisine
        ),
        nta as (
            select nta_code, avg(outdoor_t::int) as rate from at_t group by nta_code
        ),
        nta_cuisine as (
            select nta_code, cuisine, count(*) as n, sum(outdoor_t::int) as k
            from at_t group by nta_code, cuisine
        ),
        outdoor as (
            select camis, bin, latitude, longitude from at_t
            where outdoor_t and latitude is not null
        ),
        universe as (
            select * from at_t
            where not outdoor_t
              and not pending_only
              -- adopted before T but via a lapsed/unmatched license is not observable;
              -- restaurants adopting after the horizon count as non-adopters.
        ),
        pairs as (
            select
                u.camis,
                2 * 6371000 * asin(sqrt(
                    power(sin(radians(o.latitude - u.latitude) / 2), 2)
                    + cos(radians(u.latitude)) * cos(radians(o.latitude))
                    * power(sin(radians(o.longitude - u.longitude) / 2), 2)
                )) as meters
            from universe u
            join outdoor o
              on o.latitude between u.latitude - 0.0045 and u.latitude + 0.0045
             and o.longitude between u.longitude - 0.006 and u.longitude + 0.006
            where u.latitude is not null
        ),
        near as (
            select camis,
                   count(*) filter (where meters <= 100) as peers_100m,
                   count(*) filter (where meters <= 250) as peers_250m,
                   min(meters) as nearest_m
            from pairs group by camis
        ),
        address as (
            select address_key, count(*) as restaurants_at_address
            from base group by address_key
        ),
        same_bin as (
            select distinct u.camis
            from universe u join outdoor o on o.bin = u.bin and u.bin is not null
        ),
        grade as (
            select camis, arg_max(grade, inspection_date) as grade
            from inspections
            where grade in ('A', 'B', 'C') and inspection_date < date '{cutoff}'
            group by camis
        )
        select
            u.camis,
            u.nta_code,
            u.cuisine,
            coalesce(near.peers_100m, 0)::double as peers_100m,
            coalesce(near.peers_250m, 0)::double as peers_250m,
            near.nearest_m,
            -coalesce(near.nearest_m, 500) as closeness,
            city.rate as city_rate,
            (coalesce(a.restaurants_at_address, 1) >= {SHARED_ADDRESS_MIN})::int::double
                as shared_address,
            (c.k + {CUISINE_PRIOR} * city.rate) / (c.n + {CUISINE_PRIOR}) as cuisine_rate,
            nta.rate as nta_rate,
            -- same NTA and cuisine, self excluded (self is not outdoor at T)
            (nc.k + {CUISINE_PRIOR} * nta.rate) / (nc.n - 1 + {CUISINE_PRIOR})
                as nta_cuisine_rate,
            case when g.grade is null then null else (g.grade = 'A')::int::double end as grade_a,
            date_diff('day', u.first_inspection, date '{cutoff}') / 365.25 as tenure_years,
            (coalesce(near.nearest_m, 1e9) <= 10 or sb.camis is not null)::int::double
                as same_site,
            (u.accepted and u.adopted_on >= date '{cutoff}' and u.adopted_on < date '{end}')
                ::int as adopted
        from universe u
        cross join city
        left join near using (camis)
        left join address a on a.address_key = u.address_key
        left join same_bin sb using (camis)
        left join cuisine c using (cuisine)
        left join nta using (nta_code)
        left join nta_cuisine nc on nc.nta_code = u.nta_code and nc.cuisine = u.cuisine
        left join grade g using (camis)
        order by u.camis
        """
    ).fetchdf()


def _index(rate: pd.Series, city: pd.Series) -> pd.Series:
    """Rate relative to the city rate at the same cutoff, capped and scaled to 0..1."""

    return np.minimum(rate / city, INDEX_CAP) / INDEX_CAP


def components(features: pd.DataFrame) -> pd.DataFrame:
    """Score components on 0..1. Rates are indexed to the city rate so the scale does not
    drift as overall adoption grows; missing stays missing."""

    city = features["city_rate"]
    return pd.DataFrame(
        {
            "street_cluster": np.minimum(features["peers_250m"], PEER_CAP) / PEER_CAP,
            "cuisine_fit": _index(features["cuisine_rate"], city),
            "neighborhood_cuisine_fit": _index(features["nta_cuisine_rate"], city),
            "neighborhood_rate": _index(features["nta_rate"], city),
        },
        index=features.index,
    )


def fit_logistic(x: np.ndarray, y: np.ndarray, iterations: int = 50) -> np.ndarray:
    """Newton/IRLS logistic regression with a small ridge; returns [intercept, *coefs]."""

    design = np.column_stack([np.ones(len(x)), x])
    beta = np.zeros(design.shape[1])
    ridge = np.eye(design.shape[1]) * 1e-3
    ridge[0, 0] = 0
    for _ in range(iterations):
        p = 1 / (1 + np.exp(-design @ beta))
        gradient = design.T @ (y - p) - ridge @ beta
        hessian = design.T @ (design * (p * (1 - p))[:, None]) + ridge
        step = np.linalg.solve(hessian, gradient)
        beta += step
        if np.max(np.abs(step)) < 1e-8:
            break
    return beta


def points_from_coefficients(coefficients: dict[str, float]) -> dict[str, int]:
    """Normalize positive coefficients to integer points summing to 100."""

    positive = {key: max(value, 0.0) for key, value in coefficients.items()}
    total = sum(positive.values())
    if total == 0:
        return {key: 0 for key in coefficients}
    raw = {key: value * 100 / total for key, value in positive.items()}
    points = {key: int(round(value / 5) * 5) for key, value in raw.items()}
    drift = 100 - sum(points.values())
    if drift:
        largest = max(points, key=points.get)
        points[largest] += drift
    return points


def score(frame: pd.DataFrame, points: dict[str, int]) -> pd.Series:
    """Score 0..100 renormalized over available components."""

    available = sum(frame[key].notna() * weight for key, weight in points.items())
    raw = sum(frame[key].fillna(0) * weight for key, weight in points.items())
    return (raw * 100 / available.replace(0, np.nan)).round(1)


def capture(values: pd.Series, outcome: pd.Series, share: float) -> dict[str, float]:
    """Adoption rate among the top ``share`` by value, and its lift over the base rate."""

    ordered = outcome[values.sort_values(ascending=False, kind="stable").index]
    top = ordered.head(max(1, int(len(ordered) * share)))
    base = float(outcome.mean())
    rate = float(top.mean())
    return {"top_share": share, "adoption_rate": round(rate, 4), "lift": round(rate / base, 2)}


FIXED_SCHEMES = {
    "fixed_equal": {
        "street_cluster": 25,
        "cuisine_fit": 25,
        "neighborhood_cuisine_fit": 25,
        "neighborhood_rate": 25,
    },
    "fixed_local": {
        "street_cluster": 25,
        "cuisine_fit": 25,
        "neighborhood_cuisine_fit": 30,
        "neighborhood_rate": 20,
    },
}


def gated_score(frame: pd.DataFrame, points: dict[str, int]) -> pd.Series:
    """Weighted score, halved for shared-address venues (a gate, not a weighted point:
    almost every restaurant passes it, so as a weight it swamps the ranking)."""

    raw = score(components(frame), points)
    return (raw * np.where(frame["shared_address"] == 1, SHARED_ADDRESS_FACTOR, 1.0)).round(1)


def _bands(scored: pd.Series, outcome: pd.Series) -> dict[str, dict[str, float | int | None]]:
    result = {}
    for band, mask in (
        ("0-24", scored < 25),
        ("25-49", (scored >= 25) & (scored < 50)),
        ("50-74", (scored >= 50) & (scored < 75)),
        ("75-100", scored >= 75),
    ):
        result[band] = {
            "restaurants": int(mask.sum()),
            "adoption_rate": round(float(outcome[mask].mean()), 4) if mask.any() else None,
        }
    return result


def evaluate(
    connection: duckdb.DuckDBPyConnection,
    cutoffs: list[date],
    horizon_days: int,
) -> dict[str, Any]:
    frames = {cutoff: build_features(connection, cutoff, horizon_days) for cutoff in cutoffs}
    train_cutoff = cutoffs[0]
    train = frames[train_cutoff]
    train_components = components(train)[list(COMPONENTS)]
    complete = train_components.notna().all(axis=1) & (train["shared_address"] == 0)
    beta = fit_logistic(
        train_components[complete].to_numpy(dtype=float),
        train.loc[complete, "adopted"].to_numpy(dtype=float),
    )
    coefficients = dict(zip(COMPONENTS, (float(value) for value in beta[1:]), strict=True))
    schemes = {"fitted": points_from_coefficients(coefficients), **FIXED_SCHEMES}

    results = []
    for cutoff, frame in frames.items():
        outcome = frame["adopted"]
        shared = frame["shared_address"] == 1
        entry: dict[str, Any] = {
            "cutoff": cutoff.isoformat(),
            "role": "fit" if cutoff == train_cutoff else "holdout",
            "restaurants": int(len(frame)),
            "adopters": int(outcome.sum()),
            "base_rate": round(float(outcome.mean()), 4),
            "feature_auc": {
                name: None if (value := auc(frame[name], outcome)) is None else round(value, 3)
                for name in FEATURES
            },
            "component_auc": {
                name: None if (value := auc(column, outcome)) is None else round(value, 3)
                for name, column in components(frame).items()
            },
            "shared_address": {
                "restaurants": int(shared.sum()),
                "adoption_rate": round(float(outcome[shared].mean()), 4) if shared.any() else None,
            },
            "adoption_rate_same_site": round(float(outcome[frame["same_site"] == 1].mean()), 4)
            if (frame["same_site"] == 1).any()
            else None,
            "schemes": {},
        }
        for name, points in schemes.items():
            scored = gated_score(frame, points)
            clean = frame["same_site"] == 0
            entry["schemes"][name] = {
                "score_auc": round(auc(scored, outcome) or 0, 3),
                "score_auc_excluding_same_site": round(auc(scored[clean], outcome[clean]) or 0, 3),
                "capture": [capture(scored.fillna(-1), outcome, share) for share in (0.05, 0.1)],
                "bands": _bands(scored, outcome),
            }
        results.append(entry)
    top_cuisines = (
        frames[cutoffs[-1]]
        .groupby("cuisine")
        .agg(restaurants=("camis", "size"), cuisine_rate=("cuisine_rate", "first"))
        .sort_values("restaurants", ascending=False)
        .head(25)
        .reset_index()
    )
    return {
        "horizon_days": horizon_days,
        "index_cap": INDEX_CAP,
        "peer_cap_250m": PEER_CAP,
        "shared_address_min": SHARED_ADDRESS_MIN,
        "shared_address_factor": SHARED_ADDRESS_FACTOR,
        "logistic_coefficients_on_0_1_components": {
            key: round(value, 4) for key, value in coefficients.items()
        },
        "schemes": schemes,
        "results": results,
        "cuisine_rates_latest_cutoff": top_cuisines.round(4).to_dict("records"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--enrichment", type=Path, required=True)
    parser.add_argument(
        "--cutoffs",
        default="2025-10-01,2026-01-01,2026-04-01",
        help="Comma-separated cutoff dates; the first is used to fit the weights.",
    )
    parser.add_argument("--horizon-days", type=int, default=HORIZON_DAYS)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    connection = _connect(args.snapshot, args.enrichment)
    report = {"diagnostics": diagnostics(connection)}
    cutoffs = [date.fromisoformat(value) for value in args.cutoffs.split(",")]
    report.update(evaluate(connection, cutoffs, args.horizon_days))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in report if key != "diagnostics"}, indent=2))


if __name__ == "__main__":
    main()
