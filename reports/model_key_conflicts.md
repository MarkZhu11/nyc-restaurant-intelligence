# Model Key Conflict Report

- Snapshot ID：`20261104T160158Z`
- Snapshot SHA-256：`8fcbf901a073697adc87fe4802f11537e12ec19f74962df92949c90baa09c493`
- Candidate Inspection grain：每个 Snapshot 中一组 `CAMIS + INSPECTION DATE + INSPECTION TYPE`
- Physical primary key：`(snapshot_id, inspection_id)`
- Logical `inspection_id`：candidate key 三字段的 deterministic SHA-256 surrogate；不包含 snapshot_id，便于跨 Snapshot 比较同一逻辑 Inspection

## Candidate-key 结果

| 指标 | 结果 |
|---|---|
| 候选 Inspection | 92,767 |
| 多行候选 Inspection | 73,097 |
| 含 coded violations | 89,692 |
| 含 null code | 3,075 |
| coded/null 混合组 | 0 |
| Inspection-level 属性冲突总数 | 0 |

## Functional-dependency checks

| 检查 | 冲突组 |
|---|---|
| multiple_nonnull_action_conflicts | 0 |
| action_null_state_conflicts | 0 |
| multiple_nonnull_score_conflicts | 0 |
| score_null_state_conflicts | 0 |
| multiple_nonnull_grade_conflicts | 0 |
| grade_null_state_conflicts | 0 |
| multiple_nonnull_grade_date_conflicts | 0 |
| grade_date_null_state_conflicts | 0 |

## Restaurant attribute consistency

| 检查 | 冲突 CAMIS |
|---|---|
| dba_conflicts | 0 |
| boro_conflicts | 0 |
| building_conflicts | 0 |
| street_conflicts | 0 |
| zipcode_conflicts | 0 |
| phone_conflicts | 0 |
| cuisine_conflicts | 0 |
| latitude_conflicts | 0 |
| longitude_conflicts | 0 |

Restaurant 属性冲突合计：0。

## Violation duplicate pressure

| 指标 | 结果 |
|---|---|
| 重复 Inspection + violation code 组 | 225 |
| 组中 Raw 行 | 450 |
| 冗余 Raw 行 | 225 |
| 单组最大行数 | 2 |
| 非 exact duplicate 的 code 重复组 | 0 |
| 非 exact duplicate 的冗余行 | 0 |
| code 组内 exact duplicate 冗余行 | 225 |

## Conflict examples

- Inspection conflict examples：0
- Restaurant conflict examples：0
- Violation non-exact duplicate examples：0

## 决策

1. 当前 Snapshot 的 candidate key 通过组内一致性验证。
2. 数据库不直接使用长文本组合做 physical primary key；使用 deterministic `inspection_id`，并以 `snapshot_id` 形成 snapshot-scoped primary key。
3. 未来 Snapshot 出现任一组内冲突时，Pipeline 必须 quarantine/report，不能 `first()`。
4. Violation exact duplicates 在 Raw/Staging 保留；analytical violation 只保留 canonical row，并记录 `source_row_count` 与 duplicate flag。
