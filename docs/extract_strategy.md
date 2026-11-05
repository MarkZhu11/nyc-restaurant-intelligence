# 阶段 05 Extract 策略

## 决策

使用 NYC Open Data 官方 CSV 全量导出建立 Raw Snapshot，不使用 `$limit/$offset` 对全量数据分页。

下载入口：

<https://data.cityofnewyork.us/api/views/43nn-pn8j/rows.csv?accessType=DOWNLOAD>

## 原因

- 一次 CSV 请求更接近同一时点的数据快照。
- 阶段 04 已证明 offset 分页在静态小样本上可用，但排序字段不构成平台保证的唯一行键。
- 数据集每日更新。全量分页期间发生插入、删除或 adjudication 更新时，offset 可能造成重复或漏行。
- CSV 文件可以直接记录字节大小、行数和 SHA-256，便于追溯和重复验证。
- 当前数据量约 29 万行，单文件仍适合本地下载和 DuckDB/Pandas 处理。

## 快照目录

```text
data/raw/YYYY-MM-DD/YYYYMMDDTHHMMSSZ/
├── restaurant_inspections.csv
└── snapshot_metadata.json
```

每次运行先创建隐藏的 `.SNAPSHOT_ID.incomplete` 工作目录。CSV 下载、Header、CSV 行宽、非空、源端行数、Hash、Record Date summary 和 metadata 都在该目录中完成；最后原子重命名整个目录为 UTC timestamp 正式目录。已存在的工作目录或正式目录都不会被覆盖。

`latest` 不是简单选择最新 CSV。它必须验证 CSV 与 metadata 同时存在，并核对 dataset ID、snapshot ID、文件名、字节数、SHA-256、行数、列数和列顺序。任何不一致都会 fail closed。

## 完整性检查

- CSV 非空。
- Header 与当前 27 个用户可见字段完全一致。
- 每行字段数等于 27。
- 下载记录数大于零。
- 下载前后分别查询源端 `count(*)`。
- 下载行数必须等于下载前或下载后的源端行数。
- 下载前后 source count 或 metadata revision 发生变化时拒绝发布，要求重新运行。
- 保存文件大小和 SHA-256。

## 重试策略

- 最多 3 次完整文件尝试。
- 指数退避：1 秒、2 秒。
- 网络错误、timeout、HTTP error、空文件、错误 Header/行宽和本地写入错误触发完整文件重试。
- 每次重试前删除仅属于当前运行的 `.part` 文件。
- 最终失败时删除当前 `.incomplete` 目录，不影响历史 complete snapshots。

## Provenance

Snapshot metadata 除 URL、时间、行列数、大小和 Hash 外，还记录：

- 下载响应的 ETag、Last-Modified、Content-Length、Content-Type（源端提供时）。
- 下载前后的 `rowsUpdatedAt`、`viewLastModified` 和 `publicationDate`。
- Raw `RECORD DATE` 的最小值、最大值、唯一值数量和解析失败数。

下载前后 source count 与 revision 都未变化仍不等于数据库事务级 snapshot isolation；它们是可获得的完整性与变化风险证据。

## 分页任务状态

阶段 05-09 只在选择 API 分页时适用。本项目选择 CSV 全量导出，因此不需要对全量数据执行页间重叠和漏页验证。阶段 04 的分页实验仍保留为 API 行为证据。
