# Project 3 — Week 1 Technical Audit & Improvement Review

- 审计日期：2026-11-04
- 审计范围：Stage 01–06（Define、Setup、Understand、Sample、Extract、Profile）
- 审计对象：Git branch `codex/project3-setup`，基线 commit `0e3d2c3`
- 审计方式：Repository reconnaissance、源码与文档逐项审阅、现有测试执行、Raw Snapshot 完整性核验、独立 DuckDB SQL 复算
- 变更边界：本次审计只新增本报告，没有修改实现代码、Raw Data 或既有报告

## 审计判定说明

- **PASS**：实现存在，并有仓库证据或本次实际执行证据支持。
- **PARTIAL**：主体已实现，但仍缺少关键验证、失败保护或明确决策。
- **FAIL**：缺失、错误或无法工作。
- **UNVERIFIED**：现有证据不足，且本次未能安全验证。
- **N/A**：不适用，并说明原因。

本报告中的“本审计独立 SQL”是指直接对以下只读文件执行的 DuckDB 查询，并未调用 `src/profile.py` 中的统计函数：

`data/raw/2026-11-04/20261104T160158Z/restaurant_inspections.csv`

---

# Part 1 — Executive Summary

## 1.1 总体结论

Week 1 的主体交付已经完成。43 项审计任务中：

| 状态 | 数量 |
|---|---:|
| PASS | 40 |
| PARTIAL | 3 |
| FAIL | 0 |
| UNVERIFIED | 0 |
| N/A | 0 |
| 合计 | 43 |

最终判定为：**READY WITH CONDITIONS**。

当前 Raw Snapshot 本身可以作为 Week 2 建模和转换的输入：文件存在、27 列契约正确、294,707 行可被独立读取、SHA-256 与 metadata 一致，且本次审计没有发现既有 Profile 的关键数值计算错误。项目也正确理解了 Raw 行、Restaurant、Inspection 与 Violation 的不同粒度，没有出现按 CAMIS 直接去重或对所有 null 执行 `dropna()` 的实现。

但在开始正式 Transform 和 Load 之前，应先完成三个条件：

1. 让 “latest snapshot” 只接受同时具备 CSV、metadata 且 Hash/大小/行数验证通过的完整发布单元。
2. 将本次审计验证过的 Inspection 候选键和组内一致性检查固化为可重复报告、Schema 决策和自动测试。
3. 明确 3,075 条有效检查但 violation code 为空的记录，以及 225 条完全重复冗余记录在 clean tables 中的处理和数量对账规则。

## 1.2 主要优点

以下优点均有实际证据，而不是依据完成声明判断：

- 项目边界明确。README 将 Week 1–2 限定为一个官方数据源和 Data Pipeline，并排除 Dashboard、预测模型和额外地理边界，见 `README.md:22-32`。
- 粒度理解正确。README 和语义文档明确说明 Raw 行通常是 citation，一场 Inspection 可对应多行 Violation，见 `README.md:34-52`、`docs/data_semantics.md:16-28`。
- 特殊业务状态被保留。1900 占位日期和无违规检查没有被当作垃圾数据，见 `docs/data_semantics.md:54-79`。
- 抽取采用一次性 CSV export，避免将非唯一 `$offset` 分页误当作强一致全量抽取，见 `docs/extract_strategy.md:3-17`。
- Raw Snapshot 具有来源、时间、行列数、文件大小和 SHA-256，见 `data/raw/2026-11-04/20261104T160158Z/snapshot_metadata.json:1-51`。
- Profile 基于完整 CSV，而不是 5,000 行样本；报告明确记录 Snapshot ID、Hash、294,707 行和 27 列，见 `reports/raw_profile.md:3-22`。
- 测试不是空壳。本次实际执行 `pytest` 得到 20 passed；`ruff check`、`ruff format --check`、`pip check` 和 smoke test 均通过。
- 依赖同时提供兼容范围和精确 lock，当前虚拟环境的 `pip freeze` 与 `requirements-lock.txt:1-26` 一致。

## 1.3 主要弱点

- Snapshot 的“文件发布”和“metadata 发布”不是一个原子单元。CSV 在 metadata 写入之前被重命名为正式文件，而 latest 选择只检查 CSV 是否存在。
- Inspection 候选键虽然在文档中被谨慎对待，但现有 Profile 只统计多行组和多个 violation code，没有验证组内 `ACTION/SCORE/GRADE/GRADE DATE` 是否一致。
- Week 2 cleaning rule 仍不完整。文档知道 null violation code 有多种业务原因，但尚未定义每类记录如何进入 `inspections`、`violations` 和质量隔离结果。
- Profile 没有完整输出 `ACTION`、全部 36 个 Inspection Type、Score 高值数量、Location 与经纬度一致性、Restaurant 属性组内一致性等交叉检查。
- 当前环境可运行，但没有在全新 Python 环境或 CI 中由本次审计重新安装验证，因此“另一位开发者可直接复现”只能判定为 PARTIAL。

## 1.4 最高风险

最高风险不是当前 Raw 文件已损坏；本次核验表明它没有损坏。最高风险是 Week 2 如果直接写 Transform，可能在尚未固化 grain、key、null semantics 和 duplicate policy 的情况下产生静默合并、重复计数或丢失 Inspection。

---

# Part 2 — Week 1 Completion Checklist

## 2.1 Stage 01 — Define

| Stage | Task | Status | Evidence | Required Action |
|---|---|---|---|---|
| 01 | 定义初始数据源和项目目标 | PASS | `README.md:1-3` 定义 Data Pipeline 目标；`README.md:22-30` 锁定官方数据集 `43nn-pn8j` | 无 |
| 01 | 定义 Data Pipeline 预期输出 | PASS | `README.md:34-50` 定义 Raw、Staging、Mart 和三张业务表；`README.md:54-63` 定义最低 SQL 能力 | 无 |
| 01 | 区分 Restaurant、Inspection、Violation 粒度 | PASS | `README.md:38-52`；`docs/data_semantics.md:16-28` | 无 |
| 01 | 建立 Python、Pandas、DuckDB 技术栈 | PASS | `README.md:65-73`；`requirements.txt:1-3` | 无 |
| 01 | 定义 Week 1 MVP 和成功标准 | PASS | `README.md:75-84` 定义成功标准；`README.md:198-201` 定义 Week 1/2 里程碑 | 无 |
| 01 | 记录假设和限制 | PASS | `README.md:86-94` 记录关键规则；`docs/data_semantics.md:101-116` 记录 active-only、有限历史和 adjudication 限制 | 无 |

### Stage 01 评价

范围适合六周实习中的前两周：只处理一个数据源，并把建模、统计、地理和 Dashboard 留给后续阶段。仓库没有完整的六周路线图，但这不影响 Week 1 MVP；若用于团队管理，可在后续补一页高层 milestone，不需要扩大当前技术实现。

## 2.2 Stage 02 — Setup

| Stage | Task | Status | Evidence | Required Action |
|---|---|---|---|---|
| 02 | 初始化 Git Repository | PASS | 存在完整 Git 历史；当前基线 commit 为 `0e3d2c3`，此前有 Setup、Understand、Sample、Extract 独立提交 | 无 |
| 02 | 配置 Python 开发环境 | PASS | `.venv` 存在；本次运行 Python 3.12.10；`README.md:96-105` 提供创建步骤 | 无 |
| 02 | 管理和固定依赖 | PASS | `requirements.txt:1-3`、`requirements-dev.txt:1-4`、`requirements-lock.txt:1-26`；本次 `pip check` 通过 | 无 |
| 02 | 建立可维护目录结构 | PASS | `README.md:170-187`；实际存在 `src/`、`tests/`、`docs/`、`reports/`、`sql/`、三层 data 目录 | 无 |
| 02 | 配置 `.gitignore` | PASS | `.gitignore:1-33` 排除 venv、cache、`.env`、Raw/Staging/Processed、DuckDB；`git check-ignore` 实测 Snapshot 和 `.env` 被排除 | 无 |
| 02 | 使另一位开发者可以执行项目 | PARTIAL | `README.md:96-122` 有安装和验证命令，当前环境全部通过；但本次未在全新环境重新安装，仓库也没有 CI；`.pre-commit-config.yaml:6,11` 绑定 `.venv/bin/python` | 在临时 clean venv 或最小 CI 中执行 lock 安装、smoke、pytest、ruff，并保存结果 |

### Stage 02 评价

模块分工合理：`config.py`、`schema_contract.py`、`sample_api.py`、`extract.py`、`profile.py` 各自职责清晰。`profile_sample.py` 与正式 `profile.py` 有一定重复，但一个服务 Stage 04 JSON 样本、一个服务 Stage 06 CSV 全量数据，目前不构成需要立即重构的问题。

## 2.3 Stage 03 — Understand

| Stage | Task | Status | Evidence | Required Action |
|---|---|---|---|---|
| 03 | 阅读并保存官方数据文档 | PASS | `docs/data_dictionary.md:3-25`；保存官方 XLSX、API metadata 和查询快照于 `docs/reference/` | 无 |
| 03 | 解释主要业务字段 | PASS | `docs/data_dictionary.md:29-65` 覆盖 CAMIS、DBA、BORO、Cuisine、日期、Score、Grade、Violation、Critical Flag | 无 |
| 03 | 识别 Raw 记录粒度 | PASS | `docs/data_semantics.md:16-28` 明确 Raw 行通常是 citation，且存在特殊非违规行 | 无 |
| 03 | 解释一次 Inspection 多行的原因 | PASS | `docs/data_semantics.md:81-99` 给出 CAMIS `50166892` 的 19 条违规实例 | 无 |
| 03 | 识别 missing、placeholder 和特殊记录 | PASS | `docs/data_semantics.md:54-79`；本次独立复算与文档数量一致 | 无 |
| 03 | 建立 Data Dictionary | PASS | `docs/data_dictionary.md:27-81` 覆盖实际 27 个用户字段；`docs/data_dictionary.md:172-181` 单独说明 4 个 computed fields | 无 |
| 03 | 记录数据覆盖限制 | PASS | `docs/data_semantics.md:101-116` 说明 active-only、有限历史、dismissed citation 和 snapshot 变化 | 无 |

### Stage 03 评价

数据理解是 Week 1 最扎实的部分。官方资料称 CAMIS 为“10-digit integer”，而实际快照全部为 8 位数字字符串；项目没有盲从旧字典，而是保留 Text 类型并在 Profile 报告实际长度，见 `docs/data_dictionary.md:31-40`、`reports/raw_profile.md:56-64`。这是正确的数据契约处理方式。

仍需在 Week 2 明确 Restaurant 属性代表“当前快照属性”还是“检查发生时属性”。当前数据中同一 CAMIS 的 DBA、地址、电话、Cuisine 和坐标都没有组内冲突，但这只描述本次 Snapshot，不应自动推广到未来 Snapshot。

## 2.4 Stage 04 — Sample

| Stage | Task | Status | Evidence | Required Action |
|---|---|---|---|---|
| 04 | 成功访问 NYC Open Data API | PASS | `src/sample_api.py:26-81`；本地 sidecar 保存 resolved URL；样本文件实际存在 | 无 |
| 04 | 获取 100 和 5,000 行样本 | PASS | `reports/stage04_sample_report.md:3-15`；sidecar 分别记录 100 和 5,000 行 | 无 |
| 04 | 检查 Pandas dtype 和字段分布 | PASS | `src/profile_sample.py:84-120`；`reports/stage04_sample_report.md:17-55` | 无 |
| 04 | 探索重复 CAMIS 和不同 Inspection | PASS | `src/profile_sample.py:52-80`；`reports/stage04_sample_report.md:67-95` | 无 |
| 04 | 验证 limit、offset、order 和分页行为 | PASS | `docs/api_sampling.md:11-25,40-70`；本审计重新比较保存样本，确认 page1 + page2 等于 200 行结果、两页零重叠、重复第一页相同 | 无 |
| 04 | 保存可重复探索代码 | PASS | `src/sample_api.py` 和 `src/profile_sample.py` 均提供 CLI；README 给出命令 `README.md:124-142` | 无 |

### Stage 04 评价

HTTP timeout、HTTP error、非法 JSON 和结构异常都被转换成明确错误，见 `src/sample_api.py:58-79`；对应 mock tests 见 `tests/test_sample_api.py:25-76`。样本报告也明确说明按 CAMIS 排序的 5,000 行不是随机样本，不能估计全市分布，见 `reports/stage04_sample_report.md:97-99`。没有发现把样本结论错误推广为全量比例的情况。

## 2.5 Stage 05 — Extract

| Stage | Task | Status | Evidence | Required Action |
|---|---|---|---|---|
| 05 | 设计全量抽取方法 | PASS | `docs/extract_strategy.md:3-17` 选择单次 CSV export 并解释不使用 offset 分页的原因 | 无 |
| 05 | 实现可复用 Extract | PASS | `src/extract.py:188-295` 提供 `download_snapshot()`；`src/extract.py:301-328` 提供 CLI | 无 |
| 05 | 正确处理全量 CSV / pagination | PASS | 全量使用 CSV，无分页；Stage 04 文档保留分页风险，设计合理 | 无 |
| 05 | 实现 timeout、retry 和错误处理 | PASS | `src/extract.py:57-153` 对 count 和下载做最多三次指数退避；测试覆盖 timeout、清理和失败 | 无 |
| 05 | 保存 immutable Raw Snapshot | PARTIAL | 已存在目录拒绝覆盖，见 `src/extract.py:207-217`；但 CSV 在 metadata 之前发布，且 latest 只检查 CSV，详见 Finding F-01 | 将 CSV + metadata 定义为同一个 complete snapshot 发布单元，并让 latest fail closed |
| 05 | 记录来源、时间、行数和文件身份 | PASS | `src/extract.py:253-281`；实际 sidecar 见 `snapshot_metadata.json:1-51` | 无 |
| 05 | 验证提取完整性 | PASS | 当前文件 294,707 行、27 列，下载前后 source count 均为 294,707，Hash 与 metadata 一致；阶段报告还记录第二次相同 Hash，见 `reports/stage05_completion_report.md:66-76` | 保留“结构完整但非事务快照”的限制说明 |
| 05 | 分离 Raw 与 transformed data | PASS | `data/README.md:1-5`；`.gitignore:18-27`；实际 Staging/Processed 为空 | 无 |
| 05 | 记录变化中公共数据集的限制 | PASS | `docs/extract_strategy.md:13-16`；`docs/data_semantics.md:101-116` | 无 |

### Stage 05 评价

现有 Extract 是 fail-closed 的：空文件、错误 Header、错误行宽、零数据行或 source count 不匹配都会失败，不会静默发布。当前 Snapshot 的完整性证据足以支持后续分析。

需要准确描述保证边界：下载前后 `count(*)` 相等不能证明下载期间没有“删除一行并新增一行”这类等量变化，因此它验证的是结构、数量和文件身份，不是数据库级 snapshot isolation。选择单次 CSV export 已经比 offset 分页更合适，但文档和 metadata 不应把 count 未变化等同于内容绝对未变化。

## 2.6 Stage 06 — Profile

| Stage | Task | Status | Evidence | Required Action |
|---|---|---|---|---|
| 06 | 检查完整数据集 shape | PASS | `reports/raw_profile.md:3-20` 明确 Snapshot、Hash、294,707 行和 27 列 | 无 |
| 06 | 计算每列 missing rate | PASS | `src/profile.py:97-126`；27 列结果见 `reports/raw_profile.md:24-54` | 无 |
| 06 | 计算每列 unique count | PASS | 同上；使用非空唯一值，口径清楚 | 无 |
| 06 | 识别完全重复和业务粒度重复 | PASS | `src/profile.py:325-394`；结果见 `reports/raw_profile.md:193-209` | 无 |
| 06 | 检查日期、Score 和 category | PASS | 日期与 Score 查询见 `src/profile.py:228-323`；Grade/Borough/Critical 见报告 `reports/raw_profile.md:126-191` | 扩展高 Score 和完整 enum 检查，作为 P1 改进 |
| 06 | 检查 Borough、ZIP、Latitude、Longitude | PASS | `src/profile.py:396-447`；结果见 `reports/raw_profile.md:211-229` | 无 |
| 06 | 识别并举例数据质量问题 | PASS | 12 条 Raw 样例见 `reports/raw_profile.md:231-246`；处理原则见 `reports/raw_profile.md:248-259` | 增加 cross-field 与 key consistency 检查 |
| 06 | 为 Week 2 记录 cleaning decisions | PARTIAL | 已定义保留/标准化/隔离原则，但 exact duplicates 被延后决定，且 null violation code 的 311 条特殊 Action 尚无逐类规则，见 `reports/raw_profile.md:248-259`、`docs/data_semantics.md:77-79` | 在 Transform 前建立明确 rule matrix 和数量 reconciliation |
| 06 | 生成初始 Data Profiling Report | PASS | `reports/raw_profile.md` 与 `reports/raw_profile.json` 均存在；JSON 含 27 列画像和 12 条异常样例 | 无 |

### Stage 06 评价

Profile 确实读取完整 Snapshot，而不是 accidental sample：`src/profile.py:77-94` 读取 `data/raw/.../restaurant_inspections.csv` 并严格匹配 27 列；报告记录与 Snapshot 相同的 SHA-256。

现有统计正确区分 missing 和 invalid。例如 Score missing 为 17,452，非数值为 0；日期 parsing failure 也单独统计。报告还明确说明 Score 分布是 Raw 行级分布，不能当作独立 Inspection 分布，见 `reports/raw_profile.md:140-158`。

---

# Part 3 — Technical Audit Findings

## F-01 — Complete Snapshot 发布与 latest 选择没有 fail closed

- Severity：High
- Priority：P0
- 类型：Confirmed design defect；触发条件是异常中断或目录中存在无 metadata 的正式 CSV

### Problem

CSV 在 metadata 写入之前被重命名为正式文件。若进程在两步之间被强制终止，目录会留下已验证但缺少 provenance sidecar 的 CSV。`find_latest_snapshot()` 只根据 CSV 路径排序，`profile_snapshot()` 又允许 metadata 不存在，因此下游会接受 provenance 不完整的 Snapshot。

### Evidence

- `src/extract.py:251-281`：先 `temporary_csv.rename(final_csv)`，后写 `snapshot_metadata.json`。
- `src/profile.py:77-81`：latest 只 glob `restaurant_inspections.csv`。
- `src/profile.py:213-220`：metadata 不存在时使用空字典。
- `src/profile.py:466-479`：Hash/size match 只是输出 `None/False`，不会阻止 Profile。
- 本审计在 `/tmp` 创建一个较新的无 metadata CSV 和一个较旧 complete snapshot；函数实际选择了较新的无 metadata CSV。
- `tests/test_profile.py:87-91` 也证明 Profile 对无 metadata fixture 正常运行。

### Impact

当前正式 Snapshot 没有该问题，其 metadata 与 Hash 完整。但是统一 Pipeline 使用 `latest` 后，异常目录可能被当作正式输入，破坏 provenance 和可重复性。

### Recommendation

采用简单的 complete snapshot contract：只有 CSV、metadata 和完成标志同时存在，且 metadata 中 Hash、size、row count、schema 全部匹配，目录才可被 latest 发现。可以先在 `.incomplete` 目录完成全部写入，再原子重命名整个目录。

### Verification

新增测试：较新的 incomplete 目录必须被忽略或触发明确错误；metadata 缺失、Hash 错误、size 错误、row count 错误都必须 fail closed。

## F-02 — Inspection 候选键验证存在于人的推理中，但没有固化为 artifact

- Severity：High
- Priority：P0
- 类型：Missing Week 2 prerequisite，不是已确认的数据错误

### Problem

当前 Profile 只统计 `CAMIS + INSPECTION DATE + INSPECTION TYPE` 的多行组和多个 violation code，未检查同一候选组内 Inspection-level 属性是否冲突。

### Evidence

- `src/profile.py:368-390` 只计算 group rows 和 distinct violation codes。
- `docs/data_semantics.md:24-25,42` 正确地将业务键标为未完成验证。
- `reports/stage06_completion_report.md:106-108` 也将验证留给 Stage 07。
- 本审计独立 SQL 结果：92,767 个候选 Inspection 组；73,097 个为多行组；`ACTION`、`SCORE`、`GRADE`、`GRADE DATE` 的 non-null value 和 null-state 组内冲突均为 0。

### Impact

当前快照支持该组合成为 Inspection natural-key candidate，但如果不把验证固化，Transform 可能错误聚合未来出现冲突的 Snapshot，也无法向 reviewer 解释为何多行可合并成一场 Inspection。

### Recommendation

在 Stage 07 写出 functional-dependency checks，并保存 key conflict report。数据库仍建议使用 surrogate `inspection_id`，同时对 `(snapshot_id, camis, inspection_date, inspection_type)` 建立唯一约束或验证规则；若未来冲突，不强制合并，而是 quarantine/report。

### Verification

自动测试构造同一候选键但两个 Score 或 Action 的记录，Pipeline 必须报告 conflict，而不是任意选择一个值。

## F-03 — Null violation 和 exact duplicate 的 clean-table 规则尚未决定

- Severity：High
- Priority：P0
- 类型：Confirmed incomplete specification

### Problem

`VIOLATION CODE` 为空并不只有“无违规检查”一种原因；完全重复行也不能在没有规则时直接丢弃或重复计数。当前文档识别了问题，但没有给出完整 Transform contract。

### Evidence

- `docs/data_semantics.md:67-79` 说明 null code 存在多种 Action。
- `reports/raw_profile.md:197-209` 报告 225 条完全重复冗余，并明确延后决定。
- 本审计独立 SQL：
  - 7,052 条 null-code Raw 行 = 3,977 条 placeholder + 3,075 条有效 Inspection 行。
  - 3,075 个有效 null-code Inspection 中，2,764 条是明确 no-violation；其余为 303 re-opened、5 cited-but-code-missing、2 closed-but-code-missing、1 re-closed。
  - 89,692 个候选 Inspection 含 code；3,075 个候选 Inspection 不含 code；没有一个候选组同时含 null-code 和 coded rows。
  - 287,655 条 coded Raw rows 对应 287,430 个 `(inspection candidate + violation code)`，差额正好是 225 条 exact duplicate surplus。

### Impact

简单 `dropna(violation_code)` 会把合法 Inspection 从 inspection table 中删除；简单保留全部 coded rows 又会让 violation count 至少多 225。对 re-opened 等 Action 统一标记为“no violations”也会篡改业务含义。

### Recommendation

建立 rule matrix：placeholder 只生成 Restaurant；所有真实日期候选组生成 Inspection；只有 code 非空才生成 Violation；null-code Inspection 按 Action 设置明确状态；exact duplicate 在 Raw/Staging 保留并带 lineage，在 analytical violations 中采用明确的 canonical/duplicate flag 策略并记录 225 条 reconciliation。

### Verification

转换报告必须对账到：31,422 Restaurants、92,767 candidate Inspections、3,977 placeholder Restaurants、287,655 coded source rows、3,075 null-code Inspection rows和 225 exact duplicate surplus；任何差异都要有 reason code。

## F-04 — Profile 缺少几项直接影响 Schema 的 cross-field validation

- Severity：Medium
- Priority：P1
- 类型：Confirmed coverage gap；现有计算本身未发现错误

### Problem

Profile 能回答基础缺失率和频率，但不能完整回答 key consistency、enum drift、Score 高值和地理字段相互一致性。

### Evidence

- `src/profile.py:449-457` 只输出 Violation Code Top 20、Inspection Type Top 30、Grade/Borough/Critical；未输出 ACTION，且实际 Inspection Type 有 36 个。
- `docs/data_dictionary.md:193-200` 原计划要求比较实际 Inspection Type、验证 ACTION/Grade/Critical 和地理一致性；尚未全部进入 Profile。
- Score 报告最大值 214，但没有高值数量或样例，见 `reports/raw_profile.md:140-158`。
- Profile 统计 Location missing，但未比较 WKT 与 Latitude/Longitude，见 `src/profile.py:396-447`。
- 本审计独立 SQL 补充发现：Score > 100 有 2,046 个 Raw rows、185 个候选 Inspection；无 fractional score；289,974 个非空 Location 均可解析，和经纬度不一致为 0；31,422 个 CAMIS 的主要 Restaurant 属性组内冲突均为 0。

### Impact

当前结果不会直接造成错误，但 Week 2 如果没有这些 checks，可能无法识别未来 enum/schema drift 或不一致的 Inspection-level 属性。

### Recommendation

将这些查询加入 machine-readable Profile 或 Stage 07 key report；所有 enum 输出完整值集，不只输出 Top N。高 Score 只标记为 review，不要未经业务依据删除。

### Verification

加入 synthetic conflict fixtures，并对当前 Snapshot 保存预期结果；未来 Snapshot 若出现新增 enum 或组内冲突，报告必须显式变化。

## F-05 — CSV 结构校验失败不会在同一次 Extract 中重试

- Severity：Medium
- Priority：P1
- 类型：Confirmed reliability gap；不会静默发布坏数据

### Problem

下载重试只覆盖 HTTP、I/O 和空文件。Header、行宽和 source count 校验在重试函数返回后执行；如果服务端临时返回非空但结构错误的内容，本次命令直接失败并删除目录，而不是重新下载。

### Evidence

- `src/extract.py:100-153` 是文件下载重试边界。
- `src/extract.py:227-249` 在该边界之外调用 `validate_csv()` 和 count match。
- `src/extract.py:296-298` 最终会清理整个新目录，因此安全性正确，availability 较弱。
- `tests/test_extract.py:127-153` 验证错误 Header 和 count mismatch 会失败，但没有验证它们触发新下载尝试。

### Impact

不会产生静默数据损坏，但一次瞬时坏响应会要求人工重跑，降低无人值守 Pipeline 的可靠性。

### Recommendation

把“下载 + CSV validate”放入同一个 whole-attempt retry；source count mismatch 是否重试可单独限制，避免数据持续变化时无意义重试。

### Verification

Mock 第一次返回错误 Header、第二次返回合法 CSV，预期一次命令成功且 call count 为 2。

## F-06 — Source count equality 不是事务级 completeness 证明

- Severity：Medium
- Priority：P1
- 类型：Known external-source limitation

### Problem

下载前后 count 相等，只证明数量没变；源端可能在不改变总行数的情况下替换内容。Socrata CSV export 也没有在本地 metadata 中记录 ETag、Last-Modified 或 source metadata revision。

### Evidence

- `src/extract.py:220-249` 只比较 before/after count。
- `snapshot_metadata.json:45-48` 记录 count 是否变化，但没有 HTTP revision headers。
- `docs/extract_strategy.md:13-16` 已正确说明 daily update 和分页风险。
- 当前实际文件仍具有强证据：两次下载被阶段报告记录为相同 SHA-256，见 `reports/stage05_completion_report.md:66-76`。

### Impact

对当前实习规模不是阻断项，但报告不应声称获得数据库事务意义上的完全一致快照。

### Recommendation

继续使用单次 CSV；metadata 增加可获得的 response headers、API metadata `rowsUpdatedAt/viewLastModified` 和 Raw `RECORD DATE` 范围。文档明确 completeness guarantee 的边界。

### Verification

Metadata schema test 验证这些 provenance 字段存在；不要求它们证明不可获得的事务隔离。

## F-07 — “另一开发者可复现”尚未在 clean environment 中验证

- Severity：Medium
- Priority：P1
- 类型：Unverified operational claim；当前环境实际可运行

### Problem

README、lock 和测试齐全，但本次审计只验证已有 `.venv`。没有 CI 或保存的 fresh-install evidence。

### Evidence

- `README.md:96-122` 提供安装与验证步骤。
- `requirements-lock.txt:1-26` 与当前 `pip freeze` 一致，`pip check` 通过。
- `.pre-commit-config.yaml:6,11` 假设仓库根目录存在 `.venv/bin/python`。
- 本次实际执行：smoke passed、20 tests passed、Ruff passed。

### Impact

依赖或平台差异可能直到交接时才暴露；不过这不是当前代码错误。

### Recommendation

在 `/tmp` fresh venv 或一个最小 CI job 中安装 `requirements-lock.txt` 并执行统一 verify command。保持简单，不需要引入容器或云平台。

### Verification

保存 clean-install 命令及输出；从空环境完成 smoke、20+ tests 和 Ruff。

## 3.1 未发现的严重问题

本次审计没有发现以下问题：

- 没有发现 Raw Snapshot Hash 不匹配、行数错误或 Schema 错误。
- 没有发现把 `CAMIS` 转成数值或按 CAMIS 直接丢弃检查历史的代码。
- 没有发现对 Raw 数据执行 `dropna()` 或 destructive overwrite。
- 没有发现真实 token、Raw CSV 或 DuckDB 被 Git 跟踪。
- 没有发现 Profile 将 5,000 行样本误当作全量数据。
- 没有发现现有 Profile 的已报告核心数字与独立复算不一致。

---

# Part 4 — Data Quality Assessment

## 4.1 已实际验证的 Snapshot 信息

| 指标 | 验证结果 | 验证方式 |
|---|---:|---|
| Raw rows | 294,707 | Metadata、CSV reader/Profile、独立 DuckDB 均一致 |
| Columns | 27 | Header 与 `SOURCE_CSV_COLUMNS` 一致 |
| File size | 144,626,185 bytes | Filesystem 与 metadata 一致 |
| SHA-256 | `8fcbf901a073697adc87fe4802f11537e12ec19f74962df92949c90baa09c493` | 本次重新执行 `shasum -a 256` |
| Distinct CAMIS | 31,422 | Profile 与独立 SQL |
| Candidate Inspections | 92,767 | 本审计独立 SQL；排除 1900，要求 CAMIS/date/type 非空 |
| Candidate Inspections with coded violations | 89,692 | 本审计独立 SQL |
| Valid Inspections with null violation code | 3,075 | 本审计独立 SQL |
| Placeholder rows/CAMIS | 3,977 / 3,977 | Stage 03 API check 与独立 SQL |
| Coded Raw rows | 287,655 | 本审计独立 SQL |
| Distinct candidate-inspection + violation-code pairs | 287,430 | 本审计独立 SQL |
| Exact duplicate surplus | 225 | Profile 与独立 SQL |

## 4.2 Missing、invalid 和 special value

| 字段/问题 | 已验证结果 | 解释 |
|---|---:|---|
| CAMIS missing | 0 | 当前快照可作为 Restaurant identifier |
| CAMIS format | 全部 8 位数字字符串 | 与旧字典“10-digit integer”措辞不一致；保持 VARCHAR 正确 |
| `INSPECTION DATE = 1900-01-01` | 3,977 | 尚未检查；不是历史 Inspection |
| Inspection/Grade/Record date parse failure | 0 / 0 / 0 | 只针对非空值，格式 `%m/%d/%Y` |
| Future Inspection/Grade date | 0 / 0 | 相对最大 Record Date 验证 |
| Violation code missing | 7,052 | 包括 placeholder、no-violation、re-opened 和少量异常 Action |
| Score missing / invalid / negative | 17,452 / 0 / 0 | missing 不等于 0 |
| Score range | 0–214 | 214 不应自动删除；需标记高值 review |
| Score > 100 | 2,046 Raw rows / 185 candidate Inspections | 本审计补充；Raw 行数受多违规重复影响 |
| Grade missing | 150,400（51.03%） | 不是所有 Inspection 都产生 Grade |
| Borough `0` | 294 Raw rows | 映射为 unknown，同时保留原值 |
| ZIP missing | 3,142 | 不自动从地址猜测 |
| ZIP outside project QA range | 129 Raw rows | 只是宽范围提示，不是权威 ZIP 判定 |
| Latitude/Longitude missing | 各 1,651 | 成对缺失 |
| Coordinate `(0,0)` | 3,082 | 保留记录，但不进入点位分析 |
| Location non-null | 289,974 | 本审计解析 WKT 成功，和经纬度 mismatch 为 0 |

## 4.3 Record granularity 与数据损失风险

Raw rows、Restaurants、Inspections 和 Violations 的数量完全不同：

```text
294,707 Raw rows
├── 3,977 not-yet-inspected placeholder rows → Restaurant only
└── 290,730 real-inspection rows
    └── 92,767 candidate Inspections
        ├── 89,692 with one or more coded rows
        └── 3,075 with no coded rows
```

因此以下操作会产生数据损失或错误计数：

- `drop_duplicates(subset=["CAMIS"])`：删除 Inspection history 和 Violation records。
- 将 Raw `COUNT(*)` 当作 Restaurant 或 Inspection 数量。
- 对 Raw Score 求和：同一 Inspection 的 Score 在多条 violation rows 上重复。
- 只保留 violation code 非空的行再生成 inspections：会丢失 3,075 个真实 Inspection。
- 将所有 null violation code 解释为“no violations”：会误分类 re-opened、closed 和 cited-but-code-missing 等状态。
- 直接保留全部 coded rows 作为 analytical violation count：会包含 225 条 exact duplicate surplus。

## 4.4 Week 2 必须明确的 cleaning decisions

1. **Snapshot strategy**：MVP 是单 Snapshot replace、按 snapshot 分区累积，还是 latest view；建议保留 `snapshot_id`，按 snapshot 幂等加载，另建 latest view。
2. **Inspection key**：当前 Snapshot 支持 `(CAMIS, INSPECTION DATE, INSPECTION TYPE)`，但仍使用 surrogate ID，并保存 conflict report。
3. **Placeholder**：生成 Restaurant，设置 `not_yet_inspected=true`，不生成真实 Inspection 或 Violation。
4. **Null violation code**：生成 Inspection，不生成 Violation；按 Action 设置 `no_violation/reopened/anomalous_missing_code` 等状态。
5. **Exact duplicates**：Raw 不变；Staging 保留 lineage 和 duplicate flag；clean analytical view 是否去除 225 条 duplicate surplus必须明确。
6. **Unknown enums**：保留 raw value，标准化列可使用 `unknown`，同时输出新值报告。
7. **Score/Grade missing**：保留 null，不填 0；Score 0 与 missing 分开。
8. **Geography**：`(0,0)` 和 missing 坐标不进入点位分析；Restaurant 本身仍保留。
9. **Lineage**：每个 clean row 至少能回溯到 `snapshot_id` 和一个稳定的 raw row reference/hash。

---

# Part 5 — Improvement Backlog

| ID | Priority | Issue | Proposed Improvement | Effort | Verification |
|---|---|---|---|---|---|
| A01 | P0 | CSV 与 metadata 不是原子 complete snapshot；latest 接受无 sidecar CSV | 引入 `.incomplete`/complete marker 或目录原子 rename；latest 验证 metadata、Hash、size、row count、schema | Medium | incomplete/missing/tampered snapshot tests 必须 fail closed |
| A02 | P0 | Inspection candidate key 尚未固化验证 | 输出 92,767 组的 functional-dependency report；定义 surrogate key 和 candidate-key constraint | Medium | 冲突 fixture 被 quarantine/report；当前 Snapshot 冲突为 0 |
| A03 | P0 | Null-code、placeholder、exact duplicate 规则和数量对账未完成 | 建立 Transform rule matrix、reason codes、lineage、duplicate flag 和 reconciliation report | Medium | 输入 294,707 行可完整对账到 Restaurant/Inspection/Violation/duplicate/quarantine |
| A04 | P1 | Profile 缺少 ACTION、完整 enum、key consistency、Restaurant attribute consistency、Location consistency、高 Score 样例 | 扩展 JSON/Markdown Profile 和 synthetic tests | Medium | 当前补充指标与本审计数字一致；新增 enum/conflict 能触发报告 |
| A05 | P1 | 非空但结构错误的 CSV 不在同一次运行中重试；provenance revision 较少 | 将 download + validate 放进 whole-attempt retry；记录 response headers、metadata revision、Record Date range | Medium | 第一次 malformed、第二次 valid 的 mock test 成功；metadata contract test 通过 |
| A06 | P1 | Clean-environment reproducibility 未验证 | 建立一个简单 `verify` 入口，并在临时 venv 或最小 CI 使用 lock 安装后运行 | Small | fresh environment 中 smoke、pytest、ruff 全通过 |
| A07 | P2 | `profile.py` 同时承担查询、序列化和 300+ 行 Markdown 拼接 | 等 Week 2 质量报告稳定后再拆分 query/report modules；现在不提前重构 | Medium | 重构前后 JSON 指标一致，测试无回归 |
| A08 | P2 | `reports/README.md` 仍写成未来时态，未列出现有产物 | 更新 reports index | Small | 文档链接可用 |

---

# Part 6 — Recommended Implementation Plan

以下顺序按依赖排列。每个任务都应独立完成、验证、提交，再进入下一项。

## Task 1 — Harden complete snapshot contract

### Objective

确保任何通过 `latest` 进入 Profile/Transform 的 Snapshot 都具有完整 provenance，并通过文件身份验证。

### Relevant files

- `src/extract.py`
- `src/profile.py`
- `tests/test_extract.py`
- `tests/test_profile.py`
- `docs/extract_strategy.md`

### Implementation steps

1. 在临时目录或 `.incomplete` 目录中下载 CSV。
2. 完成 Header、行宽、非空、source count、size 和 SHA-256 验证。
3. 写 `snapshot_metadata.json.part`，flush/close 后改名为正式 sidecar。
4. 最后原子发布整个 snapshot 目录，或写唯一 complete marker。
5. 修改 `find_latest_snapshot()`，只选择 complete snapshot。
6. Profile 开始前验证 metadata 存在，且 dataset ID、file name、size、Hash、row count、27 列均匹配；不匹配直接失败。

### Expected output

一个明确的 `CompleteSnapshot` 输入契约，不再以“找到 CSV 文件”代表“找到可用 Snapshot”。

### Definition of Done

- 无 metadata、Hash mismatch、size mismatch、row count mismatch、残留 `.part` 均不会进入下游。
- 当前正式 Snapshot 仍能正常通过。
- 新增 crash/incomplete tests 通过。

### Dependencies

无；这是所有 Week 2 输入的前置条件。

## Task 2 — Finalize snapshot strategy and Inspection key

### Objective

在写 Transform 之前明确单/多 Snapshot 语义、Inspection grain、candidate key 和 surrogate key。

### Relevant files

- 新建 `docs/schema.md`
- 可扩展 `src/profile.py`，或新建只读 `src/model_analysis.py`
- 新建对应 tests

### Implementation steps

1. MVP 选择按 `snapshot_id` 幂等加载，并提供 latest snapshot view。
2. 保存本次 candidate-key 统计：92,767 groups，组内 Inspection 属性冲突 0。
3. 明确 `(snapshot_id, camis, inspection_date, inspection_type)` 是当前 Snapshot 的 candidate uniqueness rule。
4. 设计 surrogate `inspection_id`；不要把 DataFrame index 当主键。
5. 冲突时输出 conflict table，不用 `first()` 静默选择。
6. 绘制 Restaurant → Inspection → Violation ERD，并标出 placeholder 不生成 Inspection。

### Expected output

`docs/schema.md`、ERD、key validation report 和 conflict test。

### Definition of Done

- 能解释为什么候选组合在当前 Snapshot 可用、为什么仍保留 surrogate key。
- 人工构造的同键不同 Score/Action 记录不会被静默合并。
- Schema 明确所有主键、外键、unique rules 和 snapshot 字段。

### Dependencies

Task 1。

## Task 3 — Define Transform rule matrix and reconciliation contract

### Objective

在实现清洗前，把每类 Raw row 到三张表的去向写成可执行规则。

### Relevant files

- 新建 `docs/transform_rules.md`
- 后续 `src/transform.py`
- 后续 `tests/test_transform.py`

### Implementation steps

1. 为 placeholder、coded violation、explicit no-violation、re-opened、cited-but-code-missing、exact duplicate 定义 rule 和 reason code。
2. 为每个 staging row 添加 `snapshot_id`、raw lineage、parse flags、duplicate flag。
3. 规定 Restaurant 属性冲突处理：当前无冲突；未来冲突必须报告，不能任意 `drop_duplicates(CAMIS)`。
4. 规定 clean violation 的 canonical duplicate policy。
5. 定义输入/输出数量守恒公式和 quarantine 结构。

### Expected output

一张 rule matrix、明确的 row-level lineage 和 reconciliation specification。

### Definition of Done

- 294,707 个输入行全部能归入 documented path。
- 3,977 placeholder 不生成 Inspection。
- 3,075 null-code real inspections 保留，且不生成 fake violation。
- 225 duplicate surplus 有明确、可审计的处置。

### Dependencies

Task 2。

## Task 4 — Extend Profile and model validation checks

### Objective

把本次审计临时执行的关键 SQL 变成可重复 artifact，降低未来 Snapshot drift 风险。

### Relevant files

- `src/profile.py`
- `tests/test_profile.py`
- `reports/raw_profile.json`
- `reports/raw_profile.md`
- `docs/data_dictionary.md`

### Implementation steps

1. 输出完整 ACTION、Grade、Critical Flag、Borough 和全部 Inspection Type 值。
2. 增加 candidate key 的 ACTION/SCORE/GRADE/GRADE DATE consistency。
3. 增加每 CAMIS Restaurant 属性 consistency。
4. 增加 violation code/description presence consistency。
5. 增加 Location WKT 与 Latitude/Longitude consistency。
6. 增加 Score >100 等 review-only 指标和样例，不将阈值当作删除规则。
7. 将 expected enum 与新增/未知值分开输出。

### Expected output

扩展后的 machine-readable quality metrics 和异常样例。

### Definition of Done

- 当前 Snapshot 的 candidate-key conflict = 0、Restaurant attribute conflict = 0、Location mismatch = 0。
- 新增冲突 fixture 会产生非零报告。
- 不使用 Top N 掩盖未知 enum。

### Dependencies

Task 2 的 grain 定义。

## Task 5 — Strengthen extraction retry and provenance

### Objective

在不引入复杂基础设施的情况下，提高无人值守 Extract 的可靠性和可解释性。

### Relevant files

- `src/extract.py`
- `tests/test_extract.py`
- `docs/extract_strategy.md`

### Implementation steps

1. 把下载和 CSV structure validation 合并为一次 whole-file attempt。
2. 第一次 Header/row-width 错误时清理 `.part` 并重试。
3. 保存可获得的 ETag、Last-Modified、Content-Length、API `rowsUpdatedAt/viewLastModified`。
4. 保存 Raw `RECORD DATE` min/max 或唯一值摘要。
5. 文档明确 before/after count 的保证边界。

### Expected output

更完整的 snapshot metadata 和 transient malformed-response recovery。

### Definition of Done

- malformed-then-valid mock 通过。
- 持续 malformed 最终失败且无残留 complete snapshot。
- provenance fields 有 schema test。

### Dependencies

Task 1 的 complete snapshot contract。

## Task 6 — Verify a clean development environment

### Objective

把“当前机器能运行”提升为“另一位开发者按文档可复现”。

### Relevant files

- `README.md`
- 可新增 `Makefile` 或一个简单 verify script
- 可选最小 CI workflow

### Implementation steps

1. 在临时目录建立全新 venv。
2. 使用 `requirements-lock.txt` 安装。
3. 运行 smoke、pytest、ruff check、ruff format check。
4. 将统一命令写入 README。

### Expected output

一个可复制的 `verify` 命令和 fresh-install 证据。

### Definition of Done

全新环境不依赖已有 `.venv` 或个人路径即可通过全部检查。

### Dependencies

可与 Task 4/5 并行，但应在 Week 2 交付前完成。

---

# Part 7 — Week 2 Readiness Assessment

## 7.1 逐项回答

### 1. Raw dataset 是否足够可靠？

是，针对显式 Snapshot `20261104T160158Z`。Hash、size、row count、Header、source count 和 Profile 均一致。建议 Week 2 在 Task 1 完成前显式传入该 Snapshot，不使用未经加强的 `latest`。

### 2. Data Dictionary 是否足够完整？

基本足够。27 个用户字段、Socrata 类型、业务含义、special values 和 4 个 computed fields 均有记录。需要补充 current-snapshot Restaurant 属性语义和完整 enum drift 结果。

### 3. Data types 和 identifiers 是否理解正确？

是。CAMIS、ZIP 和地理编码被当作字符串；日期和 Score 计划显式转换；DBA 没有被当作 key。需要在 Schema 中补充 surrogate inspection/violation identifiers。

### 4. 重要 Data Quality 问题是否记录？

核心问题已记录：placeholder、null violation、duplicate、Score、Grade、Borough、ZIP 和坐标。仍需补 cross-field consistency 和高 Score review 指标。

### 5. Extract 是否可复用？

是，现有 CLI、timeout、retry、schema validation、count 和 Hash 均可复用。complete snapshot publication 和 validation retry 需要增强。

### 6. Schema 设计前必须做哪些技术决策？

- 单 Snapshot 与多 Snapshot 查询策略。
- Inspection candidate key、surrogate key 和冲突策略。
- Violation identity、exact duplicate 和 raw lineage。
- placeholder 与各类 null-code Action 的映射。
- Restaurant 当前属性的选择与未来冲突策略。
- unknown enum、quarantine、quality flags 和 row reconciliation。

### 7. 哪些 Week 1 问题会在 Week 2 造成错误？

- 无 metadata Snapshot 被 latest 接受，会破坏 provenance。
- 未验证/未约束的 Inspection key 会造成误合并。
- 过滤 null violation code 会丢失 3,075 个真实 Inspection。
- 不处理 exact duplicate 会使 coded violation count 至少多 225。
- 用 Raw 行级 Score 分布做 Inspection 统计会产生 violation-count weighting。
- 把 `(0,0)` 或 Borough `0` 当作真实地理值会污染地图和区域 KPI。

## 7.2 Readiness decision

**READY WITH CONDITIONS**

可以立即开始 Stage 07 的只读 Data Modeling 和 key analysis；在写 Stage 08 Transform 或让统一 Pipeline 使用 `latest` 之前，必须完成：

1. Complete snapshot contract。
2. Inspection key + surrogate key 决策及 conflict validation。
3. Null-code、placeholder、exact duplicate、lineage 和 reconciliation rule matrix。

---

# Part 8 — What I Should Learn

## 8.1 已表现出理解的概念

### Raw grain 与 analytical grain

你已经能区分 Raw citation、Restaurant、Inspection 和 Violation，并知道 `COUNT(*)` 不能直接代表餐厅数或检查数。实际证据是 `docs/data_semantics.md:16-28,81-99` 和 Profile 中对 repeated candidate groups 的处理。

小练习：用一张纸写出同一 CAMIS 两次 Inspection、其中一次三条 Violation、另一次无违规时，Raw 和三张业务表各有多少行。

### Identifier 与 measure 的区别

CAMIS、ZIP、BBL 等虽由数字字符组成，但属于 identifier，不应参与数值计算。ADR 已正确记录，见 `docs/decisions/0001-camis-as-string.md:15-36`。

小练习：构造 `00123`，分别以 integer 和 VARCHAR 写入 DuckDB，解释 join 与展示的差异。

### Immutable Raw 与 provenance

你已经使用 timestamp 目录、Hash、size、source count 和 metadata，并拒绝覆盖已有目录。

小练习：手动修改一个临时 CSV 字节，重新计算 Hash，观察为何 row count 相同仍不代表文件相同。

### Missing 不等于 invalid

你正确区分 Score missing、parse failure、0，以及 `Not Applicable`、placeholder 和 no-violation 等业务状态。

小练习：建立一个 8 行 fixture，分别包含 null、空字符串、0、非法数字、placeholder 和 valid value，写出期望分类。

## 8.2 已使用但可能需要更深入理解的概念

### Atomicity 与 crash consistency

当前代码实现了 `.part` 文件和原子 rename，但 CSV 与 metadata 仍不是一个事务。文件级 atomic rename 不自动等于多文件发布原子性。

实践练习：在临时目录模拟四个中断点——下载中、验证后、CSV rename 后、metadata 后；为每个状态写出 latest 应该如何处理。

### Candidate key、functional dependency 与 surrogate key

你已经知道不能未经验证使用 `CAMIS + date`，但还需要把“组内属性一致”理解成 functional dependency：candidate key 应决定 Action、Score、Grade 等 Inspection 属性。

实践练习：写 SQL 找出同一 `(camis, date, type)` 下 `COUNT(DISTINCT score) > 1` 的组，再加入一条冲突 fixture 验证查询。

### Snapshot consistency 与 completeness

before/after count 和相同 Hash 是强证据，但不是源数据库 snapshot isolation。公共 API 的一致性保证需要诚实界定。

实践练习：设计一个数据源在下载期间“删除一行并新增一行”的例子，使前后 count 相同但内容不同。

### Row-level 与 entity-level statistics

Profile 已说明 Raw Score 分布会被多违规 Inspection 重复加权。后续 KPI 必须先确定分析 unit。

实践练习：比较 Raw 行级平均 Score 与先聚合到 Inspection 后的平均 Score，解释差异来源。

## 8.3 下一步需要学习的概念

### Relational modeling 和 grain contract

与本项目直接相关，因为 Week 2 要把一张反规范化 citation 表拆成三张实体表。

实践练习：为三张表写出一句 grain statement、主键、外键、nullable fields 和一条禁止出现的状态；再用 SQL constraint 或 validation query 表达。

### ETL reconciliation 与 data lineage

Transform 不是只得到输出，而是要解释每条输入去了哪里。placeholder、no-violation、duplicate 和 quarantine 都必须可对账。

实践练习：为 10 行 toy Raw data 生成 reconciliation 表，列出 `input_rows`、`restaurant_rows`、`inspection_rows`、`violation_rows`、`duplicate_rows`、`quarantine_rows` 和 reason codes。

### Idempotent Load 和 database transaction

同一 Snapshot 重跑不能重复插入。DuckDB transaction、unique constraints、按 snapshot replace/merge 是 Week 2 的核心。

实践练习：向测试数据库加载同一小 Snapshot 两次，断言三张表行数、主键和 run metadata 完全不变。

### Slowly changing source 与 snapshot modeling

官方数据每天更新、只保留 active 餐厅和有限历史；同一 Inspection 可能因 adjudication 改变。需要区分“当前状态表”和“历史 Snapshot 表”。

实践练习：构造两个 snapshot，同一 Inspection 的 Score 从 20 变为 18，分别设计 latest-only 和 snapshot-history 查询。

### Data quality assertions 的 severity

不是所有异常都应阻止 Pipeline。Hash mismatch 和主键冲突应 fail；Borough `0`、高 Score、旧日期通常应 warning/report。

实践练习：把现有质量规则分成 `ERROR`、`WARNING`、`INFO`，并说明每一类是否允许 Load。

---

# 实际执行的验证

本审计实际执行了以下非破坏性检查：

- `python -m src.smoke_test`：通过。
- `pytest`：20 passed。
- `ruff check .`：通过。
- `ruff format --check .`：28 files already formatted。
- `pip check`：No broken requirements found。
- `shasum -a 256`：与 metadata 一致。
- CSV 行数检查：294,708 个物理文本行，等于 Header + 294,707 data rows。
- Git ignore 检查：Raw Snapshot、metadata、`.venv` 和 `.env` 均被排除；Git 只跟踪 `.gitkeep` 和 `data/README.md`。
- 保存样本复核：100 + offset-100 与 200 行结果逐对象相同；重复第一页相同；两页零重叠。
- 独立 DuckDB SQL：复算 candidate Inspection、null-code semantics、exact duplicates、group consistency、Restaurant attribute consistency、Score edge cases、Location consistency 和 ZIP 异常。
- 官方资料核对：实时读取 NYC Open Data [dataset metadata](https://data.cityofnewyork.us/api/views/43nn-pn8j)，其描述与本地 `docs/reference/43nn-pn8j_metadata_2026-11-04.json`、当前 294,707 行及主要字段统计一致。

本审计没有执行：

- 新的大型数据下载。
- 对现有 Raw 或 report 的覆盖。
- 全新 venv 的网络安装。
- Transform、Load 或 DuckDB 业务表测试，因为这些 Stage 尚未实现。

---

# Top Five Highest-Priority Next Actions

请严格按以下顺序执行：

1. **修复 complete snapshot publication 与 latest validation**：无完整 metadata/Hash/row-count contract 的目录不得进入下游。
2. **完成 Inspection grain、candidate key、surrogate key 和 conflict report**：把本次 92,767 组、0 个组内属性冲突的结果固化为测试和 Schema 决策。
3. **完成 Transform rule matrix 与数量 reconciliation**：明确 3,977 placeholder、3,075 valid null-code inspections、287,655 coded rows 和 225 duplicate surplus 的去向。
4. **扩展 Profile 的 cross-field 和完整 enum validation**：加入 ACTION、全部 Inspection Type、group consistency、Restaurant attribute consistency、Location consistency 和高 Score review。
5. **加强 Extract retry/provenance 并完成 clean-environment verification**：结构错误响应可重试，metadata 记录 source revision，在全新 venv 中跑通统一 verify 命令。
