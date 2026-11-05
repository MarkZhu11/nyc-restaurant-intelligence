"""Build the final cross-stage Data Quality Report."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.load import LoadResult
from src.validate import ValidationResult

QUALITY_REPORT_VERSION = 1


def build_quality_payload(
    *,
    profile: dict[str, Any],
    reconciliation: dict[str, Any],
    load_result: LoadResult,
    validation_result: ValidationResult,
    pipeline_run_id: str,
) -> dict[str, Any]:
    """Combine independently produced stage evidence into one stable report contract."""

    counts = reconciliation["counts"]
    checks = reconciliation["checks"]
    validation_categories: Counter[str] = Counter()
    failed_categories: Counter[str] = Counter()
    for check in validation_result.checks:
        validation_categories[check.category] += 1
        if not check.passed:
            failed_categories[check.category] += 1

    overview = profile["overview"]
    geography = profile["geography"]
    enum_drift = profile["enum_drift"]
    raw_contract = {
        "metadata_sha256_matches": profile["snapshot"]["metadata_sha256_matches"],
        "metadata_size_matches": profile["snapshot"]["metadata_size_matches"],
        "metadata_row_count_matches": profile["snapshot"]["metadata_row_count_matches"],
        "column_count": profile["column_count"],
        "null_camis": overview["null_camis"],
        "non_digit_camis": overview["non_digit_camis"],
        "invalid_inspection_dates": overview["invalid_inspection_dates"],
        "invalid_grade_dates": overview["invalid_grade_dates"],
        "invalid_record_dates": overview["invalid_record_dates"],
        "unexpected_boros": enum_drift["boro"]["unexpected_values"],
        "unexpected_actions": enum_drift["action"]["unexpected_values"],
        "unexpected_grades": enum_drift["grade"]["unexpected_values"],
        "unexpected_critical_flags": enum_drift["critical_flag"]["unexpected_values"],
    }
    known_non_blocking_warnings = {
        "placeholder_rows": counts["placeholder_rows"],
        "null_code_real_rows": counts["null_code_real_rows"],
        "exact_duplicate_surplus_rows": counts["exact_duplicate_surplus_rows"],
        "missing_zipcode_rows": geography["missing_zipcode"],
        "zero_coordinate_rows": geography["zero_zero_coordinates"],
        "outside_nyc_coordinate_rows": geography["outside_nyc_qa_bounds"],
        "old_inspection_rows": overview["inspection_dates_before_2010"],
        "high_score_rows": reconciliation["issues_by_reason"].get("HIGH_SCORE", 0),
        "borough_zero_rows": reconciliation["issues_by_reason"].get("UNKNOWN_BORO", 0),
    }
    overall_pass = bool(
        checks.get("load_eligible")
        and counts["error_issues"] == 0
        and counts["quarantined_source_rows"] == 0
        and not any(load_result.integrity.values())
        and validation_result.overall_pass
    )
    return {
        "quality_report_version": QUALITY_REPORT_VERSION,
        "pipeline_run_id": pipeline_run_id,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "snapshot_id": validation_result.snapshot_id,
        "source_sha256": validation_result.source_sha256,
        "overall_pass": overall_pass,
        "summary": {
            "raw_rows": counts["raw_rows"],
            "restaurants": counts["restaurants"],
            "inspections": counts["inspections"],
            "violations": counts["violations"],
            "quality_issues": counts["quality_issues"],
            "warning_issues": counts["warning_issues"],
            "info_issues": counts["info_issues"],
            "error_issues": counts["error_issues"],
            "quarantined_source_rows": counts["quarantined_source_rows"],
            "validation_checks": validation_result.summary["total_checks"],
            "failed_validation_checks": validation_result.summary["failed_checks"],
            "lineage_samples": validation_result.summary["lineage_samples"],
        },
        "raw_contract": raw_contract,
        "transform": {
            "load_eligible": checks["load_eligible"],
            "checks": checks,
            "issues_by_reason": reconciliation["issues_by_reason"],
        },
        "load": {
            "already_loaded": load_result.already_loaded,
            "integrity": load_result.integrity,
            "transform_fingerprint": load_result.transform_fingerprint,
        },
        "validation": {
            "overall_pass": validation_result.overall_pass,
            "validation_fingerprint": validation_result.validation_fingerprint,
            "repeatability": validation_result.repeatability,
            "checks_by_category": dict(sorted(validation_categories.items())),
            "failed_checks_by_category": dict(sorted(failed_categories.items())),
        },
        "reconciliation": validation_result.reconciliation,
        "known_non_blocking_warnings": known_non_blocking_warnings,
        "lineage_samples": [
            {
                "case_type": sample["case_type"],
                "camis": sample["camis"],
                "dba": sample["dba"],
                "inspection_id": sample["inspection_id"],
                "inspection_date": sample["inspection_date"],
                "raw_event_rows": len(sample["raw_rows"]),
                "clean_violations": len(sample["clean_violations"]),
                "passed": sample["passed"],
            }
            for sample in validation_result.lineage_samples
        ],
    }


def render_quality_markdown(report: dict[str, Any]) -> str:
    """Render an executive-readable Data Quality Report from the JSON contract."""

    summary = report["summary"]
    raw = report["reconciliation"]["raw"]
    clean = report["reconciliation"]["clean"]
    status = "PASS" if report["overall_pass"] else "FAIL"
    passed_checks = summary["validation_checks"] - summary["failed_validation_checks"]
    lines = [
        "# Data Quality Report",
        "",
        f"- Pipeline run: `{report['pipeline_run_id']}`",
        f"- Snapshot: `{report['snapshot_id']}`",
        f"- Source SHA-256: `{report['source_sha256']}`",
        f"- Overall result: **{status}**",
        "",
        "## Executive summary",
        "",
        "| Metric | Result |",
        "|---|---:|",
        f"| Raw rows | {summary['raw_rows']:,} |",
        f"| Restaurants | {summary['restaurants']:,} |",
        f"| Inspections | {summary['inspections']:,} |",
        f"| Violations | {summary['violations']:,} |",
        f"| ERROR issues | {summary['error_issues']:,} |",
        f"| Quarantined source rows | {summary['quarantined_source_rows']:,} |",
        f"| Validation checks | {passed_checks}/{summary['validation_checks']} passed |",
        f"| Lineage samples | {summary['lineage_samples']} |",
        "",
        "## Raw contract",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    for name, value in report["raw_contract"].items():
        display = json.dumps(value, ensure_ascii=False) if isinstance(value, list) else str(value)
        lines.append(f"| `{name}` | {display} |")

    lines.extend(
        [
            "",
            "## Raw-to-clean reconciliation",
            "",
            "| Grain / lineage | Raw-derived | Clean | Result |",
            "|---|---:|---:|---|",
            _reconciliation_row(
                "Distinct CAMIS / Restaurants",
                raw["distinct_camis"],
                clean["restaurants"],
            ),
            _reconciliation_row(
                "Candidate Inspections",
                raw["candidate_inspections"],
                clean["inspections"],
            ),
            _reconciliation_row(
                "Canonical Violations",
                raw["canonical_violations"],
                clean["violations"],
            ),
            _reconciliation_row(
                "Restaurant source rows",
                raw["raw_rows"],
                clean["restaurant_source_rows"],
            ),
            _reconciliation_row(
                "Inspection source rows",
                raw["real_inspection_rows"],
                clean["inspection_source_rows"],
            ),
            _reconciliation_row(
                "Violation source rows",
                raw["coded_real_rows"],
                clean["violation_source_rows"],
            ),
            _reconciliation_row(
                "Exact-duplicate surplus",
                raw["exact_duplicate_surplus_rows"],
                clean["exact_duplicate_surplus_rows"],
            ),
            "",
            "## Quality issue taxonomy",
            "",
            "Warnings and informational conditions are retained and explicitly counted; "
            "they are not silent row deletion.",
            "",
            "| Reason | Rows |",
            "|---|---:|",
        ]
    )
    for reason, count in sorted(report["transform"]["issues_by_reason"].items()):
        lines.append(f"| `{reason}` | {count:,} |")

    lines.extend(
        [
            "",
            "## Independent Validation",
            "",
            "| Category | Checks | Failed |",
            "|---|---:|---:|",
        ]
    )
    failed = report["validation"]["failed_checks_by_category"]
    for category, count in report["validation"]["checks_by_category"].items():
        lines.append(f"| `{category}` | {count} | {failed.get(category, 0)} |")

    lines.extend(
        [
            "",
            "## Lineage review",
            "",
            "| Case | CAMIS | Restaurant | Raw event rows | Clean violations | Result |",
            "|---|---|---|---:|---:|---|",
        ]
    )
    for sample in report["lineage_samples"]:
        name = str(sample["dba"]).replace("|", "\\|")
        lines.append(
            f"| `{sample['case_type']}` | `{sample['camis']}` | {name} | "
            f"{sample['raw_event_rows']} | {sample['clean_violations']} | "
            f"{'PASS' if sample['passed'] else 'FAIL'} |"
        )

    lines.extend(
        [
            "",
            "## Known non-blocking conditions",
            "",
            "| Condition | Rows |",
            "|---|---:|",
        ]
    )
    for name, count in report["known_non_blocking_warnings"].items():
        lines.append(f"| `{name}` | {count:,} |")
    lines.extend(
        [
            "",
            "These conditions are documented warning/special states. ERROR, quarantine, "
            "failed reconciliation, failed integrity, or failed independent Validation "
            "would make the overall result FAIL.",
            "",
        ]
    )
    return "\n".join(lines)


def _match(left: Any, right: Any) -> str:
    return "PASS" if left == right else "FAIL"


def _reconciliation_row(label: str, raw_value: int, clean_value: int) -> str:
    return f"| {label} | {raw_value:,} | {clean_value:,} | {_match(raw_value, clean_value)} |"


def write_quality_report(
    report: dict[str, Any], *, markdown_path: Path, json_path: Path
) -> tuple[Path, Path]:
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_quality_markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return markdown_path, json_path
