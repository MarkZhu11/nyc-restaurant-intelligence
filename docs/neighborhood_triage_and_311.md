# 社区排序清单与 311 投诉数据（Inspection Risk Analyzer，2026-11-24）

在 rules v2 风险评分的基础上增加两件事：

1. **社区排序清单**：在每个 2020 NTA 内，把有风险等级的餐厅按风险排序，并给每个社区一个整体排名。
2. **NYC 311 餐饮投诉**：把居民投诉匹配到餐厅，作为展示层，并用 as-of 回测检验它能不能改进评分。

**结论先说：311 不进评分，只作为背景信息展示。** 回测里，加入 311 后交叉验证 AUC 只提高
0.001（95% CI −0.0004 到 +0.0023），没有达到预先定好的门槛（提升 ≥ 0.005 且 CI 不含 0），
时间外样本里持平甚至略降。

## 数据与匹配

- 来源：311 Service Requests（`erm2-nwe9`），只取 DOHMH 处理的两类：`Food Establishment`
  和 `Food Poisoning`。时间窗 2021-01-01 至 2026-11-24，共 **85,707** 条（与 API `count(*)` 一致）。
- 分类：`Food Poisoning` 为 illness；`Food Establishment` 中描述含虫鼠、垃圾、变质、温度、
  厨房、卫生间、员工卫生等的为 hygiene；许可证、等级张贴、过敏信息等为 other。
  原始 descriptor 始终保留。`Food Poisoning` 的 descriptor（"1 or 2"、"3 or More"）是报告生病的人数，不是投诉主题。
- 匹配到餐厅（`src/complaints_311.py`）：
  1. 门牌号 + 标准化街名 + ZIP 完全一致（街名统一序数词和缩写，如 `1ST AVE` = `1 AVENUE`）；
  2. 否则，同一税号地块（BBL）上只有一家餐厅时按 BBL 匹配。
  - 匹配率 **69.9%**（54,832 条按地址，5,038 条按 BBL）。
  - 同一地址有多家餐厅（美食广场、酒店）的 9,940 条标记为 `shared_address`，界面会提示，回测不计入。
  - 餐厅第一次检查之前的投诉不计，因为那时这个地址可能是别的经营者。
- 当前快照里 9,137 家餐厅在过去 12 个月至少有 1 条匹配投诉。

## 311 回测（`src/risk_backtest_311.py` → `reports/risk_backtest_311.json`）

设计与 v2 回测相同：结果是每家餐厅最近一次 Cycle 初检，特征只用这次检查之前的信息。
311 特征是检查前 365 天 / 730 天内匹配到的投诉数（含 hygiene、illness 分项）。
要求 311 数据覆盖完整的 730 天回看期，样本 14,588 家（v2 全样本 14,717 家）。

| 指标 | C 区间 | 非 A |
|---|---:|---:|
| v2 单独 | 0.686 | 0.701 |
| 只用 12 个月投诉数 | 0.529 | 0.526 |
| 5 折 CV：v2 | 0.6857 | 0.7006 |
| 5 折 CV：v2 + 311 | 0.6867 | 0.7012 |
| 提升（bootstrap 95% CI） | +0.001（−0.0004, +0.0023） | +0.0006（−0.0003, +0.0016） |
| 时间外（2026-05-08 后）：v2 / v2 + 311 | 0.667 / 0.666 | 0.675 / 0.674 |

同一风险等级内，有投诉的餐厅下次 routine 检查落入 C 区间的比例略高（High：37.4% vs 34.3%；
Elevated：28.5% vs 22.7%），但 v2 已经吸收了大部分信息，多出来的区分度很小。
所以 311 适合用来回答"这家店最近有没有居民投诉、投诉什么"，不适合改分数。

## 社区排序（`src/neighborhood_triage.py`，Supabase `api_nta_risk_triage` / `api_nta_risk_summary`）

- **社区内排序**：只包括有风险等级（证据至少 moderate）且匹配到 NTA 的餐厅，共 22,851 家。
  排序依次按风险分、证据等级、最近 routine 平均分。每行附 12 个月 311 投诉数。
- **社区整体排名**：用 v2 回测各等级的实际 C 区间比例（Low 6.3%、Watch 12.6%、Elevated 24.1%、
  High 35.3%）算出每个社区的"预期 C 区间比例"，按它排名；有等级的餐厅少于 20 家的社区不排名
  （221 个社区中 188 个有排名）。
  - `expected_c_range_rate` 看的是比例，小社区容易排前面。
  - `expected_c_range_restaurants` 看的是绝对数量（工作量），Midtown、Flatiron、East Village、Flushing 排前面。
  - `expected_c_range_in_top_25` 和随机挑 25 家的对比，说明排序在这个社区能带来多少提升。
    在只有不到 25 家有等级餐厅的社区，两者相等，排序只改变先后。

## 运行

```bash
python -m src.complaints_311 --extract --start 2021-01-01
python -m src.complaints_311 --build --snapshot data/staging/<snapshot> --enrichment data/enrichment/staging/<enrichment>
python -m src.risk_backtest_311 --snapshot data/staging/<snapshot> --complaints data/enrichment/staging/complaints_311/<run>__<snapshot>
python -m src.neighborhood_triage --snapshot ... --enrichment ... --complaints ...
# 发布（需要 SUPABASE_DB_URL；先应用 migration 20261124220000）
python -m src.publish_complaints_311 --build data/enrichment/staging/complaints_311/<run>__<snapshot>
```

`publish_complaints_311` 会同时刷新 `mart_restaurant_risk_current`。之后每次重新加载核心快照或
enrichment，都要运行 `python -m src.publish_complaints_311 --refresh-only`（或 `python -m src.refresh_serving_marts`，同时刷新户外餐饮候选表），社区排序才会更新。

Edge Function 新增 `action=neighborhoods`（社区列表与排名）和 `action=triage&nta=MN0303&limit=25`
（社区内排序）；`action=risk` 的返回多了 `complaints311`，311 层没部署时为 `null`，页面会显示"未加载"，不会报错。

## 局限

- 与 v2 回测一样：单一快照、只有在营餐厅（幸存者偏差）、历史约 3 年。
- 311 是居民的未经核实的投诉，不等于违规。约 30% 的投诉匹配不到餐厅（地址缺失、地址写的是街角、或已关店）。
- 社区排名用的是全市回测的等级比例，没有按社区单独校准。
