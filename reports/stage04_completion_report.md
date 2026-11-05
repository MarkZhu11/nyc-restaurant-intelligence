# 阶段 04 完成报告

- 阶段：04 · Sample
- 报告日期：2026-11-04
- 数据集：DOHMH New York City Restaurant Inspection Results（`43nn-pn8j`）
- API：<https://data.cityofnewyork.us/resource/43nn-pn8j.json>

## 总结

| 优先级 | 结果 |
|---|---|
| P0 | 8/8 完成 |
| P1 | Token-ready；当前低频样本不需要注册 token |
| 阶段验收 | 通过 |

实验脚本、样本、分析报告、分页说明和自动测试均已完成。可以解释任一抽样行的 Restaurant、Inspection 和 Violation 粒度。

## 任务检查

| 任务 | 状态 | 证据与自检 |
|---|---|---|
| 04-01 使用 requests 请求 JSON API | 完成 | `src/sample_api.py` 检查状态码、60 秒 timeout、网络异常、非法 JSON 和响应结构；7 个客户端测试通过 |
| 04-02 读取并保存 100 与 5,000 行 | 完成 | 两个 JSON 样本及 sidecar 已保存在 `data/raw/samples/`；行数与 SHA-256 均已核对 |
| 04-03 检查 shape、columns、dtypes、head | 完成 | 100 行为 `(100, 27)`；5,000 行为 `(5000, 27)`；字段、dtype 和前 5 行写入样本报告 |
| 04-04 检查 Pandas 类型推断 | 完成 | 标量字段由 JSON 读为字符串，`location` 为 object；CAMIS/ZIPCODE 保持字符串，Score/日期需显式转换 |
| 04-05 查看同一 CAMIS 的三行 | 完成 | CAMIS `40365904` 的三行展示同一检查的不同违规代码，不是三家餐厅 |
| 04-06 查找三类特殊案例 | 完成 | 5,000 行样本含 39 条 1900 占位日期、44 条明确无违规记录、1,358 个多违规候选检查组 |
| 04-07 计算独立 CAMIS | 完成 | 5,000 行样本含 494 个独立 CAMIS；4,957 行属于重复 CAMIS |
| 04-08 验证 limit、offset、order | 完成 | 两页 100 行拼接与单次 200 行结果一致；重复第一页 hash 一致；排序检查通过 |
| 04-09 App Token | 条件完成 | 支持从 `NYC_OPEN_DATA_APP_TOKEN` 读取并发送 header，自动测试通过；低频样本未注册外部 token |

## 自检查记录

| 小步 | 自检查 | 结果 |
|---|---|---|
| API 客户端 | mock timeout、HTTP 异常、JSON 结构、limit/offset/order、token header | 7 passed |
| 100 行下载 | JSON length、sidecar 参数、SHA-256 | 通过 |
| 5,000 行下载 | JSON length、sidecar 参数、SHA-256 | 通过 |
| Profiling | 真实 27 列 Schema、不可哈希 Location、特殊案例 | 通过；Location 问题已修复并增加回归测试 |
| 分页 | page 1 + page 2 与 200 行请求对比 | 规范化 hash 一致 |
| 重复请求 | 100 行第一页重复下载 | 文件 hash 一致 |
| 排序 | 五字段升序检查 | 通过 |

## 关键结果

- 5,000 行样本：27 列、494 个独立 CAMIS。
- 同一 CAMIS 最多出现 57 行。
- 示例 CAMIS `40365904` 的三行属于同一检查日期和类型，但违规代码不同。
- 多违规示例 CAMIS `40364581` 的候选检查组含 13 个不同违规代码。
- API 中 `score` 和日期也是字符串，后续 Transform 不能依赖自动推断。
- `location` 是嵌套 Point 对象，不能直接执行普通 object 去重统计。

## 交付物

- `src/sample_api.py`
- `src/profile_sample.py`
- `tests/test_sample_api.py`
- `tests/test_profile_sample.py`
- `reports/stage04_sample_report.md`
- `docs/api_sampling.md`
- 本地忽略目录 `data/raw/samples/`

## 阶段验收结论

验收通过。现在能够：

- 解释任一抽样行为什么可能代表违规、无违规检查或尚未检查餐厅。
- 区分 Raw 行数、独立 CAMIS 数和候选检查组数。
- 说明为什么 API 分页必须指定排序，以及每日更新会如何破坏跨页一致性。
- 说明哪些字段必须显式转换，哪些标识符必须保留为字符串。

下一步进入阶段 05 Extract，决定使用 CSV 全量快照还是 API 分页。
