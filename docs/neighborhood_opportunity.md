# Neighborhood Opportunity v1（选址机会 + 菜系缺口）

把 mentor 清单里的 Location Opportunity Analyzer 和 Competition & Market Gap Analyzer 合成一个工具。
v1 只用已有的免费公开数据，所以是**供给侧**版本：它能说“这里餐厅比相似社区少”，不能说“这里有需求”。

- 假设的目标用户：准备在 NYC 开新店的老板（待 mentor 确认）。
- 地理单位：2020 NTA。262 个 NTA 里，197 个居住型（`nta_type = 0`、人口 ≥ 5,000、收入覆盖 ≥ 50%）参与排名；
  公园、机场、墓地等 65 个记录在 `excluded` 里并注明原因。
- 入口：门户 06 · `tools/neighborhood/index.html`。

## 回答的两个问题

### 1. 选址：哪些社区值得先看？

每个因子先算 197 个社区里的百分位（0–1，平局取中位），再按权重加权平均成 0–100 分。权重在
`config/neighborhood_opportunity.json` 里设默认值，页面上可以用滑块改，改完的排序和 Python 产出逐一核对过（197/197 一致）。

| 因子 | 方向 | 默认权重 | 数据 |
|---|---|---|---|
| 常住人口 | 越高越好 | 30 | ACS 2024 tract 人口加总到 NTA |
| 家庭收入（近似） | 越高越好 | 30 | tract 收入中位数按人口加权平均，**不是**真正的 NTA 中位数 |
| 餐厅密度 | 越低越好 | 40 | 每千居民 DOHMH 餐厅数 |
| 步行 + 公交通勤占比 | 越高越好 | 0 | 居民通勤方式，只是街面活跃度的弱代理，不是人流 |
| 近一年新开店 | 越高越好 | 0 | 首次检查在最近 12 个月内的餐厅 / 千居民，反映其他经营者在往哪里开 |

选了目标菜系后会多一个“菜系缺口”因子（默认权重 40）。

### 2. 缺口：这个社区比相似社区少哪些菜系？

1. **相似社区**：在 7 个标准化 ACS 特征上找欧氏距离最近的 15 个社区。特征是 log 收入、贫困率、租房比例、本科以上比例、
   公交通勤、步行通勤、log 人口密度（人口 / NTA 面积）。没有用族裔构成。
2. **期望数**：相似社区“每个居民对应多少家该菜系”的中位数 × 本社区人口。
3. **可比**：至少 60% 的相似社区有这个菜系。
4. **缺口**：可比，期望 ≥ 2，并且本社区实际数 ≤ 期望的 75%。按缺口大小（期望 − 实际）排序，每个社区展示前 5 个。
5. **Headroom**（目标菜系模式用）：`(期望 − 实际) / (期望 + 2)`，截断到 [−1, 1]。分母加 2 是为了不让“期望 0.75 家、实际 0 家”这种小数被当成满分缺口。
   不可比的社区记为 0（相似社区也很少有，不算机会）。

`Other`、`Not Listed/Not Applicable`、`Bottled Beverages` 不参与缺口。

## 回测：新开的店会去“缺口”吗？

做法：把首次检查日期在截止日（2025-10-29）之前的餐厅当作当时的供给，重新算缺口；再看之后一年新开的 3,669 家店落在哪里。
用“新开店数 / 期望供给”来比较，避免大菜系天然开得多。

| 单元格 | 数量 | 每 100 家期望供给的新开店 | 相对全部可比单元格 |
|---|---|---|---|
| 全部可比 | 3,659 | 20.5 | 1.00 |
| 被标为缺口 | 730 | 8.1 | **0.40** |
| 已经偏多（实际 > 期望） | 1,806 | 32.5 | **1.59** |

另外，默认选址分数和“近一年每千居民新开店数”的 Spearman 相关是 **−0.56**；餐厅密度和新开店数的相关是 **0.90**。

**怎么读**：新店明显往已经扎堆的地方开，而不是去填补供给缺口。可能是因为聚集效应（商业街、人流、目的地餐饮），也可能是缺口处本来就没有外出就餐的需求。
供给数据区分不了这两种情况，这正是要问 mentor 的第一个问题：“机会”只看供给不足够不够，还是必须要有需求证据。
这项回测检验的是“经营者会不会去”，不是“去了能不能成功”。另外，过去一年关掉的店不在数据集里（幸存者偏差）。

## 局限

- 没有租金、人流、点评、搜索需求。
- 人口和收入只描述居民；Midtown、FiDi 等就业中心白天人口远多于居民。下一步可以加免费的 LEHD LODES 就业人口。
- 收入是近似值，ACS 在 250,001 美元截顶。
- 相似社区没用族裔构成，Caribbean、Bangladeshi 等与特定社区相关的菜系，缺口判断偏弱。下一步可以在 enrichment 里加 ACS B03002。
- 没有用地信息：Stuyvesant Town 这类大型住宅区商业空间很少，密度低是规划造成的，不是机会。
- DOHMH 的菜系分类把咖啡、甜品等也算作一类。

## 运行

```bash
make neighborhood-opportunity          # 读最新 enrichment 和对应的 restaurant 快照，写 reports/neighborhood_opportunity.json
make trend-dashboard                   # 校验 artifact，复制到 dist/tools/neighborhood/data/
make publish-neighborhood-opportunity  # 在一个事务里写入 Supabase；同一个 artifact 重复发布只做校验
```

Python 会核对输入 Parquet 的 SHA-256 与 transform / enrichment manifest 一致，不一致就失败。artifact 里记录了快照 ID、
enrichment ID、ACS 年份和每个输入文件的 hash。

## Supabase

Migration `20261124230000_neighborhood_opportunity.sql`（索引 `sql/061_…`）：

- `private_neighborhood_opportunity.runs`：每次发布一行，`run_id` = artifact 的 SHA-256，保存完整 artifact。
- `private_neighborhood_opportunity.nta_scores`、`nta_cuisine_cells`：同一份数字的关系表，方便 SQL 分析。
- `published_at` 是提交标记，写完所有行才设置；RLS 只允许读已发布的 run。
- 只读 API view（`security_invoker`，anon 只有 `SELECT`）：
  `neighborhood_opportunity_latest_api`（页面读这个）、`neighborhood_opportunity_ranking_api`、`nta_cuisine_gap_api`。

页面先读 live view，读不到就用打包的已校验快照，并在右上角标明来源。
