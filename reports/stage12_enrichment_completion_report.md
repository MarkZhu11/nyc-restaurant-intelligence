# Stage 12 enrichment completion report

**Run date:** 2026-11-09 (America/New_York)  
**Enrichment ID:** `20261110T031004Z`  
**Restaurant snapshot:** `20261104T160158Z`

## 结论

原 dataset registry 的方向合理，geography、2024 ACS 和 Dining Out pipeline 均已实现并
真实发布。当前里程碑状态为 `full_analytics_ready`；人口、restaurant density、poverty、
renter、unemployment、commute 和 education 指标均已生成。

## 已完成

- 抽取并固定 262 个 NTA 2020 polygons。
- 抽取并校验 2,327 条 tract→NTA crosswalk；GEOID 全部按 11 位 text 保留。
- 对 31,422 家 restaurant 执行独立 2020 NTA point-in-polygon。
- 抽取 2,539 条 Dining Out rows，识别 2,538 条当前 active license rows。
- 生成带 method/score/distance/review status 的 Dining Out auditable matches。
- 加载 2,327 条 2024 ACS tract records，crosswalk coverage 100%。
- 生成 262 行人口与社会经济字段完整的 NTA KPI mart。
- 在 Supabase 应用 2 个版本化 migration，并事务性发布全部可用 artifacts。
- 重跑 publisher 验证幂等，结果为 `already_published: true`。

## 质量结果

| Check | Result |
|---|---:|
| Restaurant valid coordinates | 30,612 |
| Restaurant spatial matches | 30,601 |
| Spatial match rate | 99.9641% |
| Ambiguous-boundary assignments | 26 |
| Unmatched valid coordinates | 11 |
| Dining Out auto-accepted | 2,478 |
| Dining Out needs review | 34 |
| Dining Out unmatched | 26 |
| ACS tract rows | 2,327 |
| ACS→crosswalk coverage | 100% |
| ACS tract population | 8,483,844 |
| NTA mart population | 8,483,844 |
| NTA rows with population | 262 / 262 |
| Remote orphan checks | 0 / 4 categories |
| Automated tests | 65 passed |
| Ruff lint / format | passed |

`needs_review` rows不会进入 outdoor-dining penetration。空间 bridge 的 26 条 boundary
ambiguous rows保留状态，便于后续人工复核，不会被静默覆盖。

## Supabase verification

最新完整 enrichment version 的远端 row counts：

| Table | Rows |
|---|---:|
| `ref_nta2020` | 262 |
| `ref_census_tract_nta2020` | 2,327 |
| `fact_acs_tract` | 2,327 |
| `bridge_restaurant_nta2020` | 31,422 |
| `dining_out_locations` | 2,539 |
| `restaurant_dining_out_matches` | 2,512 |
| `mart_nta_restaurant_kpi` | 262 |
| `loaded_enrichments` | 1 for this version（2 total） |

所有 8 张新表启用 RLS，`anon`/`authenticated` table grants 为 0。Advisor 发现的既有
`public.rls_auto_enable()` SECURITY DEFINER execute surface 已通过条件式 migration 加固；
两种 client role 现在均不可执行。Foreign-key indexes 也已补齐。

Advisor 剩余 security 信息项是“RLS enabled but no policy”。这是当前 backend-only contract
的预期状态：client roles 没有 grants，也没有任何允许访问的 policy。Performance advisor
仅提示新索引尚未被使用，属于刚创建后的正常统计状态。

## 后续运行

Census API key 已配置并通过真实请求验证。后续刷新使用：

```bash
make enrichment
make publish-enrichment
```

每次运行都会生成新的 immutable source/enrichment ID；发布器会事务性写入新版本，
相同版本再次发布只做验证，不重复插入。
