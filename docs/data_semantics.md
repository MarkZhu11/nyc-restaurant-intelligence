# NYC Restaurant Inspection 数据语义与限制

## 文档目的

本文完成阶段 03 的业务语义确认。字段列表、API 名称和 Socrata 类型见 [data_dictionary.md](data_dictionary.md)。本文重点说明记录粒度、字段关系、特殊记录、数据覆盖和建模风险。

核对来源：

- 官方数据集说明：<https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j>
- 官方 API Metadata：<https://data.cityofnewyork.us/api/views/43nn-pn8j>
- 官方 Data Dictionary：[reference/RestaurantInspectionDataDictionary_09242018.xlsx](reference/RestaurantInspectionDataDictionary_09242018.xlsx)
- 2026-11-04 API 核对结果：[reference/stage03_api_checks_2026-11-04.json](reference/stage03_api_checks_2026-11-04.json)

API 核对执行于 2026-11-04。返回记录的 `RECORD DATE` 为 2026-10-30，因此本文中的数量只描述该源端快照，不应被写成永久常量。

## 核心实体和原始粒度

```text
Restaurant（CAMIS）
└── Inspection（日期、类型、结果、分数、等级）
    └── Violation（违规代码、说明、critical 分类）
```

- Restaurant：由 `CAMIS` 标识。同一 CAMIS 可有多次检查。
- Inspection：一次检查事件。检查业务键尚未完成唯一性验证。
- Violation：一次检查中引用的一项违规。
- Raw 一行通常是一条 restaurant citation。同一检查发现多项违规则产生多行，并重复餐厅和检查字段。
- 无违规检查和尚未检查的餐厅也可能各保留一行，所以 Raw 行不能一律解释为违规。

## 检查字段

| 字段 | 业务定义 | 重要关系 |
|---|---|---|
| `INSPECTION DATE` | 检查发生日期 | `1900-01-01` 是尚未检查的占位值，不是真实事件 |
| `INSPECTION TYPE` | 检查 program 与检查类型的组合 | 区分 Initial、Re-inspection、Compliance、Reopening 等检查；是候选业务键的一部分 |
| `ACTION` | 该次检查对应的检查或执法结果 | 用于识别无违规、关闭、重开、重关和尚未检查等状态 |
| `SCORE` | 某次检查的总分 | 同一检查的每条违规行会重复该总分，不能跨行求和；结果可因 adjudication 更新 |
| `GRADE` | 与检查相关的字母等级或待定状态 | 不是所有检查都产生等级；缺失不必然是错误 |
| `GRADE DATE` | 当前等级发放日期 | 与 `INSPECTION DATE` 不同，不能用其中一个填补另一个 |
| `RECORD DATE` | 当前 Metadata 定义为生成数据抽取的日期 | 它是抽取元数据，不是检查日期；2018 字典对此字段的措辞不同 |

`CAMIS + INSPECTION DATE` 不能在未经验证时直接作为唯一检查键。同一家餐厅在同一天可能存在不同 inspection type，后续必须检验至少包含 `INSPECTION TYPE` 的候选组合，并报告仍然存在的冲突。

## 违规字段

| 字段 | 业务定义 | 重要关系 |
|---|---|---|
| `VIOLATION CODE` | 与检查关联的一项违规代码 | 一场检查可以有 0 到多项；为空不代表整行无效 |
| `VIOLATION DESCRIPTION` | 违规代码的文字说明 | 与 violation code 属于同一粒度；通常同时存在或同时缺失 |
| `CRITICAL FLAG` | 违规是否最可能导致食源性疾病 | 预期值为 `Critical`、`Not Critical`、`Not Applicable` |

`Not Applicable` 是一个明确分类，不等于 null。未知值必须保留并进入质量报告，不能自动映射为任何已知分类。

## 特殊记录

### 尚未检查

官方说明规定 `INSPECTION DATE = 1900-01-01` 表示餐厅已经申请许可但尚未接受检查。当前 API 快照中有 3,977 行、对应 3,977 个 CAMIS。

处理原则：

- 保留 Restaurant 记录。
- 标记为 `not_yet_inspected`。
- 不生成真实 Inspection 事件。
- 不把 1900 年纳入历史检查趋势。

### 无违规检查

官方说明规定，无违规检查以一行记录表示，并由 `ACTION = No violations were recorded at the time of this inspection.` 标识。当前快照中有 2,764 行符合这一 action 且 `VIOLATION CODE` 为空，涉及 2,070 个 CAMIS。

处理原则：

- 生成一条 Inspection。
- 不生成伪造的 Violation。
- 不因 `violation_code` 为空而删除整行。

### 空违规代码的其他原因

当前快照中，空 `violation_code` 还出现在尚未检查、餐厅重开和少量其他 action 中。因此，是否代表“无违规检查”必须联合 `ACTION`、日期和检查字段判断，不能只看 null。

## 多违规检查的真实证据

当前 API 快照中，CAMIS `50166892` 在 2025-05-21 的 `Pre-permit (Operational) / Initial Inspection` 产生 19 行和 19 个不同的违规代码。

这说明该组数据表示：

- 1 家 Restaurant
- 1 个候选 Inspection 事件
- 19 条 Violation citation
- 19 行 Raw 数据

因此：

- Raw `COUNT(*)` 不能作为餐厅数。
- Raw `COUNT(*)` 不能作为检查数。
- `SCORE` 不能按违规行求和。
- `drop_duplicates(subset=["camis"])` 会删除检查历史。

该例只能证明“一组相同餐厅、日期和检查类型的数据含多条违规”，不能单独证明这三个字段构成最终唯一业务键。

## 数据覆盖限制

官方说明指出：

- 数据集只包含 `RECORD DATE` 时仍处于 active 状态的餐厅和 college cafeterias。
- 包含最近一次检查之前最多三年的 sustained 或尚未 adjudicated 的违规引用。
- inactive 餐厅不在当前数据集中。
- adjudication 后被 dismissed 的违规不会保留。
- 数据来自多个大型行政系统，可能存在不合逻辑值、传输错误和缺失。

分析影响：

- 不能用当前快照直接推断纽约餐厅开店、关店或存活趋势。
- 不能把记录缺失解释为“从未发生”。
- 不能把当前快照当成所有历史违规的完整档案。
- 不同日期抽取的快照可能因状态变化和 adjudication 而不同。

## 字段分类

| 分类 | 字段 |
|---|---|
| Restaurant | `CAMIS`、`DBA`、`BORO`、`BUILDING`、`STREET`、`ZIPCODE`、`PHONE`、`CUISINE DESCRIPTION` |
| Inspection | `INSPECTION DATE`、`ACTION`、`SCORE`、`GRADE`、`GRADE DATE`、`INSPECTION TYPE` |
| Violation | `VIOLATION CODE`、`VIOLATION DESCRIPTION`、`CRITICAL FLAG` |
| Geography | `Latitude`、`Longitude`、`Community Board`、`Council District`、`Census Tract`、`BIN`、`BBL`、`NTA`、`Location` |
| Extract metadata | `RECORD DATE`；Pipeline 后续还会添加 `snapshot_id`、`ingested_at`、来源 URL 和文件 hash |

字段分类描述业务归属，不代表最终数据库已经确定主键或冲突解决规则。

## 地理字段覆盖

### 当前快照覆盖率

| 字段 | 非空 Raw 行 | 行覆盖率 | 非空独立 CAMIS | 餐厅覆盖率 | 后续用途判断 |
|---|---:|---:|---:|---:|---|
| `Latitude` | 293,056 | 99.4% | 31,059 | 98.8% | 可用于点位分析，先验证 NYC 范围 |
| `Longitude` | 293,056 | 99.4% | 31,059 | 98.8% | 与 Latitude 成对使用 |
| `Community Board` | 289,974 | 98.4% | 30,612 | 97.4% | 可分组，但不能覆盖全部餐厅 |
| `Council District` | 289,988 | 98.4% | 30,612 | 97.4% | 可分组；与边界版本核对后再空间连接 |
| `Census Tract` | 289,988 | 98.4% | 30,612 | 97.4% | 作为字符串保存，并确认年份和编码格式 |
| `BIN` | 288,830 | 98.0% | 30,447 | 96.9% | 可连接建筑数据，覆盖率在地理字段中最低 |
| `BBL` | 293,056 | 99.4% | 31,059 | 98.8% | 可连接税地块数据，作为字符串保存 |
| `NTA` | 289,974 | 98.4% | 30,612 | 97.4% | 可做社区层分析，需确认 NTA 版本 |
| `Location` | 289,974 | 98.4% | 30,612 | 97.4% | 可直接作为 Point，但需与经纬度做一致性检查 |

总计 294,707 行、31,422 个独立 CAMIS。行覆盖率会让违规较多的餐厅获得更高权重，因此地理可用性判断应优先看独立 CAMIS 覆盖率。

### 可复用结论

- 首选点位字段：`Latitude` + `Longitude`，餐厅覆盖率最高且易于质量验证。
- `Location` 可作为便捷 Point，但其覆盖率低于独立经纬度，不能替代二者。
- `BBL` 和 `BIN` 适合后续连接 NYC 建筑或税地块数据，但不是餐厅业务主键。
- Community Board、Council District、Census Tract 和 NTA 可用于聚合，不应作为唯一地理真相。
- 4 个 `:@computed_region_*` 字段由 Socrata 平台自动生成，不纳入核心 Pipeline 契约。

## 已确认的数据陷阱

1. Raw 一行通常是一条 citation，不是一家餐厅或一场检查。
2. CAMIS 是字符串标识符，不能按数值指标处理。
3. DBA 可变化且可能重复，不能作为餐厅键。
4. `1900-01-01` 是尚未检查的占位值。
5. 空 `violation_code` 可能表示无违规、尚未检查、重开或异常记录。
6. 一场检查的 `SCORE` 会在多条违规行中重复，不能求和。
7. `CAMIS + INSPECTION DATE` 尚未证明唯一，不能直接作为最终检查键。
8. Grade 或 Score 缺失可能符合业务流程，不能统一填零。
9. 当前快照只覆盖 active 餐厅和有限历史，存在 survivor bias。
10. 2018 Data Dictionary 少于当前 Schema 的字段数，地理字段必须与实时 Metadata 对照。
11. 行级地理覆盖率受违规行重复影响，应同时计算独立 CAMIS 覆盖率。
12. 行政系统可能产生不合逻辑值和缺失，未知值应报告而不是静默修正。
