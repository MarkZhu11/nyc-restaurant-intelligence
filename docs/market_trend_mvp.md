# Restaurant Market Trend MVP

## 1. 已实现的 vertical slice

```text
local immutable NYC Open Data snapshot
  -> SHA-256 / manifest validation
  -> structured Dining Out license normalization
  -> existing restaurant and NTA entity matches
  -> 2,534 market signal observations
  -> 30d / prior-90d trend snapshots
  -> confidence + evidence + insufficient behavior
  -> profile-ranked JSON Trend Card
  -> idempotent local DuckDB persistence
```

入口：

```bash
make market-trends
```

等价命令：

```bash
.venv/bin/python -m src.market_trends
```

默认输入是最新已验证 enrichment；运行不访问网络。输出：

- `data/processed/market_trends.duckdb`（被 `.gitignore` 忽略的 derived artifact）；
- `reports/market_trend_mvp_example.json`；
- `reports/market_trend_feasibility_metrics.json`。

指定输入或 as-of：

```bash
.venv/bin/python -m src.market_trends \
  --enrichment-dir data/enrichment/staging/20261110T031004Z \
  --as-of 2026-11-09 \
  --output reports/market_trend_mvp_example.json
```

## 2. 数据来源与刷新

MVP source：NYC Open Data [Dining Out NYC Locations](https://data.cityofnewyork.us/Transportation/Dining-Out-NYC-Locations/fpeh-f7ci)。

source document 保存：

- source name/type；
- title 和 official URL；
- rows-updated timestamp；
- fetched timestamp；
- raw content SHA-256；
- minimal summary；
- `A_official` reliability tier。

不把网页全文或 raw dataset 复制到 trend tables。原始 JSON 仍由 enrichment immutable snapshot
管理。

推荐刷新顺序：

```bash
make enrichment       # 需要已配置的 Census key；同时刷新 Dining Out
make market-trends    # 使用最新验证通过的本地 enrichment
```

如果 Census 暂时不可用，但需要刷新 geography/Dining Out：

```bash
make enrichment-geography
make market-trends
```

当前建议每周刷新。每日刷新不会自动增加价值，因为许可可能按行政批次写入；正式调度前应先记录
连续运行的 source revision、row count 和 backfill behavior。

外部来源不可用时，Market Trend 命令仍使用最后一个 hash-valid local snapshot。它不会把 fixture
当成 production evidence，也不会静默生成假数据。

## 3. 最小数据模型

本地 DuckDB 实际写入：

- `source_documents`
- `market_signal_observations`
- `trend_snapshots`
- `trend_snapshot_evidence`
- `trend_cards`

准备但未远程应用的 PostgreSQL schema：

- `sql/050_create_market_trend_schema.sql`
- `supabase/migrations/20261115062716_create_market_trend_mvp.sql`
- `sql/051_refine_market_trend_validity.sql`
- `supabase/migrations/20261115073853_refine_market_trend_validity.sql`

PostgreSQL 表全部启用 RLS，`anon` / `authenticated` 无 grants/policies。当前没有 frontend
contract，因此没有创建 public read policy 或 view。

### Market signal observation

每条 eligible active license 形成一条 `supply_license_issued` observation：

| Field group | 内容 |
|---|---|
| Identity | deterministic observation ID、entity type/key/name |
| Restaurant | auto-accepted CAMIS match（可为 null）和 match confidence |
| Geography | enrichment ID、NTA code、match confidence |
| Time/value | issue date、signal value = 1 |
| Evidence | source document ID、source row key、minimal field span |
| Extraction | `structured_field_parse_v1`、extraction/entity confidence |

Cuisine、dish、policy topic 在该 source 中不存在，保持 null，不由名称猜测。

### Trend snapshot

| Field | 定义 |
|---|---|
| current | as-of 向前 30 天的新许可数 |
| baseline | 此前 90 天总数折算为每 30 天 |
| growth | `current / baseline - 1`；zero baseline 时为 null |
| acceleration | current 30d 与 previous 30d 的相对差 |
| persistence | current window 中有信号的 7d buckets 占比 |
| source diversity | 支持该 snapshot 的独立 documents 数 |
| geographic spread | current window 有信号 NTA / 有历史信号 NTA |
| demand momentum | 当前固定为 null |
| supply momentum | growth / acceleration / persistence 的有界加权结果 |
| active license density percentile | NTA outdoor penetration 的 peer percentile；只作背景，不等于 competition pressure |
| data confidence | source integrity、structured extraction 与 entity/geography match |
| metric confidence | history/evidence/source adequacy；单一来源 cap=0.75 |
| business inference confidence | demand 未知时固定为低值 0.15 |
| market opportunity status | demand 未知时强制 `insufficient_evidence` |
| robust z | non-overlapping 30d full-history diagnostic；可为 null |

## 4. Stage 规则

所有窗口、阈值、权重位于 `config/market_trend_mvp.json`。

判定顺序：

1. history < 180 days → `insufficient_history`；
2. current + baseline observations < 8 → `insufficient_evidence`；
3. zero baseline 且 current ≥ 3 → `license_supply_activity_emerging`；
4. growth ≥ 50% 且 momentum > 0.25 → `license_supply_activity_accelerating`；
5. growth ≥ 50% → `license_supply_activity_emerging`；
6. growth ≤ -35% 且 momentum ≤ -0.25 → `license_supply_activity_declining`；
7. growth ≤ -15% → `license_supply_activity_saturating`；
8. 其他充分证据 → `license_supply_activity_stable`。

Robust z 不覆盖这些规则。MAD=0 时保存 `zero_median_absolute_deviation`，不加任意 epsilon。

## 5. 当前真实输出

截至 source snapshot 的纽约本地日期 2026-11-09：

- active licenses：2,538；
- eligible observations：2,534；
- 缺少 NTA 而未进入趋势：4；
- trend snapshots/cards：110；
- `insufficient_evidence`：70；
- robust z available：27；
- robust z 因 MAD=0 不可用：83。

默认 profile 指向 `MN0201`，输出：

```json
{
  "headline": "SoHo-Little Italy-Hudson Square: recent Dining Out license issuance activity is below its prior-period baseline (-78%)",
  "trend_stage": "license_supply_activity_declining",
  "market_opportunity_status": "insufficient_evidence",
  "demand_momentum": null,
  "supply_momentum": -0.388349,
  "active_license_density_percentile": 0.990991,
  "data_confidence": 0.999836,
  "metric_confidence": 0.75,
  "business_inference_confidence": 0.15
}
```

完整 card 包含 current/baseline、persistence、robust-z diagnostic、why it matters、profile actions、
五项 limitations 和 official evidence URL/hash。

## 6. User business profile

输入对象：

```json
{
  "profile_id": "example-planned-cafe-mn0201",
  "cuisine": "Cafe/Coffee/Tea",
  "business_type": "cafe",
  "target_neighborhood": "MN0201",
  "target_price_range": "mid",
  "business_stage": "planned_opening",
  "liquor_requirement": false,
  "outdoor_dining_interest": true,
  "competition_tolerance": "low",
  "desired_recommendation_type": "site_selection"
}
```

传入自定义 profile：

```bash
.venv/bin/python -m src.market_trends --profile path/to/profile.json
```

同一趋势的调查重点差异（需求未知时不直接给开店建议）：

- **Café：** 调查同类 café 的营业时段、菜单、价格与座位利用率；
- **Full-service restaurant：** 调查晚餐翻台、季节性与户外座位实际使用率；
- **Bar：** 另外调查 liquor/outdoor service 限制；
- **Delivery-first：** 补采配送半径、订单密度、配送时长与线上同类菜单。

当前 relevance 是可解释规则排序，不是训练过的推荐模型。

## 7. 已实际验证

- local source manifest/raw hash verification；
- URL/content-hash document dedup；
- deterministic observation IDs；
- restaurant match、NTA match，缺失 cuisine 保持 null；
- event classification 与 duplicate benchmark；
- 30/90-day window calculation；
- stage boundary、insufficient history/evidence；
- data/metric/business-inference confidence 与 unknown-demand gating；
- 8 个真实 NTA 的 raw count、normalized baseline、stage boundary 人工复核；
- evidence URL/hash traceability；
- Trend Card schema；
- 同一输入连续运行相同 card/run IDs 和 row counts；
- 无 LLM/网络时完整降级运行；
- 本地 DuckDB transaction 和 idempotent upsert；
- PostgreSQL schema/migration byte-for-byte sync、RLS/revoke checks。

## 8. 仍是 prototype / 未实现

- 未将 migration 应用到远程 Supabase；
- 未实现 trend publisher、public API 或 dashboard；
- 未获得消费需求 source，不能计算 market gap；
- RSS/news/menu Attention Spike 已在独立模块实现，但仍是 prototype；
- 67 条真实 RSS benchmark 已验证 TF-IDF 和 char-trigram 候选召回；两者都不能自动确认事件；
- LLM 没有运行实验；
- 没有完整 permit application/withdrawal/closure history；
- 没有 seasonally adjusted model 或 causal inference；
- thresholds 尚未在多个 source snapshots 上校准。

## 9. 测试

新增测试：

```bash
.venv/bin/python -m pytest tests/test_market_trends.py -q
```

全部项目质量门禁：

```bash
make verify
```

实验指标不是生产 SLA。扩大 sources 或 entity types 前，应新增真实人工标注 benchmark 并重新
运行 ADR 中的 re-evaluation checklist。
