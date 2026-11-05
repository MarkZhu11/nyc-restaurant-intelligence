# 阶段 04 API 样本分析报告

- 生成时间（UTC）：2026-11-04T06:24:09.666978+00:00
- 100 行样本：`data/raw/samples/restaurant_inspections_100.json`
- 5,000 行样本：`data/raw/samples/restaurant_inspections_5000.json`
- API 排序：`camis ASC, inspection_date ASC, inspection_type ASC, violation_code ASC, record_date ASC`

## 样本大小与 Schema

| 样本 | 行数 | 列数 | 缺少预期字段 | 额外字段 |
|---|---|---|---|---|
| 100 | 100 | 27 | 无 | 无 |
| 5,000 | 5000 | 27 | 无 | 无 |

两份样本均与当前 27 个用户可见 API 字段一致。Socrata JSON 会省略单行中的 null key，但 100 行和 5,000 行样本的字段并集均覆盖全部预期字段。

## 5,000 行样本字段画像

| API 字段 | Pandas dtype | 非空数 | 唯一值数 |
|---|---|---|---|
| camis | str | 5000 | 494 |
| dba | str | 5000 | 463 |
| boro | str | 5000 | 5 |
| building | str | 4990 | 419 |
| street | str | 5000 | 282 |
| zipcode | str | 4931 | 137 |
| phone | str | 4969 | 461 |
| cuisine_description | str | 4961 | 42 |
| inspection_date | str | 5000 | 782 |
| action | str | 4961 | 5 |
| violation_code | str | 4915 | 72 |
| violation_description | str | 4915 | 101 |
| critical_flag | str | 5000 | 3 |
| score | str | 4847 | 68 |
| grade | str | 2691 | 6 |
| grade_date | str | 2668 | 630 |
| record_date | str | 5000 | 3 |
| inspection_type | str | 4961 | 12 |
| latitude | str | 4990 | 473 |
| longitude | str | 4990 | 473 |
| community_board | str | 4921 | 56 |
| council_district | str | 4921 | 49 |
| census_tract | str | 4921 | 277 |
| bin | str | 4906 | 469 |
| bbl | str | 4990 | 473 |
| nta | str | 4921 | 133 |
| location | object | 4921 | 472 |

## 类型推断结论

- API JSON 将 `camis`、`zipcode`、`score`、日期、经纬度等标量全部返回为字符串。
- `camis` 和 `zipcode` 应继续作为字符串读取，不能依赖 Pandas 自动数值推断。
- `score` 后续需要显式执行数值转换，并分别记录缺失和解析失败。
- `inspection_date`、`grade_date`、`record_date` 后续需要显式执行日期转换。
- `location` 是嵌套对象，因此 Pandas dtype 为 `object`。

## 前 5 行

| camis | dba | inspection_date | inspection_type | violation_code | score | grade |
|---|---|---|---|---|---|---|
| 30075445 | MORRIS PARK BAKE SHOP | 2023-08-01T00:00:00.000 | Cycle Inspection / Initial Inspection | 04L | 38 |  |
| 30075445 | MORRIS PARK BAKE SHOP | 2023-08-01T00:00:00.000 | Cycle Inspection / Initial Inspection | 05H | 38 |  |
| 30075445 | MORRIS PARK BAKE SHOP | 2023-08-01T00:00:00.000 | Cycle Inspection / Initial Inspection | 08A | 38 |  |
| 30075445 | MORRIS PARK BAKE SHOP | 2023-08-22T00:00:00.000 | Cycle Inspection / Re-inspection | 04L | 12 | A |
| 30075445 | MORRIS PARK BAKE SHOP | 2023-08-22T00:00:00.000 | Cycle Inspection / Re-inspection | 08A | 12 | A |

## CAMIS 重复检查

- 独立 CAMIS：494
- 属于重复 CAMIS 的行：4,957
- 单个 CAMIS 最大行数：57
- 三行示例 CAMIS：`40365904`

| camis | dba | inspection_date | inspection_type | violation_code | score | grade |
|---|---|---|---|---|---|---|
| 40365904 | MEE SUM CAFE | 2023-12-13T00:00:00.000 | Cycle Inspection / Initial Inspection | 02G | 39 |  |
| 40365904 | MEE SUM CAFE | 2023-12-13T00:00:00.000 | Cycle Inspection / Initial Inspection | 04A | 39 |  |
| 40365904 | MEE SUM CAFE | 2023-12-13T00:00:00.000 | Cycle Inspection / Initial Inspection | 04L | 39 |  |

重复 CAMIS 表示同一家许可实体的多次检查或同一检查的多条违规，不是重复餐厅。

## 特殊案例覆盖

| 检查 | 5,000 行样本结果 |
|---|---|
| 1900-01-01 尚未检查 | 39 |
| 明确无违规且 violation_code 为空 | 44 |
| 含多个违规代码的候选检查组 | 1358 |
| 单组最多不同违规代码 | 13 |

多违规示例：

| camis | inspection_date | inspection_type | 行数 | 不同违规代码数 |
|---|---|---|---|---|
| 40364581 | 2024-06-10T00:00:00.000 | Cycle Inspection / Initial Inspection | 13 | 13 |

## 抽样偏差

样本按 CAMIS、检查日期、检查类型、违规代码和记录日期升序排列，因此 5,000 行并非随机样本。它适合验证 Schema、类型、重复粒度和特殊记录，但不能用来估计全市分布。
