# Stage 10 Independent Validation

## 目标与独立性边界

`src/validate.py` 对已提交的 DuckDB Snapshot 做只读验收，并从不可变 Raw CSV
重新推导业务键、数量、lineage counts 和 deterministic IDs。它不把 Stage 08
`reconciliation.json` 或 Stage 09 load result 当作期望答案，因此能够独立发现 Transform
或 Load 后的数据偏差。

Validation 固定使用四类输入：

1. `loaded_snapshots` 中的 committed Snapshot marker；
2. DuckDB 中的 `restaurants`、`inspections`、`violations`；
3. 与 marker Snapshot ID 匹配的 Raw CSV 和 metadata；
4. `sql/020_validation_checks.sql` 中已命名的独立断言。

数据库以 DuckDB `read_only=true` 打开。Raw bundle 先经过 size、SHA-256、27 列、行数和
metadata 完整性验证，再被读入 TEMP table；Validation 不更新正式数据库。

## 运行

```bash
python -m src.validate
```

默认选择 `loaded_at_utc` 最新的 committed Snapshot，在 `data/raw/` 中寻找同 ID 的唯一
Raw bundle，执行两次相同验收并比较 deterministic Validation fingerprint。输出：

- `reports/stage10_validation_report.json`：机器可读 checks、对账、样本和 fingerprint；
- `reports/stage10_lineage_review.md`：逐餐厅、逐源行的人工复核证据。

也可显式指定输入：

```bash
python -m src.validate \
  --database data/processed/nyc_restaurant_inspections.duckdb \
  --snapshot-id 20261104T160158Z \
  --raw-snapshot data/raw/2026-11-04/20261104T160158Z \
  --lineage-samples 6 \
  --repeatability-runs 2
```

Stage 10 强制 `--lineage-samples >= 5`。任何 check 失败时仍写出报告供调查，但命令以
非零状态退出；输入缺失、Snapshot 不唯一、Raw bundle 损坏或 SQL contract 无效时
fail closed。

## Validation suite

`sql/020_validation_checks.sql` 中每个 `-- check:` statement 必须返回一个非负
`failure_count`。当前 suite 加上 lineage/repeatability gates 共 37 项：

| 类别 | 项数 | 核心内容 |
|---|---:|---|
| Metadata | 3 | committed marker、Raw source hash、marker/table counts |
| Required fields | 3 | 三张实体的 key、flags、source count |
| Keys / relationships | 4 | ID/hash 格式、PK/candidate uniqueness、FK |
| Enum | 5 | Borough、Action、Grade、Inspection status、Critical flag |
| Date | 3 | placeholder 排除、Inspection/Grade/Record 日期顺序 |
| Semantics | 4 | not-yet-inspected、Violation flags、status、duplicate flag |
| Raw | 6 | keys/date parse、partition、metadata count、三层 functional dependency |
| Reconciliation | 6 | entity counts、source counts、三层 row mapping、canonical equation |
| Lineage | 2 | 至少 5 家真实餐厅、所有样本映射通过 |
| Reproducibility | 1 | 重复运行 deterministic fingerprint 一致 |

Enum 验证允许已文档化的 Borough `0` sentinel。旧 Inspection date 和高 Score 是已知
warning，不作为删除或失败条件；日期 gate 只拒绝 clean placeholder 以及违反业务顺序的日期。

## Raw-to-clean reconciliation

Raw 表由 Validation 直接读取 CSV 后计算。三层实体不能相加回 Raw rows，分别使用以下
grain 和 lineage equations：

```text
Restaurants = distinct Raw CAMIS
Inspections = distinct real (CAMIS, Inspection Date, Inspection Type)
Violations  = distinct coded (Inspection candidate key, Violation Code)

sum(Restaurant.source_row_count) = Raw rows
sum(Inspection.source_row_count) = real-inspection Raw rows
sum(Violation.source_row_count)  = coded real Raw rows

canonical Violations = coded real Raw rows - exact-duplicate surplus
```

此外，全量 mapping checks 重算每个 Inspection/Violation deterministic ID，比较每个
entity 的 source count，并比较 Violation canonical source hash。Raw functional-dependency
checks 会拒绝 Restaurant attributes、Inspection attributes 或 Inspection+code citation 的
冲突，避免 distinct counts 掩盖无法安全归并的数据。

## Lineage 人工检查

选择器优先寻找不同 CAMIS 的六类场景：

1. exact duplicate citation；
2. explicit no violations；
3. cited but violation code missing；
4. establishment reopened；
5. establishment closed；
6. multi-violation Inspection。

若某一场景在其他 Snapshot 中不存在，则按 CAMIS 稳定排序补充普通真实 Inspection，且仍须
达到至少 5 家不同 Restaurant。每个样本保存 Raw 1-based source row number、完整 source
row hash、Action/code，以及 clean Inspection/Violation IDs 和 source counts，供人工逐项复核。

## 测试

`tests/test_validate.py` 使用包含六类场景的独立 toy Snapshot 验证：

- 全套检查和 Raw-to-clean reconciliation 通过；
- 六家 Restaurant lineage 均通过；
- 两次 fingerprint 相同；
- Validation 前后数据库文件 SHA-256 不变；
- 合法但语义错误的 status 更新会被独立 check 捕获；
- 缺少 required tables 时 fail closed。
