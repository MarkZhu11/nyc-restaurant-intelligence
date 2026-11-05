# 阶段 06 完成报告：Raw Data Profile

## 验收结论

阶段 06 的 9 项 P0 和 1 项 P1 均已完成。全量 Raw Snapshot 已生成可读的 Markdown Profile 和机器可读的 JSON Profile；统计覆盖字段缺失、唯一值、日期、Score、完整枚举、重复、地理、ZIPCODE、关系建模与 cross-field checks，并保留了 14 条异常原始记录作为人工检查证据。

本阶段只读取 Raw Snapshot，没有修改、去重或删除原始记录。

## 输入快照

| 项目 | 结果 |
|---|---|
| Snapshot ID | `20261104T160158Z` |
| 数据行数 | 294,707 |
| 列数 | 27 |
| 文件大小 | 144,626,185 bytes |
| SHA-256 | `8fcbf901a073697adc87fe4802f11537e12ec19f74962df92949c90baa09c493` |
| Metadata Hash 一致 | 是 |

## 清单完成情况

| 任务 | 状态 | 完成证据与自检查 |
|---|---|---|
| 06-01 Profiling 脚本与报告 | 完成 | `src/profile.py` 可重复读取完整 CSV，输出 `reports/raw_profile.md` 和 `reports/raw_profile.json`；命令成功处理 294,707 行 |
| 06-02 全表规模、CAMIS、日期范围 | 完成 | 294,707 行、27 列、31,422 个独立 CAMIS；真实检查日期范围为 2007-08-10 至 2026-10-29 |
| 06-03 每列 null、比例、唯一值 | 完成 | 27 个字段均在 Profile 中列出缺失数、缺失率和非空唯一值；字段顺序与源契约一致 |
| 06-04 核心字段取值 | 完成 | CAMIS 非空且均为 8 位数字字符串；列出 Violation Code Top 20、全部 36 个非空 Inspection Type 及 ACTION/Grade/Borough/Critical Flag 完整频率；检查日期另有解析与范围检查 |
| 06-05 占位、异常与未来日期 | 完成 | 1900 占位日期 3,977 行；三个日期字段解析失败均为 0；未来检查/评分日期均为 0；早于 2010 的真实检查日期 84 行 |
| 06-06 Score、Grade、Borough | 完成 | Score 缺失 17,452 行、范围 0–214、中位数 22；完整输出 Grade、Borough 和 Critical Flag 频率 |
| 06-07 重复与多次检查 | 完成 | 完全重复 225 组、450 行；26,898 个 CAMIS 有多行；73,097 个候选检查组有多行，其中 73,093 组含多个违规代码 |
| 06-08 经纬度与 ZIPCODE | 完成 | 经纬度各缺失 1,651 行，`(0,0)` 3,082 行；ZIP 缺失 3,142 行，格式异常 0 行，超出项目级 NYC 宽范围 129 行 |
| 06-09 异常处置原则 | 完成 | 已定义保留、标准化、隔离、排除特定分析和延后去重原则；不静默删除异常记录 |
| 06-10 人工抽查异常记录 | 完成 | Profile 保存 14 条原始样例，覆盖占位日期、旧日期、高 Score、无违规、无效坐标、缺失 ZIP 和异常 Borough 七类 |

## 关键发现

### 粒度与重复

- 294,707 个 Raw 行只对应 31,422 个独立 CAMIS，不能把 `COUNT(*)` 当作餐厅数。
- 290,183 行属于出现多次的 CAMIS；餐厅有检查历史，不能按 CAMIS 直接去重。
- 用 `CAMIS + INSPECTION DATE + INSPECTION TYPE` 形成的候选组中，73,097 组有多行，73,093 组含多个违规代码。这支持“一次检查对应多条违规”的业务解释，但该组合目前只用于 Profile，尚未批准为最终业务键。
- 225 个完全重复组产生 225 条冗余行。Raw 层保持不可变，后续阶段必须在确认来源语义和溯源要求后再决定如何处理。

### 日期与特殊状态

- 3,977 行使用 `01/01/1900`，代表尚未检查，不是真实历史检查事件。
- 排除 1900 后，最早检查日期为 2007-08-10；早于 2010 的真实检查记录共 84 行，比最大 Record Date 早十年以上的记录共 295 行。
- `INSPECTION DATE`、`GRADE DATE`、`RECORD DATE` 的非空值均可按 `%m/%d/%Y` 解析，且没有晚于最大 Record Date 的检查或评分日期。
- `VIOLATION CODE` 缺失 7,052 行；人工样例确认其中存在“检查时没有发现违规”的合法检查，因此不能用 `dropna()` 删除。

### Score 与枚举

- Score 非空值均能解析为数值，没有负数；Raw 行级范围为 0–214，中位数 22，平均数 25.68。
- Score 是检查级属性，在同一次检查的违规行上重复；此分布不能直接当作独立检查分布。
- Borough 有 294 行取值为 `0`，必须映射为 unknown 并保留原值，不能猜测所属 Borough。
- Grade 缺失 150,400 行（51.03%）。缺失不应自动解释为数据错误，需结合检查类型、Action 和检查状态建模。

### 地理字段

- Latitude 和 Longitude 各缺失 1,651 行；没有只缺一边的记录，也没有不可解析的非空坐标。
- 3,082 行坐标为 `(0,0)`，同样是超出项目级 NYC 粗范围的全部记录；这些行保留，但不进入点位分析。
- ZIPCODE 缺失 3,142 行。非空 ZIP 都是五位数字，但有 129 行超出项目级 `10000–11699` 宽范围；该规则仅用于发现待核对值，不是行政边界或权威 ZIP 清单。

## 14 条人工样例的处置结论

| 异常类别 | 样例数 | 结论 |
|---|---:|---|
| `placeholder_date` | 2 | 保留 Restaurant；标记 `not_yet_inspected`；不生成真实 Inspection |
| `old_inspection_date` | 2 | 保留并标记；与官方来源核对；不按年龄删除 |
| `high_score` | 2 | 保留并标记 review；按 Inspection 粒度分析，不按阈值自动删除 |
| `no_violation` | 2 | 保留 Inspection；不伪造 Violation；不因 code 为空删除 |
| `invalid_coordinate` | 2 | 保留原值并加质量标志；排除点位分析 |
| `missing_zipcode` | 2 | 保留缺失；不从其他地址字段自动猜测 |
| `unexpected_boro` | 2 | 保留 `0` 原值并映射为 unknown；结合地址和地理字段核对 |

具体 CAMIS、日期和原始字段值见 `reports/raw_profile.md` 的“异常记录人工检查”表。

## 可重复运行

```bash
python -m src.profile
```

默认读取 `data/raw/` 下最新的完整快照，并更新以下文件：

- `reports/raw_profile.md`
- `reports/raw_profile.json`

也可以显式指定快照和输出位置：

```bash
python -m src.profile \
  --snapshot data/raw/2026-11-04/20261104T160158Z/restaurant_inspections.csv \
  --output-md reports/raw_profile.md \
  --output-json reports/raw_profile.json
```

## 自检查结果

- 全量 Profile：成功，294,707 行、27 列。
- Schema contract：实际 27 列与预期字段及顺序完全一致。
- Snapshot 完整性：重新计算 SHA-256，与阶段 05 metadata 一致。
- JSON：可由 `jq` 正常解析，包含 27 条 column profile、14 条人工异常样例、Inspection key consistency 和 cross-field metrics。
- 单元测试：Profiling fixture 覆盖占位日期、旧日期、重复行、候选检查多违规、无效坐标、非法 ZIP 格式和宽范围 ZIP。
- Raw 不可变性：Profile 前后 Snapshot Hash 保持不变。

## 下一阶段输入

阶段 07 应以本 Profile 为依据完成关系模型，重点验证 Inspection 候选业务键；在验证前不得把 `CAMIS + INSPECTION DATE` 或 `CAMIS + INSPECTION DATE + INSPECTION TYPE` 强行当作唯一键。
