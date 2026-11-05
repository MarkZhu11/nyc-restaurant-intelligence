# Stage 07 Completion Report — Model

## 验收结论

阶段 07 六项任务全部完成。Restaurant、Inspection 和 Violation 已定义为
snapshot-scoped relational model，并通过全量 Profile 数据和 in-memory DuckDB
约束测试验证。本阶段没有实施 Transform 或写入正式数据库。

## 任务清单

| 任务 | 状态 | 交付物 / 证据 |
|---|---|---|
| 绘制 Restaurant / Inspection / Violation ERD | PASS | `docs/schema.md` Mermaid ERD；Restaurant 0–N Inspection，Inspection 0–N Violation |
| 定义 `restaurants` 主键与字段类型 | PASS | PK `(snapshot_id, camis)`；完整 DuckDB 字段合同；CAMIS/ZIPCODE 保持 `VARCHAR` |
| 检验 Inspection 业务键 | PASS | 候选键 `(snapshot_id, camis, inspection_date, inspection_type)`；92,767 组，ACTION/SCORE/GRADE/GRADE DATE 冲突均为 0 |
| 设计 Inspection–Violation 关系 | PASS | Composite FK `(snapshot_id, inspection_id)`；Violation grain 为 Inspection + code 的 canonical citation |
| 处理无违规检查 | PASS | 保留 Inspection、`has_violations=false`、不生成伪 Violation；已有 DDL integration test |
| 编写 Schema 文档和建表 SQL | PASS | `docs/schema.md`；`sql/001_create_core_schema.sql`；`tests/test_schema_sql.py` |

## 模型决策

### Restaurant

- Grain：每个 complete Snapshot 中每个 CAMIS 一行。
- Primary key：`(snapshot_id, camis)`。
- CAMIS、ZIPCODE、Census Tract、BIN、BBL 等标识符均使用 `VARCHAR`。
- 当前 Snapshot 中的 Restaurant 属性冲突均为 0；未来冲突进入 report/quarantine。

### Inspection

- Grain：经验证的 `CAMIS + inspection_date + inspection_type` 事件。
- Candidate key：`(snapshot_id, camis, inspection_date, inspection_type)`。
- Logical surrogate：`inspection_id()` 使用 canonical JSON + SHA-256 前 128 bits。
- Physical primary key：`(snapshot_id, inspection_id)`。
- `1900-01-01` placeholder 不生成 Inspection，DDL 也显式拒绝该日期。

### Violation

- Grain：一场 Inspection 中一条 canonical violation code citation。
- Logical surrogate：`violation_id(inspection_id, violation_code)`。
- Physical primary key：`(snapshot_id, violation_id)`。
- Candidate uniqueness：`(snapshot_id, inspection_id, violation_code)`。
- 全量数据中 225 个重复 Inspection + code 组均为 exact duplicate；非 exact conflict 为 0。

## DDL 约束验证

`tests/test_schema_sql.py` 真实执行 DuckDB DDL，验证：

- Schema 连续执行两次不报错，且只创建三张核心表。
- Restaurant、Inspection、Violation primary keys 能拒绝重复。
- Inspection candidate-key `UNIQUE` 能拒绝不同 surrogate 对应同一业务事件。
- Orphan Inspection 和 orphan Violation 被 composite foreign keys 拒绝。
- Placeholder date 被 Inspection `CHECK` constraint 拒绝。
- `no_violations` Inspection 可单独存在，Violation 数量为 0。
- Surrogate key 稳定性、组成部分敏感性和空值拒绝有单元测试。

## 自检结果

| Gate | Result |
|---|---|
| `pip check` | PASS |
| Smoke test | PASS |
| `pytest` | PASS；35 passed |
| `ruff check .` | PASS |
| `ruff format --check .` | PASS；40 files |
| Full candidate-key evidence | PASS；92,767 Inspections，0 functional-dependency conflicts |

## Stage 08 入口条件

Stage 08 必须将 Raw 行转换为本 Schema，而不是为了让数据能加载而放松模型：

1. 先生成带 lineage 的标准化 Staging rows。
2. 对 Restaurant 和 Inspection functional dependencies 执行 conflict gate。
3. placeholder 只进入 Restaurant；null-code 真实检查进入 Inspection。
4. 非 exact duplicate Inspection + code 冲突必须 quarantine，不得任意取一行。
5. 输出 Restaurant / Inspection / Violation / quarantine / reconciliation 产物与自动测试。
