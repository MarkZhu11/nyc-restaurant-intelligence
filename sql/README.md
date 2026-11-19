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
  latest/history serving views。两条 Discovery migration 已通过 remote dry-run，尚未应用。

Validation runner 会先建立只读 TEMP context/Raw tables，再执行这些 queries；正式数据库
不会被修改。
