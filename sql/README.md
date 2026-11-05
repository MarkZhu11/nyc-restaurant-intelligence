# SQL

- `001_create_core_schema.sql`：Stage 07 DuckDB schema，建立 snapshot-scoped
  `restaurants`、`inspections` 和 `violations`，包含 primary key、candidate-key
  `UNIQUE`、foreign key 与基础 `CHECK` constraints。
- `002_create_load_metadata.sql`：Stage 09 已提交 Snapshot 控制表，与三张业务表在同一 transaction 中写入。
- `010_example_queries.sql`：最新已加载 Snapshot 的独立实体数量、Borough、Inspection year/type、Violation code 和 Cuisine 示例查询。
- `020_validation_checks.sql`：Stage 10 独立 Validation suite；每个命名 query 返回
  `failure_count`，覆盖 required fields、keys/FKs、enum/date、业务语义、Raw functional
  dependencies 和 Raw-to-clean full mappings。

Validation runner 会先建立只读 TEMP context/Raw tables，再执行这些 queries；正式数据库
不会被修改。
