# NYC Restaurant Inspection Results 数据字典

## 数据源

- 数据集：DOHMH New York City Restaurant Inspection Results
- 数据集 ID：`43nn-pn8j`
- 管理机构：NYC Department of Health and Mental Hygiene（DOHMH）
- 更新频率：Daily
- 官方页面：<https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j>
- 当前 Schema Metadata：<https://data.cityofnewyork.us/api/views/43nn-pn8j>
- 官方 Data Dictionary：<https://data.cityofnewyork.us/api/views/43nn-pn8j/files/ec33d2c8-81f5-499a-a238-0213a38239cd?download=true&filename=RestaurantInspectionDataDictionary_09242018.xlsx>
- 本地参考文件：[RestaurantInspectionDataDictionary_09242018.xlsx](reference/RestaurantInspectionDataDictionary_09242018.xlsx)
- Metadata 快照：[43nn-pn8j_metadata_2026-11-04.json](reference/43nn-pn8j_metadata_2026-11-04.json)
- 本文核对日期：2026-11-04

## Schema 版本说明

2018 年版官方 Data Dictionary 只说明前 18 个业务字段。当前 NYC Open Data 页面显示 27 个用户可见字段，其中新增了 9 个地理字段。API Metadata 还列出 4 个由 Socrata 自动生成的区域映射字段。

本文采用以下规则：

1. 前 18 个字段的业务定义和允许值以官方 XLSX 为基础。
2. 当前字段名称、API 字段名和 Socrata 类型以 2026-11-04 保存的 API Metadata 为准。
3. 旧 XLSX 未说明的地理字段明确标记为“2018 字典未定义”，不补造枚举或约束。
4. “允许值”表示官方预期值，不表示源端一定严格执行。未知值应保留并进入质量报告。

## 字段清单

### 餐厅属性

| 源字段 | API 字段 | Socrata 类型 | 含义 | 官方允许值或特殊规则 | Pipeline 处理提示 |
|---|---|---|---|---|---|
| `CAMIS` | `camis` | Text | 餐厅经营实体的唯一标识，按 restaurant permit 保持稳定 | 官方字典称其为 10 位整数 | 作为字符串保存。不要用 DBA 代替，也不要在 Profile 前强制校验长度 |
| `DBA` | `dba` | Text | 餐厅对外使用的名称，DBA = Doing Business As | 无固定枚举；名称可由经营者更改 | 不是稳定键，同名不代表同一家餐厅 |
| `BORO` | `boro` | Text | 餐厅所在 Borough | 官方字典列出：1 = Manhattan、2 = Bronx、3 = Brooklyn、4 = Queens、5 = Staten Island、Missing。当前 API 以文本名称为主 | 保留原值，后续再标准化；未知值进入报告 |
| `BUILDING` | `building` | Text | 餐厅地址中的建筑门牌号 | 无固定枚举 | 保留为文本 |
| `STREET` | `street` | Text | 餐厅地址中的街道名称 | 无固定枚举 | 保留为文本 |
| `ZIPCODE` | `zipcode` | Text | 餐厅地址中的邮政编码 | 无固定枚举 | 作为字符串保存，避免丢失前导零 |
| `PHONE` | `phone` | Text | 餐厅电话号码 | 由餐厅经营者或管理者提供 | 不假设格式完整或唯一 |
| `CUISINE DESCRIPTION` | `cuisine_description` | Text | 餐厅申报的菜系 | 可选，由餐厅经营者或管理者提供 | 缺失可以是合法状态；未知分类不应被猜测替换 |

### 检查属性

| 源字段 | API 字段 | Socrata 类型 | 含义 | 官方允许值或特殊规则 | Pipeline 处理提示 |
|---|---|---|---|---|---|
| `INSPECTION DATE` | `inspection_date` | Calendar date | 检查日期 | `1900-01-01` 表示餐厅尚未接受检查 | 占位日期不能生成真实 Inspection 事件 |
| `ACTION` | `action` | Text | 与该次检查关联的执法或检查结果 | 见“枚举定义” | 用于识别无违规检查和尚未检查记录；不得因 violation_code 为空直接删行 |
| `SCORE` | `score` | Number | 某次检查的总分 | 分数会根据 adjudication 结果更新 | 同一次检查的多条违规行可能重复相同总分，不能求和 |
| `GRADE` | `grade` | Text | 与检查关联的等级 | `N`、`A`、`B`、`C`、`Z`、`P`；见“枚举定义” | 缺失不一定是错误，并非所有检查都产生等级 |
| `GRADE DATE` | `grade_date` | Calendar date | 当前等级发放日期 | 未发放等级时可缺失 | 与 inspection_date 含义不同，不应互相填补 |
| `INSPECTION TYPE` | `inspection_type` | Text | 检查项目与检查类型的组合 | 见“官方 Inspection Type 列表” | 它是检查候选业务键的一部分，但唯一性必须用数据验证 |

### 违规属性

| 源字段 | API 字段 | Socrata 类型 | 含义 | 官方允许值或特殊规则 | Pipeline 处理提示 |
|---|---|---|---|---|---|
| `VIOLATION CODE` | `violation_code` | Text | 某次检查引用的一项违规代码 | 无固定枚举列表写入该 XLSX | 一场检查可对应多条 code；无违规检查或尚未检查时可以为空 |
| `VIOLATION DESCRIPTION` | `violation_description` | Text | 违规代码对应的文字说明 | 无固定枚举 | 通常与 violation_code 同粒度；空值不应独立删除 |
| `CRITICAL FLAG` | `critical_flag` | Text | 违规是否属于 critical violation | `Critical`、`Not Critical`、`Not Applicable` | 未知值保留并报告；不要把 Not Applicable 当作缺失 |

### 抽取元数据

| 源字段 | API 字段 | Socrata 类型 | 含义 | 官方允许值或特殊规则 | Pipeline 处理提示 |
|---|---|---|---|---|---|
| `RECORD DATE` | `record_date` | Calendar date | 当前 API Metadata 定义为生成该数据集抽取的日期 | 数据集每日更新 | 2018 XLSX 写作“记录加入数据集的日期”，与当前定义不完全一致；本 Pipeline 采用当前 Metadata 的抽取日期定义 |

### 地理属性

以下 9 个字段存在于当前 27 列 Schema，但不在 2018 官方 XLSX 中。

| 源字段 | API 字段 | Socrata 类型 | 含义 | 官方允许值或特殊规则 | Pipeline 处理提示 |
|---|---|---|---|---|---|
| `Latitude` | `latitude` | Number | 餐厅位置纬度 | 2018 字典未定义 | 允许缺失；坐标范围在 Profile 阶段验证 |
| `Longitude` | `longitude` | Number | 餐厅位置经度 | 2018 字典未定义 | 允许缺失；坐标范围在 Profile 阶段验证 |
| `Community Board` | `community_board` | Text | Community Board 区域标识 | 2018 字典未定义 | 作为地理标识字符串处理，不预设枚举 |
| `Council District` | `council_district` | Text | City Council District 标识 | 2018 字典未定义 | 作为地理标识字符串处理，不预设枚举 |
| `Census Tract` | `census_tract` | Text | Census Tract 标识 | 2018 字典未定义 | 作为字符串处理，避免破坏前导零或编码结构 |
| `BIN` | `bin` | Text | Building Identification Number | 2018 字典未定义 | 标识符，不转为数值计算字段 |
| `BBL` | `bbl` | Text | Borough-Block-Lot 标识 | 2018 字典未定义 | 标识符，不转为数值计算字段 |
| `NTA` | `nta` | Text | Neighborhood Tabulation Area 标识 | 2018 字典未定义 | 保留原值；后续与边界数据连接前验证格式 |
| `Location` | `location` | Point | 由经纬度表示的位置点 | 2018 字典未定义 | 与 latitude/longitude 做一致性检查；不作为业务主键 |

## 枚举定义

### ACTION

官方字典列出的预期值：

- `Violations were cited in the following area(s).`
- `No violations were recorded at the time of this inspection.`
- `Establishment re-opened by DOHMH.`
- `Establishment re-closed by DOHMH.`
- `Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed.`
- Missing：尚未检查

### GRADE

| 值 | 含义 |
|---|---|
| `N` | Not Yet Graded |
| `A` | Grade A |
| `B` | Grade B |
| `C` | Grade C |
| `Z` | Grade Pending |
| `P` | 餐厅关闭后重新开放，在相应检查中发出的 Grade Pending |

官方字典另指出，reopening inspection 中显示的等级来源于此前的 re-inspection。

### CRITICAL FLAG

| 值 | 含义 |
|---|---|
| `Critical` | 最可能导致食源性疾病的违规 |
| `Not Critical` | 非 critical 违规 |
| `Not Applicable` | 该记录不适用 critical 分类 |

## 官方 Inspection Type 列表

以下为 2018 Data Dictionary 中列出的值。空格和大小写仅按原字典规范化展示，实际数据的拼写变体需要在 Profile 阶段检查。

### Calorie Posting

- `Calorie Posting / Compliance Inspection`
- `Calorie Posting / Initial Inspection`
- `Calorie Posting / Re-Inspection`
- `Calorie Posting / Second Compliance Inspection`

### Cycle Inspection

- `Cycle Inspection / Compliance Inspection`
- `Cycle Inspection / Initial Inspection`
- `Cycle Inspection / Re-Inspection`
- `Cycle Inspection / Reopening Inspection`
- `Cycle Inspection / Second Compliance Inspection`

### Inter-Agency Task Force

- `Inter-Agency Task Force / Initial Inspection`
- `Inter-Agency Task Force / Re-Inspection`

### Pre-Permit (Non-operational)

- `Pre-Permit (Non-operational) / Compliance Inspection`
- `Pre-Permit (Non-operational) / Initial Inspection`
- `Pre-Permit (Non-operational) / Re-Inspection`
- `Pre-Permit (Non-operational) / Second Compliance Inspection`

### Pre-Permit (Operational)

- `Pre-Permit (Operational) / Compliance Inspection`
- `Pre-Permit (Operational) / Initial Inspection`
- `Pre-Permit (Operational) / Re-Inspection`
- `Pre-Permit (Operational) / Reopening Inspection`
- `Pre-Permit (Operational) / Second Compliance Inspection`

### Smoke-Free Air Act

- `Smoke-Free Air Act / Complaint (Initial Inspection)`
- `Smoke-Free Air Act / Compliance Inspection`
- `Smoke-Free Air Act / Initial Inspection`
- `Smoke-Free Air Act / Limited Inspection`
- `Smoke-Free Air Act / Re-Inspection`
- `Smoke-Free Air Act / Second Compliance Inspection`

### Trans Fat

- `Trans Fat / Compliance Inspection`
- `Trans Fat / Initial Inspection`
- `Trans Fat / Re-Inspection`
- `Trans Fat / Second Compliance Inspection`

## Socrata 自动生成字段

当前 API Metadata 还包含以下 4 个隐藏或平台生成字段。它们根据 `location` 与 Socrata 上的区域多边形自动匹配，不属于官方 27 个用户可见源字段，也不应成为三张核心业务表的必要依赖。

| API 字段 | 显示名称 | 类型 |
|---|---|---|
| `:@computed_region_f5dn_yrer` | Community Districts | Number |
| `:@computed_region_yeji_bk3q` | Borough Boundaries | Number |
| `:@computed_region_sbqj_enih` | Police Precincts | Number |
| `:@computed_region_92fq_4b7q` | City Council Districts | Number |

## 已确认的数据建模含义

- `CAMIS` 属于 Restaurant 粒度。
- `INSPECTION DATE`、`ACTION`、`SCORE`、`GRADE`、`GRADE DATE`、`INSPECTION TYPE` 属于 Inspection 粒度。
- `VIOLATION CODE`、`VIOLATION DESCRIPTION`、`CRITICAL FLAG` 属于 Violation 粒度。
- 原始表的一行通常代表一条 violation citation，不等于一家餐厅或一场检查。
- 无违规检查仍可能保留一行，`violation_code` 为空。
- `1900-01-01` 表示尚未检查，不是历史检查事件。
- 全量 Snapshot 已验证 `CAMIS + INSPECTION DATE + INSPECTION TYPE` 是当前数据的
  Inspection candidate key；数据库仍使用 deterministic `inspection_id` 作为 logical surrogate。

## Clean layer 派生字段

以下字段不来自官方 27 列，而由 Pipeline 按已文档化规则生成：

| 字段 | 所属表 | 类型 | 定义 |
|---|---|---|---|
| `snapshot_id` | all | VARCHAR | Raw bundle 的 UTC Snapshot ID；physical keys 的 scope |
| `inspection_id` | inspections/violations | VARCHAR | candidate key JSON canonical form 的 SHA-256 前 128 bits，前缀 `insp_` |
| `violation_id` | violations | VARCHAR | `inspection_id + violation_code` 的 deterministic hash，前缀 `viol_` |
| `inspection_status` | inspections | VARCHAR | `violations_cited`、`no_violations`、`reopened`、`closed`、`reclosed`、`cited_missing_code`、`unknown` |
| `has_violations` | inspections | BOOLEAN | 是否存在 canonical coded Violation child rows |
| `missing_violation_code` | inspections | BOOLEAN | Action 表示 cited/closed/reclosed，但没有 coded Violation |
| `not_yet_inspected` | restaurants | BOOLEAN | 该 CAMIS 只有 `1900-01-01` placeholder，没有真实 Inspection |
| `source_row_hash` | violations/staging | VARCHAR | 27 个 Raw fields canonical serialization 的 SHA-256 |
| `source_row_count` | all | BIGINT | 该 clean entity/citation 映射的 Raw source rows 数 |
| `is_exact_duplicate_group` | violations | BOOLEAN | canonical citation 的 `source_row_count > 1` |
| `has_data_quality_warning` | all | BOOLEAN | entity 对应 source rows 至少存在一个 non-blocking warning |

完整字段类型、nullability 和 constraints 见 `docs/schema.md`。

## Stage 11 已完成的实值验证

| 检查 | 正式 Snapshot 结果 |
|---|---|
| CAMIS | 31,422 distinct；全部非空、8 位数字。官方旧字典的“10 位整数”不适用于当前值 |
| Borough | 五个文本 Borough + `0` sentinel；无空值；`0` 共 294 Raw rows |
| Action | 5 个已文档化非空值；placeholder rows 为空；无未知值 |
| Grade | `N/A/B/C/Z/P` 与 null；无未知值 |
| Critical Flag | `Critical/Not Critical/Not Applicable`；无未知值 |
| Inspection dates | 0 parse errors；3,977 个 `1900-01-01` placeholder |
| Grade / Record dates | 0 parse errors；无 future date |
| Inspection candidate key | 92,767 groups；0 attribute conflicts |
| Restaurant attributes | 31,422 CAMIS；0 functional-dependency conflicts |
| Violation business key | 287,430 canonical groups；225 exact-duplicate surplus；0 non-exact conflicts |
| 独立 Validation | 37/37 checks PASS |

地理字段仍是 QA/enrichment 候选，不把 `(0,0)`、missing 或 QA bounds 外坐标解释为可删除
Restaurant。当前 warning 数量与处理见 `reports/data_quality_report.md`。
