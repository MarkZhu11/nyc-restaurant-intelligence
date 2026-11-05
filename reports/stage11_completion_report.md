# Stage 11 Completion Report — Deliver

## 验收结论

Stage 11 已完成。统一入口 `python -m src.pipeline` 已连接 Raw integrity、Profile、Transform、
transactional Load、Independent Validation、Data Quality Report 和 run manifest。正式 Snapshot
`20261104T160158Z` 运行 PASS；新的 clean-room 环境从正式 Raw 数据重新生成 Staging 和
115,355,648-byte DuckDB，首次全量运行 PASS，第二次幂等复跑同样 PASS。

## 任务完成情况

| 任务 | 状态 | 证据 |
|---|---|---|
| 各模块连接为一个 Pipeline 入口 | PASS | `src/pipeline.py`；CLI 支持 latest/ID/path 和可选 `--extract` |
| Raw Data 到 DuckDB 完整执行 | PASS | Clean-room fresh Transform + fresh transaction Load |
| 自动 Data Quality Report | PASS | `src/quality_report.py`；Markdown + JSON 由每次 Pipeline 自动生成 |
| 完善 README / Data Dictionary / Schema | PASS | Stage 11 usage、derived fields、control metadata 与 validation contract |
| 干净环境重新运行 | PASS | 26 locked packages；52 tests；fresh full pipeline + idempotent rerun |
| 3 分钟演示 | PASS | `docs/stage11_demo.md`，按 30–40 秒段落组织 |
| 下一阶段工作说明 | PASS | `docs/next_stage.md`，含 P0/P1/P2 与 Stage 12 Definition of Done |

## 正式 Pipeline run

Latest run：`20261105T033334Z_existing_raw_snapshot`

| Stage | Result | Seconds | Notes |
|---|---|---:|---|
| Raw integrity | PASS | 1.029 | metadata、size、SHA-256、27 columns、294,707 rows |
| Profile | PASS | 2.542 | Raw Profile 与 model conflicts |
| Transform | PASS | 0.040 | 既有 immutable output 重新验证后复用 |
| Load | PASS | 0.113 | committed Snapshot 验证；无重复写入 |
| Independent Validate | PASS | 7.241 | 37/37 checks；6 lineage samples |
| Data Quality Report | PASS | <0.001 | 0 ERROR；0 quarantine |
| **Total** | **PASS** | **10.966** | Validation fingerprint 稳定 |

实体结果：

| Grain | Rows |
|---|---:|
| Raw | 294,707 |
| Restaurants | 31,422 |
| Inspections | 92,767 |
| Violations | 287,430 |

## Data Quality Report

自动报告汇总而不是替代各阶段 evidence：

- Raw manifest/hash/size/row/schema contract；
- required fields、enum/date 和 schema drift；
- 19,706 个显式 quality issues：12,429 WARNING、7,277 INFO、0 ERROR；
- Transform reconciliation、Load integrity、37 项独立 Validation；
- 6 家真实餐厅的 source-row lineage；
- placeholder、null-code、exact duplicate、地理、旧日期和高 Score 等 non-blocking 状态。

全部 Raw-to-clean equations PASS：

```text
294,707 Raw rows       = 294,707 Restaurant source rows
290,730 real rows      = 290,730 Inspection source rows
287,655 coded rows     = 287,655 Violation source rows
287,430 canonical rows = 287,655 coded - 225 duplicate surplus
```

## Clean-room delivery verification

新环境：`/tmp/nyc-stage11-clean.Y5PmXQ/venv`，Python 3.12.10，从
`requirements-lock.txt` 安装 26 个精确版本。

### Quality gates

| Gate | Result |
|---|---|
| `pip check` | PASS |
| Smoke test | PASS |
| `pytest` | PASS；52 passed |
| `ruff check .` | PASS |
| `ruff format --check .` | PASS；61 files |

### Fresh full run

| Metric | Result |
|---|---|
| Elapsed | 16.040 seconds |
| Transform reused | false |
| Load already committed | false |
| Fresh Staging artifacts | 8 |
| Fresh DuckDB | 115,355,648 bytes |
| Data Quality | PASS |
| Validation | 37/37 PASS |
| Content artifact SHA-256 | 7/7 match formal Staging |
| Validation fingerprint | `72f2832ff8c85e63c835827c9df8d54455c824057d40e37ddd0616d11a4783e6` |

第二次在 clean output 上复跑耗时 11.239 秒，`transform_reused=true`、
`load_already_committed=true`，entity counts 与 fingerprint 均不变。

## 交付物

### Runtime

- `src/pipeline.py`
- `src/quality_report.py`
- `tests/test_pipeline.py`
- `Makefile` 的 `pipeline` target

### Reports

- `reports/data_quality_report.md`
- `reports/data_quality_report.json`
- `reports/pipeline_run_report.json`
- `reports/stage11_clean_environment_report.json`
- 本 completion report

### Documentation

- `docs/pipeline.md`
- `docs/clean_environment_verification.md`
- `docs/stage11_demo.md`
- `docs/next_stage.md`
- 更新后的 `README.md`、`docs/data_dictionary.md`、`docs/schema.md`

## 最终命令

```bash
make verify
make pipeline
```

需要下载一个新 Snapshot 并执行全部阶段时：

```bash
python -m src.pipeline --extract
```

正式数据库与 Raw/Staging 大文件继续由 `.gitignore` 排除；Git 只交付代码、SQL、测试、文档和
可复核的小型报告。
