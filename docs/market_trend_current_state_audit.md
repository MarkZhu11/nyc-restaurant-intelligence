# Market Trend Engine Current State Audit

> **2026-11-18 Discovery production amendment:** The repository now has a topic-agnostic
> Discovery pipeline before the existing known-topic Monitoring engine. It includes
> general RSS ingestion, three deduplication layers, candidate lifecycle, real
> sampling-frame history, audited promotion, read-only serving views, local API,
> weekly workflow, and four Dashboard pages. The two Discovery migrations are applied
> in production and the first immutable run is published. Twelve contiguous real
> general-frame weeks now include explicit zero-mention metrics and feed completeness;
> consumer demand remains unknown and the single-source-family history is not sufficient
> to validate an attention trend. See
> `docs/trend_discovery.md` and `reports/trend_discovery_feasibility_report.md`.

> **2026-11-15 Validity Sprint amendment:** The repository now also has real RSS/menu
> ingestion, a 67-record reviewed benchmark, supply-safe semantics and an eight-NTA review.
> Consumer demand, stable attention history, and menu change history remain
> absent. The serving API and dashboard gap was closed by later stages. See
> `reports/market_trend_validity_sprint.md`.

**审计日期：** 2026-11-15（America/New_York）  
**分支：** `codex/supabase-integration`  
**审计原则：** 以仓库与本地 artifacts 为准；不把报告中记载的远程状态当作本轮重新验证结果。

## 1. 审计结论

仓库已经有可靠的 Restaurant Inspection core pipeline，以及一套本地尚未提交的 NTA、ACS、
Dining Out enrichment。Market Trend Engine 开始前缺少的不是基础 ETL，而是四个最小组件：

1. 可去重、可追溯的 `source_document`；
2. 带抽取方法和置信度的 `market_signal_observation`；
3. 明确窗口、基准、阶段和证据不足行为的 `trend_snapshot`；
4. 把指标、限制、证据和用户类型组合成业务输出的 Trend Card。

当前最适合的代表性场景是 **按 NTA 观察 Dining Out NYC 新许可的供给发放动量**。它可以复用
官方快照、issue date、NTA 和餐厅匹配，不需要新增付费 API 或大规模抓取。它只能回答供给侧
许可变化，不能回答消费需求；因此 MVP 中 `demand_momentum` 必须为 `null`。

## 2. 启动时 Git 状态

- HEAD：`176c1d8 docs: finalize environment integration report`。
- 分支与 `origin/codex/supabase-integration` 对齐。
- 工作树在本任务开始前已经包含 Stage 12 enrichment 的修改与未跟踪文件，包括
  `src/enrichment.py`、`src/publish_enrichment.py`、`sql/040...`、`sql/041...`、两份 migration、
  文档、数据 artifacts 和报告。
- 本任务没有覆盖、还原或提交这些既有修改。
- `.env` 存在但未读取或打印；secrets 未进入新增文件。

这也解释了仓库的一个状态差异：README 把 Stage 12 标为完成，但当前 Git HEAD/远端分支并不
包含这些本地 Stage 12 文件。`docs/next_stage.md` 仍把 enrichment 写成未来事项，也已落后于
本地实际成果。

## 3. 可直接复用的现有组件

### Core inspection pipeline

| 组件 | 实际状态 | Market Trend 可复用方式 |
|---|---|---|
| Immutable extract | Raw CSV、metadata、SHA-256、before/after count | Evidence hash、刷新审计模式 |
| Typed transform | Restaurant / inspection / violation Parquet | CAMIS、cuisine、检查实体与 lineage |
| DuckDB load | Transactional、idempotent、load marker | 本地 MVP persistence 模式 |
| Validation | 37 项独立 checks、reconciliation | 趋势 artifact 的 fail-closed 验证思路 |
| Supabase publish | Parent-first COPY、事务、marker | 将来发布 trend schema 时复用 |

当前正式 core snapshot 为 `20261104T160158Z`：

| Grain | Rows |
|---|---:|
| Raw source rows | 294,707 |
| Restaurants | 31,422 |
| Inspections | 92,767 |
| Violations | 287,430 |

Inspection date 覆盖 2007-08-10 至 2026-10-29，但源数据只保留当前 active restaurants 和
有限检查历史。因此这些日期不能用于重建全市餐厅开店、关闭或存活趋势。

### Geography / demographic / Dining Out enrichment

最新完整 enrichment 为 `20261110T031004Z`：

| Artifact | Rows / result |
|---|---:|
| 2020 NTA | 262 |
| Tract→NTA crosswalk | 2,327 |
| 2024 ACS tract facts | 2,327 |
| Restaurant→NTA bridge | 31,422 |
| Dining Out locations | 2,539 |
| Active Dining Out licenses | 2,538 |
| Auto-accepted restaurant matches | 2,478 |
| NTA KPI mart | 262 |

空间匹配、name/address/BIN/BBL 候选和 confidence 已经存在，不应为 Trend Engine 重写。
`mart_nta_restaurant_kpi` 还提供 restaurant count、outdoor penetration 和人口背景，可用于
competition context，但不能自动当成需求变化。

### Schema 和 Supabase

- Core 与 enrichment 表均有版本化 PostgreSQL schema/migration。
- 所有现有 `public` 表启用 RLS，`anon` / `authenticated` 无开放 grants/policies。
- Stage 12 报告记载 enrichment 已发布到远程 Supabase；本轮没有重新连接或修改远程项目。
- 本地固定的 Supabase CLI 为 3.1.0。2026-11 的 CLI v3 默认针对本地，远程操作必须显式
  `--remote` 并确认。本轮只创建本地 migration，没有执行 `db push`。

### 测试、依赖和运行入口

- 启动基线：65 tests passed，Ruff lint/format passed，`pip check` passed。
- Python 3.12；已有 DuckDB、pandas、requests、psycopg、pytest、Ruff。
- 没有 sentence-transformers、spaCy 模型、scikit-learn 或本地 LLM 依赖。
- 没有 FastAPI、Streamlit、React/Next.js 或其他 frontend/dashboard。
- Makefile 已有 core、enrichment 和 Supabase publish 入口。

## 4. 启动时不存在的关键能力

| 缺口 | 影响 |
|---|---|
| 没有 source-document / observation / trend schema | 结论无法逐层回溯到 evidence |
| 没有历史趋势窗口与阈值配置 | 无法一致计算 growth、acceleration、stage |
| 没有 evidence-backed card contract | 用户只能看数据表或 KPI，不能看行动含义与限制 |
| 没有 benchmark | 无法用指标比较规则、NLP/embedding、LLM |
| 没有 demand source | 不能输出真实 demand momentum 或 market gap |
| 没有多次 Restaurant snapshot diff | 不能可靠判断餐厅开店、关闭或 supply stock 变化 |
| 没有 unstructured evidence ingest | 新闻、政策和菜单事件仍是未来能力 |
| 没有 serving API/frontend | 当前用户输出只能是 CLI/JSON artifact |

## 5. 哪些趋势现在能判断，哪些不能

### 现在可验证

- Dining Out active-license cohort 按 issue date 的发放流量；
- 发放流量在 NTA 间的差异；
- 当前 30 天与此前 90 天折算基准的变化；
- 当前户外经营 penetration 在 NTA peers 中的分位；
- 证据是否足够、来源是否单一、统计异常法是否适用。

### 必须积累更多历史或新数据

- 餐厅真实开店/关闭：需要多个完整 DOHMH snapshots 或官方许可 history；
- 菜系 supply stock 的净变化：需要 snapshot-to-snapshot CAMIS diff；
- 消费需求：需要合法的交易、预订、搜索、客流或其他需求 proxy；
- 季节性：至少需要多个完整年度且要识别许可行政批次；
- market gap：必须同时有可比 demand 和 supply，当前不能仅凭 penetration 给出；
- 新闻/政策因果解释：需要多来源 evidence 与人工核验，不能由共时变化推出。

## 6. 场景选择

选择：**SoHo-Little Italy-Hudson Square（MN0201）等 NTA 的 Dining Out 新许可供给动量**。

选择理由：

- NYC Open Data 官方来源、免费、无需新增 key；
- 当前快照有 2024-10 至 2026-11 的 issue dates；
- 许可已有 NTA 和可审计 restaurant matching；
- 一条 card 可以同时展示变化幅度、供给动量、competition context、证据与限制；
- 产品价值不在复述许可清单，而在统一窗口、peer context、证据充分度和用户动作；
- 能明确展示系统何时拒绝结论：没有 demand 时保留 `null`，稀疏 NTA 返回
  `insufficient_evidence`。

## 7. 本轮实际补齐的最小组件

本轮新增的实现、实验和验证见：

- `src/market_trends.py`
- `config/market_trend_mvp.json`
- `sql/050_create_market_trend_schema.sql`
- `tests/fixtures/market_trends/benchmark.json`
- `tests/test_market_trends.py`
- `reports/market_trend_feasibility_report.md`
- `docs/decisions/0002-market-trend-mvp-architecture.md`
- `docs/market_trend_mvp.md`

这些文件形成了本地可运行 MVP；远程 migration、公开 API 和 frontend 仍未执行或实现。

Validity Sprint additionally added:

- `src/attention_signals.py` and `config/attention_signal_mvp.json`;
- 67 real reviewed RSS records in `tests/fixtures/attention_signals/`;
- an eight-NTA review fixture under `tests/fixtures/market_trends/`;
- local-only semantic forward migration `sql/051_refine_market_trend_validity.sql`;
- replayable attention and dedup reports plus ADR 0003.
