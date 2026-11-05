# Transform Rules and Reconciliation Contract

## 原则

1. Raw Snapshot 不修改、不覆盖、不静默删除。
2. 每个 Staging row 必须携带 `snapshot_id` 和 raw lineage。
3. missing、invalid、unknown 和 legitimate special state 分开表示。
4. 无法安全归并的冲突进入 quarantine/report，不使用任意 `first()`。
5. 每次 Transform 输出数量 reconciliation。

## Raw lineage

Staging 至少生成：

| 字段 | 含义 |
|---|---|
| `snapshot_id` | complete snapshot manifest 中的 ID |
| `source_file_sha256` | Raw CSV Hash |
| `source_row_number` | CSV data row 的 1-based 序号，不含 Header |
| `source_row_hash` | 27 个原始字段 canonical serialization 的 SHA-256 |
| `duplicate_group_hash` | 完全相同行共享的 hash |
| `duplicate_ordinal` | 同一 duplicate group 内的稳定序号 |
| `source_row_count` | canonical clean row 对应的 Raw rows 数 |

`source_row_number` 只在同一 Snapshot 内有意义。跨 Snapshot 比较使用业务键和 deterministic logical ID。

## Rule matrix

| Rule ID | 条件 | Restaurant | Inspection | Violation | Quality / status |
|---|---|---:|---:|---:|---|
| R01 | `inspection_date = 1900-01-01` | 1 | 0 | 0 | `not_yet_inspected=true` |
| R02 | 真实日期、code 非空 | 1 per CAMIS | 1 per candidate key | 1 per canonical citation | 正常 coded inspection |
| R03 | 真实日期、code 为空、Action 明确 no violations | 1 per CAMIS | 1 | 0 | `inspection_status=no_violations` |
| R04 | 真实日期、code 为空、Action re-opened | 1 per CAMIS | 1 | 0 | `inspection_status=reopened` |
| R05 | 真实日期、code 为空、Action closed/re-closed | 1 per CAMIS | 1 | 0 | 保留 Action；`missing_violation_code=true` |
| R06 | 真实日期、code 为空、Action 表示 cited | 1 per CAMIS | 1 | 0 | warning/quarantine detail；不得伪造 code |
| R07 | 27 个 Raw 字段完全重复 | Raw 全保留 | 按 candidate key 只生成一场 | clean 只保留 canonical citation | `is_exact_duplicate_group=true`、记录 count |
| R08 | candidate key 组内 Inspection 属性冲突 | 保留 | conflict/quarantine | 不提前关联 | Pipeline ERROR，阻止正式 Load |
| R09 | CAMIS 内 Restaurant 属性冲突 | conflict report | 仅在规则明确后选择 | 不受影响 | 不允许无条件 `first()` |
| R10 | unknown enum、旧日期、高 Score、无效地理 | 保留 | 保留 | 保留 | warning flag；只排除不适用分析 |
| R11 | Action 表示 no violations 但 code 非空 | 保留 | `status=unknown` | 保留 coded citation | `ACTION_CODE_CONFLICT` warning |

## 当前 Snapshot baseline

Snapshot：`20261104T160158Z`

| 指标 | 数量 |
|---|---:|
| Raw rows | 294,707 |
| Distinct CAMIS / expected Restaurants | 31,422 |
| Placeholder rows / Restaurants | 3,977 |
| Real-inspection Raw rows | 290,730 |
| Candidate Inspections | 92,767 |
| Inspections with coded violations | 89,692 |
| Inspections with null code | 3,075 |
| Coded source rows | 287,655 |
| Canonical inspection + violation-code pairs | 287,430 |
| Exact duplicate surplus rows | 225 |

Null violation code 的 7,052 行分解：

| Action | Raw rows |
|---|---:|
| Placeholder / null Action | 3,977 |
| Explicit no violations | 2,764 |
| Re-opened | 303 |
| Violations cited but code missing | 5 |
| Closed but code missing | 2 |
| Re-closed | 1 |

## Reconciliation equations

```text
raw_rows
= placeholder_rows
 + real_inspection_rows

real_inspection_rows
= coded_source_rows
 + real_null_code_rows

canonical_violations
= coded_source_rows
 - exact_duplicate_surplus_rows
```

当前 baseline：

```text
294,707 = 3,977 + 290,730
290,730 = 287,655 + 3,075
287,430 = 287,655 - 225
```

Restaurant、Inspection、Violation 是不同 grain，不能相加回 Raw rows。Reconciliation 使用 lineage mapping 和 reason counts 证明每条 Raw row 的去向。

## Load gating

以下为 ERROR，阻止正式 Load：

- Snapshot manifest/Hash/size/row count/Schema 不匹配。
- CAMIS 缺失。
- Candidate Inspection 组内 Action、Score、Grade 或 Grade Date 冲突。
- 同一 Inspection + violation code 对应多个非完全相同的 Raw rows。
- 主键重复或外键断裂。
- 输入行无法进入任何 rule，或 reconciliation 不守恒。

以下为 WARNING，允许保留并加载：

- Borough `0` 或 unknown enum。
- Score 高值、旧检查日期。
- 缺失/`(0,0)` 坐标。
- null violation code 的特殊 Action。
- exact duplicate group（前提是 Raw lineage 和 clean policy 已记录）。

## Definition of Done for Transform

- 规则由自动测试覆盖。
- 同一 Snapshot 重跑输出完全一致。
- 所有 clean rows 可回溯到 Snapshot 和 Raw source rows。
- 输出 reconciliation report，当前 baseline 数量相符。
- 不因 null violation、placeholder、unknown enum 或地理异常静默删除 Restaurant/Inspection。

实现、输出文件和 issue taxonomy 见 `docs/transform.md`；机器可读的全量对账结果见
`reports/stage08_reconciliation.json`。
