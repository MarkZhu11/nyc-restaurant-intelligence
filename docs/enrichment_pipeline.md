# Stage 12 enrichment pipeline

## 目标与边界

Stage 12 把已有 restaurant/inspection/violation mart 与三个 NYC 官方数据集及一个 Census
数据集连接起来。它不覆盖 core 表，也不把第三方 raw history 镜像到 Supabase。

| Source | ID / vintage | 当前用途 |
|---|---|---|
| 2020 Neighborhood Tabulation Areas | `9nt8-h7nd` | 权威 2020 NTA geometry 和维表 |
| 2020 Census Tracts→NTAs | `hm78-6dwm` | 11 位 GEOID 到 6 位 NTA code 的确定性 bridge |
| ACS 5-year | 2024 `acs/acs5` | tract-level estimates 和 margins of error |
| Dining Out NYC | `fpeh-f7ci` | outdoor-dining license dimension 和 restaurant matching |

原报告的 Sprint A 划分总体合理：先建立共同 geography，再做 demographics，最后进行
无 CAMIS 的 Dining Out entity matching。当前实现把 geography coverage 设为硬 gate，
Dining Out 低置信度记录不进入 KPI，几十百万行的候选 source 仍留在后续 sprint。

## 重要核对与调整

1. 2026 年 Census Data API 已对所有 query 强制要求 key。Pipeline 不会用第三方数据静默
   替代；无 key 时必须显式传 `--allow-missing-acs`。
2. `hm78-6dwm` 的 API 已直接提供完整 11 位 GEOID，例如 `36005001901`。实现仍将它作为
   text 校验，避免 leading-zero 丢失。
3. DOHMH restaurant source 的 `NTA` 是旧版 code，不能直接连接 NTA 2020。实现对坐标做
   point-in-polygon，并保留 `matched`、`ambiguous_boundary`、`unmatched`、
   `missing_coordinate` 和 `invalid_coordinate`。
4. ACS median household income 只保留在 tract fact；NTA mart 不求和、也不把平均数冒充
   median。Additive count 的 NTA margin of error 使用 root-sum-of-squares。
5. Dining Out 没有 CAMIS。匹配结果保存 method、name score、total score、distance 和
   review status；只有 `auto_accepted` 进入 outdoor-dining KPI。

## 数据流

```text
official APIs
  -> immutable source bundle + hashes + source revisions
  -> validated Parquet references / bridges / matches / KPI
  -> one PostgreSQL transaction
  -> loaded_enrichments commit marker
```

输出表：

- `ref_nta2020`
- `ref_census_tract_nta2020`
- `fact_acs_tract`
- `bridge_restaurant_nta2020`
- `dining_out_locations`
- `restaurant_dining_out_matches`
- `mart_nta_restaurant_kpi`
- `loaded_enrichments`

所有 public tables 启用 RLS，`anon`/`authenticated` 无 grants。当前没有 frontend contract，
所以没有添加“允许所有人读取”的 policy。未来公开 dashboard 时应另建窄范围、
`security_invoker` 的 API view，并只授予 `SELECT`。

## 指标口径

- Restaurant count：空间匹配到 NTA 的 distinct CAMIS。
- Density：restaurant count / ACS population × 1,000；ACS 未加载时为 null。
- Grade A share：每家 restaurant 最新 inspection 中 A / 最新有效 A/B/C grade。
- Critical inspection rate：至少一条 Critical violation 的 inspections / inspections。
- Cuisine HHI：NTA 内 cuisine restaurant share 的平方和。
- Outdoor penetration：至少一个 `auto_accepted` active Dining Out match 的 restaurants /
  restaurant count。
- Demographic shares：只用 additive numerators/denominators 聚合后计算。

## 运行与恢复

完整运行：

```bash
make enrichment
make publish-enrichment
```

没有 Census key 时：

```bash
make enrichment-geography
make publish-enrichment
```

Extract 先写 `.incomplete` 目录，before/after source row count 一致后才原子发布。Transform
重新校验 source hashes 和 restaurant transform manifest。Publisher 重新校验所有 Parquet
hash/row count，并在一个 transaction 中写入 7 张表和 load marker。相同 enrichment 再次
发布只执行验证，不重复插入。

## 当前真实运行

- Enrichment ID: `20261110T031004Z`
- Restaurant snapshot: `20261104T160158Z`
- Geography gate: PASS
- Restaurant valid coordinates: 30,612
- Spatial matches: 30,601（99.9641%）
- Dining Out active licenses: 2,538
- Auto-accepted matches: 2,478
- Needs review: 34
- Unmatched: 26
- ACS: 2,327 tracts，crosswalk coverage 100%
- ACS population reconciliation: tract = NTA mart = 8,483,844
- NTA KPI rows with population: 262 / 262
- Supabase status: `full_analytics_ready`

完整机器可读结果见 `data/enrichment/staging/20261110T031004Z/validation_report.json` 和
`reports/supabase_enrichment_publish_report.json`。
