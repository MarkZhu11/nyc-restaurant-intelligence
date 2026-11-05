# Stage 08 Completion Report — Transform

## 验收结论

阶段 08 八项任务全部完成。`src/transform.py` 已在 294,707 行 complete Raw Snapshot
上实际运行，生成 typed Staging、Restaurant / Inspection / Violation Parquet、quality
issues、quarantine、manifest 和 reconciliation。全量输出满足 Stage 07 DuckDB Schema，
ERROR 与 quarantined source rows 均为 0，`load_eligible=true`。

## 任务清单

| 任务 | 状态 | 实现与证据 |
|---|---|---|
| 统一列名、空格、字符串分类 | PASS | 27 列映射为 snake_case；trim + whitespace collapse；空字符串转 `NULL` |
| 转换日期和数字 | PASS | Date → `DATE`，Score → `INTEGER`，坐标 → `DOUBLE`；原文本和 invalid flags 保留 |
| 保留 CAMIS、ZIPCODE 字符串 | PASS | Raw 以 all-varchar 读取；clean Parquet 中两者均为 `VARCHAR`；测试覆盖前导零 |
| 标记 1900 placeholder | PASS | 3,977 行标记 `is_placeholder_date`；生成 Restaurant，不生成 Inspection/Violation |
| 标记无效、缺失与冲突 | PASS | typed flags + `quality_issues.parquet`；ERROR 子集进入 `quarantine.parquet` |
| 生成检查级数据 | PASS | 290,730 个真实 Raw rows 归并为 92,767 Inspections，lineage source-row sum 守恒 |
| 生成三张独立实体表 | PASS | 31,422 Restaurants；92,767 Inspections；287,430 canonical Violations |
| 记录排除/隔离及原因 | PASS | issue-grain reason/severity/disposition/detail；0 ERROR；0 quarantined source rows |

## 产物

Snapshot output：`data/staging/20261104T160158Z/`（大文件按 `.gitignore` 不进入 Git）。

| Artifact | Row count | 用途 |
|---|---:|---|
| `standardized_rows.parquet` | 294,707 | 源粒度 typed data + lineage + flags |
| `restaurants.parquet` | 31,422 | Snapshot 中每个 CAMIS 一行 |
| `inspections.parquet` | 92,767 | 每个已验证 Inspection candidate key 一行 |
| `violations.parquet` | 287,430 | 每个 canonical Inspection + code citation 一行 |
| `quality_issues.parquet` | 19,706 | INFO/WARNING/ERROR issue grain |
| `quarantine.parquet` | 0 | ERROR issues；空表仍保留 Schema |
| `reconciliation.json` | — | 数量守恒与 Load gate |
| `transform_manifest.json` | — | 源 Hash、产物 Hash/大小/行数与生成时间 |

## Reconciliation

```text
294,707 Raw
= 3,977 placeholder
+ 290,730 real Inspection rows
+ 0 missing/invalid Inspection Date rows

290,730 real Inspection rows
= 287,655 coded rows
+ 3,075 null-code rows

287,430 canonical Violations
= 287,655 coded source rows
- 225 exact-duplicate surplus rows
```

Lineage 对账：

- Restaurant `source_row_count` sum = 294,707。
- Inspection `source_row_count` sum = 290,730。
- Violation `source_row_count` sum = 287,655。
- Restaurant / Inspection / Violation conflict groups 均为 0。
- 所有 8 项 reconciliation checks 为 true。

## Quality issues

| Severity / reason | Issue rows | 处置 |
|---|---:|---|
| INFO — `PLACEHOLDER_DATE` | 3,977 | Restaurant only |
| INFO — `NULL_VIOLATION_CODE` | 3,075 | Inspection only，不伪造 Violation |
| INFO — `EXACT_DUPLICATE` | 225 | Raw/Staging 保留，Violation canonicalized |
| WARNING — invalid/missing coordinates | 4,733 | 保留，排除 point analysis |
| WARNING — missing ZIPCODE | 3,142 | 保留 null，不推断 |
| WARNING — invalid/out-of-range ZIPCODE | 129 | 保留原值，不作行政边界删除 |
| WARNING — high Score | 2,046 | 保留 review flag |
| WARNING — coded + Not Applicable critical flag | 1,807 | 保留 review flag |
| WARNING — unknown Borough | 294 | 保留原值 |
| WARNING — old Inspection Date | 84 | 保留 review flag |
| WARNING — `ACTION_CODE_CONFLICT` | 194 | 保留 Violation；164 Inspections 标记 `unknown` |
| ERROR | 0 | 当前 Snapshot 可进入 Stage 09 |

`ACTION_CODE_CONFLICT` 是 Stage 08 cross-field 检查的新发现：Action 表示 no violations，
但仍有 code。不做无业务根据的自动修正。

## 安全与确定性

- Transform 产物先写入隐藏 `.incomplete` 目录，只在全部成功后原子发布。
- 已存在的 Snapshot output 拒绝覆盖。
- 第二次全量转换在独立 `/tmp` 目录运行，6 个 Parquet 和 reconciliation
  的 SHA-256 与首次输出逐一相同。
- 三张全量 Parquet 已实际插入 in-memory DuckDB Stage 07 Schema；所有 PK/FK/
  `UNIQUE`/`CHECK` constraints 通过，orphan 计数为 0。

## 自动测试覆盖

- 正常 placeholder / no-violation / multi-violation / exact-duplicate 分流。
- 空格标准化、CAMIS/ZIPCODE 前导零、date/numeric typed conversion。
- 非法 Score 保留 raw text 且 typed value 为 null。
- 缺失 CAMIS、Restaurant conflict、Inspection conflict、non-exact Violation conflict quarantine。
- Stage 07 DDL compatibility。
- 跨输出目录逻辑确定性。

## 最终质量门禁

| Gate | Existing environment | Clean locked environment |
|---|---|---|
| `pip check` | PASS | PASS |
| Smoke test | PASS | PASS |
| `pytest` | PASS；42 passed | PASS；42 passed |
| `ruff check .` | PASS | PASS |
| `ruff format --check .` | PASS；44 files | PASS；44 files |
| Full Transform | PASS；294,707 Raw rows | PASS；294,707 Raw rows |
| Artifact/reconciliation comparison | baseline | PASS；所有 Hash 和对账结果相同 |

## Stage 09 入口条件

Stage 09 必须先重新计算 `transform_manifest.json` 中的每个 artifact Hash/行数，确认
`load_eligible=true`，再以事务方式按 Restaurant → Inspection → Violation 顺序幂等加载。
