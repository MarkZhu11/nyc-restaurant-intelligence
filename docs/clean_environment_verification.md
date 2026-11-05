# Stage 11 Clean Environment Verification

- 验证日期（America/New_York）：2026-11-04
- Python：3.12.10
- 临时根目录：`/tmp/nyc-stage11-clean.Y5PmXQ`
- 安装来源：`requirements-lock.txt`
- 锁定依赖：26
- 输入：正式 immutable Raw Snapshot `20261104T160158Z`

## 1. 新建环境与精确安装

```bash
python3 -m venv /tmp/nyc-stage11-clean.Y5PmXQ/venv
/tmp/nyc-stage11-clean.Y5PmXQ/venv/bin/python \
  -m pip install -r requirements-lock.txt
```

安装完成后 `pip check` 返回 `No broken requirements found`。

## 2. 干净环境质量门禁

```bash
make verify PYTHON=/tmp/nyc-stage11-clean.Y5PmXQ/venv/bin/python
```

| Gate | Result |
|---|---|
| Exact lock installation | PASS；26 packages |
| `pip check` | PASS |
| `python -m src.smoke_test` | PASS |
| `pytest` | PASS；52 passed |
| `ruff check .` | PASS |
| `ruff format --check .` | PASS；61 files（最终交付树复核） |

## 3. Fresh Raw-to-DuckDB Pipeline

输出全部指向空的 `/tmp` 目录，没有使用项目内既有 Staging 或 DuckDB：

```bash
/tmp/nyc-stage11-clean.Y5PmXQ/venv/bin/python -m src.pipeline \
  --snapshot data/raw/2026-11-04/20261104T160158Z \
  --raw-root data/raw \
  --staging-root /tmp/nyc-stage11-clean.Y5PmXQ/final_staging \
  --database /tmp/nyc-stage11-clean.Y5PmXQ/final_processed/nyc_restaurant_inspections.duckdb \
  --reports-dir /tmp/nyc-stage11-clean.Y5PmXQ/final_reports
```

首次运行：

| Metric | Result |
|---|---|
| Pipeline | PASS |
| Elapsed | 16.040 seconds |
| Transform reused | false；fresh 8 artifacts |
| Load already committed | false；fresh transaction |
| DuckDB size | 115,355,648 bytes（约 112 MB） |
| Raw rows | 294,707 |
| Restaurants | 31,422 |
| Inspections | 92,767 |
| Violations | 287,430 |
| Validation | 37/37 passed |
| Lineage samples | 6 |
| Data Quality | PASS；0 ERROR、0 quarantine |

Fresh run 的 6 个 Parquet 和 `reconciliation.json` 与正式 Staging 逐文件 SHA-256 比较，
7/7 完全相同。`transform_manifest.json` 含生成时间和 output path，不作为 content
reproducibility 比较对象；Load 使用的 artifact fingerprint 相同。

Validation fingerprint：
`72f2832ff8c85e63c835827c9df8d54455c824057d40e37ddd0616d11a4783e6`，与正式环境一致。

## 4. Clean output 幂等复跑

使用同一命令第二次运行：

| Metric | Result |
|---|---|
| Pipeline | PASS |
| Elapsed | 11.239 seconds |
| Transform reused | true；先重新验证 manifest/hash/counts |
| Load already committed | true；无重复插入 |
| Entity counts | 与首次完全相同 |
| Validation fingerprint | 与首次及正式环境完全相同 |

## 结论

项目不依赖原有 `.venv`、`data/staging/` 或正式 DuckDB。精确 lock 可在新环境安装，代码质量
门禁通过，正式 Raw Snapshot 能从零生成 typed Parquet、约 112 MB DuckDB、独立 Validation、
lineage evidence、Data Quality Report 和 run manifest。重复执行保持幂等。

临时目录只用于本次 clean-room 证据，不属于 Git 交付物。
