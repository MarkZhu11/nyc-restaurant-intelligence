# 下一阶段工作说明

> 2026-11-15 状态更新：本文原先把 geography/enrichment 和 analytical marts 列为未来工作；
> 本地工作树现已完成 Stage 12 NTA/ACS/Dining Out enrichment，并完成一个 Market Trend MVP。
> 当前真正未完成的是连续 snapshot history、需求侧数据、远程 trend publication、serving API
> 和 Dashboard。Validity Sprint 已加入真实 RSS/menu spike，但历史仍不足；当前边界与下一步以
> `docs/market_trend_mvp.md`、`docs/attention_signal_spike.md`、ADR 0002 和 ADR 0003 为准。

> 2026-11-16 更新：Discovery、跨周 sampling-frame 计算、serving contract 和 owner-only
> Dashboard 已实现。当前最高优先级变为：获授权后应用两条 Discovery migration；连续积累
> 12 个 general-frame 周；建立 50–100 条真实 Discovery benchmark；接入合法需求代理。
> 详见 `docs/trend_discovery.md` 与 ADR 0006。

> 2026-11-25 更新：Risk rules v2、NTA 风险排序与 311 背景、Outdoor Dining Opportunity v1 已合并并上线；
> Neighborhood Opportunity（PR #7）与 public context（PR #5）仍未合并。当前优先级、限制和需要
> mentor 决定的问题以 `reports/Gateway_Solutions_NYC_Restaurant_Intelligence_Final_Summary.md`
> 第 7–8 节与 `reports/mentor_questions.md` 为准；本文下方内容保留为历史计划。

## 当前交付边界

Stage 11 已提供单一官方数据源的完整 Snapshot Pipeline：Extract（可选）→ Profile →
Transform → transactional Load → independent Validation → Data Quality Report。当前数据库
适合可复核的 descriptive analytics，但尚未提供生产调度、历史变化模型或 Dashboard serving
layer。

## 建议优先级

### P0 — 定时运行与可观测性

- 使用 scheduler 每日/每周运行 `python -m src.pipeline --extract`。
- 保存 run metadata、duration、Snapshot freshness 和失败阶段。
- 对 source schema drift、row-count 异常、ERROR/quarantine、Validation failure 发告警。
- 设定 Raw/Staging/processed retention 与备份策略；不删除审计所需 Snapshot。

验收：连续 7 次计划运行可追踪；失败有明确告警和可重跑 run ID。

### P0 — 跨 Snapshot history 与变更检测

- 当前 Restaurant attributes 是 Snapshot-current state，不是历史 SCD。
- 增加 Snapshot-to-Snapshot diff：新增/消失 CAMIS、新 Inspection、新/变更 citation。
- 明确官方数据回溯修改与真正新增记录的区别。
- 设计 Restaurant SCD2 或 snapshot comparison mart，不覆盖 core snapshot tables。

验收：任意两个 Snapshot 可输出 entity adds/removes/changes，并能追到各自 source hashes。

### P1 — Analytics marts 与 Dashboard contract

- 建立 latest complete Snapshot view。
- 增加按 Borough、Cuisine、Inspection year/type、Violation code 的聚合 marts。
- 为“餐厅数、检查数、违规数”固化 metric definitions，避免 Raw `COUNT(*)` 误用。
- 在公开 Dashboard 前加入 suppress/label 规则和 freshness timestamp。

验收：Dashboard query 只依赖 documented marts，关键指标与 core tables 对账。

### P1 — 地理质量与 enrichment

- 处理 0/0、缺失和 NYC QA bounds 外坐标，不把 QA bounds 当真实行政边界。
- 引入版本化的 NYC borough/NTA/community district boundaries。
- spatial join 结果保留 boundary dataset version 和匹配状态。

验收：地理 enrichment 可重建，unmatched/ambiguous 数量进入 Data Quality Report。

### P2 — 性能与发布

- 对常用查询做 benchmark；必要时增加 materialized marts。
- 定义 DuckDB artifact 发布、checksum、版本和消费者兼容策略。
- 增加 CI 中的 toy end-to-end Pipeline；正式全量 clean-room 作为 release gate。
- 评估容器化，但仍以 lock file、immutable Raw 和 report artifacts 为重现基础。

## 暂不建议

- 在未建立跨 Snapshot history 前做趋势因果解释。
- 用 DBA 代替 CAMIS 连接外部数据。
- 把 null violation code 统一解释为 no violations。
- 为了 Dashboard 简便而删除 warning rows、exact duplicates 或 placeholder lineage。
- 在没有 metric contract 和数据漂移监控前直接上线预测或选址评分。

## 下一里程碑建议

Stage 12 可定义为 **Operate & Analyze**：完成定时 Snapshot、run observability、跨 Snapshot
diff 和第一组 documented analytical marts。其 Definition of Done：

1. 至少两个真实 Snapshot 通过相同 Pipeline；
2. 自动生成 change report 和 freshness/status；
3. 四类核心指标有 SQL tests；
4. Dashboard-ready mart 不改变 core entity grain；
5. release clean-room gate 可由单一命令复现。
