import pandas as pd

from src.profile_sample import analyze_sample


def test_analyze_sample_detects_required_cases() -> None:
    rows = [
        {
            "camis": "10000001",
            "dba": "Example",
            "inspection_date": "2026-01-02T00:00:00.000",
            "inspection_type": "Cycle Inspection / Initial Inspection",
            "action": "Violations were cited in the following area(s).",
            "violation_code": "02B",
            "score": "12",
            "grade": "A",
            "location": {"type": "Point", "coordinates": [-73.9, 40.8]},
        },
        {
            "camis": "10000001",
            "dba": "Example",
            "inspection_date": "2026-01-02T00:00:00.000",
            "inspection_type": "Cycle Inspection / Initial Inspection",
            "action": "Violations were cited in the following area(s).",
            "violation_code": "10F",
            "score": "12",
            "grade": "A",
            "location": {"type": "Point", "coordinates": [-73.9, 40.8]},
        },
        {
            "camis": "10000001",
            "dba": "Example",
            "inspection_date": "2026-02-03T00:00:00.000",
            "inspection_type": "Cycle Inspection / Re-inspection",
            "action": "No violations were recorded at the time of this inspection.",
            "violation_code": None,
            "score": "0",
            "grade": None,
            "location": {"type": "Point", "coordinates": [-73.9, 40.8]},
        },
        {
            "camis": "10000002",
            "dba": "New Restaurant",
            "inspection_date": "1900-01-01T00:00:00.000",
            "inspection_type": None,
            "action": None,
            "violation_code": None,
            "score": None,
            "grade": None,
            "location": None,
        },
    ]
    expected_fields = list(rows[0])

    profile = analyze_sample(pd.DataFrame(rows), expected_fields)

    assert profile["rows"] == 4
    assert profile["unique_camis"] == 2
    assert profile["placeholder_rows"] == 1
    assert profile["no_violation_rows"] == 1
    assert profile["multi_violation_groups"] == 1
    assert profile["max_distinct_violation_codes"] == 2
    assert profile["example_camis"] == "10000001"
    location_profile = next(row for row in profile["field_profile"] if row["field"] == "location")
    assert location_profile["unique"] == 1
