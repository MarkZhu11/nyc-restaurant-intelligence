# Raw Data Profile

- 生成时间（UTC）：2026-11-05T03:33:37.845396+00:00
- Snapshot：`data/raw/2026-11-04/20261104T160158Z/restaurant_inspections.csv`
- Snapshot ID：`20261104T160158Z`
- Profile 耗时：2.54 秒
- SHA-256：`8fcbf901a073697adc87fe4802f11537e12ec19f74962df92949c90baa09c493`
- Metadata Hash 一致：True

## 总览

| 指标 | 结果 |
|---|---|
| 数据行数 | 294,707 |
| 列数 | 27 |
| 独立 CAMIS | 31,422 |
| 原始最早检查日期 | 1900-01-01 00:00:00 |
| 排除 1900 后最早检查日期 | 2007-08-10 00:00:00 |
| 最晚检查日期 | 2026-10-29 00:00:00 |
| Record Date 范围 | 2026-10-30 00:00:00 至 2026-10-30 00:00:00 |

Raw 一行通常是一条 citation，不是一家餐厅或一次检查。所有重复指标必须按业务粒度解释。

## 每列缺失率和唯一值

| 字段 | 缺失数 | 缺失率 | 非空唯一值 |
|---|---|---|---|
| CAMIS | 0 | 0.00% | 31,422 |
| DBA | 1 | 0.00% | 24,622 |
| BORO | 0 | 0.00% | 6 |
| BUILDING | 952 | 0.32% | 8,558 |
| STREET | 0 | 0.00% | 2,319 |
| ZIPCODE | 3,142 | 1.07% | 253 |
| PHONE | 110 | 0.04% | 27,739 |
| CUISINE DESCRIPTION | 4,057 | 1.38% | 90 |
| INSPECTION DATE | 0 | 0.00% | 1,919 |
| ACTION | 3,977 | 1.35% | 5 |
| VIOLATION CODE | 7,052 | 2.39% | 147 |
| VIOLATION DESCRIPTION | 7,052 | 2.39% | 231 |
| CRITICAL FLAG | 0 | 0.00% | 3 |
| SCORE | 17,452 | 5.92% | 157 |
| GRADE | 150,400 | 51.03% | 6 |
| GRADE DATE | 160,575 | 54.49% | 1,660 |
| RECORD DATE | 0 | 0.00% | 1 |
| INSPECTION TYPE | 3,977 | 1.35% | 36 |
| Latitude | 1,651 | 0.56% | 24,884 |
| Longitude | 1,651 | 0.56% | 24,884 |
| Community Board | 4,733 | 1.61% | 69 |
| Council District | 4,719 | 1.60% | 51 |
| Census Tract | 4,719 | 1.60% | 1,179 |
| BIN | 5,877 | 1.99% | 21,446 |
| BBL | 1,651 | 0.56% | 21,038 |
| NTA | 4,733 | 1.61% | 193 |
| Location | 4,733 | 1.61% | 24,883 |

## 核心字段检查

| 检查 | 结果 |
|---|---|
| CAMIS 缺失 | 0 |
| CAMIS 长度范围 | 8–8 |
| CAMIS 含非数字字符 | 0 |
| Violation Code 缺失 | 7052 |
| Inspection Type 缺失 | 3977 |

### Action 完整频率

| 值 | 行数 |
|---|---|
| Violations were cited in the following area(s). | 273,761 |
| Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. | 11,121 |
| <NULL> | 3,977 |
| No violations were recorded at the time of this inspection. | 2,958 |
| Establishment re-opened by DOHMH. | 1,629 |
| Establishment re-closed by DOHMH. | 1,261 |

### Inspection Type 完整频率

| 值 | 行数 |
|---|---|
| Cycle Inspection / Initial Inspection | 157,549 |
| Cycle Inspection / Re-inspection | 56,545 |
| Pre-permit (Operational) / Initial Inspection | 40,070 |
| Pre-permit (Operational) / Re-inspection | 10,514 |
| Administrative Miscellaneous / Initial Inspection | 9,616 |
| <NULL> | 3,977 |
| Pre-permit (Non-operational) / Initial Inspection | 3,408 |
| Cycle Inspection / Reopening Inspection | 2,437 |
| Cycle Inspection / Compliance Inspection | 1,778 |
| Pre-permit (Operational) / Compliance Inspection | 1,741 |
| Administrative Miscellaneous / Re-inspection | 1,738 |
| Inter-Agency Task Force / Initial Inspection | 1,396 |
| Pre-permit (Operational) / Reopening Inspection | 921 |
| Smoke-Free Air Act / Initial Inspection | 652 |
| Pre-permit (Non-operational) / Re-inspection | 520 |
| Calorie Posting / Initial Inspection | 482 |
| Trans Fat / Initial Inspection | 432 |
| Pre-permit (Operational) / Second Compliance Inspection | 159 |
| Administrative Miscellaneous / Compliance Inspection | 143 |
| Cycle Inspection / Second Compliance Inspection | 90 |
| Sodium Warning / Initial Inspection | 85 |
| Calorie Posting / Re-inspection | 83 |
| Pre-permit (Non-operational) / Compliance Inspection | 69 |
| Smoke-Free Air Act / Re-inspection | 69 |
| Administrative Miscellaneous / Reopening Inspection | 68 |
| Trans Fat / Re-inspection | 65 |
| Accelerated Inspection Program / Second Compliance Inspection | 20 |
| Accelerated Inspection Program / Initial Inspection | 19 |
| Administrative Miscellaneous / Second Compliance Inspection | 16 |
| Pre-permit (Non-operational) / Second Compliance Inspection | 14 |
| Calorie Posting / Compliance Inspection | 11 |
| Smoke-Free Air Act / Compliance Inspection | 6 |
| Sodium Warning / Re-inspection | 6 |
| Accelerated Inspection Program / Reopening Inspection | 4 |
| Trans Fat / Second Compliance Inspection | 2 |
| Inter-Agency Task Force / Re-inspection | 1 |
| Trans Fat / Compliance Inspection | 1 |

### Violation Code Top 20

| 值 | 行数 |
|---|---|
| 10F | 41,057 |
| 08A | 25,070 |
| 06C | 19,004 |
| 10B | 18,919 |
| 02G | 18,862 |
| 06D | 18,450 |
| 02B | 15,360 |
| 04L | 13,751 |
| 04N | 11,391 |
| 04A | 7,672 |
| 10G | 7,438 |
| <NULL> | 7,052 |
| 04H | 6,238 |
| 05D | 5,506 |
| 06F | 5,359 |
| 06E | 5,132 |
| 04M | 5,085 |
| 08C | 5,033 |
| 06A | 4,940 |
| 09C | 4,278 |

### Enum drift

| 字段 | 未预期值 / 未在 2018 字典值 | 预期但未观察值 |
|---|---|---|
| ACTION | 无 | 无 |
| GRADE | 无 | 无 |
| BORO | 0 | 无 |
| CRITICAL FLAG | 无 | 无 |
| INSPECTION TYPE | Accelerated Inspection Program / Initial Inspection, Accelerated Inspection Program / Reopening Inspection, Accelerated Inspection Program / Second Compliance Inspection, Administrative Miscellaneous / Compliance Inspection, Administrative Miscellaneous / Initial Inspection, Administrative Miscellaneous / Re-inspection, Administrative Miscellaneous / Reopening Inspection, Administrative Miscellaneous / Second Compliance Inspection, Sodium Warning / Initial Inspection, Sodium Warning / Re-inspection | 不适用 |

Inspection Type 使用 2018 Data Dictionary 作为 legacy comparison，新增值只报告，不自动判为无效。

## 日期质量

| 检查 | 行数 | 处理原则 |
|---|---|---|
| 1900-01-01 占位日期 | 3977 | 保留餐厅，排除真实检查事件 |
| Inspection Date 解析失败 | 0 | 隔离并报告 |
| Grade Date 解析失败 | 0 | 保留原值并报告 |
| Record Date 解析失败 | 0 | 阻止正式下游加载 |
| 未来 Inspection Date | 0 | 相对最大 Record Date 检查 |
| 未来 Grade Date | 0 | 相对最大 Record Date 检查 |
| 其他 2000 年前 Inspection Date | 0 | 人工检查 |
| 排除 1900 后早于 2010 的 Inspection Date | 84 | 保留并抽样核对 |
| 比最大 Record Date 早 10 年以上 | 295 | 保留并抽样核对 |

## Score 分布

| 指标 | 结果 |
|---|---|
| 缺失 | 17,452 |
| 非法文本 | 0 |
| 负数 | 0 |
| 最小值 | 0.00 |
| P25 | 12.00 |
| 中位数 | 22.00 |
| 平均值 | 25.68 |
| P75 | 33.00 |
| 最大值 | 214.00 |
| 0 | 2,616 |
| 1–13 | 102,999 |
| 14–27 | 74,570 |
| 28+ | 97,070 |

Score 是检查级总分，会在同一检查的多条违规行中重复。以上分布是 Raw 行分布，不代表独立检查分布。

## Grade、Borough 和 Critical Flag

### Grade

| 值 | 行数 |
|---|---|
| <NULL> | 150,400 |
| A | 97,528 |
| B | 17,743 |
| C | 12,826 |
| N | 10,187 |
| Z | 5,315 |
| P | 708 |

### Borough

| 值 | 行数 |
|---|---|
| Manhattan | 108,985 |
| Brooklyn | 74,468 |
| Queens | 74,053 |
| Bronx | 27,490 |
| Staten Island | 9,417 |
| 0 | 294 |

### Critical Flag

| 值 | 行数 |
|---|---|
| Critical | 154,075 |
| Not Critical | 131,773 |
| Not Applicable | 8,859 |

## 重复与多次检查

| 指标 | 结果 |
|---|---|
| 完全重复组 | 225 |
| 完全重复组中的行 | 450 |
| 去重后可减少的行 | 225 |
| 最大完全重复组 | 2 |
| 出现多行的 CAMIS | 26,898 |
| 属于重复 CAMIS 的行 | 290,183 |
| 单个 CAMIS 最大行数 | 92 |
| 重复候选检查组 | 73,097 |
| 候选检查组中的行 | 271,060 |
| 单组最大行数 | 24 |
| 含多个违规代码的候选组 | 73,093 |

候选检查组使用 CAMIS + Inspection Date + Inspection Type，仅用于 Profile；下方继续验证组内 Inspection 属性一致性。完全重复行不在 Raw 层删除。

## 关系建模与候选键验证

| Inspection candidate-key 检查 | 结果 |
|---|---|
| 候选键字段 | CAMIS + INSPECTION DATE + INSPECTION TYPE |
| 候选 Inspection | 92,767 |
| 含 coded violation 的 Inspection | 89,692 |
| 含 null violation code 的 Inspection | 3,075 |
| 同时含 coded/null rows 的 Inspection | 0 |
| ACTION 非空值冲突 | 0 |
| ACTION null-state 冲突 | 0 |
| SCORE 非空值冲突 | 0 |
| SCORE null-state 冲突 | 0 |
| GRADE 非空值冲突 | 0 |
| GRADE null-state 冲突 | 0 |
| GRADE DATE 非空值冲突 | 0 |
| GRADE DATE null-state 冲突 | 0 |

| Restaurant 属性组内冲突 | CAMIS 数 |
|---|---|
| dba | 0 |
| boro | 0 |
| building | 0 |
| street | 0 |
| zipcode | 0 |
| phone | 0 |
| cuisine | 0 |
| latitude | 0 |
| longitude | 0 |

当前快照支持该组合成为 Inspection candidate key，但正式表仍使用稳定 surrogate inspection_id，并以 snapshot_id 约束每次加载。未来冲突必须报告，不得 first()。

## 地理与 ZIPCODE

| 检查 | 行数 | 比例 |
|---|---|---|
| Latitude 缺失 | 1651 | 0.56% |
| Longitude 缺失 | 1651 | 0.56% |
| 仅一个坐标缺失 | 0 | 0.00% |
| Latitude 非数值 | 0 | 0.00% |
| Longitude 非数值 | 0 | 0.00% |
| 坐标为 (0, 0) | 3082 | 1.05% |
| 超出全球物理范围 | 0 | 0.00% |
| 超出 NYC QA 范围 | 3082 | 1.05% |
| Location 缺失 | 4733 | 1.61% |
| ZIPCODE 缺失 | 3142 | 1.07% |
| ZIPCODE 格式异常 | 0 | 0.00% |
| 五位 ZIP 超出项目级 NYC 宽范围 | 129 | 0.04% |
| 有效格式 ZIPCODE 唯一值 | 253 |  |

NYC QA 范围是项目级粗检查：纬度 [40.4, 41.0]，经度 [-74.3, -73.6]，ZIP 数值 [10000, 11699]。它们不是行政边界或权威清单。

## Cross-field validation

| 检查 | 结果 |
|---|---|
| Score > 100 的 Raw 行 | 2046 |
| Score > 100 的候选 Inspection | 185 |
| 非整数 Score 行 | 0 |
| Score = 0 但有 violation code | 577 |
| Score 缺失但有 violation code | 12439 |
| Violation code/description presence mismatch | 0 |
| Null code 但 Critical Flag 非 Not Applicable | 0 |
| Coded row 但 Critical Flag = Not Applicable | 1807 |
| Location 无法解析 | 0 |
| Location 与经纬度不一致 | 0 |
| Location 缺失但存在可用经纬度 | 0 |
| Inspection + code 重复组 | 225 |
| Inspection + code 冗余行 | 225 |
| Inspection + code 非 exact duplicate 组 | 0 |
| Code 重复组内 exact duplicate 冗余行 | 225 |

### Null Violation Code 按 Action 分布

| Action | Raw 行 | 独立 CAMIS |
|---|---|---|
| <NULL> | 3,977 | 3,977 |
| No violations were recorded at the time of this inspection. | 2,764 | 2,070 |
| Establishment re-opened by DOHMH. | 303 | 294 |
| Violations were cited in the following area(s). | 5 | 5 |
| Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. | 2 | 2 |
| Establishment re-closed by DOHMH. | 1 | 1 |

Score 高值是 review flag，不是删除条件；null violation code 需要结合 Action决定 Inspection 状态，不能统一解释为无违规。

## 14 条异常记录人工检查

| 原因 | CAMIS | DBA | BORO | ZIPCODE | 检查日期 | Action | 违规代码 | Score | Latitude | Longitude | 处理决定 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| placeholder_date | 40355985 | FRANK RIDOLFI | Manhattan | 10014 | 01/01/1900 |  |  |  | 40.732048319911 | -74.003453047588 | 保留 Restaurant；标记 not_yet_inspected；不生成真实检查事件 |
| placeholder_date | 40356022 | PARK AVENUE SANDWICH SHOPPE.INC. | Manhattan | 10022 | 01/01/1900 |  |  |  | 40.760634504797 | -73.972457570937 | 保留 Restaurant；标记 not_yet_inspected；不生成真实检查事件 |
| old_inspection_date | 41036106 | SEATTLE CAFE | Manhattan | 10029 | 01/03/2008 | No violations were recorded at the time of this inspection. |  |  | 40.788259795547 | -73.953389487013 | 保留并标记；与官方来源核对；不得仅因记录较旧而删除 |
| old_inspection_date | 41036106 | SEATTLE CAFE | Manhattan | 10029 | 02/22/2008 | Violations were cited in the following area(s). | 02G | 28 | 40.788259795547 | -73.953389487013 | 保留并标记；与官方来源核对；不得仅因记录较旧而删除 |
| high_score | 40402222 | RAB'S COUNTRY LANE | Staten Island | 10305 | 08/24/2023 | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. | 03E | 120 | 40.589507305947 | -74.089442859147 | 保留并标记 review；按 Inspection 粒度分析，不以阈值自动删除 |
| high_score | 40402222 | RAB'S COUNTRY LANE | Staten Island | 10305 | 08/24/2023 | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. | 05A | 120 | 40.589507305947 | -74.089442859147 | 保留并标记 review；按 Inspection 粒度分析，不以阈值自动删除 |
| no_violation | 40365789 | PATSY'S ITALIAN RESTAURANT | Manhattan | 10019 | 04/07/2026 | No violations were recorded at the time of this inspection. |  |  | 40.765618195284 | -73.98239751366 | 保留 Inspection；不生成 Violation；不得因 code 为空删行 |
| no_violation | 40365789 | PATSY'S ITALIAN RESTAURANT | Manhattan | 10019 | 08/12/2025 | No violations were recorded at the time of this inspection. |  | 0 | 40.765618195284 | -73.98239751366 | 保留 Inspection；不生成 Violation；不得因 code 为空删行 |
| invalid_coordinate | 40356078 | I. & L. DELICACIES,INC. | Manhattan |  | 01/01/1900 |  |  |  | 0 | 0 | 保留原值并标记；排除点位分析；不猜测坐标 |
| invalid_coordinate | 40361757 | POPAL FRIED CHICKEN INC. | Brooklyn |  | 01/01/1900 |  |  |  | 0 | 0 | 保留原值并标记；排除点位分析；不猜测坐标 |
| missing_zipcode | 40376583 | WAR MEMORIAL ICE SKATING RINK | Staten Island |  | 12/13/2024 | Violations were cited in the following area(s). | 10F | 2 | 0 | 0 | 保留原值并报告；不从其他地址字段自动推断 |
| missing_zipcode | 40379628 | HASAKI | Manhattan |  | 06/13/2023 | Violations were cited in the following area(s). | 06D | 12 | 0 | 0 | 保留原值并报告；不从其他地址字段自动推断 |
| unexpected_boro | 41654607 | BROOKLYN CRAB | 0 | 07304 | 02/18/2026 | Violations were cited in the following area(s). | 04H | 24 |  |  | 保留 raw 值并进入未知分类；与地址和地理字段交叉检查 |
| unexpected_boro | 41654607 | BROOKLYN CRAB | 0 | 07304 | 02/18/2026 | Violations were cited in the following area(s). | 04L | 24 |  |  | 保留 raw 值并进入未知分类；与地址和地理字段交叉检查 |

## 异常处置原则

| 异常类别 | 处置 |
|---|---|
| 合法特殊状态 | 保留并增加明确标志，例如 not_yet_inspected 或 no_violations |
| 格式可标准化 | 保留原值，同时生成标准化字段和解析失败统计 |
| 未知枚举或冲突 | 保留原值，映射为 unknown，并进入质量报告 |
| 不适合特定分析 | 保留记录，只从该分析范围排除，例如无效坐标不进入地图 |
| 无法安全关联 | 隔离到 reject/quarantine 结果并记录原因，不静默删除 |
| 完全重复行 | Raw 层保持不可变；Transform 层在确认来源语义后再决定是否去重 |

本阶段不修改 Raw Snapshot。所有删除、标准化、隔离和业务键决策留给后续 Model 与 Transform 阶段。
