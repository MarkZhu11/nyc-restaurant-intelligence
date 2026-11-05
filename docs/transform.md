# Stage 08 Transform Implementation

## 目标

`src/transform.py` 将一个通过 complete snapshot validation 的 Raw CSV 转换为带类型、
lineage、quality flags 和 reconciliation 的 Parquet 产物。本阶段不写入持久化
DuckDB；Stage 09 只加载通过 `load_eligible` gate 的输出。

## 运行

```bash
python -m src.transform
```

默认选择最新 complete Raw Snapshot，并原子发布到：

```text
data/staging/<snapshot_id>/
├── standardized_rows.parquet
├── restaurants.parquet
├── inspections.parquet
├── violations.parquet
├── quality_issues.parquet
├── quarantine.parquet
├── reconciliation.json
└── transform_manifest.json
```

所有文件先在 `.SNAPSHOT_ID.incomplete` 目录生成；成功后原子重命名。已存在的
Snapshot 输出不被覆盖。

## Standardization

- 27 个官方列名映射为 snake_case。
- 字符串去除首尾空格，内部连续 whitespace 折叠为单空格，空字符串转为
  SQL `NULL`。
- CAMIS、ZIPCODE、Census Tract、BIN、BBL 保持 `VARCHAR`，不丢失前导零。
- Inspection/Grade/Record Date 转为 `DATE`；Score 转为 `INTEGER`；地理字段转为
  `DOUBLE`/`INTEGER`。
- 转换失败不覆盖原文本；`*_raw` 与 `invalid_*` flags 保留在
  `standardized_rows.parquet`。

## Lineage

每个标准化 Raw row 保留：

- `snapshot_id`
- `source_file_sha256`
- `source_row_number`
- `source_row_hash`
- `duplicate_group_hash`
- `duplicate_ordinal`
- `duplicate_group_size`

`source_row_hash` 是 27 个原始字段按源列顺序的 canonical JSON SHA-256。因此完全
相同的 Raw rows 共享 hash，但仍用 `source_row_number` 和 `duplicate_ordinal` 分别跟踪。

## Entity derivation

### restaurants

- 每个 Snapshot + CAMIS 一行。
- 同一 CAMIS 最多允许一个非空标准化属性值；多个非空值是 ERROR conflict。
- `not_yet_inspected=true` 仅在该 CAMIS 没有任何真实 Inspection Date 时设置。

### inspections

- 使用已验证的 CAMIS + Inspection Date + Inspection Type candidate key。
- `1900-01-01` placeholder 不生成 Inspection。
- Action、Score、Grade 或 Grade Date 存在组内冲突时，整个 Inspection 及其
  Violations 进入 quarantine。
- null violation code 不删除 Inspection；根据 Action 映射为 `no_violations`、
  `reopened`、`closed`、`reclosed` 或 `cited_missing_code`。

### violations

- 只有非空 violation code 生成 Violation。
- 完全重复 citation 只生成一条 canonical row，并写入 `source_row_count` 和
  `is_exact_duplicate_group`。
- 同一 Inspection + code 存在多个非完全相同 Raw rows 时，该 Violation 进入
  ERROR quarantine，不任意选取一行。

## Quality issue contract

`quality_issues.parquet` 是 issue grain：同一 source row 可以有多个 reason。

| Severity | 含义 | Stage 09 |
|---|---|---|
| `ERROR` | 无法安全建键/关联/解析 | 进入 `quarantine.parquet`，`load_eligible=false` |
| `WARNING` | 可保留的异常、未知值或 cross-field 矛盾 | 保留并设 entity warning flag |
| `INFO` | placeholder、null-code、exact duplicate 等受控分流 | 按 documented rule 处理 |

`quarantine.parquet` 是 `quality_issues` 中 ERROR 的子集。当前 Snapshot 没有 ERROR，但输出仍
保留空表及 Schema。

## Reconciliation gate

`reconciliation.json` 至少验证：

```text
Raw = placeholder + real + missing-date + invalid-date
Real = coded + null-code
Canonical Violations = coded source rows - exact duplicate surplus
```

另外核对 Staging 行数、三张实体的 lineage source-row 总数、conflict groups 和
ERROR issue 数。所有守恒式为 true 且 ERROR=0 时，`load_eligible=true`。

## 当前 Snapshot 的新发现

194 个 Raw rows（164 个 Inspection candidates）的 Action 表示“No violations”，但同时存在
violation code。它们被保留为 Violation，Inspection status 设为 `unknown`，并记录
`ACTION_CODE_CONFLICT` WARNING。在获得更权威业务规则前不强制改写为
`no_violations` 或 `violations_cited`。
