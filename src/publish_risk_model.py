"""Transactionally publish one scored Inspection Risk Model (XGBoost) run to Supabase.

The input is the directory written by ``src.risk_model`` (``output/risk_model/<snapshot>``)
plus the evaluation report. Publishing the same scores again only verifies the existing run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import psycopg
from psycopg.types.json import Jsonb

from src.config import get_settings
from src.publish_supabase import SupabasePublishError, validate_database_url
from src.risk_model import MODEL_VERSION, REPORT_PATH, read_parquet


class RiskModelArtifactError(ValueError):
    """The scores directory or report is incomplete or inconsistent."""


@dataclass(frozen=True)
class RiskModelPublishResult:
    run_id: str
    already_published: bool
    scored_restaurants: int


def load_artifact(
    scores_dir: Path, report_path: Path
) -> tuple[dict[str, Any], dict[str, Any], pd.DataFrame]:
    """Load and cross-check the manifest, report and scores before any database work."""

    manifest_path = scores_dir / "manifest.json"
    scores_path = scores_dir / "risk_model_scores.parquet"
    for path in (manifest_path, scores_path, report_path):
        if not path.is_file():
            raise RiskModelArtifactError(f"Missing {path}.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    digest = hashlib.sha256(scores_path.read_bytes()).hexdigest()
    if digest != manifest.get("scores_sha256") or digest != report.get("scores_sha256"):
        raise RiskModelArtifactError("Scores do not match the manifest and report hashes.")
    if (
        manifest.get("model_version") != MODEL_VERSION
        or report.get("model_version") != MODEL_VERSION
    ):
        raise RiskModelArtifactError(f"Expected model version {MODEL_VERSION}.")
    scores = read_parquet(scores_path)
    validate_scores(scores, manifest)
    return manifest, report, scores


def validate_scores(scores: pd.DataFrame, manifest: dict[str, Any]) -> None:
    if len(scores) != manifest.get("rows") or scores.empty:
        raise RiskModelArtifactError("Row count does not match the manifest.")
    if not scores["camis"].astype(str).str.fullmatch(r"\d{8}").all():
        raise RiskModelArtifactError("Every CAMIS must be eight digits.")
    if scores["camis"].duplicated().any():
        raise RiskModelArtifactError("Duplicate CAMIS in scores.")
    if (
        not scores["probability"].between(0, 1).all()
        or not scores["percentile"].between(0, 100).all()
    ):
        raise RiskModelArtifactError("Probability or percentile out of range.")
    for drivers in scores["drivers"]:
        if not isinstance(json.loads(drivers), list):
            raise RiskModelArtifactError("Drivers must be a JSON array.")


def run_id_for(manifest: dict[str, Any]) -> str:
    canonical = json.dumps(
        {
            key: manifest[key]
            for key in ("model_version", "restaurant_snapshot_id", "scores_sha256")
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def write_run(
    cursor: psycopg.Cursor[Any],
    manifest: dict[str, Any],
    report: dict[str, Any],
    scores: pd.DataFrame,
) -> RiskModelPublishResult:
    """Insert one run inside the caller's transaction (idempotent)."""

    run_id = run_id_for(manifest)
    existing = cursor.execute(
        "select published_at from private_risk_model.runs where run_id = %s", (run_id,)
    ).fetchone()
    if existing is not None:
        return RiskModelPublishResult(run_id, True, len(scores))
    cursor.execute(
        """insert into private_risk_model.runs (
            run_id, model_version, restaurant_snapshot_id, enrichment_id, as_of_date,
            scored_restaurants, evaluation, feature_labels
        ) values (%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            run_id,
            manifest["model_version"],
            manifest["restaurant_snapshot_id"],
            manifest.get("enrichment_id"),
            manifest["as_of_date"],
            len(scores),
            Jsonb(report["evaluation"]),
            Jsonb(manifest["feature_labels"]),
        ),
    )
    cursor.executemany(
        """insert into private_risk_model.scores (
            run_id, camis, probability, percentile, prior_scored_inspections, drivers
        ) values (%s,%s,%s,%s,%s,%s::jsonb)""",
        [
            (
                run_id,
                str(row.camis),
                float(row.probability),
                float(row.percentile),
                int(row.prior_scored_inspections),
                row.drivers,
            )
            for row in scores.itertuples(index=False)
        ],
    )
    # The commit marker: the API view only reads runs with published_at set.
    cursor.execute(
        "update private_risk_model.runs set published_at = now() where run_id = %s", (run_id,)
    )
    return RiskModelPublishResult(run_id, False, len(scores))


def publish(
    scores_dir: Path, report_path: Path, database_url: str | None
) -> RiskModelPublishResult:
    manifest, report, scores = load_artifact(scores_dir, report_path)
    try:
        with (
            psycopg.connect(
                validate_database_url(database_url),
                autocommit=False,
                connect_timeout=15,
                application_name="nyc-risk-model-publisher",
                prepare_threshold=None,
                sslmode="require",
            ) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute("set local lock_timeout = '10s'")
            cursor.execute("set local statement_timeout = '5min'")
            return write_run(cursor, manifest, report, scores)
    except (psycopg.Error, OSError) as exc:
        raise SupabasePublishError(f"Risk model publication failed: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scores", type=Path, required=True, help="output/risk_model/<snapshot_id>"
    )
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    parser.add_argument(
        "--publish-report",
        type=Path,
        default=Path("reports/supabase_risk_model_publish_report.json"),
    )
    args = parser.parse_args()
    result = publish(args.scores, args.report, get_settings().supabase_db_url)
    payload = asdict(result)
    args.publish_report.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
