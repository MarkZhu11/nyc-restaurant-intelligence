# Stage 11 — 3 分钟演示稿

## 演示准备

打开三个文件：

1. `README.md`
2. `reports/data_quality_report.md`
3. `reports/stage10_lineage_review.md`

终端位于项目根目录，正式 Raw Snapshot 和 DuckDB 已存在。

## 0:00–0:30 — 问题与数据 grain

讲稿：

> 这个项目把 NYC DOHMH Restaurant Inspection Results 从不可变 Raw Snapshot 转成可查询、
> 可验证的 DuckDB。最关键的建模点是 Raw 一行通常是一条违规引用，不是一家餐厅，也不一定
> 是一场检查。因此我把数据拆成 Restaurant、Inspection、Violation 三个 grain，并保留
> snapshot scope 和 source-row lineage。

展示 README 的数据层和目标业务表。

## 0:30–1:05 — 一条命令完成 Pipeline

运行：

```bash
python -m src.pipeline --snapshot 20261104T160158Z
```

讲稿：

> 统一入口先校验 Raw metadata、文件大小、SHA-256、27 列和行数，然后 Profile、Transform、
> transaction Load、独立 Validation，最后生成 Data Quality Report。对相同 Snapshot 重跑时，
> immutable Transform 必须再次通过 manifest/hash/row-count 验证才会复用，Load 则由 committed
> marker 和 artifact fingerprint 保证幂等。

指出终端结果：Pipeline PASS、294,707 Raw rows、31,422 Restaurants、92,767 Inspections、
287,430 Violations。

## 1:05–1:45 — Data Quality 与 reconciliation

展示 `reports/data_quality_report.md`。

讲稿：

> 这里不是只看表行数。Raw 和 clean 是不同 grain，所以分别对账：Restaurant source counts
> 覆盖全部 294,707 行，Inspection source counts 覆盖 290,730 个真实日期行，Violation source
> counts 覆盖 287,655 个 coded rows。225 个 exact-duplicate surplus 被 canonicalize 为
> 287,430 条 Violation，而不是静默丢弃。最终 0 ERROR、0 quarantine，37 项独立检查全部通过。

展示 issue taxonomy，说明 warning 保留而不是删除。

## 1:45–2:25 — Lineage 实例

展示 `reports/stage10_lineage_review.md` 的 exact duplicate 和 null-code 样例。

讲稿：

> 每个 clean row 都能追到 Raw Snapshot。这里 JIMBO'S 的同一场检查有 10 个 Raw rows，成对
> 重复后形成 5 个 canonical Violations，每个保留 source row hash 和 count=2。另一个无违规或
> cited-but-code-missing 的检查会保留 Inspection，但不会伪造 Violation code。报告保存了真实
> Raw row number、hash、deterministic Inspection/Violation IDs，可人工复核。

## 2:25–2:50 — Clean-room 与工程保证

讲稿：

> 我用全新的 `/tmp` venv 从 26 个精确锁定依赖安装，52 个测试和 ruff 全部通过；随后从正式
> Raw Snapshot 写入全新的 staging 和 112 MB DuckDB，首次全量 Pipeline 16 秒通过。第二次
> 重跑复用了已验证 Transform、Load 返回 already committed，Validation fingerprint 与正式环境
> 完全一致。

展示 `docs/clean_environment_verification.md`。

## 2:50–3:00 — 收尾与下一步

讲稿：

> 当前交付是一个可重复、可审计的 analytics-ready 数据底座。下一阶段优先加入定时增量 Snapshot、
> 跨 Snapshot history/diff、可观测性告警和面向 Dashboard 的 marts，而不是改变已验证的 Raw
> 语义或三层实体 grain。

展示 `docs/next_stage.md`。

## 备用命令

```bash
make verify
make pipeline
python -m src.pipeline --help
```

若现场网络不可用，不使用 `--extract`；演示从已保存且有 SHA-256 的 Raw Snapshot 开始，仍是
完整 Raw-to-DuckDB 执行。
