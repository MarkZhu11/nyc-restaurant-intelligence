# SQL

- `001_create_core_schema.sql`：Stage 07 DuckDB schema，建立 snapshot-scoped
  `restaurants`、`inspections` 和 `violations`，包含 primary key、candidate-key
  `UNIQUE`、foreign key 与基础 `CHECK` constraints。
- `002_create_load_metadata.sql`：Stage 09 已提交 Snapshot 控制表，与三张业务表在同一 transaction 中写入。
- `010_example_queries.sql`：最新已加载 Snapshot 的独立实体数量、Borough、Inspection year/type、Violation code 和 Cuisine 示例查询。
- `020_validation_checks.sql`：Stage 10 独立 Validation suite；每个命名 query 返回
  `failure_count`，覆盖 required fields、keys/FKs、enum/date、业务语义、Raw functional
  dependencies 和 Raw-to-clean full mappings。
- `030_create_supabase_schema.sql`：core mart 的 Supabase/PostgreSQL publication schema。
- `040_create_enrichment_schema.sql`：2020 NTA、tract crosswalk、ACS、restaurant geography、
  Dining Out matches、NTA KPI 和 enrichment load marker。
- `041_harden_enrichment_access_and_indexes.sql`：收回公共 `SECURITY DEFINER` helper 的
  client execute 权限，并补齐所有 enrichment foreign-key indexes。
- `050_create_market_trend_schema.sql`：最小 `source_documents`、
  `market_signal_observations`、`trend_snapshots` 和 evidence link schema；所有表默认
  backend-only，启用 RLS 且不授予 client roles。
- `051_refine_market_trend_validity.sql`：将供给阶段、活跃许可证密度分位和三层置信度
  的语义写入 schema，并在 demand 未知时强制 `market_opportunity_status` 为
  `insufficient_evidence`。
- `057_create_trend_discovery_platform.sql`：指向 Supabase CLI 生成的 Discovery migration；
  增加 source runs、candidate/alias/mention、event cluster、weekly metric、evaluation、
  promotion log 与候选卡片投影，原始表全部 backend-only。
- `058_create_trend_discovery_serving.sql`：指向 SELECT-only、security-invoker 的 Discovery
  latest/history serving views。两条 Discovery migration 已于 2026-11-18 通过 remote dry-run 后应用到生产，并有只读审计
  `reports/supabase_trend_discovery_audit.json`。
- `052`–`056`：Market Trend serving view、浏览器 SELECT-only 授权、load-marker 索引，以及周度
  multi-trend 平台与四个只读 API view。
- `059_risk_rules_v2.sql`：Inspection Risk Score v2（见 `docs/risk_score_methodology.md`）。
- `060_outdoor_dining_opportunity.sql`：Outdoor Dining Opportunity v1 的 NTA/candidate views 与
  compliance slot。
- `061_outdoor_dining_candidates_mart.sql`：预计算的 outdoor candidate mart（修复 MN0502 超时）。
- `062_neighborhood_opportunity.sql`：Neighborhood Opportunity v1 的发布表、RLS 与三个只读 API view（见 `docs/neighborhood_opportunity.md`）。
- `063_risk_model_xgb.sql`：Inspection Risk Model（XGBoost）v1 的发布表、RLS 与仅 service_role 可读的 `api_restaurant_risk_model`（见 `docs/risk_model_xgb.md`）。
- `064_merge_violation_key_indexes.sql`：把 violations 的 candidate key 与覆盖索引合并为一个带 INCLUDE 的唯一约束（省约 31 MB）。
- `065_trend_news_store.sql`：Market Trends 新闻库 `trend_news_articles`（只有登录用户可读）与仅 service_role 可调用的 `ingest_trend_news()`（见 `docs/trend_news_store.md`）。

`052` 之后的文件都只是 `\ir` 指向 `supabase/migrations/` 中的正式 migration；以后者为准。
311 社区排序 migration（`20261124220000`）只存在于 `supabase/migrations/`。

Validation runner 会先建立只读 TEMP context/Raw tables，再执行这些 queries；正式数据库
不会被修改。
