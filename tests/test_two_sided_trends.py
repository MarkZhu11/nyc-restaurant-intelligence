import json
from copy import deepcopy
from pathlib import Path

import pytest

from src.two_sided_trends import (
    TwoSidedTrendError,
    compose_two_sided_trend_card,
    validate_two_sided_trend_card,
)


def _reports() -> tuple[dict[str, object], dict[str, object]]:
    supply = json.loads(Path("reports/market_trend_mvp_example.json").read_text(encoding="utf-8"))
    attention = json.loads(Path("reports/attention_signal_spike.json").read_text(encoding="utf-8"))
    return supply, attention


def test_two_sided_card_is_deterministic_traceable_and_safely_gated() -> None:
    supply, attention = _reports()
    first = compose_two_sided_trend_card(supply, attention)
    second = compose_two_sided_trend_card(supply, attention)

    assert first == second
    assert first["supply_activity"]["status"] == "license_supply_activity_declining"
    assert first["attention_momentum"]["value"] is None
    assert first["menu_adoption"]["status"] == "insufficient_history"
    assert first["consumer_demand"] is None
    assert first["market_opportunity_status"] == "insufficient_evidence"
    assert first["confidence"]["business_inference_confidence"] <= 0.25
    assert first["competition_context"]["active_license_density_percentile"] > 0.9
    assert len(first["recommended_actions"]) == 4
    assert all(item["url"] for item in first["evidence"])
    assert {item["dimension"] for item in first["evidence"]} >= {
        "supply_activity",
        "official_menu_presence",
    }
    validate_two_sided_trend_card(first)


def test_unknown_demand_cannot_be_promoted_to_an_opportunity() -> None:
    supply, attention = _reports()
    card = compose_two_sided_trend_card(supply, attention)
    unsafe = deepcopy(card)
    unsafe["market_opportunity_status"] = "emerging_opportunity"

    with pytest.raises(TwoSidedTrendError, match="Unknown demand"):
        validate_two_sided_trend_card(unsafe)


def test_scope_mismatch_is_explicit_instead_of_silently_joined() -> None:
    supply, attention = _reports()
    card = compose_two_sided_trend_card(supply, attention)

    assert "not Matcha- or café-specific" in card["supply_activity"]["scope"]
    assert "NYC-wide" in card["attention_momentum"]["scope"]
    assert any("not MN0201-specific" in value for value in card["limitations"])
