# Stage 09 DuckDB Load

## 目标

`src/load.py` 将 Stage 08 的 complete Transform output 验证后，以单一 DuckDB transaction
加载到 snapshot-scoped `restaurants`、`inspections` 和 `violations`。

数据库默认位置：

```text
data/processed/nyc_restaurant_inspections.duckdb
```

该文件是可重建的本地产物，由 `.gitignore` 排除。

## 运行

```bash
python -m src.load
```

也可显式指定：

```bash
python -m src.load \
  --transform-dir data/staging/20261104T160158Z \
  --database data/processed/nyc_restaurant_inspections.duckdb \
  --report reports/stage09_load_report.json
```

## Pre-load validation

任何 DuckDB 写入之前必须通过：

1. Transform directory 名符合 UTC Snapshot ID。
2. `transform_manifest.json` 和 `reconciliation.json` 存在且结构正确。
3. 6 个 Parquet 与 reconciliation 的 size、SHA-256 和行数与 manifest 一致。
4. Manifest、reconciliation 的 Snapshot ID、source Hash 和 transform version 一致。
5. Reconciliation 所有 checks 为 true、ERROR=0、quarantined source rows=0。
6. `load_eligible=true`。

最新 Transform 选择也会 fail closed：最新 timestamp 目录不完整时，不静默回退到
更旧输出。

## Transaction boundary

以下操作在同一 transaction 中完成：

1. 初始化 Stage 07 core Schema。
2. 初始化 `loaded_snapshots` control table。
3. 按 Restaurant → Inspection → Violation 顺序插入。
4. 核对三表行数、PK/candidate-key duplicates 和 orphan FKs。
5. 写入 successful load marker。

任何建表、插入或 Validation 失败都执行 rollback。`loaded_snapshots` 只记录已成功
commit 的 Snapshot。

## Idempotency

`loaded_snapshots.snapshot_id` 是 primary key。首次加载保存：

- source SHA-256
- transform version
- transform fingerprint
- 原始 manifest SHA-256
- 三张表预期行数
- UTC load timestamp

Transform fingerprint 只基于 source/version/artifact hashes 和行数，不包含生成时间或目录路径。
因此同一 Snapshot 在另一 clean environment 中生成完全相同产物时，仍被识别为幂等
重跑。

重复加载会：

1. 重新验证所有 artifact。
2. 核对 control metadata 与实际数据库行数/引用完整性。
3. 返回 `already_loaded=true`。
4. 不插入、更新或删除任何业务行。

## SQL artifacts

- `sql/001_create_core_schema.sql`：三张核心表及 PK/FK/UNIQUE/CHECK constraints。
- `sql/002_create_load_metadata.sql`：已提交 Snapshot control table。
- `sql/010_example_queries.sql`：独立实体数量、Borough、Inspection year/type、
  Violation code 与 Cuisine queries。

## 当前全量 Load

| Metric | Result |
|---|---:|
| Snapshot | `20261104T160158Z` |
| Restaurants | 31,422 |
| Inspections | 92,767 |
| Violations | 287,430 |
| Load markers | 1 |
| PK/candidate-key duplicate groups | 0 |
| Orphan Inspections | 0 |
| Orphan Violations | 0 |
| Second run | `already_loaded=true` |
