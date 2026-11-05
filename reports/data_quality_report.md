# Data Quality Report

- Pipeline run: `20261105T033334Z_existing_raw_snapshot`
- Snapshot: `20261104T160158Z`
- Source SHA-256: `8fcbf901a073697adc87fe4802f11537e12ec19f74962df92949c90baa09c493`
- Overall result: **PASS**

## Executive summary

| Metric | Result |
|---|---:|
| Raw rows | 294,707 |
| Restaurants | 31,422 |
| Inspections | 92,767 |
| Violations | 287,430 |
| ERROR issues | 0 |
| Quarantined source rows | 0 |
| Validation checks | 37/37 passed |
| Lineage samples | 6 |

## Raw contract

| Check | Result |
|---|---|
| `metadata_sha256_matches` | True |
| `metadata_size_matches` | True |
| `metadata_row_count_matches` | True |
| `column_count` | 27 |
| `null_camis` | 0 |
| `non_digit_camis` | 0 |
| `invalid_inspection_dates` | 0 |
| `invalid_grade_dates` | 0 |
| `invalid_record_dates` | 0 |
| `unexpected_boros` | ["0"] |
| `unexpected_actions` | [] |
| `unexpected_grades` | [] |
| `unexpected_critical_flags` | [] |

## Raw-to-clean reconciliation

| Grain / lineage | Raw-derived | Clean | Result |
|---|---:|---:|---|
| Distinct CAMIS / Restaurants | 31,422 | 31,422 | PASS |
| Candidate Inspections | 92,767 | 92,767 | PASS |
| Canonical Violations | 287,430 | 287,430 | PASS |
| Restaurant source rows | 294,707 | 294,707 | PASS |
| Inspection source rows | 290,730 | 290,730 | PASS |
| Violation source rows | 287,655 | 287,655 | PASS |
| Exact-duplicate surplus | 225 | 225 | PASS |

## Quality issue taxonomy

Warnings and informational conditions are retained and explicitly counted; they are not silent row deletion.

| Reason | Rows |
|---|---:|
| `ACTION_CODE_CONFLICT` | 194 |
| `CODED_NOT_APPLICABLE_CRITICAL_FLAG` | 1,807 |
| `EXACT_DUPLICATE` | 225 |
| `HIGH_SCORE` | 2,046 |
| `INVALID_OR_MISSING_COORDINATES` | 4,733 |
| `INVALID_ZIPCODE` | 129 |
| `MISSING_ZIPCODE` | 3,142 |
| `NULL_VIOLATION_CODE` | 3,075 |
| `OLD_INSPECTION_DATE` | 84 |
| `PLACEHOLDER_DATE` | 3,977 |
| `UNKNOWN_BORO` | 294 |

## Independent Validation

| Category | Checks | Failed |
|---|---:|---:|
| `dates` | 3 | 0 |
| `enums` | 5 | 0 |
| `keys` | 3 | 0 |
| `lineage` | 2 | 0 |
| `metadata` | 3 | 0 |
| `raw` | 6 | 0 |
| `reconciliation` | 6 | 0 |
| `relationships` | 1 | 0 |
| `reproducibility` | 1 | 0 |
| `required` | 3 | 0 |
| `semantics` | 4 | 0 |

## Lineage review

| Case | CAMIS | Restaurant | Raw event rows | Clean violations | Result |
|---|---|---|---:|---:|---|
| `exact_duplicate` | `40390409` | THE FAMOUS JIMBO'S HAMBURGER PALACE | 10 | 5 | PASS |
| `no_violations` | `40365789` | PATSY'S ITALIAN RESTAURANT | 1 | 0 | PASS |
| `cited_missing_code` | `40962335` | THE SOUL SPOT | 1 | 0 | PASS |
| `reopened` | `40365546` | REBEN LUNCHEONETTE | 1 | 1 | PASS |
| `closed` | `40365938` | NANCY'S RESTAURANT | 9 | 9 | PASS |
| `multi_violation` | `30075445` | MORRIS PARK BAKE SHOP | 3 | 3 | PASS |

## Known non-blocking conditions

| Condition | Rows |
|---|---:|
| `placeholder_rows` | 3,977 |
| `null_code_real_rows` | 3,075 |
| `exact_duplicate_surplus_rows` | 225 |
| `missing_zipcode_rows` | 3,142 |
| `zero_coordinate_rows` | 3,082 |
| `outside_nyc_coordinate_rows` | 3,082 |
| `old_inspection_rows` | 84 |
| `high_score_rows` | 2,046 |
| `borough_zero_rows` | 294 |

These conditions are documented warning/special states. ERROR, quarantine, failed reconciliation, failed integrity, or failed independent Validation would make the overall result FAIL.
