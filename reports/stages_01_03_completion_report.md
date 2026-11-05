# 阶段 01–03 完成报告

- 项目：NYC Restaurant Inspection Data Pipeline
- 报告日期：2026-11-04
- 数据集：DOHMH New York City Restaurant Inspection Results（`43nn-pn8j`）
- 检查范围：01 Define、02 Setup、03 Understand

## 总结

| 阶段 | P0 | P1 | 验收结果 |
|---|---|---|---|
| 01 · Define | 6/6 完成 | 1/1 完成 | 范围、数据层、分析目标、粒度、技术栈和验收条件已记录 |
| 02 · Setup | 6/6 完成 | 1/1 完成 | 本地环境可运行，测试和代码检查通过，已创建首次提交 |
| 03 · Understand | 10/10 完成 | 1/1 完成 | 数据字典、字段语义、特殊记录、限制、字段分类和地理覆盖已确认 |

前三阶段没有遗留的 P0 项。阶段 04 可以在当前基础上开始 API 小样本实验。

## 阶段 01 · Define

| 任务 | 状态 | 验收证据 |
|---|---|---|
| 01-01 限定 Week 1–2 范围 | 完成 | README 明确只交付 Restaurant Inspection Pipeline，并排除 Dashboard、预测和外部地理数据 |
| 01-02 定义 Raw、Staging、Mart | 完成 | README 的“数据层”定义位置、粒度和用途 |
| 01-03 定义最低 SQL 分析能力 | 完成 | README 列出独立餐厅、检查、违规、Borough 和菜系分析 |
| 01-04 写明 Raw 粒度 | 完成 | README 和 `docs/data_semantics.md` 均明确 Raw 行通常是 citation |
| 01-05 确定技术栈 | 完成 | Python、requests、pandas、DuckDB、pytest 已写入依赖并安装 |
| 01-06 写入 MVP 成功标准 | 完成 | README 包含快照、可追溯、三表、幂等、测试和复现标准 |
| 01-07 确认 Repo、环境和存储约定 | 完成 | README 的“当前默认决策”记录本地 repo、`.venv`、数据和数据库路径、密钥规则 |

阶段验收：通过。

## 阶段 02 · Setup

| 任务 | 状态 | 验收证据 |
|---|---|---|
| 02-01 初始化 Git、README、ignore 和依赖文件 | 完成 | 分支 `codex/project3-setup`；首次提交 `4073957` |
| 02-02 创建虚拟环境并安装依赖 | 完成 | `.venv`；范围依赖和 `requirements-lock.txt` 均已保存 |
| 02-03 建立项目目录 | 完成 | `src/`、`sql/`、`tests/`、`data/raw/`、`data/staging/`、`data/processed/`、`reports/`、`docs/` |
| 02-04 排除大文件、数据库和密钥 | 完成 | `.gitignore` 排除 `.venv`、`.env`、数据产物和 DuckDB 文件 |
| 02-05 集中配置 | 完成 | `src/config.py` 管理 URL、路径、数据库和 token |
| 02-06 最小脚本与首次 Commit | 完成 | `python -m src.smoke_test` 通过；首次提交已创建 |
| 02-07 代码规范工具 | 完成 | Ruff 与 pre-commit 已配置；本地 hook 已安装并通过 |

验证结果：

- Smoke test：通过
- pytest：3 passed
- Ruff lint：通过
- Ruff format：通过
- pre-commit：通过

阶段验收：通过。

## 阶段 03 · Understand

| 任务 | 状态 | 验收证据 |
|---|---|---|
| 03-01 记录数据集基本信息 | 完成 | 数据集名称、机构、ID、Daily 更新和来源 URL 已写入 README 与数据字典 |
| 03-02 阅读 Data Dictionary | 完成 | `docs/data_dictionary.md` 覆盖当前 27 个源字段及允许值 |
| 03-03 确认 CAMIS 语义与类型 | 完成 | ADR 0001；Pandas `string`、DuckDB `VARCHAR`；自动测试覆盖 |
| 03-04 确认检查字段 | 完成 | `docs/data_semantics.md` 定义日期、类型、action、score、grade、grade date 和 record date |
| 03-05 确认违规字段 | 完成 | 违规代码、说明、critical flag 的粒度与枚举已记录 |
| 03-06 确认 1900 占位日期 | 完成 | 官方说明与 API 均验证；当前快照 3,977 行和 3,977 个 CAMIS |
| 03-07 确认无违规检查 | 完成 | 当前快照有 2,764 条无违规 action 且 violation code 为空的记录 |
| 03-08 确认一场检查多行 | 完成 | CAMIS `50166892` 的一个候选检查组有 19 行和 19 个违规代码 |
| 03-09 确认覆盖限制 | 完成 | active-only、有限历史、dismissed violation 排除和行政系统错误均已记录 |
| 03-10 完成字段分类 | 完成 | 27 个字段分为 Restaurant、Inspection、Violation、Geography、Extract Metadata |
| 03-11 检查地理字段覆盖 | 完成 | 同时计算 294,707 行和 31,422 个独立 CAMIS 的 9 个地理字段覆盖率 |

阶段验收要求：

- 数据字典：完成。
- 至少 5 个数据陷阱：完成，共记录 12 个。
- 真实数据证据：完成，包括占位日期、无违规和多违规示例。
- 地理复用判断：完成，经纬度为首选点位字段，其他地理标识用于补充连接或分组。

阶段验收：通过。

## 数据与文档一致性检查

| 检查 | 结果 |
|---|---|
| 当前用户可见源字段数量 | 27，全部已进入数据字典 |
| 2018 XLSX 字段数量 | 18，版本差异已记录 |
| Socrata 自动区域字段 | 4 个，已标记为平台生成并排除核心契约 |
| CAMIS 类型 | API Metadata 为 Text；项目契约为 string/VARCHAR |
| Record Date 定义差异 | 旧 XLSX 与当前 Metadata 的措辞差异已记录 |
| API 统计快照 | 已保存为 `docs/reference/stage03_api_checks_2026-11-04.json` |

## 进入阶段 04 的条件

以下前置条件已经满足：

- 已知 API endpoint 和字段名。
- 已知必须显式指定的字符串字段。
- 已知不得删除的特殊记录。
- 已知抽样时需要寻找的三类样例：1900 占位日期、无违规检查、多违规检查。
- 已知不能提前假设检查业务键唯一。

下一步应严格进入阶段 04 Sample，不提前实现全量 Extract。
