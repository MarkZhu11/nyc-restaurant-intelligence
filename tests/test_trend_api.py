from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.build_trend_dashboard import (
    build_dashboard_data,
    build_data_status,
    build_discovery_dashboard_data,
    build_unified_site,
)
from src.trend_api import resolve_request


@pytest.fixture
def trend_paths(tmp_path: Path) -> tuple[Path, Path]:
    card = {
        "card_id": "a" * 64,
        "market_opportunity_status": "insufficient_evidence",
        "consumer_demand": None,
    }
    card_path = tmp_path / "card.json"
    card_path.write_text(json.dumps(card), encoding="utf-8")
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<h1>Dashboard</h1>", encoding="utf-8")
    return card_path, static


def test_api_serves_validated_card_and_health(trend_paths: tuple[Path, Path]) -> None:
    card, static = trend_paths
    status, content_type, body = resolve_request("GET", "/api/v1/trends/two-sided", card, static)
    assert status == 200
    assert json.loads(body)["consumer_demand"] is None
    assert content_type == "application/json; charset=utf-8"
    assert resolve_request("GET", "/health", card, static)[0] == 200
    assert b"Dashboard" in resolve_request("GET", "/", card, static)[2]
    weekly = json.loads(resolve_request("GET", "/api/v1/trends", card, static)[2])
    assert {row["trend_id"] for row in weekly} == {
        "matcha_cafe",
        "omakase",
        "korean_fried_chicken",
    }
    detail = json.loads(resolve_request("GET", "/api/v1/trends/omakase", card, static)[2])
    assert detail["trend_id"] == "omakase"
    history = json.loads(resolve_request("GET", "/api/v1/trends/omakase/history", card, static)[2])
    assert len(history) == 1
    discovery = json.loads(resolve_request("GET", "/api/v1/discovery", card, static)[2])
    assert {row["canonical_label"] for row in discovery} == {"Opening", "Doughnut Shop"}
    detail = json.loads(
        resolve_request("GET", f"/api/v1/discovery/{discovery[0]['candidate_id']}", card, static)[2]
    )
    assert detail["candidate_id"] == discovery[0]["candidate_id"]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_api_rejects_write_methods(trend_paths: tuple[Path, Path], method: str) -> None:
    card, static = trend_paths
    status, _, body = resolve_request(method, "/api/v1/trends/two-sided", card, static)
    assert status == 405
    assert json.loads(body) == {"error": "read_only_api"}


def test_api_does_not_allow_path_traversal(trend_paths: tuple[Path, Path]) -> None:
    card, static = trend_paths
    assert resolve_request("GET", "/../card.json", card, static)[0] == 404


def test_dashboard_build_copies_only_a_validated_card(tmp_path: Path) -> None:
    source = Path("reports/two_sided_trend_card.json")
    destination = tmp_path / "data" / "card.json"
    result = build_dashboard_data(source, destination)
    assert json.loads(destination.read_text(encoding="utf-8")) == json.loads(
        source.read_text(encoding="utf-8")
    )
    assert result["card_id"] == json.loads(source.read_text(encoding="utf-8"))["card_id"]


def test_dashboard_copy_has_no_promoted_opportunity() -> None:
    card = json.loads(Path("reports/two_sided_trend_card.json").read_text(encoding="utf-8"))
    assert card["consumer_demand"] is None
    assert card["market_opportunity_status"] == "insufficient_evidence"
    assert card["confidence"]["business_inference_confidence"] <= 0.25


def test_dashboard_build_copies_manifest_validated_discovery(tmp_path: Path) -> None:
    source = Path("reports/trend_discovery.json")
    destination = tmp_path / "data" / "trend_discovery.json"
    result = build_discovery_dashboard_data(source, destination)
    report = json.loads(destination.read_text(encoding="utf-8"))
    assert result["run_id"] == report["run_id"]
    assert result["card_count"] == 2
    assert all(row["evidence"] for row in report["candidate_cards"])
    assert all(
        row["lifecycle_status"] != "validated_attention_trend" for row in report["candidate_cards"]
    )


def test_published_market_trends_page_reads_the_free_source_board() -> None:
    trend_root = Path("sites/market-trend-dashboard/dist/tools/market-trends")
    html = (trend_root / "index.html").read_text(encoding="utf-8")
    script = (trend_root / "app.js").read_text(encoding="utf-8")
    assert all(f'data-verdict="{view}"' in html for view in ("rising", "steady", "cooling"))
    assert all(f'data-view="{view}"' in html for view in ("discover", "watchlist", "policy"))
    method = (trend_root / "method.html").read_text(encoding="utf-8")
    assert 'id="sources-heading"' in method and 'id="rules-table"' in method
    assert "market_trend_board.json" in script
    assert (trend_root / "data" / "market_trend_board.json").exists()


def test_unified_site_routes_every_tool(tmp_path: Path) -> None:
    destination = tmp_path / "site"
    result = build_unified_site(destination)
    home = (destination / "index.html").read_text(encoding="utf-8")
    assert result["tools"] == [
        "comparison",
        "risk",
        "report",
        "market-trends",
        "neighborhood",
        "changes",
        "assistant",
    ]
    assert (destination / "tools" / "changes" / "lib" / "changes.mjs").is_file()
    assert "tools/changes/index.html" in (destination / "index.html").read_text(encoding="utf-8")
    assert "Restaurant Intelligence" in home
    assert "tools/restaurant/index.html?tool=comparison" in home
    assert "tools/restaurant/index.html?tool=risk" in home
    assert "tools/restaurant/index.html?tool=report" in home
    assert "tools/market-trends/index.html" in home
    assert not (destination / "architecture.html").exists()
    assert (destination / "tools" / "restaurant" / "app.js").is_file()
    assert (destination / "tools" / "market-trends" / "app.js").is_file()
    assert (destination / "tools" / "neighborhood" / "lib" / "opportunity.mjs").is_file()
    assert "tools/neighborhood/index.html" in home
    assert (destination / "tools" / "assistant" / "lib" / "assistant.mjs").is_file()
    assert "tools/assistant/index.html" in home
    assert not (destination / "tools" / "restaurant" / "tests").exists()
    assert not (destination / "tools" / "restaurant" / "live").exists()


def test_unified_site_links_about_page_from_every_tool(tmp_path: Path) -> None:
    destination = tmp_path / "site"
    build_unified_site(destination)
    about = (destination / "about.html").read_text(encoding="utf-8")
    for section in ("audience", "method", "sources", "disclaimer", "privacy"):
        assert f'id="{section}"' in about
    assert "./about.html" in (destination / "index.html").read_text(encoding="utf-8")
    for tool in ("restaurant", "market-trends", "neighborhood"):
        page = (destination / "tools" / tool / "index.html").read_text(encoding="utf-8")
        assert "../../about.html" in page, tool


def test_data_status_copies_dates_for_the_freshness_line(tmp_path: Path) -> None:
    board = tmp_path / "board.json"
    board.write_text(
        json.dumps(
            {
                "as_of": "2026-12-10",
                "generated_at_utc": "2026-12-10T01:17:25+00:00",
                "discovery": {
                    "topics": [
                        {"headlines": [{"published_at": "2026-12-09T22:41:30+00:00"}]},
                        {"headlines": [{"published_at": "2026-11-27T12:48:17+00:00"}]},
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    opportunity = tmp_path / "opportunity.json"
    opportunity.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-11-29T04:27:52+00:00",
                "restaurant_snapshot_id": "20261104T160158Z",
                "enrichment_id": "20261110T031004Z",
                "acs_vintage": 2024,
            }
        ),
        encoding="utf-8",
    )
    destination = tmp_path / "site" / "data-status.json"
    build_data_status(
        destination,
        board_source=board,
        opportunity_source=opportunity,
        changes_source=tmp_path / "missing.json",
    )
    status = json.loads(destination.read_text(encoding="utf-8"))
    assert status["news"] == {
        "as_of": "2026-12-10",
        "latest_headline": "2026-12-09",
        "generated_at_utc": "2026-12-10T01:17:25+00:00",
    }
    assert status["opportunity"]["inspection_update"] == "2026-11-04"
    assert status["opportunity"]["neighborhood_data"] == "2026-11-10"
    assert "changes" not in status
