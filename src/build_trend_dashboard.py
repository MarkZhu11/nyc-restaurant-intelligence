"""Build the unified Restaurant Intelligence portal and validated trend data."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from src.market_trend_board import validate_board
from src.neighborhood_opportunity import validate_report as validate_opportunity_report
from src.publish_trend_discovery import validate_discovery_report
from src.snapshot_changes import validate_report as validate_changes_report
from src.two_sided_trends import validate_two_sided_trend_card
from src.weekly_market_trends import validate_weekly_card

DEFAULT_INPUT = Path("reports/two_sided_trend_card.json")
SITE_ROOT = Path("sites/market-trend-dashboard")
PORTAL_SOURCE = SITE_ROOT / "portal"
TREND_SOURCE = SITE_ROOT / "trend"
NEIGHBORHOOD_SOURCE = SITE_ROOT / "neighborhood"
CHANGES_SOURCE = SITE_ROOT / "changes"
ASSISTANT_SOURCE = SITE_ROOT / "assistant"
RESTAURANT_SOURCE = Path("web")
DEFAULT_STATIC_DIR = SITE_ROOT / "dist"
TREND_STATIC_DIR = DEFAULT_STATIC_DIR / "tools" / "market-trends"
RESTAURANT_STATIC_DIR = DEFAULT_STATIC_DIR / "tools" / "restaurant"
NEIGHBORHOOD_STATIC_DIR = DEFAULT_STATIC_DIR / "tools" / "neighborhood"
CHANGES_STATIC_DIR = DEFAULT_STATIC_DIR / "tools" / "changes"

DEFAULT_OUTPUT = TREND_STATIC_DIR / "data" / "two_sided_trend_card.json"
DEFAULT_WEEKLY_INPUT = Path("reports/weekly_market_trends.json")
DEFAULT_WEEKLY_OUTPUT = TREND_STATIC_DIR / "data" / "weekly_market_trends.json"
DEFAULT_DISCOVERY_INPUT = Path("reports/trend_discovery.json")
DEFAULT_DISCOVERY_OUTPUT = TREND_STATIC_DIR / "data" / "trend_discovery.json"
DEFAULT_OPPORTUNITY_INPUT = Path("reports/neighborhood_opportunity.json")
DEFAULT_OPPORTUNITY_OUTPUT = NEIGHBORHOOD_STATIC_DIR / "data" / "neighborhood_opportunity.json"
DEFAULT_BOARD_INPUT = Path("reports/market_trend_board.json")
DEFAULT_BOARD_OUTPUT = TREND_STATIC_DIR / "data" / "market_trend_board.json"
DEFAULT_CHANGES_INPUT = Path("reports/snapshot_changes.json")
DEFAULT_CHANGES_OUTPUT = CHANGES_STATIC_DIR / "data" / "snapshot_changes.json"


def build_unified_site(destination: Path = DEFAULT_STATIC_DIR) -> dict[str, object]:
    """Assemble portal and tool sources into one deployable static directory."""

    required = (
        PORTAL_SOURCE,
        TREND_SOURCE,
        RESTAURANT_SOURCE,
        NEIGHBORHOOD_SOURCE,
        CHANGES_SOURCE,
        ASSISTANT_SOURCE,
    )
    missing = [str(path) for path in required if not path.is_dir()]
    if missing:
        raise FileNotFoundError(f"Missing site source directories: {', '.join(missing)}")

    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)

    shutil.copytree(PORTAL_SOURCE, destination, dirs_exist_ok=True)
    shutil.copytree(TREND_SOURCE, destination / "tools" / "market-trends")
    shutil.copytree(NEIGHBORHOOD_SOURCE, destination / "tools" / "neighborhood")
    shutil.copytree(CHANGES_SOURCE, destination / "tools" / "changes")
    shutil.copytree(ASSISTANT_SOURCE, destination / "tools" / "assistant")
    shutil.copytree(
        RESTAURANT_SOURCE,
        destination / "tools" / "restaurant",
        ignore=shutil.ignore_patterns("tests", "e2e", "live", "tools"),
    )
    return {
        "output": str(destination),
        "tools": [
            "comparison",
            "risk",
            "report",
            "market-trends",
            "neighborhood",
            "changes",
            "assistant",
        ],
    }


def build_dashboard_data(source: Path, destination: Path) -> dict[str, object]:
    card = json.loads(source.read_text(encoding="utf-8"))
    validate_two_sided_trend_card(card)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(card, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {"card_id": card["card_id"], "output": str(destination)}


def build_weekly_dashboard_data(source: Path, destination: Path) -> dict[str, object]:
    report = json.loads(source.read_text(encoding="utf-8"))
    for card in report["cards"]:
        validate_weekly_card(card)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {
        "run_id": report["run_id"],
        "trend_count": len(report["trend_definitions"]),
        "card_count": len(report["cards"]),
        "output": str(destination),
    }


def build_discovery_dashboard_data(source: Path, destination: Path) -> dict[str, object]:
    report = json.loads(source.read_text(encoding="utf-8"))
    validate_discovery_report(report)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {
        "run_id": report["run_id"],
        "candidate_count": len(report["candidate_topics"]),
        "card_count": len(report["candidate_cards"]),
        "output": str(destination),
    }


def build_opportunity_dashboard_data(source: Path, destination: Path) -> dict[str, object]:
    report = json.loads(source.read_text(encoding="utf-8"))
    validate_opportunity_report(report)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    return {
        "restaurant_snapshot_id": report["restaurant_snapshot_id"],
        "neighborhood_count": len(report["neighborhoods"]),
        "output": str(destination),
    }


def build_board_dashboard_data(source: Path, destination: Path) -> dict[str, object]:
    """Copy the free-source Market Trends board; the page explains a missing file itself."""

    if not source.is_file():
        return {"status": "missing", "input": str(source)}
    board = json.loads(source.read_text(encoding="utf-8"))
    validate_board(board)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(board, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    return {"as_of": board["as_of"], "topics": len(board["topics"]), "output": str(destination)}


def build_changes_dashboard_data(source: Path, destination: Path) -> dict[str, object]:
    report = json.loads(source.read_text(encoding="utf-8"))
    validate_changes_report(report)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    return {
        "previous": report["previous"]["snapshot_id"],
        "current": report["current"]["snapshot_id"],
        "output": str(destination),
    }


def _iso_day(value: object) -> str | None:
    text = str(value or "")
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    if len(text) >= 9 and text[8] == "T" and text[:8].isdigit():  # 20261104T160158Z
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return None


def _latest_headline_day(board: object) -> str | None:
    days: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "published_at" and (day := _iso_day(value)):
                    days.append(day)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(board)
    return max(days) if days else None


def build_data_status(
    destination: Path,
    *,
    board_source: Path = DEFAULT_BOARD_INPUT,
    opportunity_source: Path = DEFAULT_OPPORTUNITY_INPUT,
    changes_source: Path = DEFAULT_CHANGES_INPUT,
) -> dict[str, object]:
    """Write the small "data as of" file every page reads for its freshness line.

    Pages must not download the large tool files just to print a date, so the dates are copied
    here at build time. Inspection dates for the restaurant tools come live from Supabase instead.
    """

    status: dict[str, object] = {"status_version": 1}
    if board_source.is_file():
        board = json.loads(board_source.read_text(encoding="utf-8"))
        status["news"] = {
            "as_of": _iso_day(board.get("as_of")),
            "latest_headline": _latest_headline_day(board.get("discovery")),
            "generated_at_utc": board.get("generated_at_utc"),
        }
    if opportunity_source.is_file():
        report = json.loads(opportunity_source.read_text(encoding="utf-8"))
        status["opportunity"] = {
            "built": _iso_day(report.get("generated_at_utc")),
            "inspection_update": _iso_day(report.get("restaurant_snapshot_id")),
            "neighborhood_data": _iso_day(report.get("enrichment_id")),
            "acs_vintage": report.get("acs_vintage"),
        }
    if changes_source.is_file():
        changes = json.loads(changes_source.read_text(encoding="utf-8"))
        status["changes"] = {
            "previous_through": _iso_day(changes["previous"].get("data_through")),
            "current_through": _iso_day(changes["current"].get("data_through")),
            "current_update": _iso_day(changes["current"].get("snapshot_id")),
        }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "output": str(destination),
        **{k: v for k, v in status.items() if k != "status_version"},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--weekly-input", type=Path, default=DEFAULT_WEEKLY_INPUT)
    parser.add_argument("--weekly-output", type=Path, default=DEFAULT_WEEKLY_OUTPUT)
    parser.add_argument("--discovery-input", type=Path, default=DEFAULT_DISCOVERY_INPUT)
    parser.add_argument("--discovery-output", type=Path, default=DEFAULT_DISCOVERY_OUTPUT)
    parser.add_argument("--opportunity-input", type=Path, default=DEFAULT_OPPORTUNITY_INPUT)
    parser.add_argument("--opportunity-output", type=Path, default=DEFAULT_OPPORTUNITY_OUTPUT)
    parser.add_argument("--board-input", type=Path, default=DEFAULT_BOARD_INPUT)
    parser.add_argument("--board-output", type=Path, default=DEFAULT_BOARD_OUTPUT)
    parser.add_argument("--changes-input", type=Path, default=DEFAULT_CHANGES_INPUT)
    parser.add_argument("--changes-output", type=Path, default=DEFAULT_CHANGES_OUTPUT)
    args = parser.parse_args()
    print(
        json.dumps(
            {
                "site": build_unified_site(),
                "legacy": build_dashboard_data(args.input, args.output),
                "weekly": build_weekly_dashboard_data(args.weekly_input, args.weekly_output),
                "discovery": build_discovery_dashboard_data(
                    args.discovery_input, args.discovery_output
                ),
                "neighborhood": build_opportunity_dashboard_data(
                    args.opportunity_input, args.opportunity_output
                ),
                "changes": build_changes_dashboard_data(args.changes_input, args.changes_output),
                "market_board": build_board_dashboard_data(args.board_input, args.board_output),
                "data_status": build_data_status(
                    DEFAULT_STATIC_DIR / "data-status.json",
                    board_source=args.board_input,
                    opportunity_source=args.opportunity_input,
                    changes_source=args.changes_input,
                ),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
