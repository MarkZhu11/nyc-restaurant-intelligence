# Project 3 Mentor Meeting: 1-Hour Crash Course

**项目：** NYC Restaurant Intelligence and Business Analytics Platform  
**准备日期：** 2026-11-12  
**Meeting：** 2026-11-13  
**目标：** 60 分钟后，你不需要会背代码，但要能讲清楚项目解决什么问题、数据怎样流动、结果为什么可信、目前有什么限制，以及下一步做什么。

> 最重要的原则：不要假装自己逐行手写了全部代码。可以诚实地说你大量使用了 AI coding agent 来加速实现，但你能够解释架构、关键决策、验证方法、结果与风险。

## 0. 当前真实状态

- 2026-11-12 重新运行 `make verify`：65 tests passed，Ruff lint 和 format 全部通过。
- 2026-11-12 对 Supabase 做了只读检查：连接成功；core 表数量正确；RLS 全部开启；client privileges 为 0；orphan inspections 和 violations 都是 0。
- Core snapshot：`20261104T160158Z`。
- Full enrichment：`20261110T031004Z`，状态 `full_analytics_ready`。
- Stage 12 enrichment 已发布到 Supabase，但当前 Stage 12 代码、迁移和报告仍是本地未提交改动；当前 Git 分支与远端仍停在 commit `176c1d8`。

Meeting 前需要决定：把 Stage 12 整理成 commit 并 push，或者明确告诉 mentor 这是当前 local working branch 的最新结果。不要把“数据库已发布”说成“GitHub 已经包含全部 enrichment 代码”。

## 1. 60 分钟学习安排

| 时间 | 学习内容 | 你必须达到的结果 |
|---|---|---|
| 0-5 分钟 | 一句话、30 秒介绍、关键数字 | 能回答“这个项目是做什么的？” |
| 5-15 分钟 | Raw grain 和三张核心表 | 能解释为什么不能直接在 raw data 上 `COUNT(*)` |
| 15-30 分钟 | Core pipeline | 能从 Extract 讲到 Validate 和 Supabase |
| 30-40 分钟 | NTA、ACS、Dining Out enrichment | 能解释三个外部数据集怎样连接 |
| 40-50 分钟 | 结果、限制、安全 | 能解释结果为什么可信、哪些结论不能下 |
| 50-60 分钟 | 英文汇报稿、Q&A、演示顺序 | 能完整练习一次 8-10 分钟汇报 |

如果只剩 20 分钟，优先读：第 2、3、5、7、9、12 节。

## 2. 先建立项目心智模型

### 一句话版本

I built a reproducible data pipeline that converts NYC restaurant inspection records into validated restaurant, inspection, and violation entities, enriches them with neighborhood, Census, and outdoor dining data, and publishes versioned analytical tables to Supabase.

中文意思：我把 NYC 餐厅检查的原始记录转换成粒度正确、可验证、可追溯的数据表，再连接社区、人口和户外餐饮数据，最后把版本化分析结果发布到 Supabase。

### 30 秒版本

The raw NYC inspection dataset is not analysis-ready because one inspection can produce many violation rows. I first separated the data into restaurants, inspections, and violations, then added immutable snapshots, lineage, validation, and idempotent loading. After the core pipeline was stable, I enriched restaurants with 2020 NTA geography, 2024 ACS demographics, and Dining Out licenses. The current output is a 262-row neighborhood KPI mart published to Supabase.

### 整体数据流

```text
NYC Open Data
  -> immutable raw CSV + metadata + SHA-256
  -> profile and semantic checks
  -> typed Parquet: restaurants / inspections / violations
  -> DuckDB transactional load
  -> independent validation and lineage review
  -> Supabase PostgreSQL publication

NTA boundaries + tract crosswalk + ACS + Dining Out
  -> spatial bridge + demographic facts + auditable matches
  -> 262-row NTA KPI mart
  -> Supabase enrichment publication
```

### 你要理解的三个层次

1. **Core entities：** 餐厅、检查事件、违规引用。
2. **Enrichment：** 餐厅属于哪个 NTA、该区域人口特征、是否有 Dining Out license。
3. **Serving result：** 每个 NTA 一行的 KPI mart，供 Dashboard 或分析使用。

## 3. 最关键概念：Raw 一行到底是什么

Raw dataset 的一行通常是一条 violation citation。假设一家餐厅在一次检查中发现 19 个违规：

```text
1 restaurant
1 inspection
19 violations
19 raw rows
```

所以 raw `COUNT(*)` 既不是餐厅数，也不是检查数。若直接统计 raw rows，违规多的餐厅会被重复计算。

### 三张核心表

| 表 | 粒度 | 主要键 | 作用 |
|---|---|---|---|
| `restaurants` | 每个 snapshot 中每个 CAMIS 一行 | `snapshot_id + camis` | 餐厅主体 |
| `inspections` | 每次真实检查事件一行 | deterministic `inspection_id` | 检查日期、类型、分数、等级 |
| `violations` | 每项 canonical violation 一行 | deterministic `violation_id` | 违规代码、说明、critical flag |

### 必须会解释的特殊记录

- `CAMIS`：官方餐厅标识，应作为字符串，不是数值指标。
- `DBA`：餐厅名称，可能变化或重复，不能作为主键。
- `1900-01-01`：尚未检查的 placeholder，不是真实 inspection。
- null violation code：可能表示无违规、尚未检查、重开或数据异常，不能简单删行。
- exact duplicate：保留证据并通过 `source_row_count` 对账，不是静默丢弃。

### 术语速记

- **Grain：** 一行代表什么。
- **Snapshot：** 某一时间固定下来的完整源数据版本。
- **Lineage：** clean row 能追溯到哪些 raw rows。
- **Hash：** 文件或记录的数字指纹，用来发现内容变化。
- **Idempotent：** 相同输入重复运行，不会重复插入或改变结果。
- **Transaction：** 一组数据库写入要么全部成功，要么全部回滚。
- **Orphan：** child row 找不到对应 parent row。
- **Mart：** 面向分析使用的整理后数据表。

## 4. Core pipeline 大体怎么做

### Step 1 - Setup

配置 Git/GitHub、Python virtual environment、固定依赖、pytest、Ruff、pre-commit、Makefile、Supabase CLI 和 migrations。Secrets 放在被 Git 忽略的 `.env`，不会提交到仓库。

### Step 2 - Understand and sample

阅读官方 metadata 和 data dictionary，抽取 100 与 5,000 行样本，确认字段、分页、null、日期和特殊值。目的不是用样本做最终分析，而是理解 source contract。

### Step 3 - Immutable extract

正式下载前后都检查 source count 和 revision。文件先写入 `.incomplete` 目录，再检查：

- 27 列 header；
- row count；
- file size；
- SHA-256；
- 下载前后 source 是否一致。

全部通过后才 atomic rename 为正式 snapshot。结果是 294,707 行的不可变快照。

### Step 4 - Profile

统计 null、distinct、unknown enums、日期、坐标、ZIP、duplicate、key conflict 和 cross-field relationships。Profile 的重点不是“清理得越少越好”，而是把每种风险量化并记录处置规则。

### Step 5 - Transform

安全解析日期、数字和坐标，生成 typed Parquet。用经过验证的 business keys 和 SHA-256 生成 deterministic IDs，并保存 source row hash、duplicate ordinal、source row count、quality issues、quarantine、manifest 和 reconciliation。

结果：

- 31,422 restaurants；
- 92,767 inspections；
- 287,430 canonical violations；
- 225 条 exact-duplicate surplus 被显式对账；
- ERROR = 0，quarantine = 0。

### Step 6 - DuckDB load

DuckDB 是本地 analytical system of record。Load 前重新验证 manifest、hash、row count 和 reconciliation；三张表与 `loaded_snapshots` marker 在一个 transaction 中写入。相同 snapshot 再运行时只验证，不重复插入。

### Step 7 - Independent validation

Validation 不直接相信 Transform 自己的输出，而是从 raw 和 DuckDB 重新计算：

- primary/candidate keys；
- foreign keys；
- row counts；
- placeholder 和 null-code semantics；
- raw-to-clean reconciliation；
- deterministic fingerprints；
- 6 家真实餐厅的 lineage review。

最终 37/37 independent checks PASS。

## 5. 为什么同时使用 DuckDB 和 Supabase

### DuckDB 的角色

- 本地快速做数据转换和分析；
- 直接读写 Parquet；
- 适合批处理、验证和 clean-room reproduction；
- 不需要把未验证的中间数据放到远端。

### Supabase 的角色

- 托管 PostgreSQL publication target；
- 为未来 Dashboard/API 提供远端数据；
- 保存版本化、已经验证的 mart；
- 不替代本地 transformation 和 lineage。

### 发布怎么保证安全

1. Publisher 重新验证本地 artifacts。
2. 使用 PostgreSQL `COPY`，按 parent-to-child 顺序写入。
3. 全部写入和 integrity checks 在一个 transaction 中完成。
4. 最后写 `loaded_snapshots` 或 `loaded_enrichments` commit marker。
5. 相同版本已存在时，只做 verification，返回 `already_published=true`。
6. 所有 public tables 启用 RLS。
7. `anon` 和 `authenticated` 当前没有 table grants，也没有开放 policy。
8. Service-role、数据库密码和完整连接字符串不会进入前端或 Git。

### 2026-11-12 远端只读核对

- PostgreSQL 17.11；
- restaurants 31,422；
- inspections 92,767；
- violations 287,430；
- core tables RLS 全部开启；
- schema columns、constraints 和 required indexes 匹配；
- client privileges = 0；
- orphan inspections = 0；
- orphan violations = 0。

## 6. Stage 12 enrichment 怎么做

### 6.1 NTA geography

NTA 是 NYC 的 Neighborhood Tabulation Area，用于稳定地做社区层统计。DOHMH source 自带的 NTA 可能属于旧版本，所以没有直接连接，而是：

1. 获取 262 个 2020 NTA polygons；
2. 使用每家餐厅的 longitude/latitude；
3. 执行 point-in-polygon；
4. 保存 `matched`、`ambiguous_boundary`、`unmatched`、`missing_coordinate` 和 `invalid_coordinate`。

结果：30,612 家餐厅有有效坐标，30,601 家获得 NTA assignment，覆盖率 99.9641%。其中 26 条是 boundary ambiguous，11 条有效坐标未匹配。没有静默丢弃。

### 6.2 ACS demographics

ACS 是 American Community Survey。这里使用 2024 ACS 5-year tract estimates，因为 tract 可以通过官方 crosswalk 连接到 NTA。

步骤：

1. 用 Census API key 获取五个 NYC counties；
2. 保留 11 位 tract GEOID 为 text；
3. 通过 2,327 行 tract-to-NTA crosswalk 连接；
4. 对 population、poverty numerator/denominator 等 additive counts 求和；
5. margins of error 使用 root-sum-of-squares；
6. median household income 不跨 tract 相加，因为 median 不是 additive。

结果：2,327 ACS tracts，crosswalk coverage 100%；tract population 与 NTA mart population 都是 8,483,844；262/262 NTA 有人口字段。

### 6.3 Dining Out entity matching

Dining Out license 没有 CAMIS，不能直接 join。匹配使用多种证据：

- exact BIN；
- exact BBL；
- normalized address；
- coordinate distance；
- restaurant name similarity。

每条 match 保存 method、score、distance 和 review status。只有 `auto_accepted` 才进入 outdoor dining KPI。

结果：2,539 source rows；2,538 active licenses；2,478 auto-accepted；34 needs review；26 unmatched。`2,478 + 34 = 2,512`，所以 Supabase match table 有 2,512 行。

### 6.4 NTA KPI mart

最终每个 NTA 一行，共 262 行，主要指标：

- restaurants per 1,000 population；
- latest grade A share；
- critical inspection rate；
- cuisine HHI；
- outdoor dining penetration；
- poverty、renter、unemployment、transit、walking、education shares。

状态 `full_analytics_ready` 表示 geography、ACS、Dining Out 和 KPI artifacts 都已完整发布并通过 gate。

## 7. 关键结果和你应该怎样解释

| 指标 | 结果 | 你应该怎样说 |
|---|---:|---|
| Raw rows | 294,707 | 原始 violation-level records |
| Restaurants | 31,422 | distinct CAMIS，不是 raw row count |
| Inspections | 92,767 | 经验证的检查事件 |
| Violations | 287,430 | exact duplicate 规范化后的 canonical citations |
| Core validation | 37/37 PASS | 独立于 transform 的验证 |
| Automated tests | 65 passed | 2026-11-12 重新运行 |
| NTA coverage | 99.9641% | 有效坐标中 30,601 / 30,612 获得 assignment |
| ACS coverage | 100% | 2,327 crosswalk tracts 全部有 ACS |
| Dining auto-accepted | 2,478 | 只有这些进入 outdoor KPI |
| KPI mart | 262 rows | 每个 NTA 一行 |
| Remote core orphans | 0 | parent-child integrity 通过 |
| Status | full_analytics_ready | 完整 enrichment 已发布 |

### 这些结果说明什么

- 数据从 raw citation grain 被正确转为 entity grain。
- 所有关键步骤都有 hash、row count、manifest 或 reconciliation 证据。
- 重复运行不会重复加载。
- Geography 和 ACS coverage 足够支持 NTA 分析。
- Dining matching 的不确定性被保留，没有伪装成官方确定性连接。

### 这些结果不能说明什么

- 不能用当前 DOHMH snapshot 直接推断开店、关店或存活率。
- NTA 是统计区域，不完全等于居民口中的 neighborhood。
- ACS 5-year 是多年估计，不是 2024 年单年精确人口。
- Dining Out matching 不是官方 CAMIS mapping。
- Density、transit 或 demographics 与商业成功的关系不是 causal ROI。
- 目前没有完成 Dashboard、预测模型或最终选址评分。

## 8. 8-10 分钟英文汇报稿

### Opening - 45 seconds

Hi, I would like to give a short update on the NYC Restaurant Intelligence project. The goal of the first phase was to build a reliable analytical foundation rather than jump directly into a dashboard. I focused on making the data reproducible, correctly modeled, validated, and safe to publish.

### The source problem - 60 seconds

The main modeling issue is that one raw row is usually a violation citation, not one restaurant or one inspection. A single inspection can create many rows. Therefore, using a raw row count would overcount restaurants and inspections. I separated the data into three entities: restaurants identified by CAMIS, inspection events, and violation citations.

### Core pipeline - 90 seconds

The core pipeline starts with an immutable NYC Open Data snapshot. It verifies the schema, row count, file size, source revision, and SHA-256 hash before publishing the snapshot. The pipeline then profiles the data, performs typed transformations, writes Parquet artifacts with lineage, loads them transactionally into DuckDB, and runs an independent validation suite. The current snapshot contains 294,707 raw rows, which become 31,422 restaurants, 92,767 inspections, and 287,430 canonical violations. All 37 independent validation checks passed.

### Supabase - 60 seconds

Supabase is the publication layer, while DuckDB remains the local transformation and validation layer. The publisher revalidates artifacts, loads parent and child tables in one PostgreSQL transaction, checks foreign-key integrity, and writes a commit marker only after everything passes. The same version can be republished safely without duplicate rows. RLS is enabled and client roles currently have no table privileges.

### Enrichment - 2 minutes

After the core model was stable, I added three enrichment sources. First, I mapped restaurant coordinates to 2020 NTA polygons, because the source NTA field may use an older geography version. This assigned 30,601 out of 30,612 restaurants with valid coordinates, or 99.9641 percent.

Second, I loaded 2024 ACS 5-year data for 2,327 NYC census tracts and connected them to NTA using the official crosswalk. Coverage was 100 percent, and the tract and NTA population totals reconciled to 8,483,844.

Third, I matched Dining Out licenses to restaurants using building identifiers, normalized address, distance, and name similarity. Out of 2,538 active licenses, 2,478 were auto-accepted, 34 require review, and 26 remain unmatched. Only auto-accepted matches are used in the KPI.

### Result and next step - 90 seconds

The final output is a 262-row NTA KPI mart with restaurant density, inspection quality, cuisine concentration, outdoor dining penetration, and demographic context. The latest enrichment is published with the status full analytics ready. The next steps are to review uncertain Dining Out matches, create a restricted serving layer for dashboard queries, add refresh monitoring, and build the first neighborhood comparison dashboard.

### AI agent disclosure - 30 seconds

I used an AI coding agent extensively to accelerate implementation and documentation. I provided the project goal and environment, reviewed the generated evidence and outputs, and I am now consolidating the architecture and validation logic. I do not want to overstate manual line-by-line coding, but I can explain the system design, key decisions, results, and remaining risks.

## 9. Mentor 可能会问什么

### Q1. Why can't you analyze the raw table directly?

Because raw rows are mostly violation citations. Restaurant and inspection fields repeat across multiple violation rows, so direct aggregation would double count entities and scores.

### Q2. Why use CAMIS instead of the restaurant name?

CAMIS is the official restaurant identifier. DBA names can change and different restaurants can share similar names.

### Q3. Why use both DuckDB and Supabase?

DuckDB is efficient for local batch transformation, Parquet, and validation. Supabase is the managed PostgreSQL publication layer for future applications. Only validated outputs are published remotely.

### Q4. How do you know the pipeline is reproducible?

Snapshots are immutable, artifacts have hashes and manifests, keys are deterministic, transformations reconcile counts, and repeated loads use committed version markers instead of inserting duplicates.

### Q5. What does idempotent mean here?

Running the same snapshot or publishing the same enrichment again produces the same verified state and does not create duplicate rows.

### Q6. What happens if the pipeline fails halfway?

Raw and transform outputs are built in incomplete directories and only atomically published after validation. Database publication uses a transaction, so partial writes are rolled back and the commit marker is not written.

### Q7. Why recalculate NTA instead of using the source NTA column?

The source field may use an older NTA geography version. Point-in-polygon against the 2020 boundary provides an explicit and versioned assignment.

### Q8. What is ACS 5-year data?

It is a rolling five-year Census estimate designed to provide stable small-area statistics. It includes sampling uncertainty, so margins of error should be retained.

### Q9. Why can't median household income be added across tracts?

A median is not additive. Adding or averaging tract medians would not produce the true NTA median without the underlying household distribution.

### Q10. How reliable is the Dining Out match?

It is auditable but not official. The system combines multiple identifiers and similarity signals, stores the evidence, and excludes uncertain matches from the KPI until reviewed.

### Q11. How is Supabase secured?

RLS is enabled on all exposed public tables. The client roles currently have no table privileges or open policies. Secrets remain in local or deployment secret storage, never in Git or frontend code.

### Q12. What is the biggest remaining risk?

The biggest analytical risk is overinterpreting snapshot data or probabilistic matches. The biggest delivery risk is that the latest Stage 12 code is still a local uncommitted change even though the remote data has been published.

### Q13. What would you improve next?

Review the uncertain Dining Out records, commit and push the enrichment implementation, add security-invoker serving views with minimum grants, automate refresh monitoring, and build a dashboard prototype.

### Q14. Did you write all of this yourself?

No. I used an AI coding agent heavily for implementation. I directed the task and environment and reviewed the results. I am now making sure I understand the architecture, validation, and limitations. I can explain what the system does and how the evidence supports the result, but I would not claim I manually wrote every line.

## 10. Meeting 演示顺序

### 推荐演示，不超过 5 分钟

1. 打开 `README.md`，展示 Stage 01-12 的状态和整体数据层。
2. 打开 `reports/data_quality_report.md`，展示 37/37 checks 和 core counts。
3. 打开 `reports/stage12_enrichment_completion_report.md`，展示 NTA、ACS、Dining Out 结果。
4. 在 terminal 运行 `make verify`，展示 65 tests passed。
5. 如果网络稳定且 `.env` 已配置，运行 `make check-supabase`，只展示 read-only counts、RLS 和 orphan checks。

### Meeting 中不要做

- 不要打开或共享 `.env`。
- 不要展示 database URL、password、service-role key 或 Census API key。
- 不要现场运行 `make enrichment` 或任何 publish 命令；这些是长流程或写操作。
- 不要在没有备份结果的情况下依赖实时网络。
- 不要说 Stage 12 已 push 到 GitHub，除非 meeting 前确实完成 commit 和 push。

### 演示失败时的备用说法

The live command is not required to trust the result. The repository contains machine-readable run reports with snapshot IDs, hashes, row counts, validation results, and publication integrity checks. I can walk through those artifacts instead.

## 11. Meeting 前 15 分钟检查清单

- [ ] 决定 Stage 12 是否 commit/push；若不 push，准备说明 local working state。
- [ ] 运行 `git status --short`，知道哪些文件未提交。
- [ ] 运行 `make verify`，确认仍是 65 passed。
- [ ] 运行 `make check-supabase`，确认只读远端状态。
- [ ] 打开 README、data quality report、Stage 12 report 和 Week 1 report。
- [ ] 关闭 `.env`、password manager 和带 secrets 的 terminal history。
- [ ] 准备一张结果截图，以防网络失败。
- [ ] 练习一次 8-10 分钟英文汇报并计时。
- [ ] 把下方速查表放在第二屏或打印出来。

## 12. 最后一页速查表

### 一句话

Reproducible NYC restaurant data pipeline: raw citations -> validated entities -> NTA/ACS/Dining Out enrichment -> Supabase KPI mart.

### 必背数字

- 294,707 raw rows
- 31,422 restaurants
- 92,767 inspections
- 287,430 violations
- 37/37 core checks
- 65 automated tests
- 30,601 / 30,612 NTA assignments = 99.9641%
- 2,327 ACS tracts = 100% crosswalk coverage
- 2,478 auto-accepted, 34 review, 26 unmatched Dining Out
- 262 NTA KPI rows
- 0 remote core orphans

### 必背五个设计决定

1. Raw row 不是 restaurant 或 inspection。
2. Immutable snapshots + hashes + lineage。
3. DuckDB 做本地 transform/validate，Supabase 做 publication。
4. NTA 用 point-in-polygon；ACS 只聚合 additive counts。
5. Dining Out 不确定匹配保留 review status，只让 auto-accepted 进入 KPI。

### 当前状态

- Core remote verified on 2026-11-12。
- Enrichment status: `full_analytics_ready`。
- 65 tests passed。
- Stage 12 published to Supabase but still uncommitted locally。

### 下一步

1. Review 34 + 26 Dining Out records。
2. Commit and push Stage 12 cleanly。
3. Add restricted serving views。
4. Build dashboard prototype。
5. Add scheduling and monitoring。

### 最后提醒

讲清楚“为什么这样设计”和“怎样验证”，比背代码更重要。对 AI agent 的使用保持诚实；对尚未完成的 Git commit、Dashboard 和 causal claims 不要过度陈述。
