# Inspection Risk Score 方法说明（rules v2，2026-11-19）

Risk Score 是一个**分诊（triage）指标**：它帮助用户决定先看哪家餐厅、先问哪些问题。
它不是对某一次检查结果的预测，也不是食品安全结论。v2 的每个组件和权重都由
as-of 回测选出，回测脚本和结果都在仓库里，可以复现。

- SQL：`supabase/migrations/20261119180000_risk_rules_v2.sql`
- 回测：`python -m src.risk_backtest --snapshot data/staging/<snapshot_id>`
  → `reports/risk_backtest_v2.json`
- SQL 执行测试：`tests/test_risk_rules_sql.py`（嵌入式 Postgres，跑真实 migrations）

## 为什么要改 v1

| v1 问题 | 证据（2026-11-04 快照） |
|---|---|
| "最新分数"取的是最近一次**任意类型**的检查，行政、禁烟、卡路里等检查没有分数，导致权重最大（30 分）的组件丢失 | 1,603 家餐厅的最新一次检查没有分数，但更早有评分检查 |
| "分数恶化"把复检和下一轮初检当成可比。初检平均比前一次复检高约 5 分，所以正常的检查周期会被判为恶化 | 复检→初检这种转换里，58% 被判为"恶化"；该信号的回测 AUC 是 0.49 |
| 距上次检查超过 365 天会加分。常规检查之间的间隔中位数约 500 天，所以这条规则惩罚的是正常餐厅 | 回测 AUC 0.47，方向相反 |
| critical 违规事件按绝对次数计分 | 86% 的评分检查都至少有一条 critical 违规，计数主要反映被检查了多少次 |
| Peer benchmark 用合并后的 critical 率，外加拍定的 +0.10 容差 | 把 peer 信息加入 v2 后，AUC 没有提升 |
| Inter-Agency Task Force 检查几乎都是 0 分（97%） | 它会被误当成"最近一次干净的检查" |

## v2 公式

所有分数组件都换算到 0–28 的尺度（28 是 DOHMH 的 C 级门槛），线性计分：

| 组件 | 权重 | 定义 |
|---|---:|---|
| Recent routine average | 45 | 最近最多 3 次 routine 初检（Cycle / Pre-permit Operational Initial）的平均分，45 × min(avg, 28) / 28 |
| Latest scored inspection | 25 | 最近一次有分数的卫生检查（跳过无分数检查和 Task Force），25 × min(score, 28) / 28 |
| Non-A grade share | 20 | B 或 C 等级占全部 A/B/C 等级的比例 × 20 |
| Recent repeats | 10 | 在最近 3 次评分检查中至少出现 2 次的违规代码数，最多计 3 个，10 × n / 3 |

`risk_score = round(已得分 × 100 / 可用权重)`。缺失的组件从分母里去掉，不按 0 风险处理。

**证据等级**
- high：4 个组件全部可用，且至少有 2 次 routine 检查
- moderate：可用权重 ≥ 70，且至少有 2 次评分检查
- limited：其余情况。此时 `risk_band = insufficient_evidence`，**不显示风险等级**。

**风险等级**：低于 25 为 Low，低于 50 为 Watch，低于 75 为 Elevated，75 及以上为 High。

**只作为背景展示、不计分的信息**：最近两次 routine 检查的分差、距上次检查的天数、critical
率，以及同 NTA、同菜系的 peer 对比（按餐厅加权、排除自身、至少 5 家）。

## 回测结果

- **设计**：对每家餐厅，取它最近一次 Cycle 初检作为结果；特征只用这次检查**之前**的检查
  计算；要求之前至少有 2 次评分检查。
- **样本**：14,717 家餐厅。结果为 C 区间（≥28）的基础率是 18.6%，非 A 区间（≥14）是 39.7%。

| 指标 | AUC，C 区间 | AUC，非 A |
|---|---:|---:|
| v1（不含 peer） | 0.627 | 0.630 |
| **v2** | **0.688** | **0.703** |
| 单独使用 routine average | 0.675 | 0.687 |
| 单独使用 score change（v1 的 trend） | 0.487 | 0.485 |
| 单独使用 days since inspection（v1 的 recency） | 0.466 | 0.453 |

**v2 各等级的实际结果**（下一次 routine 检查落在 C 区间的比例）：

| 等级 | 餐厅数 | 下次 routine 检查为 C 区间 |
|---|---:|---:|
| Low | 2,259 | 6.3% |
| Watch | 5,813 | 12.6% |
| Elevated | 4,354 | 24.1% |
| High | 2,291 | 35.3% |

前端会把对应等级的比例和全市基础率一起展示。

## 311 投诉（2026-11-24 补充回测）

把 NYC 311 的 Food Establishment / Food Poisoning 投诉按地址匹配到餐厅后，加入 v2 做 as-of
回测：5 折交叉验证 AUC 从 0.6857 到 0.6867（+0.001，95% CI −0.0004 到 +0.0023），时间外样本持平。
没有达到"提升 ≥ 0.005 且 CI 不含 0"的门槛，所以 **311 只作为背景展示，不计分**。
详见 [neighborhood_triage_and_311.md](neighborhood_triage_and_311.md) 和 `reports/risk_backtest_311.json`。

## 局限

- 只有一个快照，而且只含仍在营业的餐厅，存在幸存者偏差；历史大约只有 3 年。
- 结果变量是检查分数，不是食源性疾病或其他食品安全事件。
- AUC 约 0.69，适合用来排序和分诊，不适合对单个餐厅做判断。
- 组件权重参考了回测里单因素和 logistic 系数的相对大小，没有做严格拟合。积累多个快照后，
  应该在时间外样本（out-of-time）上重新校准。

## XGBoost 第二意见（2026-11-29 补充）

同一份快照上训练了一个 XGBoost 模型，预测下一次例行检查出现 3 条及以上 critical 违规的概率，
用时间切分验证（2026 年的检查作测试集）。在同口径的 9,710 个测试样本上 AUC 0.704，v2 为 0.684，
配对 bootstrap 95% CI 为 +0.013 至 +0.029。v2 仍是主分数，模型在页面上作为带 SHAP 解释的第二意见。
详见 [risk_model_xgb.md](risk_model_xgb.md)。
