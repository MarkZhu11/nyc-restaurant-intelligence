# Restaurant Intelligence Platform

本项目把两类证据合并为一个 NYC 餐饮决策平台：公开数据库 pipeline 提供可重复、可验证的餐厅与社区事实；non-dataset market intelligence pipeline 负责趋势发现、证据门槛与跨周监测。统一的 **Restaurant Intelligence** GUI 将 Restaurant Comparison、Inspection Risk Analyzer、Customer Report Generator 和 Market Trend Explorer 组织为独立子页面。

统一站点：<https://nyc-restaurant-intelligence.yz11501.workers.dev>

**交接 / Handoff：** 把项目转给新的组织或公司，请看 [docs/HANDOFF.md](docs/HANDOFF.md)。
新电脑一条命令完成环境：`make setup`；检查工具、配置与 secrets：`make doctor`；
所有与账号相关的地址集中在 `config/deployment.json`，用 `make configure ARGS="..."` 一次改全。

完整项目框架与技术说明见 [Weekly Progress Report（LaTeX）](reports/weekly_progress_2026-11-18/main.tex)。

## 当前进度

| 阶段 | 状态 | 主要产出 |
|---|---|---|
| 01 · Define | 完成 | 本 README 中的范围、架构和验收标准 |
| 02 · Setup | 完成 | Git、`.venv`、依赖、目录、配置、测试和 pre-commit |
| 03 · Understand | 完成 | 数据字典、业务语义、限制、地理覆盖和数据陷阱 |
| 04 · Sample | 完成 | API 客户端、100/5,000 行样本、类型分析和分页验证 |
| 05 · Extract | 完成 | 不可变 CSV 全量快照、重试、校验、Hash 和元数据 |
| 06 · Profile | 完成 | 全量字段画像、cross-field checks、14 条人工样例和处置原则 |
| 07 · Model | 完成 | ERD、字段类型、candidate/surrogate keys、关系约束与可执行 DuckDB DDL |
| 08 · Transform | 完成 | Typed Staging、三张 clean Parquet、lineage、quality issues、quarantine 与 reconciliation |
| 09 · Load | 完成 | Manifest fail-closed validation、transactional DuckDB Load、幂等重跑、完整性检查与示例 SQL |
| 10 · Validate | 完成 | 37 项独立 checks、Raw-to-clean 对账、6 个真实餐厅 lineage 人工复核与重复结果验证 |
| 11 · Deliver | 完成 | 统一 Pipeline、自动 Data Quality Report、clean-room 全量复跑、演示与下一阶段计划 |
| 12 · Enrich | 完成 | 2020 NTA、2024 ACS、空间连接、Dining Out 审计匹配、NTA KPI 与 Supabase 发布 |
| 13 · Market Trend MVP | 本地验证 | Evidence/Signal/Trend schema、方法实验、Dining Out 供给动量与个性化 Trend Card |
| 14 · Trend Validity Sprint | 本地验证 | 供给语义安全、8 NTA 人工复核、67 条真实 RSS benchmark、Matcha attention/menu spike |
| 15 · Trend Discovery | 生产可用 MVP | General-feed discovery、12 周真实历史、60 条人工 benchmark、人工晋升、只读 Dashboard |
| 16 · Unified Portal | 完成 | Restaurant Intelligence 主入口、四个工具子页面、统一导航、可部署静态 bundle 与 LaTeX 周报 |
| 17 · Risk v2 + 311 triage | 完成 | Risk rules v2（回测 AUC 0.69）、NTA 内风险排序、311 投诉作为背景（不计分） |
| 18 · Outdoor Dining v1 | 完成 | NTA 渗透率分层、回测 adoption score（holdout AUC 0.80–0.82）、预计算 candidate mart |
| 19 · Final summary | 完成 | Mentor 总结 PDF、mentor 问题清单与主架构图（见 `reports/` 与 `docs/architecture/`） |
| 20 · Neighborhood Opportunity v1 | 供给侧 MVP | 197 个居住型 NTA 可调权重排名、相似社区菜系缺口、新开店回测、Supabase 发布与门户 06 页面，见 [docs/neighborhood_opportunity.md](docs/neighborhood_opportunity.md) |
| 21 · Public Context & Policy | Pipeline + 测试 | SLA 酒牌、NYS 餐饮应税销售、City Record 规则公告、Federal Register、NYC Council Legistar（需 token） |
| 22 · Market Trends on free data | 完成 | Discover（近 2 周新闻发现新话题 + AI 本周总结）、Watchlist（新开店 / 新闻 / Wikipedia 三信号判断升温或降温）、政策关键词；每天由 GitHub Actions 刷新，不写 Supabase，见 [docs/market_trends_free_sources.md](docs/market_trends_free_sources.md) |
| 23 · UI cleanup + hosting | 完成 | 去掉“证据不足 / 待审核”类标签、户外餐饮申请前检查清单、Hudson Dusk 配色、Cloudflare Pages 部署说明见 [docs/deploy_cloudflare_pages.md](docs/deploy_cloudflare_pages.md) |
| 24 · Trend news store | 完成 | Market Trends 新闻存入 Supabase（`trend_news_articles`，仅登录用户可读），Discover 页登录后可下载 CSV/JSON；释放旧 enrichment、旧趋势表和重复索引的空间，见 [docs/trend_news_store.md](docs/trend_news_store.md) |
| 25 · Site clarity pass | 完成 | 首页先讲用途和三个决定入口（比较 / 风险 / 机会）；风险分和机会分旁边的“为什么”（主要因素、来源、日期）；每页顶部“数据截至”一行（`dist/data-status.json` + 实时检查数据版本）；登录说明；手机端卡片式列表；全站中英文一致；空结果和报错给出下一步；地图底图改用无需密钥的 OpenStreetMap |
| 26 · Snapshot replace mode | 完成 | 新快照替换旧快照（先校验、预估空间，再一次性清空旧快照及其衍生表并重新加载），免费版 0.5 GB 内可持续更新，见 [docs/replace_snapshot.md](docs/replace_snapshot.md) |
| 27 · Members-only features | 完成 | 社区机会、AI 分析助手、报告打印 / 存为 PDF、XGBoost 第二风险模型需要登录（免费账号）；助手和风险模型在 Edge Function 端校验登录，见 [docs/auth.md](docs/auth.md) |

前三阶段检查结果见 [reports/stages_01_03_completion_report.md](reports/stages_01_03_completion_report.md)。
阶段 04 检查结果见 [reports/stage04_completion_report.md](reports/stage04_completion_report.md)。
阶段 05 检查结果见 [reports/stage05_completion_report.md](reports/stage05_completion_report.md)。
阶段 06 检查结果见 [reports/stage06_completion_report.md](reports/stage06_completion_report.md)，完整数据画像见 [reports/raw_profile.md](reports/raw_profile.md)。
Week 1 Technical Audit 见 [docs/WEEK1_TECHNICAL_AUDIT.md](docs/WEEK1_TECHNICAL_AUDIT.md)，五项优先改进的验收结果见 [reports/week1_audit_improvements_completion_report.md](reports/week1_audit_improvements_completion_report.md)。

## Core pipeline 范围

Stage 01–11 的 core pipeline 只处理一个官方数据源：

- 数据集：DOHMH New York City Restaurant Inspection Results
- 数据集 ID：`43nn-pn8j`
- 管理机构：NYC Department of Health and Mental Hygiene（DOHMH）
- 官方页面：<https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j>
- API 资源：<https://data.cityofnewyork.us/resource/43nn-pn8j.json>

Stage 12 在独立、版本化的 enrichment layer 中加入 NTA、ACS 与 Dining Out；它不改变
core 三表粒度。Stage 13–15 增加 Market Trend vertical slice、validity spike、自动候选发现
和 owner-only Dashboard；真实消费需求、预测模型与完整选址评分仍不在当前能力范围内。

Stage 21 在独立的 public context layer 中加入更多免费公开数据与政策层来源（
SLA 酒牌、NYS 餐饮应税销售，以及 City Record、Federal Register、NYC Council 的规则与立法）。
来源调研、口径和限制见 [docs/public_context_sources.md](docs/public_context_sources.md)：

```bash
make public-context          # 抓取全部来源并构建
make public-context-replay   # 用最新的本地来源快照重新构建
```

## 数据层

| 数据层 | 位置 | 粒度与用途 |
|---|---|---|
| Raw | `data/raw/YYYY-MM-DD/` | 不可变的官方快照和获取元数据；源数据一行通常是一条 violation citation |
| Staging | `data/staging/` | 标准化列名、类型和特殊值后的源粒度数据 |
| Mart | DuckDB 与 `data/processed/` | 可查询的 `restaurants`、`inspections`、`violations` 三张核心业务表 |

Raw 数据中的一行不等于一家餐厅，也不一定等于一场检查。一场检查可能因多条违规产生多行；无违规检查也可能保留一行。

## 目标业务表

| 表 | 目标粒度 |
|---|---|
| `restaurants` | 每个当前快照中的 `CAMIS` 一行 |
| `inspections` | 每个经验证的检查事件一行 |
| `violations` | 每条违规引用一行，并关联到检查 |

全量数据已验证 `CAMIS + INSPECTION DATE + INSPECTION TYPE` 可作为当前
Snapshot 的 Inspection candidate key；`CAMIS + INSPECTION DATE` 仍不被假设为唯一键。

## 最低 SQL 分析能力

最终数据库至少支持以下查询：

- 独立餐厅数量，整体及按 Borough 分组
- 检查次数，整体及按年份或检查类型分组
- 违规次数，整体及按违规代码分组
- 按菜系统计独立餐厅数

餐厅数必须基于独立 `CAMIS`，检查数必须基于经验证的检查键，不能直接使用 Raw 表的 `COUNT(*)`。

## 技术栈

- Python 3.12
- requests
- pandas
- DuckDB
- pytest
- ruff
- pre-commit
- Supabase PostgreSQL、RLS 与 security-invoker views
- Deno / TypeScript Edge Function
- HTML、CSS 与 JavaScript ES Modules
- GitHub Actions 与 OpenAI Sites 静态部署

## Unified Restaurant Intelligence

统一入口由同一个静态部署包提供，四个业务工具分别路由到子页面：

| 子页面 | 入口 | Serving path |
|---|---|---|
| Restaurant Comparison | `tools/restaurant/?tool=comparison` | Supabase Edge Function `compare` |
| Inspection Risk Analyzer | `tools/restaurant/?tool=risk` | Supabase Edge Function `risk` |
| Customer Report Generator | `tools/restaurant/?tool=report` | Supabase Edge Function `profile` / `compare` |
| Outdoor Dining Opportunity (v1) | `tools/restaurant/?tool=outdoor` | Supabase Edge Function `outdoor` / `outdoor_candidates`；见 [docs/outdoor_dining_opportunity.md](docs/outdoor_dining_opportunity.md) |
| Market Trends | `tools/market-trends/` | 静态文件 `data/market_trend_board.json`（每天由 `market-trend-board.yml` 生成）；规则与来源见 `method.html` |
| Neighborhood Opportunity | `tools/neighborhood/` | `neighborhood_opportunity_latest_api`，失败时使用 validated snapshot |

构建并在本地运行完整站点：

```bash
make trend-dashboard
make trend-api
# http://127.0.0.1:8765
```

### Inspection Risk Score（rules v2）

Risk Score 是经过 as-of 回测的分诊指标，不是对某次检查的预测，也不是食品安全结论。v2 用 4 个
有回测支持的组件替换了 v1 的 7 个规则组件：recent routine average 45、latest scored inspection 25、
non-A share 20、recent repeats 10。在 14,717 家餐厅上的 AUC 为 0.69（v1 约 0.63）；证据不足时
不显示风险等级。公式、回测与 v1 问题见 [docs/risk_score_methodology.md](docs/risk_score_methodology.md)：

**社区排序与 311 投诉**：每个 2020 NTA 内的餐厅风险排序和社区整体排名，附 NYC 311 餐饮投诉作为背景信息。
311 在回测中没有提升 AUC（+0.001，不显著），因此不计分。见 [docs/neighborhood_triage_and_311.md](docs/neighborhood_triage_and_311.md)。

```bash
python -m src.risk_backtest --snapshot data/staging/<snapshot_id>
```

`make trend-dashboard` 会从 `portal/`、`trend/` 与仓库根目录 `web/` 组装
`sites/market-trend-dashboard/dist/`，同时验证并写入三份 trend JSON artifacts。

## 成功标准

- 从空目录可获取一份完整、带元数据的 NYC 官方快照。
- Raw 快照不可被覆盖，每条业务数据可追溯到来源快照。
- 生成粒度正确的 `restaurants`、`inspections`、`violations`。
- 主键、外键、异常数据和无违规检查均得到正确处理。
- SQL 查询不会重复计算餐厅、检查或违规。
- 同一快照重复运行不会产生重复数据。
- 自动测试和质量报告可复核。
- README 能指导他人在新环境中复现 Pipeline。

## 关键数据规则

- `CAMIS` 是餐厅许可证对应的标识符，始终按字符串处理。
- `DBA` 是可变的餐厅名称，不能替代 `CAMIS`。
- `INSPECTION DATE = 1900-01-01` 表示尚未检查，不是真实检查事件。
- `VIOLATION CODE` 为空可能表示无违规检查，不能直接删行。
- 未知枚举、冲突记录和异常值应保留或隔离并报告，不能为了方便直接删除。

详细字段说明见 [docs/data_dictionary.md](docs/data_dictionary.md)，字段关系、特殊记录和数据限制见 [docs/data_semantics.md](docs/data_semantics.md)。CAMIS 类型决策见 [ADR 0001](docs/decisions/0001-camis-as-string.md)。

关系模型与键决策见 [docs/schema.md](docs/schema.md)，特殊记录、lineage 和数量对账规则见 [docs/transform_rules.md](docs/transform_rules.md)。
Stage 07 验收见 [reports/stage07_completion_report.md](reports/stage07_completion_report.md)，DuckDB DDL 见 [sql/001_create_core_schema.sql](sql/001_create_core_schema.sql)。
Stage 08 实现说明见 [docs/transform.md](docs/transform.md)，验收与对账见 [reports/stage08_completion_report.md](reports/stage08_completion_report.md) 和 [reports/stage08_reconciliation.json](reports/stage08_reconciliation.json)。
Stage 09 加载设计见 [docs/load.md](docs/load.md)，验收与机器可读结果见 [reports/stage09_completion_report.md](reports/stage09_completion_report.md) 和 [reports/stage09_load_report.json](reports/stage09_load_report.json)。
Stage 10 独立验证设计见 [docs/validate.md](docs/validate.md)，验收、机器可读结果和 lineage 证据见 [reports/stage10_completion_report.md](reports/stage10_completion_report.md)、[reports/stage10_validation_report.json](reports/stage10_validation_report.json) 和 [reports/stage10_lineage_review.md](reports/stage10_lineage_review.md)。
Stage 11 集成说明见 [docs/pipeline.md](docs/pipeline.md)，最终验收与自动质量报告见 [reports/stage11_completion_report.md](reports/stage11_completion_report.md) 和 [reports/data_quality_report.md](reports/data_quality_report.md)。Clean-room 证据见 [docs/clean_environment_verification.md](docs/clean_environment_verification.md)。

## 本地设置

macOS 或 Linux 上一条命令（需要 Node 22+ 与 Python 3.12+）：

```bash
make setup          # npm ci、.venv、.env、pre-commit，最后运行 make doctor
make doctor         # 随时检查工具、config/deployment.json 与 .env（不打印密钥）
```

macOS ARM64 上还会在被 Git 忽略的 `.tools/` 中安装固定版本的 GitHub CLI；其他系统使用已安装的 `gh`（可选）。
`WITH_BROWSERS=1 make setup` 会额外安装 E2E 测试用的 Chromium。首次使用时再完成
一次性账户与项目关联：

```bash
./.tools/bin/gh auth login --hostname github.com --git-protocol https --web
./node_modules/.bin/supabase login
./node_modules/.bin/supabase link --project-ref imxisobtuataudxfpuyf
```

凭据保存在系统钥匙串或 CLI 的本机配置中，不进入 Git。常规的 Python-only 设置仍可手动执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
cp .env.example .env
pre-commit install
```

`NYC_OPEN_DATA_APP_TOKEN` 当前是可选项。不要提交真实 token。

`requirements-dev.txt` 使用兼容范围安装依赖。若需要复现 2026-11-04 已验证的精确环境，改用：

```bash
python -m pip install -r requirements-lock.txt
```

## 最终交付快速开始

从仓库中最新的完整 Raw Snapshot 执行 Profile → Transform → Load → Validate → Report：

```bash
python -m src.pipeline --snapshot latest
```

或使用 Make target：

```bash
make pipeline
```

需要先从 NYC Open Data 下载一个新 immutable Snapshot 时：

```bash
python -m src.pipeline --extract
```

正式执行会生成/更新 `reports/data_quality_report.md`、
`reports/data_quality_report.json` 和 `reports/pipeline_run_report.json`。相同 Snapshot
重复运行时，Transform 只有在 manifest、hash、row count 和 reconciliation 全部重新验证后
才会复用；Load 不重复插入。

## 验证环境

```bash
python -m src.smoke_test
pytest
ruff check .
ruff format --check .
```

也可以运行统一质量门禁：

```bash
make verify
```

在非默认虚拟环境中使用 `make verify PYTHON=/path/to/venv/bin/python`。

## API 样本实验

```bash
python -m src.sample_api \
  --limit 100 \
  --output data/raw/samples/restaurant_inspections_100.json

python -m src.sample_api \
  --limit 5000 \
  --output data/raw/samples/restaurant_inspections_5000.json

python -m src.profile_sample \
  --sample-100 data/raw/samples/restaurant_inspections_100.json \
  --sample-5000 data/raw/samples/restaurant_inspections_5000.json \
  --metadata docs/reference/43nn-pn8j_metadata_2026-11-04.json \
  --output reports/stage04_sample_report.md
```

样本文件和 sidecar 位于被 Git 忽略的 `data/raw/samples/`。分页行为和排序风险见 [docs/api_sampling.md](docs/api_sampling.md)。

## 全量 Raw Snapshot

```bash
python -m src.extract
```

正式抽取使用官方 CSV 全量导出。下载、结构校验、source revision 和 metadata 先在隐藏 `.incomplete` 目录完成，再原子发布不可覆盖的 UTC timestamp 目录。每个 complete snapshot 包含 `restaurant_inspections.csv` 和 `snapshot_metadata.json`。策略与完整性规则见 [docs/extract_strategy.md](docs/extract_strategy.md)。

## 全量 Raw Profile

```bash
python -m src.profile
```

命令默认读取 `data/raw/` 下最新 complete snapshot，并对 metadata、Hash、size、row count 和 27 列源契约 fail closed。输出 `reports/raw_profile.md`、`reports/raw_profile.json` 和 `reports/model_key_conflicts.md`。也可使用 `--snapshot`、`--output-md`、`--output-json` 和 `--model-report` 显式指定路径。

## Transform

```bash
python -m src.transform
```

命令从最新 complete Raw Snapshot 生成 snapshot-scoped Parquet 产物：标准化源行、
`restaurants`、`inspections`、`violations`、quality issues、quarantine、manifest 和
reconciliation。输出先在隐藏 `.incomplete` 目录构建，通过后原子发布。

## DuckDB Load

```bash
python -m src.load
```

命令先 fail-closed 验证 Transform manifest、artifact Hash/行数和 reconciliation gate，
再以一个 transaction 初始化 Schema、加载三张业务表、验证完整性并写入
load marker。对同一 Snapshot 重复执行时不会重复插入。

## Supabase publication

Supabase 是经过验证的 Mart 发布目标，不替代本地 DuckDB 的转换、验证和 lineage。
配置本地 `SUPABASE_DB_URL` 后可运行：

```bash
make check-supabase
make publish-supabase
```

该命令重新验证 Transform bundle，并在一个 PostgreSQL transaction 中批量发布
`restaurants`、`inspections`、`violations` 和 committed load marker。表默认启用 RLS，
`anon` 与 `authenticated` 没有访问权限。连接、Schema 和安全说明见
[docs/supabase.md](docs/supabase.md)，版本化基线见
[`supabase/migrations/`](supabase/migrations/)。

## Geography, demographics, and Dining Out enrichment

Stage 12 在不改变 core entity grain 的前提下增加版本化 enrichment：

- NYC 2020 NTA boundary（`9nt8-h7nd`）和 2020 tract→NTA crosswalk（`hm78-6dwm`）；
- 2024 ACS 5-year tract estimates 与每个 estimate 对应的 margin of error；
- Dining Out NYC（`fpeh-f7ci`）及可审计 restaurant entity matching；
- restaurant→NTA bridge 和 NTA restaurant KPI mart。

完整运行需要在被忽略的 `.env` 中配置 `CENSUS_API_KEY`：

```bash
make enrichment
make publish-enrichment
```

如果 Census key 尚未到位，可显式运行地理/Dining Out 阶段：

```bash
make enrichment-geography
make publish-enrichment
```

partial run 不会伪造人口数据：`fact_acs_tract` 保持为空，KPI 中人口与 demographics
字段为 null，load marker 标记为 `geography_dining_ready`。完整设计、指标口径、质量门禁和
当前验证结果见 [docs/enrichment_pipeline.md](docs/enrichment_pipeline.md) 与
[reports/stage12_enrichment_completion_report.md](reports/stage12_enrichment_completion_report.md)。

## Restaurant Market Trend MVP

当前代表性场景是按 2020 NTA 计算 Dining Out NYC 新许可供给动量。它验证本地官方 snapshot
hash 后生成 source documents、2,534 条 signal observations、30/90 天 trend snapshots、
confidence/evidence 和 profile-ranked Trend Cards：

```bash
make market-trends
```

默认命令不访问网络，也不修改远程 Supabase。真实运行生成 110 个 NTA cards，其中 70 个因
证据不足明确返回 `insufficient_evidence`。Demand source 当前不存在，所以
`demand_momentum` 保持 null，不把卫生检查或人口指标冒充消费需求。

Validity Sprint 将阶段改为供给范围内的 `license_supply_activity_*`，将竞争字段改为
`active_license_density_percentile`，并拆分 data/metric/business-inference confidence。
Demand 缺失时强制 `market_opportunity_status=insufficient_evidence`，recommended actions
只列后续调查。8 个真实 NTA 已逐一复核原始计数与规则边界。

Matcha Attention Spike 使用 7 个公开 RSS 和 4 个官方菜单页：

```bash
make attention-signals                       # 离线重放最新 hash-valid snapshot
.venv/bin/python -m src.attention_signals --extract  # 获取新 snapshot
```

67 条真实人工标注 RSS benchmark 比较 exact title、TF-IDF 与 character-trigram Jaccard。
媒体关注度、菜单存在性、搜索意向和消费需求保持为不同字段；当前真实输出因历史与样本框不足，
仍返回 `attention_momentum.value=null` 和 `market_opportunity_status=insufficient_evidence`。

双侧卡片、只读 API 和 dashboard 已可运行：

```bash
make two-sided-trends
make trend-dashboard
make trend-api                # http://127.0.0.1:8765
make publish-market-trends    # 幂等发布到 Supabase
```

远程原始 Market Trend 表保持 backend-only；浏览器角色只能 SELECT
`public.market_trend_cards_api` 中已审核发布的卡片。当前统一 Restaurant Intelligence 站点为
<https://nyc-restaurant-intelligence.yz11501.workers.dev>。产品口径与发布验证见
[双侧 Trend Card 文档](docs/two_sided_trend_card.md) 和
[产品化报告](reports/market_trend_productization_report.md)。

动态周度平台已增加 Matcha cafés、Omakase 和 Korean fried chicken 三个配置化主题。
Dashboard 每五分钟读取 Supabase catalog/latest/history/evidence API，新周数据发布后无需
重新部署前端：

```bash
make weekly-market-trends
make publish-weekly-market-trends
```

> 2026-11-25 状态：workflow 已在默认分支上，但唯一一次定时运行（2026-11-23）在 publish 步骤失败，
> 原因是仓库 secret `SUPABASE_DB_URL` 尚未配置；因此 2026-11-15 之后没有新的周度数据。

版本化的 GitHub Actions workflow 每周一运行，但只有在代码进入默认分支并配置
`SUPABASE_DB_URL` repository secret 后才会实际启用。规则和可选开源模型的边界、首个真实
周度运行结果见 [周度平台文档](docs/weekly_market_trends.md) 与
[Phase 1 报告](reports/weekly_market_trend_phase1_report.md)。

Trend Discovery 现在位于已知主题 Monitoring 之前。五个 general RSS 源不再绑定
`trend_id`；系统先做 NYC 餐饮相关性、三层去重、候选抽取和每周排名，再由人工审核决定是否
晋升到 Monitoring。Discovery Score 只用于 review queue，Trend Confidence 单独计算：

```bash
make trend-discovery
make trend-dashboard
make trend-api                         # /api/v1/discovery
make publish-trend-discovery           # 仅在远程 schema 获授权后
```

当前状态（2026-11-25）：这是一个人工审核的候选队列，不是自动趋势发现；目前 2 个候选、0 个
validated trend，且每周刷新尚未成功运行（见上文 workflow 状态）。

首个真实 general-feed 运行抓取 85 篇文档，22 篇通过相关性，4/5 feeds 成功；只产生
`Opening`（watching）和 `Doughnut Shop`（new candidate）两个待审核候选，0 个 validated
trend。Dashboard 已新增 Discover、Watchlist、Validated Trends、Monitored Topics。远程 Discovery
migration 已于 2026-11-18 应用；live API 不可用时才使用 validated snapshot fallback。
注意：12 周历史使用 Google News frame，与 live editorial frame 不可比，live 评估不会读取它。
Evidence coverage（原 Trend Confidence）在当前窗口事件不足 4 个时按比例降低，零事件即为 0；
没有历史数据的 discovery 报告默认拒绝发布。详见
[Discovery 运行手册](docs/trend_discovery.md)、
[可行性报告](reports/trend_discovery_feasibility_report.md) 和
[ADR 0006](docs/decisions/0006-trend-discovery-before-monitoring.md)。

完整运行、字段、阶段规则与 prototype 边界见 [docs/market_trend_mvp.md](docs/market_trend_mvp.md)；
审计、实验与架构决定分别见
[docs/market_trend_current_state_audit.md](docs/market_trend_current_state_audit.md)、
[reports/market_trend_feasibility_report.md](reports/market_trend_feasibility_report.md) 和
[ADR 0002](docs/decisions/0002-market-trend-mvp-architecture.md)。
Validity Sprint 结果见 [reports/market_trend_validity_sprint.md](reports/market_trend_validity_sprint.md)、
[Attention Spike 文档](docs/attention_signal_spike.md) 和
[ADR 0003](docs/decisions/0003-attention-signal-spike.md)。

## Independent Validation

```bash
python -m src.validate
```

命令以 read-only 模式打开正式 DuckDB，直接从匹配的不可变 Raw CSV 重建 required
fields、enum/date、PK/FK、业务语义、Raw-to-clean reconciliation 和 deterministic IDs。
默认保存 6 个不同真实餐厅的逐源行 lineage 证据，并以两次 deterministic fingerprint
验证重复结果一致性。它不使用 Stage 08 reconciliation 作为期望答案。

## Integrated Pipeline

最终入口为：

```bash
python -m src.pipeline --snapshot latest
```

该入口按 Raw integrity → Profile → Transform → Load → Validate → Data Quality Report
执行。`--extract` 可在最前面增加官方全量抽取。各阶段仍可独立运行，统一入口负责路径传递、
幂等复用、跨阶段报告和最终非零失败状态。完整参数与恢复语义见
[docs/pipeline.md](docs/pipeline.md)。

正式 Snapshot 的最新结果：

| Metric | Result |
|---|---:|
| Raw rows | 294,707 |
| Restaurants | 31,422 |
| Inspections | 92,767 |
| Violations | 287,430 |
| ERROR / quarantined rows | 0 / 0 |
| Independent Validation | 37/37 PASS |
| Lineage review | 6 real Restaurants |

## 最终交付材料

- 自动 Data Quality：[reports/data_quality_report.md](reports/data_quality_report.md)
- Pipeline run manifest：[reports/pipeline_run_report.json](reports/pipeline_run_report.json)
- 3 分钟演示：[docs/stage11_demo.md](docs/stage11_demo.md)
- 下一阶段计划：[docs/next_stage.md](docs/next_stage.md)
- Clean-room 复现：[docs/clean_environment_verification.md](docs/clean_environment_verification.md)
- Stage 12 enrichment：[reports/stage12_enrichment_completion_report.md](reports/stage12_enrichment_completion_report.md)
- Market Trend MVP：[docs/market_trend_mvp.md](docs/market_trend_mvp.md)
- Market Trend feasibility：[reports/market_trend_feasibility_report.md](reports/market_trend_feasibility_report.md)
- Trend Validity Sprint：[reports/market_trend_validity_sprint.md](reports/market_trend_validity_sprint.md)
- Trend Discovery：[docs/trend_discovery.md](docs/trend_discovery.md)
- Trend Discovery feasibility：[reports/trend_discovery_feasibility_report.md](reports/trend_discovery_feasibility_report.md)

## 项目结构

```text
.
├── README.md
├── requirements.txt
├── requirements-dev.txt
├── requirements-lock.txt
├── src/
├── sql/
├── tests/
├── docs/
├── config/
├── data/
│   ├── raw/
│   ├── staging/
│   ├── enrichment/
│   └── processed/
└── reports/
```

`data/raw/`、`data/staging/` 和 `data/processed/` 中的大文件是可重建或不可变的本地产物，
不进入 Git；代码、SQL、测试、文档和小型 evidence reports 进入版本控制。

## 当前默认决策

- Repository：当前工作目录中的本地 Git 仓库。
- 运行环境：本地 Python 3.12 虚拟环境 `.venv`。
- 数据存储：项目内 `data/` 目录；大文件不进入 Git。
- 数据库位置：`data/processed/nyc_restaurant_inspections.duckdb`，不进入 Git。
- 密钥管理：只从环境变量或本地 `.env` 读取，`.env` 不进入 Git。
- 团队标准：目前未提供额外标准，先采用本 README 和配置文件中的约定。

## 里程碑

- Week 1 终点（2026-11-06）：完整 Raw Snapshot、数据结构说明、第一份 Raw Profile。
- Week 2 终点（2026-11-13）：完整 ETL、DuckDB 三表、测试、质量报告和文档。
- Stage 11 交付（2026-11-04 验证）：统一 Pipeline 与 clean-room Raw-to-DuckDB release gate。
- Stage 12 交付（2026-11-09 验证）：NTA、2024 ACS、Dining Out 和完整 KPI enrichment 已发布。
- Stage 13 prototype（2026-11-15 本地验证）：Dining Out evidence→signal→trend→Trend Card 链路；远程发布和 Dashboard 尚未实现。
- Stage 14 validity sprint（2026-11-15 本地验证）：安全语义、真实 RSS benchmark 与 Matcha attention/menu spike；consumer demand 仍未知。
- Stage 15 discovery MVP（2026-11-16 验证）：topic-agnostic general feeds、三层去重、候选生命周期、跨周计算、人工晋升和四页 owner-only Dashboard；远程 Discovery schema 已于 2026-11-18 应用。
- Demo hardening（2026-11-19）：合并 Sprint 2–5 分支历史与 CI；Risk rules v2（回测 AUC 0.69）；各工具结果页增加一句话结论与可比性提示；Evidence coverage 加入最小事件量。
