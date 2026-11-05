"""Profile the saved NYC restaurant API samples."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

NO_VIOLATIONS_ACTION = "No violations were recorded at the time of this inspection."
PLACEHOLDER_INSPECTION_DATE = "1900-01-01T00:00:00.000"
INSPECTION_GROUP_FIELDS = ["camis", "inspection_date", "inspection_type"]


def load_json_rows(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
        raise ValueError(f"Expected a list of objects in {path}")
    return payload


def load_expected_fields(metadata_path: Path) -> list[str]:
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    return [
        column["fieldName"] for column in metadata["columns"] if column.get("position", 0) <= 27
    ]


def _present(series: pd.Series) -> pd.Series:
    return series.notna() & series.astype("string").str.strip().ne("")


def _unique_count(series: pd.Series) -> int:
    try:
        return int(series.nunique(dropna=True))
    except TypeError:
        normalized = series.dropna().map(
            lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True)
        )
        return int(normalized.nunique(dropna=True))


def analyze_sample(df: pd.DataFrame, expected_fields: list[str]) -> dict[str, Any]:
    observed_fields = list(df.columns)
    violation_present = _present(df["violation_code"])
    placeholder_mask = df["inspection_date"].eq(PLACEHOLDER_INSPECTION_DATE)
    no_violation_mask = df["action"].eq(NO_VIOLATIONS_ACTION) & ~violation_present

    candidate_groups = (
        df.loc[violation_present]
        .groupby(INSPECTION_GROUP_FIELDS, dropna=False)
        .agg(
            row_count=("violation_code", "size"),
            distinct_violation_codes=("violation_code", "nunique"),
        )
        .reset_index()
    )
    multi_groups = candidate_groups.loc[candidate_groups["distinct_violation_codes"] > 1]
    multi_groups = multi_groups.sort_values(
        ["distinct_violation_codes", "row_count"], ascending=False
    )

    camis_counts = df["camis"].value_counts(dropna=False)
    repeated_camis = camis_counts.loc[camis_counts >= 3]
    example_camis = str(repeated_camis.index[0]) if not repeated_camis.empty else None
    example_columns = [
        "camis",
        "dba",
        "inspection_date",
        "inspection_type",
        "violation_code",
        "score",
        "grade",
    ]
    same_camis_rows = (
        df.loc[df["camis"].eq(example_camis), example_columns].head(3).fillna("")
        if example_camis is not None
        else pd.DataFrame(columns=example_columns)
    )

    field_profile = []
    for field in expected_fields:
        if field in df.columns:
            field_profile.append(
                {
                    "field": field,
                    "dtype": str(df[field].dtype),
                    "non_null": int(df[field].notna().sum()),
                    "unique": _unique_count(df[field]),
                }
            )
        else:
            field_profile.append({"field": field, "dtype": "missing", "non_null": 0, "unique": 0})

    return {
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "observed_fields": observed_fields,
        "missing_expected_fields": sorted(set(expected_fields) - set(observed_fields)),
        "unexpected_fields": sorted(set(observed_fields) - set(expected_fields)),
        "field_profile": field_profile,
        "unique_camis": int(df["camis"].nunique(dropna=True)),
        "rows_with_repeated_camis": int(df["camis"].duplicated(keep=False).sum()),
        "max_rows_per_camis": int(camis_counts.max()),
        "example_camis": example_camis,
        "same_camis_rows": same_camis_rows.to_dict(orient="records"),
        "placeholder_rows": int(placeholder_mask.sum()),
        "no_violation_rows": int(no_violation_mask.sum()),
        "multi_violation_groups": int(multi_groups.shape[0]),
        "max_distinct_violation_codes": (
            int(multi_groups["distinct_violation_codes"].max()) if not multi_groups.empty else 0
        ),
        "multi_violation_example": (
            multi_groups.iloc[0].to_dict() if not multi_groups.empty else None
        ),
        "head": df[example_columns].head(5).fillna("").to_dict(orient="records"),
    }


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    lines.extend("| " + " | ".join(_cell(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def build_report(
    *,
    sample_100_path: Path,
    sample_5000_path: Path,
    metadata_path: Path,
) -> str:
    expected_fields = load_expected_fields(metadata_path)
    sample_100 = pd.DataFrame(load_json_rows(sample_100_path))
    sample_5000 = pd.DataFrame(load_json_rows(sample_5000_path))
    profile_100 = analyze_sample(sample_100, expected_fields)
    profile_5000 = analyze_sample(sample_5000, expected_fields)

    report: list[str] = [
        "# 阶段 04 API 样本分析报告",
        "",
        f"- 生成时间（UTC）：{datetime.now(UTC).isoformat()}",
        f"- 100 行样本：`{sample_100_path}`",
        f"- 5,000 行样本：`{sample_5000_path}`",
        "- API 排序：`camis ASC, inspection_date ASC, inspection_type ASC, "
        "violation_code ASC, record_date ASC`",
        "",
        "## 样本大小与 Schema",
        "",
        _table(
            ["样本", "行数", "列数", "缺少预期字段", "额外字段"],
            [
                [
                    "100",
                    profile_100["rows"],
                    profile_100["columns"],
                    ", ".join(profile_100["missing_expected_fields"]) or "无",
                    ", ".join(profile_100["unexpected_fields"]) or "无",
                ],
                [
                    "5,000",
                    profile_5000["rows"],
                    profile_5000["columns"],
                    ", ".join(profile_5000["missing_expected_fields"]) or "无",
                    ", ".join(profile_5000["unexpected_fields"]) or "无",
                ],
            ],
        ),
        "",
        "两份样本均与当前 27 个用户可见 API 字段一致。Socrata JSON 会省略单行中的 "
        "null key，但 100 行和 5,000 行样本的字段并集均覆盖全部预期字段。",
        "",
        "## 5,000 行样本字段画像",
        "",
        _table(
            ["API 字段", "Pandas dtype", "非空数", "唯一值数"],
            [
                [row["field"], row["dtype"], row["non_null"], row["unique"]]
                for row in profile_5000["field_profile"]
            ],
        ),
        "",
        "## 类型推断结论",
        "",
        "- API JSON 将 `camis`、`zipcode`、`score`、日期、经纬度等标量全部返回为字符串。",
        "- `camis` 和 `zipcode` 应继续作为字符串读取，不能依赖 Pandas 自动数值推断。",
        "- `score` 后续需要显式执行数值转换，并分别记录缺失和解析失败。",
        "- `inspection_date`、`grade_date`、`record_date` 后续需要显式执行日期转换。",
        "- `location` 是嵌套对象，因此 Pandas dtype 为 `object`。",
        "",
        "## 前 5 行",
        "",
        _table(
            [
                "camis",
                "dba",
                "inspection_date",
                "inspection_type",
                "violation_code",
                "score",
                "grade",
            ],
            [
                [
                    row["camis"],
                    row["dba"],
                    row["inspection_date"],
                    row["inspection_type"],
                    row["violation_code"],
                    row["score"],
                    row["grade"],
                ]
                for row in profile_5000["head"]
            ],
        ),
        "",
        "## CAMIS 重复检查",
        "",
        f"- 独立 CAMIS：{profile_5000['unique_camis']:,}",
        f"- 属于重复 CAMIS 的行：{profile_5000['rows_with_repeated_camis']:,}",
        f"- 单个 CAMIS 最大行数：{profile_5000['max_rows_per_camis']:,}",
        f"- 三行示例 CAMIS：`{profile_5000['example_camis']}`",
        "",
        _table(
            [
                "camis",
                "dba",
                "inspection_date",
                "inspection_type",
                "violation_code",
                "score",
                "grade",
            ],
            [
                [
                    row["camis"],
                    row["dba"],
                    row["inspection_date"],
                    row["inspection_type"],
                    row["violation_code"],
                    row["score"],
                    row["grade"],
                ]
                for row in profile_5000["same_camis_rows"]
            ],
        ),
        "",
        "重复 CAMIS 表示同一家许可实体的多次检查或同一检查的多条违规，不是重复餐厅。",
        "",
        "## 特殊案例覆盖",
        "",
        _table(
            ["检查", "5,000 行样本结果"],
            [
                ["1900-01-01 尚未检查", profile_5000["placeholder_rows"]],
                ["明确无违规且 violation_code 为空", profile_5000["no_violation_rows"]],
                ["含多个违规代码的候选检查组", profile_5000["multi_violation_groups"]],
                ["单组最多不同违规代码", profile_5000["max_distinct_violation_codes"]],
            ],
        ),
        "",
        "多违规示例：",
        "",
        _table(
            ["camis", "inspection_date", "inspection_type", "行数", "不同违规代码数"],
            [
                [
                    profile_5000["multi_violation_example"]["camis"],
                    profile_5000["multi_violation_example"]["inspection_date"],
                    profile_5000["multi_violation_example"]["inspection_type"],
                    profile_5000["multi_violation_example"]["row_count"],
                    profile_5000["multi_violation_example"]["distinct_violation_codes"],
                ]
            ],
        ),
        "",
        "## 抽样偏差",
        "",
        "样本按 CAMIS、检查日期、检查类型、违规代码和记录日期升序排列，因此 5,000 行并非随机样本。"
        "它适合验证 Schema、类型、重复粒度和特殊记录，但不能用来估计全市分布。",
        "",
    ]
    return "\n".join(report)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-100", type=Path, required=True)
    parser.add_argument("--sample-5000", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = build_report(
        sample_100_path=args.sample_100,
        sample_5000_path=args.sample_5000,
        metadata_path=args.metadata,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"Wrote sample profile to {args.output}")


if __name__ == "__main__":
    main()
