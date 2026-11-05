# Week 2 Relational Schema Decision

## 范围与 Snapshot 策略

MVP 采用 snapshot-scoped tables：每次运行以 `snapshot_id` 标识输入，重复加载同一 Snapshot 必须幂等。业务表可保留多个 Snapshot，分析默认通过 latest view 选择最新 complete snapshot。

所有业务表都保留 `snapshot_id`。同一逻辑 Restaurant 或 Inspection 可以跨 Snapshot 比较，但 physical primary key 必须包含 `snapshot_id`，避免不同数据版本互相覆盖。

## ERD

```mermaid
erDiagram
    RESTAURANTS ||--o{ INSPECTIONS : "snapshot_id + camis"
    INSPECTIONS ||--o{ VIOLATIONS : "snapshot_id + inspection_id"

    RESTAURANTS {
        VARCHAR snapshot_id PK
        VARCHAR camis PK
        VARCHAR dba
        VARCHAR zipcode
        BOOLEAN not_yet_inspected
        BIGINT source_row_count
    }

    INSPECTIONS {
        VARCHAR snapshot_id PK,FK
        VARCHAR inspection_id PK
        VARCHAR camis FK
        DATE inspection_date
        VARCHAR inspection_type
        VARCHAR inspection_status
        BOOLEAN has_violations
        BIGINT source_row_count
    }

    VIOLATIONS {
        VARCHAR snapshot_id PK,FK
        VARCHAR violation_id PK
        VARCHAR inspection_id FK
        VARCHAR violation_code
        VARCHAR source_row_hash
        BIGINT source_row_count
    }
```

关系基数：Restaurant 可以有 0–N 个 Inspection；Inspection 可以有 0–N 个
Violation。没有 Violation 的 Inspection 仍是有效业务记录。

## restaurants

Grain：一个 complete Snapshot 中每个 `CAMIS` 一行。

Primary key：`(snapshot_id, camis)`。

`CAMIS` 使用 `VARCHAR`。DBA、地址、电话、Cuisine 和地理字段是当前 Snapshot 中的 Restaurant 属性，不解释为 Inspection 发生时的历史属性。

### restaurants 字段合同

| 字段 | DuckDB 类型 | Null | 说明 |
|---|---|---|---|
| `snapshot_id` | `VARCHAR` | 否 | Snapshot scope，composite PK |
| `camis` | `VARCHAR` | 否 | Restaurant natural identifier，composite PK |
| `dba` | `VARCHAR` | 是 | 餐厅名称 |
| `boro` | `VARCHAR` | 是 | 保留 unknown 原值，不使用 DB enum |
| `building`, `street` | `VARCHAR` | 是 | 地址文本 |
| `zipcode` | `VARCHAR` | 是 | 标识符，不转数字 |
| `phone` | `VARCHAR` | 是 | 标识符，不转数字 |
| `cuisine_description` | `VARCHAR` | 是 | Cuisine 类别 |
| `latitude`, `longitude` | `DOUBLE` | 是 | 解析后坐标；异常原值由 Raw/Staging 保留 |
| `community_board`, `council_district` | `INTEGER` | 是 | 行政区编号 |
| `census_tract`, `bin`, `bbl`, `nta` | `VARCHAR` | 是 | 地理/建筑标识符，保留前导零 |
| `location_wkt` | `VARCHAR` | 是 | 官方 `Location` WKT |
| `record_date` | `DATE` | 是 | 解析后的源记录日期 |
| `not_yet_inspected` | `BOOLEAN` | 否 | 仅有 placeholder、无真实 Inspection 时为 true |
| `has_data_quality_warning` | `BOOLEAN` | 否 | 未知枚举/地理等 warning |
| `source_row_count` | `BIGINT` | 否 | 该 Restaurant 映射的 Raw 行数 |

当前 Snapshot 验证：31,422 个 CAMIS；DBA、BORO、BUILDING、STREET、ZIPCODE、PHONE、CUISINE、Latitude、Longitude 的组内非空值冲突均为 0。未来出现冲突时必须输出 conflict report，不能使用无条件 `first()` 或 `drop_duplicates(CAMIS)`。

## inspections

Grain：一个 Snapshot 中，每个经验证的 `CAMIS + INSPECTION DATE + INSPECTION TYPE` 候选事件一行；`1900-01-01` 不生成真实 Inspection。

Candidate key：

```text
(snapshot_id, camis, inspection_date, inspection_type)
```

Logical surrogate：`inspection_id` 由规范化后的 `camis`、ISO inspection date 和 inspection type 生成 deterministic SHA-256 identifier。它不包含 `snapshot_id`，因此同一逻辑 Inspection 可跨 Snapshot 比较。

Physical primary key：

```text
(snapshot_id, inspection_id)
```

Foreign key：

```text
(snapshot_id, camis) -> restaurants(snapshot_id, camis)
```

当前 Snapshot 验证：

| 检查 | 结果 |
|---|---:|
| Candidate Inspections | 92,767 |
| 多行 Candidate Inspections | 73,097 |
| 含 coded violations | 89,692 |
| 含 null violation code | 3,075 |
| 同时含 coded/null rows | 0 |
| ACTION 组内冲突 | 0 |
| SCORE 组内冲突 | 0 |
| GRADE 组内冲突 | 0 |
| GRADE DATE 组内冲突 | 0 |

若未来任一 Inspection-level 属性在 candidate key 组内出现多个非空值或 null-state 冲突，该组进入 conflict/quarantine，不得静默合并。

### inspections 字段合同

| 字段 | DuckDB 类型 | Null | 说明 |
|---|---|---|---|
| `snapshot_id`, `inspection_id` | `VARCHAR` | 否 | Composite PK |
| `camis` | `VARCHAR` | 否 | 与 `snapshot_id` 组成 Restaurant FK |
| `inspection_date` | `DATE` | 否 | 真实检查日期；DDL 拒绝 `1900-01-01` |
| `inspection_type` | `VARCHAR` | 否 | Candidate-key 组成部分 |
| `action` | `VARCHAR` | 是 | 官方 Action 原语义 |
| `score` | `INTEGER` | 是 | 检查级 Score；高值可保留 |
| `grade` | `VARCHAR` | 是 | 保留 unknown 值 |
| `grade_date`, `record_date` | `DATE` | 是 | 解析后日期 |
| `inspection_status` | `VARCHAR` | 否 | Transform 生成的受控状态 |
| `has_violations` | `BOOLEAN` | 否 | 是否存在 canonical violations |
| `missing_violation_code` | `BOOLEAN` | 否 | Action 表示违规但 code 缺失 |
| `has_data_quality_warning` | `BOOLEAN` | 否 | 检查级 warning |
| `source_row_count` | `BIGINT` | 否 | 该 Inspection 映射的 Raw 行数 |

## violations

Grain：一个 Inspection 中一条 canonical violation citation。只有 `violation_code` 非空的 Raw rows 才能生成 Violation；null code 不生成伪造记录。

当前 Snapshot 在 exact duplicate 之外，`(inspection candidate + violation_code)` 唯一。由于官方源没有 citation ID，clean Violation 使用 deterministic `violation_id`，并保留：

- `snapshot_id`
- `inspection_id`
- `violation_code`
- `source_row_hash`
- `source_row_count`
- `is_exact_duplicate_group`

Physical primary key：`(snapshot_id, violation_id)`。

Foreign key：`(snapshot_id, inspection_id) -> inspections(snapshot_id, inspection_id)`。

Raw/Staging 保留所有 287,655 条 coded source rows。Clean analytical violations 对完全相同的 citation group 保留一条 canonical row，并将原始重复数量写入 `source_row_count`；当前预计 287,430 条 canonical violations，225 条 duplicate surplus 被显式对账，而不是静默消失。

### violations 字段合同

| 字段 | DuckDB 类型 | Null | 说明 |
|---|---|---|---|
| `snapshot_id`, `violation_id` | `VARCHAR` | 否 | Composite PK |
| `inspection_id` | `VARCHAR` | 否 | 与 `snapshot_id` 组成 Inspection FK |
| `violation_code` | `VARCHAR` | 否 | 与 Inspection 组成 citation business key |
| `violation_description` | `VARCHAR` | 是 | 官方描述 |
| `critical_flag` | `VARCHAR` | 是 | Critical 分类，unknown 原值可保留 |
| `source_row_hash` | `VARCHAR` | 否 | 64 位 Raw canonical SHA-256 |
| `source_row_count` | `BIGINT` | 否 | Canonical citation 对应的 Raw 行数 |
| `is_exact_duplicate_group` | `BOOLEAN` | 否 | `source_row_count > 1` 时为 true |
| `has_data_quality_warning` | `BOOLEAN` | 否 | Violation 级 warning |

## Placeholder 与无违规检查

- `INSPECTION DATE = 1900-01-01`：生成 Restaurant，设置 `not_yet_inspected=true`，不生成 Inspection/Violation。
- 真实日期且 violation code 为空：生成 Inspection，不生成 Violation。
- `ACTION = No violations were recorded...`：Inspection status 为 `no_violations`。
- re-opened、closed、re-closed 或 cited-but-code-missing：保留原始 Action，并设置对应 status/quality flag，不统一改写为 `no_violations`。

## Surrogate key 实现

`src/keys.py::inspection_id()` 使用 JSON canonical representation 和 SHA-256 前 128 bits，避免分隔符碰撞。`violation_id()` 在验证 Inspection + violation code 唯一性后使用同样方式生成。Key components 不能为空。

Hash surrogate 不替代 candidate-key validation。数据库仍必须验证 candidate key uniqueness 和组内 functional dependency。

## DuckDB DDL 与约束

DDL：`sql/001_create_core_schema.sql`。其中固化了：

- 三张表的 snapshot-scoped composite primary keys。
- Restaurant–Inspection–Violation composite foreign keys。
- Inspection candidate key 和 Inspection + violation code 的 `UNIQUE` constraints。
- placeholder date、空 key、lineage hash/row count 与受控 status 的 `CHECK` constraints。
- `CREATE TABLE IF NOT EXISTS`，Schema 初始化本身可重复执行。

`tests/test_schema_sql.py` 在 in-memory DuckDB 中实际执行 DDL，并验证 PK、candidate
key、FK、placeholder 约束以及“Inspection 可以没有 Violation”的建模语义。

## Load control table

`loaded_snapshots` 不是业务实体，而是 transaction commit、idempotency 和 provenance control：

| 字段 | 类型 | 约束 / 含义 |
|---|---|---|
| `snapshot_id` | VARCHAR | PK；与三张业务表的 snapshot scope 对应 |
| `source_sha256` | VARCHAR | 64-character Raw CSV SHA-256 |
| `transform_version` | INTEGER | Transform contract version |
| `transform_fingerprint` | VARCHAR | UNIQUE；source/version/artifact hashes/counts 的 canonical fingerprint |
| `transform_manifest_sha256` | VARCHAR | 已加载 manifest 的 SHA-256 |
| `restaurants_rows` | BIGINT | committed expected count |
| `inspections_rows` | BIGINT | committed expected count |
| `violations_rows` | BIGINT | committed expected count |
| `loaded_at_utc` | TIMESTAMP | 与业务 inserts 同 transaction 写入 |

Marker 只在三张表全部插入并通过 integrity validation 后 commit。出现业务 rows 但没有 marker
被视为无效状态；同 Snapshot marker 与 transform fingerprint 不一致时拒绝加载。

DDL：`sql/002_create_load_metadata.sql`。

## Stage 11 operational schema contract

统一 Pipeline 从 Raw 重建并验证以下关系：

```text
distinct Raw CAMIS
    = restaurants rows
    = Restaurant PK groups

distinct real (CAMIS, inspection_date, inspection_type)
    = inspections rows
    = Inspection candidate-key groups

distinct coded (Inspection candidate key, violation_code)
    = violations rows
    = Violation candidate-key groups
```

另外必须满足 source-row lineage sums、deterministic ID 全量重算、PK/FK、enum/date、flags/status
semantics 和 committed marker counts。`sql/020_validation_checks.sql` 独立于 Transform
reconciliation 执行这些规则；正式 Snapshot 为 37/37 PASS。

Stage 11 clean-room 重新生成的数据库为 115,355,648 bytes，包含 31,422 Restaurants、
92,767 Inspections、287,430 Violations 和 1 个 committed Snapshot marker。

## 证据产物

- `reports/model_key_conflicts.md`
- `reports/raw_profile.json` 的 `modeling` 和 `cross_field` sections
- `docs/transform_rules.md`
- `sql/001_create_core_schema.sql`
- `sql/002_create_load_metadata.sql`
- `sql/020_validation_checks.sql`
- `tests/test_schema_sql.py`
- `reports/data_quality_report.md`
