"""Run the complete NYC restaurant Raw-to-DuckDB delivery pipeline."""

from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.config import Settings, get_settings
from src.extract import download_snapshot
from src.load import LoadResult, load_transform_output, validate_transform_output
from src.profile import (
    build_model_conflict_markdown,
    profile_snapshot,
    write_profile,
)
from src.quality_report import build_quality_payload, write_quality_report
from src.snapshot import (
    SNAPSHOT_ID_PATTERN,
    CompleteSnapshot,
    find_latest_snapshot,
    validate_complete_snapshot,
)
from src.transform import transform_snapshot
from src.validate import render_lineage_report, validate_database

LOGGER = logging.getLogger(__name__)
PIPELINE_VERSION = 1


@dataclass(frozen=True)
class PipelineResult:
    pipeline_version: int
    run_id: str
    snapshot_id: str
    source_sha256: str
    snapshot_path: Path
    staging_path: Path
    database_path: Path
    reports_dir: Path
    transform_reused: bool
    load_already_committed: bool
    overall_pass: bool
    counts: dict[str, int]
    validation_fingerprint: str
    stages: list[dict[str, Any]]
    outputs: dict[str, str]
    started_at_utc: str
    completed_at_utc: str
    elapsed_seconds: float

    def as_json(self) -> dict[str, Any]:
        payload = asdict(self)
        for field in (
            "snapshot_path",
            "staging_path",
            "database_path",
            "reports_dir",
        ):
            payload[field] = _display_path(getattr(self, field))
        return payload


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path.resolve())


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _stage(name: str, started: float, **details: Any) -> dict[str, Any]:
    return {
        "name": name,
        "status": "PASS",
        "elapsed_seconds": round(time.perf_counter() - started, 6),
        **details,
    }


def run_pipeline(
    snapshot_path: Path,
    *,
    raw_root: Path,
    staging_root: Path,
    database_path: Path,
    reports_dir: Path,
    reuse_transform: bool = True,
    lineage_sample_count: int = 6,
    repeatability_runs: int = 2,
    source_mode: str = "existing_raw_snapshot",
) -> PipelineResult:
    """Profile, transform, load, validate, and report one immutable Raw Snapshot."""

    pipeline_started = time.perf_counter()
    started_at = datetime.now(UTC)
    run_id = f"{started_at.strftime('%Y%m%dT%H%M%SZ')}_{source_mode}"
    stages: list[dict[str, Any]] = []
    reports_dir.mkdir(parents=True, exist_ok=True)

    stage_started = time.perf_counter()
    snapshot: CompleteSnapshot = validate_complete_snapshot(snapshot_path)
    stages.append(
        _stage(
            "raw_snapshot",
            stage_started,
            mode=source_mode,
            rows=snapshot.row_count,
            sha256=snapshot.sha256,
        )
    )

    stage_started = time.perf_counter()
    profile = profile_snapshot(snapshot.csv_path)
    write_profile(
        profile,
        markdown_path=reports_dir / "raw_profile.md",
        json_path=reports_dir / "raw_profile.json",
    )
    (reports_dir / "model_key_conflicts.md").write_text(
        build_model_conflict_markdown(profile), encoding="utf-8"
    )
    stages.append(
        _stage(
            "profile",
            stage_started,
            rows=profile["row_count"],
            columns=profile["column_count"],
        )
    )

    stage_started = time.perf_counter()
    transform_dir = staging_root / snapshot.snapshot_id
    if transform_dir.exists():
        if not reuse_transform:
            raise FileExistsError(
                f"Transform output already exists and reuse is disabled: {transform_dir}"
            )
        validated_transform = validate_transform_output(transform_dir)
        if (
            validated_transform.snapshot_id != snapshot.snapshot_id
            or validated_transform.source_sha256 != snapshot.sha256
        ):
            raise ValueError("Existing Transform output does not match the selected Raw Snapshot")
        reconciliation = validated_transform.reconciliation
        transform_reused = True
    else:
        transformed = transform_snapshot(snapshot.csv_path, output_root=staging_root)
        transform_dir = transformed.output_dir
        reconciliation = transformed.reconciliation
        transform_reused = False
    _write_json(reports_dir / "stage08_reconciliation.json", reconciliation)
    stages.append(
        _stage(
            "transform",
            stage_started,
            reused=transform_reused,
            load_eligible=reconciliation["checks"]["load_eligible"],
            restaurants=reconciliation["counts"]["restaurants"],
            inspections=reconciliation["counts"]["inspections"],
            violations=reconciliation["counts"]["violations"],
        )
    )

    stage_started = time.perf_counter()
    load_result: LoadResult = load_transform_output(transform_dir, database_path=database_path)
    _write_json(reports_dir / "stage09_load_report.json", load_result.as_json())
    stages.append(
        _stage(
            "load",
            stage_started,
            already_committed=load_result.already_loaded,
            integrity_failures=sum(load_result.integrity.values()),
        )
    )

    stage_started = time.perf_counter()
    validation_result = validate_database(
        database_path,
        raw_root=raw_root,
        raw_snapshot=snapshot.snapshot_dir,
        snapshot_id=snapshot.snapshot_id,
        lineage_sample_count=lineage_sample_count,
        repeatability_runs=repeatability_runs,
    )
    _write_json(reports_dir / "stage10_validation_report.json", validation_result.as_json())
    (reports_dir / "stage10_lineage_review.md").write_text(
        render_lineage_report(validation_result), encoding="utf-8"
    )
    stages.append(
        _stage(
            "validate",
            stage_started,
            passed=validation_result.overall_pass,
            passed_checks=validation_result.summary["passed_checks"],
            total_checks=validation_result.summary["total_checks"],
            lineage_samples=validation_result.summary["lineage_samples"],
        )
    )

    stage_started = time.perf_counter()
    quality_report = build_quality_payload(
        profile=profile,
        reconciliation=reconciliation,
        load_result=load_result,
        validation_result=validation_result,
        pipeline_run_id=run_id,
    )
    quality_markdown, quality_json = write_quality_report(
        quality_report,
        markdown_path=reports_dir / "data_quality_report.md",
        json_path=reports_dir / "data_quality_report.json",
    )
    stages.append(
        _stage(
            "quality_report",
            stage_started,
            passed=quality_report["overall_pass"],
        )
    )

    completed_at = datetime.now(UTC)
    outputs = {
        "raw_profile_markdown": _display_path(reports_dir / "raw_profile.md"),
        "raw_profile_json": _display_path(reports_dir / "raw_profile.json"),
        "model_conflicts": _display_path(reports_dir / "model_key_conflicts.md"),
        "transform_reconciliation": _display_path(reports_dir / "stage08_reconciliation.json"),
        "load_report": _display_path(reports_dir / "stage09_load_report.json"),
        "validation_report": _display_path(reports_dir / "stage10_validation_report.json"),
        "lineage_report": _display_path(reports_dir / "stage10_lineage_review.md"),
        "data_quality_markdown": _display_path(quality_markdown),
        "data_quality_json": _display_path(quality_json),
        "pipeline_run_report": _display_path(reports_dir / "pipeline_run_report.json"),
    }
    result = PipelineResult(
        pipeline_version=PIPELINE_VERSION,
        run_id=run_id,
        snapshot_id=snapshot.snapshot_id,
        source_sha256=snapshot.sha256,
        snapshot_path=snapshot.snapshot_dir.resolve(),
        staging_path=transform_dir.resolve(),
        database_path=database_path.resolve(),
        reports_dir=reports_dir.resolve(),
        transform_reused=transform_reused,
        load_already_committed=load_result.already_loaded,
        overall_pass=bool(quality_report["overall_pass"]),
        counts={
            "raw_rows": snapshot.row_count,
            "restaurants": load_result.restaurants_rows,
            "inspections": load_result.inspections_rows,
            "violations": load_result.violations_rows,
        },
        validation_fingerprint=validation_result.validation_fingerprint,
        stages=stages,
        outputs=outputs,
        started_at_utc=started_at.isoformat(),
        completed_at_utc=completed_at.isoformat(),
        elapsed_seconds=round(time.perf_counter() - pipeline_started, 6),
    )
    _write_json(reports_dir / "pipeline_run_report.json", result.as_json())
    return result


def _resolve_existing_snapshot(raw_root: Path, value: str) -> Path:
    if value == "latest":
        return find_latest_snapshot(raw_root)
    if SNAPSHOT_ID_PATTERN.fullmatch(value):
        candidates = sorted(path for path in raw_root.glob(f"????-??-??/{value}") if path.is_dir())
        if len(candidates) != 1:
            raise FileNotFoundError(
                f"Expected one Raw Snapshot directory for {value}; found {len(candidates)}"
            )
        return candidates[0]
    path = Path(value)
    if not path.exists():
        raise FileNotFoundError(f"Raw Snapshot path does not exist: {path}")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--snapshot",
        default="latest",
        help="Existing Raw Snapshot: latest, a Snapshot ID, or a path.",
    )
    source.add_argument(
        "--extract",
        action="store_true",
        help="Download a new immutable Raw Snapshot before running the pipeline.",
    )
    parser.add_argument("--raw-root", type=Path, default=None)
    parser.add_argument("--staging-root", type=Path, default=None)
    parser.add_argument("--database", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    parser.add_argument("--no-reuse-transform", action="store_true")
    parser.add_argument("--lineage-samples", type=int, default=6)
    parser.add_argument("--repeatability-runs", type=int, default=2)
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = parse_args()
    settings: Settings = get_settings()
    raw_root = args.raw_root or settings.raw_data_dir
    if args.extract:
        extracted = download_snapshot(output_root=raw_root, settings=settings)
        snapshot_path = extracted.snapshot_dir
        source_mode = "downloaded_snapshot"
    else:
        snapshot_path = _resolve_existing_snapshot(raw_root, args.snapshot)
        source_mode = "existing_raw_snapshot"

    result = run_pipeline(
        snapshot_path,
        raw_root=raw_root,
        staging_root=args.staging_root or settings.staging_data_dir,
        database_path=args.database or settings.duckdb_path,
        reports_dir=args.reports_dir or settings.reports_dir,
        reuse_transform=not args.no_reuse_transform,
        lineage_sample_count=args.lineage_samples,
        repeatability_runs=args.repeatability_runs,
        source_mode=source_mode,
    )
    print(f"Pipeline: {'PASS' if result.overall_pass else 'FAIL'}")
    print(f"Run: {result.run_id}")
    print(f"Snapshot: {result.snapshot_id}")
    print(
        "Rows: "
        f"{result.counts['raw_rows']} raw, "
        f"{result.counts['restaurants']} restaurants, "
        f"{result.counts['inspections']} inspections, "
        f"{result.counts['violations']} violations"
    )
    print(f"Transform reused: {result.transform_reused}")
    print(f"Load already committed: {result.load_already_committed}")
    print(f"Reports: {result.reports_dir}")
    if not result.overall_pass:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
