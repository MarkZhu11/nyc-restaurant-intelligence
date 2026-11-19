# Market Trend Feasibility Experiment Report

> **Validity Sprint amendment (2026-11-15):** This report records the initial structured-source
> experiment. Its synthetic text benchmark and old short field names are superseded by the
> 67-record real RSS benchmark and safety contract in
> `reports/market_trend_validity_sprint.md`. The current implementation uses
> `license_supply_activity_*`, `active_license_density_percentile`, three confidence fields, and
> mandatory unknown-demand opportunity gating.

**实验日期：** 2026-11-15（America/New_York）  
**场景：** Dining Out NYC 新许可供给动量，按 2020 NTA 统计  
**结论：** 采用 deterministic-first 混合架构；TF-IDF 仅用于未来非结构化来源的去重候选，
LLM 暂缓；阶段判定使用透明 KPI 规则，robust z-score 仅作诊断。

## 1. 测试数据

实验使用两组互相隔离的数据：

1. **12 条人工标注 fixture**：包含 6 对 duplicate-event pairs，用于可重复比较事件分类、
   entity extraction 和去重。它明确标记为 `production_evidence=false`，不能支持真实市场结论。
2. **真实官方 snapshot**：NYC Open Data `fpeh-f7ci`，content SHA-256
   `011b8a9e...258141ce`。2,539 rows 中 2,538 条 active；截至 2026-11-09，2,534 条同时有
   issue date 和 NTA，进入 observation。4 条 active row 因缺少 NTA 被排除并保留在上游数据中。

配置、fixture 和机器可读结果：

- `config/market_trend_mvp.json`
- `tests/fixtures/market_trends/benchmark.json`
- `reports/market_trend_feasibility_metrics.json`
- `reports/market_trend_mvp_example.json`

## 2. 方法 A：确定性规则

实现内容：

- 对官方 JSON/Parquet 字段直接解析；
- URL + content hash 生成 deterministic `source_document_id`；
- location ID + signal + date 生成 deterministic observation ID；
- 复用已有 NTA、BIN/BBL/address/name restaurant matching；
- fixture 上用关键词/正则分类 event type、dictionary alias 抽取区域；
- normalized exact title 用于最保守的 duplicate 判断。

实际结果：

| Metric | Result |
|---|---:|
| Event accuracy | 1.000 |
| Event coverage | 1.000 |
| Entity precision | 0.846 |
| Entity recall | 1.000 |
| Duplicate precision | 1.000 |
| Duplicate recall | 0.167 |
| Duplicate F1 | 0.286 |
| Fixture runtime | 约 0.3 ms |
| Paid API cost | $0 |

失败案例与解释：

- `NYC officials ... East Village` 会同时召回 `New York City` 和 `East Village`，说明 alias
  dictionary 不能可靠区分 actor、event location 和 market geography，造成 precision 损失。
- exact title 只找到 1/6 duplicate pairs；对改写标题几乎没有 recall。
- 对当前结构化官方数据，这些弱点不影响 issue date、license status、NTA 和 location ID 的
  直接解析，因此确定性方法仍是生产主路径。

## 3. 方法 B：传统 NLP / TF-IDF

在相同 12 条 fixture 上实现 word unigram + bigram TF-IDF cosine，阈值固定为 0.43。用途仅是
duplicate-event candidate recall，不负责事实确认、实体绑定或趋势评分。

| Metric | Result |
|---|---:|
| Duplicate precision | 1.000 |
| Duplicate recall | 0.500 |
| Duplicate F1 | 0.667 |
| Fixture runtime | 约 0.2–0.3 ms |
| Paid API cost | $0 |

相对 exact title，recall 从 0.167 提升到 0.500，F1 从 0.286 提升到 0.667，说明它对改写标题有
真实增益。但仍漏掉 3/6 pairs，原因是 TF-IDF 只能利用词面重叠，不能稳定理解更深的语义改写。

决定：保留为未来 RSS/news ingestion 的 **候选聚类**，候选必须再经规则或人工确认。当前
Dining Out structured source 没有文章转载问题，所以不让 TF-IDF 进入 MVP factual path。

## 4. 方法 C：LLM 结构化抽取

状态：`not_run`。

环境没有同时配置明确的本地 `MARKET_TREND_LLM_MODEL` 和本地 runtime；本任务未调用付费 API、
未下载大型模型，也未读取任何 secret。因此 JSON 合法率、unsupported-claim rate、实体
precision/recall 和单批成本没有可诚实报告的实验值。

这不是把 LLM 判定为“无效”，而是当前 structured source 不需要它，且环境不满足零付费、
可重复的受控实验条件。系统在无 LLM 时完整运行，降级路径已验证。

重新测试条件：

- 引入至少 50 条人工标注的真实 RSS/policy/menu snippets；
- 有明确允许使用的本地小模型或预算；
- 固定 JSON Schema、temperature 和版本；
- 量化 unsupported spans、日期/status confusion、runtime 与每 1,000 条成本；
- LLM 输出只能形成 candidate observation，不能直接决定事实或 trend stage。

## 5. 趋势方法 1：透明 KPI 规则

当前窗口为 30 天，baseline 为此前 90 天并折算到 30 天。计算：

- growth；
- current-vs-previous-30d acceleration；
- 7 天 bucket persistence；
- source diversity；
- 当前信号的 geographic spread；
- supply momentum；
- outdoor penetration peer percentile 作为 competition pressure；
- evidence/history/source/match confidence。

所有窗口、权重和阈值集中在 `config/market_trend_mvp.json`。阶段规则对不足历史或证据先返回
`insufficient_history` / `insufficient_evidence`，不会为了填卡强行分类。

真实运行：

| Result | Value |
|---|---:|
| Eligible observations | 2,534 |
| NTA snapshots | 110 |
| `insufficient_evidence` | 70 |
| `declining` | 34 |
| `established` | 3 |
| `saturating` | 3 |
| Demand momentum | 110/110 为 `null` |

Selected profile 的目标 NTA `MN0201`：

- current 30d = 5；
- prior 90d = 68，折算 baseline = 22.67 / 30d；
- growth = -77.94%；
- acceleration = -28.57%；
- persistence = 0.60；
- supply momentum = -0.388；
- competition pressure = 0.991 peer percentile；
- stage = `declining`；
- confidence = 0.75（单一来源 cap）。

解释边界：这是 **新许可发放流量下降**，不是现有许可数量下降，也不是消费需求下降。

## 6. 趋势方法 2：robust z-score

实现使用不重叠的 30 天 historical buckets，以 median / MAD 计算 robust z。它不参与阶段决定，
只作为统计诊断。

| Result | Value |
|---|---:|
| NTA total | 110 |
| z-score available | 27 |
| MAD=0 / unavailable | 83 |
| Selected `MN0201` robust z | +0.289 |
| Selected statistical anomaly | false |

失败原因：多数 NTA 的 30 天 counts 稀疏，历史 median absolute deviation 为 0；强行加入 epsilon
会制造看似精确但不稳定的异常分数。对 MN0201，full-history robust z 也没有识别最近 90→30 天
的明显降温，因为早期项目 ramp-up 时段拉低了全历史中心。这说明“全历史异常”与“近期动量”
回答的是不同问题。

决定：透明近期 KPI 负责 stage；robust z 保留为 diagnostic。获得更多稳定历史、季节性重复和
更密集信号后再评估 EWMA/seasonal baseline/change-point。

## 7. 统一评估

| 维度 | 规则/structured parse | TF-IDF candidate | LLM | 透明 KPI stage | Robust z |
|---|---|---|---|---|---|
| 准确性 | 稳定字段高；fixture entity precision 0.846 | 去重 precision 1.0 | 未测 | 公式确定 | 稀疏时不可用 |
| 覆盖率 | 当前官方 source 2,534/2,538 active+NTA | 12/12 fixture 可计算 | 未测 | 110 NTA，70 明确不足 | 27/110 可用 |
| 去重能力 | precision 高、recall 低 | recall 提升至 0.5 | 未测 | 不适用 | 不适用 |
| 趋势价值 | 生成可审计 observations | 只改善候选整合 | 未证实 | 能回答近期供给变化 | 提供长期异常背景 |
| 可解释性 | 字段→observation 直接可见 | cosine 不等于事实 | 风险较高 | 高，所有权重集中配置 | 中等 |
| 可追溯性 | URL/hash/source row key | 返回候选 pair | 未测 | snapshot→document link | 同一 observation history |
| 成本 | $0 | $0 | 未使用 | $0 | $0 |
| 稳定性 | 无网络时读本地 snapshot | 完全本地 | 未验证 | deterministic | MAD=0 常见 |
| 维护性 | 新 structured source 需 adapter | 阈值/词面 drift | 模型/schema drift | 集中配置 | 需更长稳定 history |
| 产品价值 | 把许可行变为可组合 signal | 防止转载放大趋势 | 尚未证明 | 变化+竞争+限制+动作 | 防止把常态当异常 |

## 8. 最终架构决定

采用：

1. structured fields / deterministic rules 作为 ingestion 主路径；
2. 复用现有 restaurant/NTA entity matching；
3. TF-IDF 只作为未来 unstructured duplicate candidate recall；
4. LLM 暂缓，未来只处理规则无法解决的语义歧义；
5. transparent KPI rules 决定 stage；
6. robust z 作为诊断，不覆盖 stage；
7. 模板基于已验证指标生成解释和动作；
8. 每张卡必须包含 evidence、limitations，未知需求保持 `null`。

完整决策见 `docs/decisions/0002-market-trend-mvp-architecture.md`。

## 9. 运行性能与可重复性

- 全量本地运行：约 3.78 秒（一次 `/usr/bin/time -p` 测量，包含 benchmark、2,534 observations、
  110 snapshots/cards 和 DuckDB upsert）。
- 连续两次运行得到相同 `run_id`、`card_id`、指标、row counts 和 selected card。
- 本地库保持 1 source document、2,534 unique observations、110 snapshots、110 evidence links、
  110 cards。
- 本轮没有 remote write、付费 API 或网络依赖。

## 10. 限制

- benchmark 很小且是 synthetic，指标只用于可行性选择，不代表生产准确率；
- official snapshot 是 active-license cohort，不是完整行政事件历史；
- 只有一个 source document，无法验证 source diversity；
- 无 demand signal、无 cuisine-specific demand、无 causal inference；
- 当前输出是 CLI/JSON 与本地 DuckDB，不是公开 API/dashboard；
- PostgreSQL migration 只生成在本地，尚未应用到远程 Supabase。
