from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.weekly_market_trends import (
    WeeklyTrendError,
    build_weekly_report,
    completed_week_bounds,
    load_weekly_config,
    validate_weekly_card,
)


def _document(
    trend_id: str,
    title: str,
    published_at: str,
    source_id: str,
) -> dict[str, object]:
    key = f"{trend_id}-{source_id}-{published_at}"
    return {
        "document_id": (key.encode().hex() + "0" * 64)[:64],
        "trend_id": trend_id,
        "source_id": source_id,
        "source_name": source_id,
        "source_type": "nyc_topic_search_feed",
        "reliability_tier": "C_aggregator",
        "title": title,
        "normalized_title": title.lower(),
        "url": f"https://example.com/{key}",
        "published_at": published_at,
        "fetched_at": "2026-11-16T11:00:00+00:00",
        "summary": f"New York restaurant report about {title}",
        "content_hash": ("f" + key.encode().hex() + "0" * 64)[:64],
    }


def test_completed_week_is_previous_monday_through_sunday() -> None:
    assert completed_week_bounds(datetime(2026, 11, 16, 12, tzinfo=UTC), "America/New_York") == (
        date(2026, 11, 9),
        date(2026, 11, 15),
    )


def test_weekly_report_builds_multiple_safe_cards() -> None:
    config = load_weekly_config()
    documents = [
        _document("matcha_cafe", "Matcha café opens in NYC", "2026-11-13T12:00:00+00:00", "m1"),
        _document("matcha_cafe", "Matcha menu guide", "2026-10-30T12:00:00+00:00", "m2"),
        _document("omakase", "Omakase restaurant opens in NYC", "2026-11-12T12:00:00+00:00", "o1"),
        _document("omakase", "Omakase counter guide", "2026-10-29T12:00:00+00:00", "o2"),
        _document(
            "korean_fried_chicken",
            "Korean fried chicken arrives in NYC",
            "2026-11-11T12:00:00+00:00",
            "k1",
        ),
        _document(
            "korean_fried_chicken",
            "Korean chicken restaurant guide",
            "2026-10-28T12:00:00+00:00",
            "k2",
        ),
    ]
    manifest = {
        "snapshot_id": "20261116T110000Z",
        "fetched_at": "2026-11-16T11:00:00+00:00",
        "week_start": "2026-11-09",
        "week_end": "2026-11-15",
        "documents_sha256": "a" * 64,
        "sources": [
            {
                "source_id": source,
                "trend_id": trend,
                "status": "ok",
            }
            for trend, source in [
                ("matcha_cafe", "m1"),
                ("matcha_cafe", "m2"),
                ("omakase", "o1"),
                ("omakase", "o2"),
                ("korean_fried_chicken", "k1"),
                ("korean_fried_chicken", "k2"),
            ]
        ],
    }
    report = build_weekly_report(documents, manifest, config)
    assert len(report["cards"]) == 3
    assert {row["trend_id"] for row in report["cards"]} == {
        "matcha_cafe",
        "omakase",
        "korean_fried_chicken",
    }
    assert all(row["consumer_demand"] is None for row in report["cards"])
    assert all(
        row["market_opportunity_status"] == "insufficient_evidence" for row in report["cards"]
    )
    assert all(
        row["confidence"]["business_inference_confidence"] <= 0.25 for row in report["cards"]
    )
    assert len(report["source_documents"]) == len(documents)
    assert len(report["candidate_weekly_metrics"]) == 3
    assert all(
        row["attention_momentum"]["completed_snapshot_weeks"] == 1 for row in report["cards"]
    )


def test_weekly_report_uses_comparable_cross_week_history() -> None:
    config = load_weekly_config()
    current = _document(
        "matcha_cafe", "Matcha cafe opens in NYC", "2026-11-13T12:00:00+00:00", "m1"
    )
    manifest = {
        "snapshot_id": "20261116T110000Z",
        "fetched_at": "2026-11-16T11:00:00+00:00",
        "week_start": "2026-11-09",
        "week_end": "2026-11-15",
        "documents_sha256": "a" * 64,
        "sources": [
            {
                "source_id": feed["id"],
                "trend_id": feed["trend_id"],
                "status": "ok",
            }
            for feed in config["feeds"]
        ],
    }
    first = build_weekly_report([current], manifest, config)
    metric = next(
        row for row in first["candidate_weekly_metrics"] if row["candidate_id"] == "matcha_cafe"
    )
    start = date(2026, 8, 17)
    history = []
    for index in range(12):
        row = {
            **metric,
            "metric_id": f"history-{index}",
            "week_start": (start + timedelta(weeks=index)).isoformat(),
            "week_end": (start + timedelta(weeks=index, days=6)).isoformat(),
            "mention_count": 1,
            "unique_document_count": 1,
            "unique_event_count": 1,
            "unique_publisher_count": 2,
            "source_family_count": 2,
        }
        history.append(row)
    report = build_weekly_report(
        [current],
        manifest,
        config,
        history_by_topic={"matcha_cafe": history},
        history_source="test_fixture",
    )
    card = next(row for row in report["cards"] if row["trend_id"] == "matcha_cafe")
    assert card["attention_momentum"]["completed_snapshot_weeks"] == 13
    assert card["attention_momentum"]["sampling_frame_id"] == "nyc_topic_query_rss_v1"
    assert report["history_source"] == "test_fixture"


def test_weekly_card_rejects_promoted_opportunity_without_demand() -> None:
    config = load_weekly_config()
    card = {
        "card_id": "a" * 64,
        "trend_id": config["trends"][0]["trend_id"],
        "week_start": "2026-11-09",
        "week_end": "2026-11-15",
        "decision_readiness": "not_ready",
        "market_opportunity_status": "emerging_opportunity",
        "consumer_demand": None,
        "confidence": {"business_inference_confidence": 0.1},
        "evidence": [{"url": "https://example.com"}],
        "limitations": ["Demand unknown"],
    }
    with pytest.raises(WeeklyTrendError, match="Unknown demand"):
        validate_weekly_card(card)
