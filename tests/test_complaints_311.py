from datetime import date

import numpy as np
import pandas as pd

from src.complaints_311 import (
    address_key,
    complaint_category,
    match_complaints,
    normalize_bbl,
    normalize_street,
    restaurant_summary,
    split_incident_address,
    typed_complaints,
)
from src.risk_backtest_311 import fast_auc, fit_logistic


def _complaint(
    key,
    created,
    address,
    zipcode,
    bbl=None,
    kind="Food Establishment",
    desc="Rodents/Insects/Garbage",
):
    return {
        "unique_key": key,
        "created_date": created,
        "complaint_type": kind,
        "descriptor": desc,
        "incident_address": address,
        "incident_zip": zipcode,
        "bbl": bbl,
    }


RESTAURANTS = pd.DataFrame(
    [
        {
            "camis": "1",
            "building": "130",
            "street": "1ST AVE",
            "zipcode": "10009",
            "bbl": "1004380031",
        },
        {
            "camis": "2",
            "building": "210",
            "street": "E 14th St",
            "zipcode": "10003",
            "bbl": "1008970010",
        },
        {
            "camis": "3",
            "building": "210",
            "street": "EAST 14 STREET",
            "zipcode": "10003",
            "bbl": "1008970010",
        },
        {
            "camis": "4",
            "building": "21-05",
            "street": "31 STREET",
            "zipcode": "11105",
            "bbl": "4008420001",
        },
    ]
)


def test_street_normalization_expands_abbreviations_and_ordinals():
    assert normalize_street("1ST AVE") == normalize_street("1 AVENUE")
    assert normalize_street("E 14th St.") == normalize_street("EAST 14 STREET")
    assert normalize_street("BROADWAY") == "BROADWAY"
    assert split_incident_address("21-05 31 STREET") == ("2105", "31STREET")
    assert address_key("130", "1ST AVE", "10009-1234") == "130|1AVENUE|10009"
    assert address_key(None, "1 AVENUE", "10009") is None


def test_bbl_and_category_rules():
    assert normalize_bbl("1004380031") == "1004380031"
    assert normalize_bbl("1004380031.0") == "1004380031"
    assert normalize_bbl("0") is None
    assert normalize_bbl("1000000000") is None
    assert complaint_category("Food Poisoning", "1 or 2") == "illness"
    assert complaint_category("Food Establishment", "Food Temperature") == "hygiene"
    assert complaint_category("Food Establishment", "Letter Grading") == "other"


def test_match_tiers_and_shared_addresses():
    complaints = typed_complaints(
        [
            _complaint("a", "2026-05-01T10:00:00", "130 1 AVENUE", "10009"),
            _complaint("b", "2026-05-02T10:00:00", "210 EAST   14 STREET", "10003"),
            _complaint("c", "2026-05-03T10:00:00", "21-05 31 STREET", "11105"),
            # Address does not match but the tax lot holds exactly one restaurant.
            _complaint("d", "2026-05-04T10:00:00", "21-07 31 STREET", "11105", bbl="4008420001"),
            # Same lot as two restaurants: not attributable by BBL.
            _complaint("e", "2026-05-05T10:00:00", "999 NOWHERE", "10003", bbl="1008970010"),
        ]
    )
    matches = match_complaints(complaints, RESTAURANTS)
    by_key = matches.groupby("unique_key")
    assert set(by_key.get_group("a").camis) == {"1"}
    assert set(by_key.get_group("b").camis) == {"2", "3"}
    assert set(by_key.get_group("b").candidate_count) == {2}
    assert by_key.get_group("c").match_method.tolist() == ["address"]
    assert by_key.get_group("d").match_method.tolist() == ["bbl_unique"]
    assert "e" not in set(matches.unique_key)


def test_summary_windows_and_first_seen_floor():
    complaints = typed_complaints(
        [
            _complaint("a", "2026-10-01T10:00:00", "130 1 AVENUE", "10009"),
            _complaint(
                "b",
                "2025-12-01T10:00:00",
                "130 1 AVENUE",
                "10009",
                kind="Food Poisoning",
                desc="1 or 2",
            ),
            _complaint("c", "2024-06-01T10:00:00", "130 1 AVENUE", "10009"),
            _complaint("d", "2026-11-20T10:00:00", "130 1 AVENUE", "10009"),
        ]
    )
    matches = match_complaints(complaints, RESTAURANTS)
    first_seen = pd.Series([date(2025, 1, 1)], index=["1"])
    summary = restaurant_summary(
        complaints, matches, as_of=date(2026, 11, 10), first_seen=first_seen
    )
    row = summary.set_index("camis").loc["1"]
    assert row.complaints_90d == 1  # a
    assert row.complaints_365d == 2  # a, b; d is after as_of
    assert row.illness_365d == 1
    assert row.complaints_total == 2  # c predates the operator's first inspection


def test_logistic_and_auc_helpers():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(2000, 2))
    y = (rng.random(2000) < 1 / (1 + np.exp(-(1.5 * x[:, 0])))).astype(int)
    predict, _ = fit_logistic(x, y)
    assert fast_auc(predict(x), y) > 0.75
    assert abs(fast_auc(np.array([1, 2, 3, 4.0]), np.array([0, 0, 1, 1])) - 1.0) < 1e-9
