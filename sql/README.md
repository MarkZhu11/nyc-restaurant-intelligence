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
- `supabase/migrations/20261115075019_create_comparison_serving_layer.sql`：Sprint 0 的
  service-role-only `security_invoker` serving views、指标口径和 comparison 查询索引。
- `supabase/migrations/20261115185021_optimize_comparison_serving_queries.sql`：依据远端
  `EXPLAIN ANALYZE` 将 comparison aggregations 下推到已选 CAMIS，并缩窄 search contract。

Validation runner 会先建立只读 TEMP context/Raw tables，再执行这些 queries；正式数据库
不会被修改。
