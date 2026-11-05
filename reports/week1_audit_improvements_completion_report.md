# Week 1 Audit Improvements Completion Report

## 总结

Technical Audit 提出的五项最高优先级改进已完成。现有 Raw CSV 未被修改；Profile 已用新的 complete snapshot contract 对原 Snapshot 重新验证并生成扩展报告。

## 1. Complete Snapshot publication 与 latest validation

完成内容：

- 新增 `src/snapshot.py`，统一 CSV structure 与 complete snapshot validation。
- Extract 在隐藏 `.SNAPSHOT_ID.incomplete` 目录完成下载、结构校验、metadata 后，原子重命名整个目录。
- `latest` 选择最新 timestamp 目录后，强制验证 CSV + metadata、dataset ID、snapshot ID、file name、size、SHA-256、row count、column count 和列顺序。
- Profile 不再接受无 metadata Snapshot，也不再只报告 Hash mismatch 后继续运行。
- 新增 incomplete newest snapshot、tampered Hash 和 verified bundle tests。

验收：现有 `20261104T160158Z` Snapshot 通过完整 contract；Raw SHA-256 保持 `8fcbf901a073697adc87fe4802f11537e12ec19f74962df92949c90baa09c493`。

## 2. Inspection grain、candidate key、surrogate key 与 conflict report

完成内容：

- 新增 `docs/schema.md`，定义 snapshot-scoped Restaurant、Inspection、Violation grain 和 keys。
- 新增 `src/keys.py::inspection_id()`，用 canonical key components 生成 deterministic SHA-256 surrogate。
- Profile 新增 Inspection functional-dependency checks 和 Restaurant attribute consistency checks。
- 新增 `reports/model_key_conflicts.md`。
- Synthetic test 可识别同一 candidate key 下 Score 冲突和同一 CAMIS 下 DBA 冲突。

全量结果：

| 指标 | 结果 |
|---|---:|
| Candidate Inspections | 92,767 |
| Multirow candidates | 73,097 |
| ACTION/SCORE/GRADE/GRADE DATE 冲突 | 0 |
| Restaurant attribute conflicts | 0 |
| Duplicate Inspection + violation-code groups | 225 |
| Non-exact duplicate Inspection + code groups | 0 |

## 3. Placeholder、null-code、exact duplicate、lineage 与 reconciliation

完成内容：

- 新增 `docs/transform_rules.md`，定义 R01–R10 rule matrix。
- 定义 `snapshot_id`、source row number/hash、duplicate group/ordinal、source row count lineage contract。
- 明确 placeholder 只生成 Restaurant；真实 null-code row 生成 Inspection 但不生成 Violation。
- 明确 exact duplicates 在 Raw/Staging 保留，analytical violation 使用 canonical row 并记录 source count。
- 定义 ERROR/WARNING gate 和数量守恒公式。

Baseline reconciliation：

```text
294,707 = 3,977 placeholder + 290,730 real-inspection rows
290,730 = 287,655 coded rows + 3,075 real null-code rows
287,430 canonical violation pairs = 287,655 coded rows - 225 duplicate surplus
```

## 4. Cross-field 与完整 enum Profile

完成内容：

- 输出完整 ACTION 和全部 36 个 Inspection Type，不再只显示 Top 30。
- 增加 expected enum drift；Borough `0` 被显式报告，10 个当前 Inspection Type 不在 2018 legacy dictionary 中。
- 增加 Inspection key、Restaurant attribute、violation code/description、Location/WKT、Score edge 和 null-code Action checks。
- Enum frequency 对 `ACTION`、`INSPECTION TYPE`、`GRADE`、`BORO`、`CRITICAL FLAG` 都使用完整取值，不依赖 Top-N 截断。
- 显式区分 exact duplicate 与“同 Inspection + code 但内容不同”的真冲突；当前后者为 0。
- 高 Score 增加 2 条人工样例；异常样例总数从 12 增至 14。

关键结果：

- Score > 100：2,046 Raw rows、185 candidate Inspections。
- Fractional Score：0。
- Violation code/description presence mismatch：0。
- Location parse failure：0；Location 与经纬度 mismatch：0。
- Null-code Action 完整分布已写入 Markdown 与 JSON。

## 5. Extract retry/provenance 与 clean environment

完成内容：

- CSV Header/row-width 等结构错误现在位于 whole-file retry 内。
- Extract 下载前后读取 source count 和 `rowsUpdatedAt/viewLastModified/publicationDate`；任一 count/revision 变化则拒绝发布。
- 新 Snapshot metadata 将保存 response ETag、Last-Modified、Content-Length、Content-Type（存在时）和 Record Date summary。
- 新增 malformed-first/valid-second retry test 和 source revision changed rejection test。
- 新增 `Makefile` 统一 `make verify`。
- 从 `requirements-lock.txt` 创建全新 `/tmp` venv 并完成实际验证，见 `docs/clean_environment_verification.md`。

说明：现有 Raw Snapshot 保持 immutable，因此没有回写新 provenance fields；这些字段从下一次 Extract 开始写入。现有 Snapshot 仍通过 core manifest validation。

## 最终质量门禁

| Check | Result |
|---|---|
| Existing environment | 29 tests passed |
| Fresh locked environment | 29 tests passed |
| Ruff | PASS |
| Format | PASS；38 files |
| pip check | PASS |
| Smoke test | PASS |
| Full Profile | PASS；294,707 rows / 27 columns |
| Snapshot Hash unchanged | PASS |

## 主要交付物

- `src/snapshot.py`
- `src/keys.py`
- `src/extract.py`
- `src/profile.py`
- `docs/schema.md`
- `docs/transform_rules.md`
- `docs/clean_environment_verification.md`
- `reports/model_key_conflicts.md`
- `reports/raw_profile.md`
- `reports/raw_profile.json`
- `Makefile`
