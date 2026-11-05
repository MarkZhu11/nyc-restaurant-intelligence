# Stage 11 Integrated Pipeline

## 入口与范围

统一入口：

```bash
python -m src.pipeline --snapshot latest
```

它将一个 immutable Raw Snapshot 依次连接为：

```text
Raw integrity → Profile → Transform → Load → Independent Validation
              → Data Quality Report → Pipeline run manifest
```

默认不会重新下载数据；`--snapshot` 可接受 `latest`、Snapshot ID 或目录/CSV path。
需要从 NYC Open Data 获取新数据时使用：

```bash
python -m src.pipeline --extract
```

`--extract` 调用 Stage 05 的原子 Snapshot 下载，成功发布完整 Raw bundle 后才继续执行。

## 完整命令

```bash
python -m src.pipeline \
  --snapshot 20261104T160158Z \
  --raw-root data/raw \
  --staging-root data/staging \
  --database data/processed/nyc_restaurant_inspections.duckdb \
  --reports-dir reports \
  --lineage-samples 6 \
  --repeatability-runs 2
```

可选项：

- `--no-reuse-transform`：要求 Transform output 必须不存在；适合 fresh output 目录。
- `--lineage-samples`：至少 5；默认 6。
- `--repeatability-runs`：独立 Validation evaluation 次数；默认 2。

## 阶段行为

| Stage | 输入 | 输出 | Failure behavior |
|---|---|---|---|
| Raw integrity | CSV + metadata | validated Snapshot identity | size/hash/schema/count 任一不符即停止 |
| Profile | validated Raw CSV | Raw Profile + model conflicts | 无法解析或 contract 不符即停止 |
| Transform | Raw CSV | 6 Parquet + reconciliation + manifest | error/quarantine/reconciliation failure 不可 Load |
| Load | verified Transform artifacts | DuckDB + committed marker | 单 transaction rollback |
| Validate | DuckDB + Raw CSV | 37 checks + reconciliation + lineage | report FAIL，CLI non-zero |
| Quality report | all stage evidence | Markdown + JSON | 任一 hard gate 失败则 overall FAIL |

## 幂等与恢复

- Raw Snapshot immutable，不覆盖。
- 若 `data/staging/<snapshot_id>` 已存在，Pipeline 先重新验证 manifest、artifact hashes、
  row counts 和 reconciliation，再复用；不会静默跳过验证。
- Load 使用 `loaded_snapshots` 和 deterministic artifact fingerprint。重复 Snapshot 不重复插入。
- Profile、Validation、Quality 和 run reports 是可重建的交付报告，会被当前 run 更新。
- 新 Snapshot 使用新的 snapshot-scoped rows，可与历史 Snapshot 并存。

Pipeline 不自动删除或修复失败 output。若 fresh Transform 在隐藏 `.incomplete` 目录失败，
Transform 会清理该工作目录；已发布 output 始终保留。

## 自动报告

默认在 `reports/` 生成：

| 文件 | 用途 |
|---|---|
| `raw_profile.md/json` | 27 列 Raw quality profile |
| `model_key_conflicts.md` | candidate key 与 functional dependencies |
| `stage08_reconciliation.json` | Transform 守恒与 issue taxonomy |
| `stage09_load_report.json` | Load counts、integrity、idempotency |
| `stage10_validation_report.json` | 独立 validation 与 Raw-to-clean reconciliation |
| `stage10_lineage_review.md` | 至少 5 家真实餐厅逐源行证据 |
| `data_quality_report.md/json` | 跨阶段 Data Quality 汇总 |
| `pipeline_run_report.json` | 本次 run、路径、timing、reuse/load 状态 |

## Data Quality 总门禁

Data Quality overall PASS 同时要求：

1. Transform `load_eligible=true`；
2. ERROR issues = 0；
3. quarantined source rows = 0；
4. Load integrity metrics 全为 0；
5. Independent Validation overall PASS。

Warning/INFO（placeholder、null-code、exact duplicate、缺失地理、高 Score、旧日期等）
必须显式计数，但不会被静默删除，也不会在已文档化规则成立时误判为 ERROR。

## 程序接口

测试或调度系统可直接调用：

```python
from pathlib import Path
from src.pipeline import run_pipeline

result = run_pipeline(
    Path("data/raw/2026-11-04/20261104T160158Z"),
    raw_root=Path("data/raw"),
    staging_root=Path("data/staging"),
    database_path=Path("data/processed/nyc_restaurant_inspections.duckdb"),
    reports_dir=Path("reports"),
)
assert result.overall_pass
```
