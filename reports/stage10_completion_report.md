# Stage 10 Completion Report — Independent Validation

## 验收结论

Stage 10 已完成。`src.validate` 以 read-only 模式对正式数据库 Snapshot
`20261104T160158Z` 运行，并直接从不可变 Raw CSV 重建期望业务 grain、lineage counts、
source hashes 和 deterministic IDs。37/37 checks 通过；两次完整 evaluation 的 Validation
fingerprint 均为
`72f2832ff8c85e63c835827c9df8d54455c824057d40e37ddd0616d11a4783e6`。

## 任务清单

| 任务 | 状态 | 实现与证据 |
|---|---|---|
| 独立 Validation suite | PASS | `sql/020_validation_checks.sql`；不读取 Stage 08 reconciliation 作为期望值 |
| Required fields | PASS | Restaurant、Inspection、Violation key/flag/lineage fields 全部有效 |
| Enum 与 date rules | PASS | Borough、Action、Grade、status、Critical flag 和三组日期检查 |
| PK/FK 与业务语义 | PASS | uniqueness、orphan、flags、status derivation 和 duplicate semantics 全部通过 |
| Raw-to-clean reconciliation | PASS | Raw CSV 独立重算 counts、source-row sums 和三层 full mappings |
| 至少 5 个真实餐厅 lineage 人工检查 | PASS | 6 个不同 CAMIS，覆盖 6 类边界场景，逐源行证据全部通过 |
| 重复结果一致性 | PASS | 2 次 evaluation fingerprint 完全一致 |
| 只读保证与负向测试 | PASS | toy DB 前后 Hash 不变；语义篡改被捕获；缺表 fail closed |

## 正式数据库结果

| Metric | Raw 独立推导 | Clean / lineage | Result |
|---|---:|---:|---|
| Raw rows / Restaurant source rows | 294,707 | 294,707 | PASS |
| Distinct CAMIS / Restaurants | 31,422 | 31,422 | PASS |
| Real-inspection Raw rows / Inspection source rows | 290,730 | 290,730 | PASS |
| Candidate Inspections / Inspections | 92,767 | 92,767 | PASS |
| Coded real Raw rows / Violation source rows | 287,655 | 287,655 | PASS |
| Canonical coded groups / Violations | 287,430 | 287,430 | PASS |
| Exact-duplicate surplus | 225 | 225 | PASS |

守恒式：

```text
294,707 = 3,977 placeholder + 290,730 real-inspection rows
290,730 = 287,655 coded + 3,075 null-code real rows
287,430 = 287,655 coded rows - 225 exact-duplicate surplus
```

## Validation checks

| Category | Checks | Failed |
|---|---:|---:|
| Metadata | 3 | 0 |
| Required fields | 3 | 0 |
| Keys | 3 | 0 |
| Relationships | 1 | 0 |
| Enums | 5 | 0 |
| Dates | 3 | 0 |
| Semantics | 4 | 0 |
| Raw | 6 | 0 |
| Reconciliation | 6 | 0 |
| Lineage | 2 | 0 |
| Reproducibility | 1 | 0 |
| **Total** | **37** | **0** |

## Lineage 人工复核

| Case | CAMIS | Restaurant | Inspection date | Raw event rows | Clean violations | Result |
|---|---|---|---|---:|---:|---|
| Exact duplicate | `40390409` | THE FAMOUS JIMBO'S HAMBURGER PALACE | 2026-02-10 | 10 | 5 | PASS |
| No violations | `40365789` | PATSY'S ITALIAN RESTAURANT | 2025-08-12 | 1 | 0 | PASS |
| Cited, code missing | `40962335` | THE SOUL SPOT | 2025-10-05 | 1 | 0 | PASS |
| Reopened | `40365546` | REBEN LUNCHEONETTE | 2024-03-05 | 1 | 1 | PASS |
| Closed | `40365938` | NANCY'S RESTAURANT | 2023-01-12 | 9 | 9 | PASS |
| Multi-violation | `30075445` | MORRIS PARK BAKE SHOP | 2023-08-01 | 3 | 3 | PASS |

人工逐项检查确认：

- 每家 Restaurant 的 Raw row count 等于 clean `source_row_count`；
- 每场 Inspection 的 Raw source rows、candidate key 和 `inspection_id` 一致；
- null-code 场景未生成伪造 Violation；
- 每个 coded group 的 code、canonical source hash、source count 和 `violation_id` 一致；
- exact duplicate 样例的 10 个 Raw rows 成对映射为 5 个 canonical Violations，且每个
  `source_row_count=2`、duplicate flag 为 true。

完整 row numbers、hashes 和 IDs 见 `reports/stage10_lineage_review.md`。

## 交付物

- `src/validate.py`
- `sql/020_validation_checks.sql`
- `tests/test_validate.py`
- `docs/validate.md`
- `reports/stage10_validation_report.json`
- `reports/stage10_lineage_review.md`
- 本 completion report

## 运行方式

```bash
python -m src.validate
```

正式运行输出 `Validation: PASS`、`Checks: 37/37 passed`、`Lineage samples: 6`。任一
check 失败时报告仍会保存，但进程返回非零状态。

## 最终质量门禁

| Gate | Result |
|---|---|
| `pip check` | PASS |
| Smoke test | PASS |
| `pytest` | PASS；51 passed |
| `ruff check .` | PASS |
| `ruff format --check .` | PASS；53 files |
| Full formal Validation | PASS；37/37 checks |
| Repeatability | PASS；2/2 fingerprints identical |
