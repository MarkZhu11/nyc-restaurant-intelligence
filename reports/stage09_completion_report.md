# Stage 09 Completion Report — Load

## 验收结论

阶段 09 七项任务全部完成。Snapshot `20261104T160158Z` 已从 Stage 08 Parquet 以
单一 transaction 加载到 `data/processed/nyc_restaurant_inspections.duckdb`。第二次
执行返回 `already_loaded=true`，三张表行数、load marker 数和原始 load timestamp
均未变化。

## 任务清单

| 任务 | 状态 | 实现与证据 |
|---|---|---|
| 安装并初始化 DuckDB | PASS | Lock 中 `duckdb==2.0.0`；DDL 在 transaction 内初始化；全量本地 DB 已生成 |
| 建立三张核心业务表 | PASS | `sql/001_create_core_schema.sql`；额外 `loaded_snapshots` 只用于提交状态/幂等控制 |
| 将 clean data 写入数据库 | PASS | 31,422 Restaurants；92,767 Inspections；287,430 Violations |
| 检查 PK 唯一和 FK 完整性 | PASS | 5 项 PK/candidate-key duplicate checks = 0；2 项 orphan checks = 0 |
| 同一 Snapshot 重复加载不重复 | PASS | 首次 `already_loaded=false`；第二次 `true`；load marker 仍为 1 |
| 完成三张表独立数量 SQL | PASS | `sql/010_example_queries.sql` 第 1 个 query；全量结果与 Transform 一致 |
| 保存示例 SQL | PASS | Entity counts、Borough、Inspection year/type、Violation code、Cuisine 共 5 组 query |

## Pre-load gate

加载前重新计算了全部 Transform artifact 的 size、SHA-256 和 Parquet row count，并验证：

- Manifest / reconciliation / directory Snapshot ID 一致。
- Source SHA-256 一致。
- Transform artifact fingerprint：`801e54c04ce88e6fc9072f97db2c14ce5e242e1b757b0943da3df99c9ed1cc85`。
- Reconciliation 全部 checks 为 true。
- ERROR issues = 0；quarantined source rows = 0。
- `load_eligible=true`。

任一文件缺失、被篡改、行数不符或 Load gate 失败时，数据库不会开始写入。

## 全量数据库结果

| Table | Grain | Rows |
|---|---|---:|
| `restaurants` | Snapshot + CAMIS | 31,422 |
| `inspections` | Snapshot + validated Inspection candidate key | 92,767 |
| `violations` | Snapshot + canonical Inspection/code citation | 287,430 |
| `loaded_snapshots` | Committed Snapshot load | 1 |

Integrity checks：

| Check | Result |
|---|---:|
| Restaurant PK duplicate groups | 0 |
| Inspection PK duplicate groups | 0 |
| Inspection candidate-key duplicate groups | 0 |
| Violation PK duplicate groups | 0 |
| Violation candidate-key duplicate groups | 0 |
| Orphan Inspections | 0 |
| Orphan Violations | 0 |

## Idempotency 验收

| Run | Result | Business rows | Load markers | `loaded_at_utc` |
|---|---|---|---:|---|
| First | `already_loaded=false` | 31,422 / 92,767 / 287,430 | 1 | `2026-11-04T22:40:20.376636` |
| Second | `already_loaded=true` | 31,422 / 92,767 / 287,430 | 1 | 与 First 完全相同 |

幂等判定使用 artifact fingerprint，不使用 manifest 生成时间或文件路径。测试已证明：
同一 Snapshot 在两个不同目录重新 Transform，只要 artifact 内容相同，第二次 Load
仍不重复插入。

## 示例 SQL 实跑结果

独立实体数量：

```text
Restaurants = 31,422
Inspections = 92,767
Violations  = 287,430
```

Restaurant by Borough：

| Borough | Restaurants |
|---|---:|
| Manhattan | 12,563 |
| Brooklyn | 8,006 |
| Queens | 7,001 |
| Bronx | 2,636 |
| Staten Island | 1,117 |
| `0` | 99 |

Top 5 canonical Violation Codes：

| Code | Violations |
|---|---:|
| `10F` | 41,038 |
| `08A` | 25,050 |
| `06C` | 18,988 |
| `10B` | 18,905 |
| `02G` | 18,847 |

## Transaction / failure tests

- 篡改 Parquet 后，manifest size/Hash validation 在数据库文件创建前拒绝加载。
- `load_eligible=false` 的 Transform output 被拒绝。
- 最新 Transform directory 不完整时 fail closed，不回退到旧 Snapshot。
- 在 core tables 创建后人为触发 metadata DDL 失败，transaction rollback 后数据库为 0 tables。

## 交付物

- `src/load.py`
- `sql/001_create_core_schema.sql`
- `sql/002_create_load_metadata.sql`
- `sql/010_example_queries.sql`
- `tests/test_load.py`
- `docs/load.md`
- `reports/stage09_load_report.json`

## 最终质量门禁

| Gate | Existing environment | Clean locked environment |
|---|---|---|
| `pip check` | PASS | PASS |
| Smoke test | PASS | PASS |
| `pytest` | PASS；49 passed | PASS；49 passed |
| `ruff check .` | PASS | PASS |
| `ruff format --check .` | PASS；48 files | PASS；48 files |
| Full manifest validation | PASS | PASS |
| Full DuckDB load | PASS | PASS；新建临时 DB |
| Second identical load | PASS；`already_loaded=true` | PASS；`already_loaded=true` |
| Saved example SQL | PASS | PASS |

## Stage 10 入口条件

数据库已可用作独立 Validation 的固定输入。Stage 10 应在不改变加载数据的情况下，
扩展 required fields、enum/date rules、Raw-to-clean reconciliation、至少 5 个真实餐厅 lineage 人工追踪和
重复 Pipeline 结果一致性验证。
