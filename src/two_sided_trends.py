"""Compose supply and attention evidence into a safely gated two-sided Trend Card."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

DEFAULT_SUPPLY_REPORT = Path("reports/market_trend_mvp_example.json")
DEFAULT_ATTENTION_REPORT = Path("reports/attention_signal_spike.json")
DEFAULT_OUTPUT = Path("reports/two_sided_trend_card.json")
TWO_SIDED_CARD_VERSION = 1


class TwoSidedTrendError(RuntimeError):
    """Raised when a two-sided card would violate its evidence contract."""


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _stable_id(namespace: str, value: Any) -> str:
    payload = f"{namespace}|{_canonical_json(value)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TwoSidedTrendError(f"Cannot read valid JSON: {path}") from exc
    if not isinstance(value, dict):
        raise TwoSidedTrendError(f"Expected a JSON object: {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def compose_two_sided_trend_card(
    supply_report: dict[str, Any], attention_report: dict[str, Any]
) -> dict[str, Any]:
    """Combine separately scoped supply and attention signals without inventing demand."""

    supply = supply_report["selected_trend_card"]
    attention = attention_report["attention_card"]
    profile = supply_report["selected_profile"]
    geography = supply["geography"]
    geography_name = geography.get("name") or geography["code"]
    concept = "Matcha café concept"

    supply_section = {
        "status": supply["trend_stage"],
        "scope": (
            "All Dining Out active-license issuance in the selected NTA; not Matcha- or "
            "café-specific supply."
        ),
        "current_30d_issuances": supply["metrics"]["current_value"],
        "prior_90d_normalized_to_30d": supply["metrics"]["baseline_value"],
        "growth": supply["metrics"]["growth"],
        "persistence": supply["metrics"]["persistence"],
        "supply_momentum": supply["supply_momentum"],
        "data_confidence": supply["data_confidence"],
        "metric_confidence": supply["metric_confidence"],
    }
    attention_section = {
        **attention["attention_momentum"],
        "scope": "NYC-wide Matcha media mentions; not neighborhood-level demand.",
        "data_confidence": attention["data_confidence"],
        "metric_confidence": attention["metric_confidence"],
    }
    menu_section = {
        **attention["menu_adoption"],
        "scope": (
            "Current presence on four official NYC Matcha business/menu pages; first snapshot "
            "only, so no adoption change is inferred."
        ),
    }
    evidence: list[dict[str, Any]] = []
    for item in supply["evidence"]:
        evidence.append({**item, "dimension": "supply_activity", "scope": geography["code"]})
    for item in attention["evidence"]:
        evidence.append({**item, "dimension": item["evidence_type"], "scope": "NYC"})

    core = {
        "card_version": TWO_SIDED_CARD_VERSION,
        "card_type": "two_sided_market_context",
        "entity": {
            "type": "business_concept",
            "key": "matcha_cafe",
            "name": concept,
        },
        "geography": geography,
        "as_of": max(supply["as_of"], attention["as_of"]),
        "user_business_profile": profile,
        "headline": (
            f"{geography_name} Matcha café brief: license issuance is below its prior baseline; "
            "attention and demand remain unconfirmed"
        ),
        "what_changed": {
            "supply": supply["what_changed"],
            "attention": (
                "The current rolling-feed sample has no eligible Matcha mention in the latest "
                "30 days and one in the prior 90 days; the sampling frame is insufficient for "
                "a momentum claim."
            ),
            "menu": "Four official Matcha business/menu pages show current adoption presence.",
        },
        "supply_activity": supply_section,
        "attention_momentum": attention_section,
        "menu_adoption": menu_section,
        "search_intent_momentum": None,
        "consumer_demand": None,
        "competition_context": {
            "active_license_density_percentile": supply["active_license_density_percentile"],
            "scope": (
                "Outdoor-license density across all restaurant types; not direct Matcha café "
                "competition."
            ),
        },
        "market_opportunity_status": "insufficient_evidence",
        "confidence": {
            "data_confidence": min(supply["data_confidence"], attention["data_confidence"]),
            "metric_confidence": min(supply["metric_confidence"], attention["metric_confidence"]),
            "business_inference_confidence": min(
                supply["business_inference_confidence"],
                attention["business_inference_confidence"],
            ),
        },
        "why_it_matters": (
            "This brief prevents three common mistakes: treating license issuance as demand, "
            "treating citywide media mentions as neighborhood behavior, and treating current "
            "menu presence as adoption growth. It narrows the next validation work for a planned "
            "café without issuing an investment verdict."
        ),
        "recommended_actions": [
            (
                f"Collect at least four weeks of {geography_name} search-intent, foot-traffic, "
                "reservation, or transaction evidence before making a demand claim."
            ),
            (
                "Audit at least five cafés in the target trade area for Matcha menu breadth, "
                "price, format, hours, seating, and observed queue/traffic."
            ),
            (
                "Continue weekly RSS and official-menu snapshots for 90 days, then recompute "
                "attention and menu-adoption changes on a comparable sampling frame."
            ),
            (
                "Verify whether the recent Dining Out issuance decline reflects administrative "
                "batching, applications, withdrawals, closures, or a genuine supply change."
            ),
        ],
        "limitations": [
            "Supply activity is NTA-specific but covers all Dining Out licenses, not Matcha cafés.",
            "Attention and menu evidence are NYC-wide, not MN0201-specific.",
            "Rolling RSS feeds are incomplete historical sampling frames.",
            "Menu presence has only one snapshot and cannot establish adoption growth.",
            "Consumer demand and search intent are unknown.",
            "No total opportunity score is calculated.",
        ],
        "evidence": evidence,
        "source_runs": {
            "supply_run_id": supply_report["run_id"],
            "attention_snapshot_id": attention_report["snapshot_id"],
        },
    }
    card = {"card_id": _stable_id("two_sided_trend_card", core), **core}
    validate_two_sided_trend_card(card)
    return card


def validate_two_sided_trend_card(card: dict[str, Any]) -> None:
    required = {
        "card_id",
        "supply_activity",
        "attention_momentum",
        "menu_adoption",
        "consumer_demand",
        "competition_context",
        "market_opportunity_status",
        "confidence",
        "recommended_actions",
        "limitations",
        "evidence",
    }
    missing = sorted(required - card.keys())
    if missing:
        raise TwoSidedTrendError(f"Two-sided Trend Card missing fields: {missing}")
    if card["consumer_demand"] is None:
        if card["market_opportunity_status"] != "insufficient_evidence":
            raise TwoSidedTrendError("Unknown demand must force insufficient_evidence")
        if float(card["confidence"]["business_inference_confidence"]) > 0.25:
            raise TwoSidedTrendError("Unknown demand requires low business inference confidence")
    if (
        card["attention_momentum"].get("value") is None
        and card["market_opportunity_status"] != "insufficient_evidence"
    ):
        raise TwoSidedTrendError("Unknown attention momentum must force insufficient_evidence")
    if not card["evidence"] or any(not item.get("url") for item in card["evidence"]):
        raise TwoSidedTrendError("Every two-sided card requires traceable evidence URLs")
    dimensions = {item["dimension"] for item in card["evidence"]}
    if "supply_activity" not in dimensions or "official_menu_presence" not in dimensions:
        raise TwoSidedTrendError("Two-sided card requires supply and menu evidence")
    serialized = _canonical_json(card).casefold()
    forbidden = (
        "market is declining.",
        "consumer demand is growing",
        "emerging opportunity",
        "不建议进入",
        "市场正在衰退",
    )
    if any(claim in serialized for claim in forbidden):
        raise TwoSidedTrendError("Two-sided card contains an unsupported business conclusion")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--supply-report", type=Path, default=DEFAULT_SUPPLY_REPORT)
    parser.add_argument("--attention-report", type=Path, default=DEFAULT_ATTENTION_REPORT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    card = compose_two_sided_trend_card(
        _read_json(args.supply_report),
        _read_json(args.attention_report),
    )
    _write_json(args.output, card)
    print(json.dumps(card, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
