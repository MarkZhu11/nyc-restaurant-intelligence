# NYC Open Data API 样本实验

## 入口与客户端

- Endpoint：<https://data.cityofnewyork.us/resource/43nn-pn8j.json>
- 实验脚本：`src/sample_api.py`
- Profiling 脚本：`src/profile_sample.py`
- Timeout：60 秒，由 `src/config.py` 集中管理
- 异常处理：网络异常、timeout、HTTP error、非法 JSON 和异常 JSON 结构均转换为清晰的 `SampleDownloadError`

请求参数：

- `$limit`：本次最多返回的行数
- `$offset`：跳过排序结果中的前 N 行
- `$order`：分页前必须指定的顺序

当前样本排序：

```text
camis ASC,
inspection_date ASC,
inspection_type ASC,
violation_code ASC,
record_date ASC
```

## 已保存样本

样本位于 `data/raw/samples/`，被 `.gitignore` 排除。每个样本都有 `.metadata.json` sidecar，记录 resolved URL、请求参数、行数、获取时间和 SHA-256。

| 样本 | 行数 | Offset | SHA-256 |
|---|---:|---:|---|
| `restaurant_inspections_100.json` | 100 | 0 | `7a9ba3d78aae4000df6360d9bf3c133f163a372e6d9f37ac5293ff82dae08102` |
| `restaurant_inspections_5000.json` | 5,000 | 0 | `6e2bdb0ae85821254b55ef30a59362157263554042006134150846c883d4f133` |
| `restaurant_inspections_100_offset100.json` | 100 | 100 | 见本地 sidecar |
| `restaurant_inspections_200.json` | 200 | 0 | 见本地 sidecar |

样本文件不是全量 Raw Snapshot，也不能替代阶段 05 的正式抽取产物。

## Limit、Offset 和 Order 验证

执行了以下对照：

1. 请求 limit 100、offset 0。
2. 请求 limit 100、offset 100。
3. 请求 limit 200、offset 0。
4. 将前两个 100 行结果按顺序拼接，与 200 行请求比较。
5. 重复请求 limit 100、offset 0。

结果：

- 两个分页样本均准确返回 100 行。
- 拼接结果与单次 200 行请求的规范化 SHA-256 相同：`e05fa41140526e264860d531acd3b3efc45d1cc809cd7e2e00148a43c52082b1`。
- 两次第一页请求的文件 SHA-256 均为 `7a9ba3d78aae4000df6360d9bf3c133f163a372e6d9f37ac5293ff82dae08102`。
- 200 行结果通过 CAMIS、检查日期、检查类型、违规代码和记录日期的升序检查。

## 分页风险

当前 `$order` 能为样本实验提供可重复顺序，但不能保证全量分页绝对安全：

- 数据中可能存在排序字段完全相同的行。
- 数据集每日更新，跨页请求之间可能发生插入、删除或 adjudication 更新。
- `$offset` 越大，源端分页成本通常越高。

阶段 05 必须在以下方案中明确选择：

- 优先考虑一次性 CSV 全量导出，形成时间一致的快照。
- 如果使用 API 分页，应固定完整排序策略，检查页间重叠和缺口，并记录源端更新风险。

本阶段不把样本排序误称为最终唯一键，也不据此推断 Inspection 业务键。

## App Token

客户端通过环境变量 `NYC_OPEN_DATA_APP_TOKEN` 读取可选 token，并在存在时发送 `X-App-Token` header。真实 token 不写入代码、样本元数据或 Git。

当前少量样本请求在无 token 模式下成功，未触发限流。因此本阶段没有创建外部账号或注册 token。Token header 行为已通过自动测试；如果阶段 05 选择高频 API 分页，再由项目负责人提供或注册 token。

## 样本结论

- 100 行和 5,000 行样本均含当前 27 个用户可见字段。
- API JSON 将 CAMIS、ZIPCODE、SCORE、日期和经纬度等标量返回为字符串。
- 5,000 行样本包含尚未检查、无违规检查和多违规检查三类目标案例。
- CAMIS 在样本中大量重复，证明 Raw 行不是餐厅粒度。
- 详细结果见 `reports/stage04_sample_report.md`。
