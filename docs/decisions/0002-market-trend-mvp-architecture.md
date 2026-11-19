# ADR 0002: Deterministic-first Market Trend MVP

> **Amended by ADR 0003 and the 2026-11-15 Validity Sprint:** Supply stages are now explicitly
> named `license_supply_activity_*`; active-license density is context rather than direct
> competition pressure; confidence is split into data/metric/business-inference dimensions; unknown
> demand forces `market_opportunity_status=insufficient_evidence`. The initial synthetic text
> experiment is superseded by the 67-record real RSS benchmark in the new ADR.

- **Status:** Accepted for MVP
- **Date:** 2026-11-15
- **Scope:** Dining Out NYC license supply by NTA

## Context

Project 3 已有经过验证的 restaurant、inspection、violation、NTA、ACS 和 Dining Out artifacts，
但没有 evidence / observation / trend contract。目标是用最小真实链路验证“发生了什么→什么在
变化→对经营者意味着什么”，而不是增加新闻摘要层。

可行性实验比较了 deterministic rules、TF-IDF duplicate candidates、LLM feasibility、透明
KPI stage 和 robust z-score。结果见 `reports/market_trend_feasibility_report.md`。

## Decision

采用 deterministic-first 混合架构：

```text
validated official snapshot
  -> deterministic structured-field parsing
  -> existing restaurant / NTA matching
  -> source_document + market_signal_observation
  -> 30d current / 90d baseline transparent metrics
  -> rule-based trend stage + robust-z diagnostic
  -> evidence-backed template Trend Card
  -> profile relevance ranking
```

### 被选择的组件

1. **Structured parsing** 负责 URL、hash、issue date、license status、location ID 和 NTA。
2. **Existing entity matching** 复用 enrichment 中的 CAMIS/NTA/match score，不另建重复 matcher。
3. **TF-IDF** 将来只做 RSS/news duplicate-event candidate recall。
4. **Transparent KPI rules** 是 stage authority；配置集中在一个版本化 JSON。
5. **Robust z-score** 保留为统计 diagnostic，并允许返回不可用原因。
6. **Template explanation** 只引用已计算指标；不让生成式模型补事实。
7. **Evidence-first storage** 保存 source metadata/hash、observation extraction fields、snapshot
   methodology 和 evidence links，不存整页网页全文。
8. **Null-preserving contract**：缺少 demand 就返回 `null`，证据不足返回 explicit stage。

## Evidence for the decision

- Deterministic event accuracy 1.0、coverage 1.0，但 entity precision 0.846，说明它适合稳定字段，
  不适合把任意文本中的所有 alias 都当成 event geography。
- Exact-title duplicate recall 0.167；TF-IDF 提升到 0.500，precision 保持 1.0，证明 TF-IDF 对
  paraphrase candidate recall 有增益，但不足以自动确认事件同一性。
- 没有受控、零付费 LLM 环境；当前 source 本身是结构化数据，增加 LLM 只会增加成本和
  reproducibility 风险。
- 110 个 NTA 中 83 个 robust-z 因 `MAD=0` 不可用；不能让统计异常分数成为稀疏数据的唯一
  stage authority。
- Selected NTA 的近期规则 growth 为 -77.9%，full-history robust z 为 +0.289；两者回答不同
  时间尺度，近期业务动量需要明确窗口而不是一个无上下文 anomaly score。

## Rejected or deferred alternatives

### Pure LLM extraction/scoring

拒绝用于 MVP。没有必要的本地模型配置，没有 benchmark 数值，也不能让 LLM 决定事实真实性、
trend score 或 opportunity。

### Embedding/TF-IDF on structured license rows

拒绝进入 production path。location ID、date、status、NTA 都有稳定字段；向量方法不会提高这些
字段的正确性。TF-IDF 只对未来非结构化转载聚类有价值。

### Robust z-score as the sole stage engine

拒绝。75% 以上 NTA 的 MAD 为 0，稀疏时无法稳定工作；selected NTA 也显示 full-history anomaly
与 recent momentum 不一致。

### Inspection activity as demand

拒绝。卫生检查是监管活动，不是消费者交易、搜索或客流，使用它会制造 demand claim。

### Remote Supabase publication in this task

暂缓。本轮只生成 migration 和本地 DuckDB；没有用户授权修改远程 production schema。

## Consequences

### Positive

- 无付费 API、无网络也可重复运行；
- 每个结果可回到 official URL、content hash 和 source row key；
- 业务用户能看到 current、baseline、growth、competition、confidence 和 limitations；
- 证据不足时系统拒绝阶段判断；
- 未来可以按 source adapter 扩展，而不改趋势合同。

### Trade-offs

- 当前 card 只表达 supply issuance，不是完整 market demand/supply；
- 规则阈值需要在更多 snapshots 上校准；
- 单来源 confidence 上限为 0.75；
- template actions 是规则型建议，不是个性化推荐模型；
- TF-IDF 和 LLM 对非结构化来源的生产价值尚未验证。

## Applicability boundary

本 ADR 只批准 `dining_out_license_supply_by_nta` MVP。它不能自动推广到 cuisine demand、dish
popularity、restaurant closure、policy causal impact 或 market gap。

## Re-evaluation triggers

满足任一条件时重新评估：

- 积累至少 12 个月的连续 snapshots，并覆盖两个相同季节；
- 引入第二个独立 supply 或 demand source；
- 有至少 50 条真实、人工标注的 unstructured documents；
- TF-IDF duplicate recall 低于产品需要，且 embedding/LLM 有可量化提升；
- robust-z/EWMA/change-point 在至少 80% 目标实体上稳定可用；
- 需要从 evidence 生成跨来源复杂事件，而规则维护成本明显超过受控模型方案；
- 准备公开 API 时，需要重新设计 security-invoker views、grants 和 RLS policies。
