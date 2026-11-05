# ADR 0001：CAMIS 按字符串保存

- 状态：Accepted
- 日期：2026-11-04
- 对应任务：03-03

## 背景

NYC Open Data 将 `CAMIS` 定义为餐厅经营实体的唯一标识，并说明该值在同一 restaurant permit 下保持稳定。当前 API Metadata 将 `camis` 的类型声明为 Text。

`CAMIS` 用于标识和连接记录，不参与算术运算。餐厅名称 `DBA` 可以变化，也可能重复，因此不能替代 `CAMIS`。

官方字典同时将 CAMIS 描述为“10-digit integer”，但这个描述不能成为立即转换为整数的理由。字段长度和字符模式必须在后续 Profile 阶段根据真实数据验证。

## 决策

- Raw 读取时将 `camis` 显式指定为字符串。
- Staging 和中间文件继续使用字符串类型。
- DuckDB 中使用 `VARCHAR`。
- Join、去重和质量检查均使用字符串值，不做整数转换。
- 不使用 `DBA`、地址或 DataFrame 行号代替 CAMIS。

代码层的初始类型契约位于 `src/schema_contract.py`。

## 原因

- 标识符的数字外观不代表数值含义。
- 字符串处理不会丢失潜在前导零。
- 避免缺失值或异常字符触发不必要的整数转换失败。
- 与官方 API 的 Text 类型保持一致。

## 影响

- `restaurants` 表计划以字符串 CAMIS 作为业务主键。
- 同一 CAMIS 的多条 Raw 记录仍需保留，因为它们可能属于不同检查或不同违规。
- Profile 阶段需要报告 CAMIS 的非空率、唯一值数、长度分布和非数字字符，但不能擅自修正或删除异常值。

## 来源

- NYC Open Data Dataset：<https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j>
- NYC Open Data API Metadata：<https://data.cityofnewyork.us/api/views/43nn-pn8j>
- 项目数据字典：[../data_dictionary.md](../data_dictionary.md)
