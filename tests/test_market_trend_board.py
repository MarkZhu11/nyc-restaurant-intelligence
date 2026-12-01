from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from src.market_trend_board import (
    MarketBoardError,
    add_months,
    build_board,
    classify,
    interest_signal,
    load_topics,
    name_matches,
    news_signal,
    news_windows,
    normalize_openings,
    parse_news_rss,
    policy_summary,
    supply_signal,
    topic_matches,
    validate_board,
    verdict,
)
from src.public_context import load_config as load_public_config
from src.snapshot import sha256_file

AS_OF = date(2026, 12, 1)
TOPICS = load_topics()


def opening(camis: str, opened: str, cuisine: str = "Thai", name: str = "Somewhere") -> dict:
    return {
        "camis": camis,
        "dba": name,
        "cuisine_description": cuisine,
        "boro": "Manhattan",
        "first_prepermit": opened,
    }


# --- thresholds and verdict -------------------------------------------------------------


def test_classify_uses_inclusive_thresholds() -> None:
    assert classify(1.15, 1.15, 0.87) == "up"
    assert classify(1.149, 1.15, 0.87) == "flat"
    assert classify(0.87, 1.15, 0.87) == "down"
    assert classify(None, 1.15, 0.87) is None


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["up", "up", "down"], "rising"),
        (["up", "up", None], "rising"),
        (["up", None, None], "steady"),
        (["up", "flat", "flat"], "steady"),
        (["down", "down", "flat"], "cooling"),
        (["down", "flat", None], "steady"),
        (["up", "down", "flat"], "steady"),
        (["flat", "flat", "flat"], "steady"),
    ],
)
def test_verdict_needs_two_signals_agreeing(statuses: list, expected: str) -> None:
    result = verdict(statuses)
    assert result["verdict"] == expected
    assert result["signals_measured"] == sum(status is not None for status in statuses)


# --- matching ---------------------------------------------------------------------------


def test_name_matching_needs_a_word_start() -> None:
    assert name_matches("Cha Cha Matcha", ["matcha"])
    assert name_matches("SMASHBURGER", ["smash"])
    assert not name_matches("Kombucha Bar", ["boba"])


def test_topic_rule_conditions_are_combined_with_and() -> None:
    rules = [{"cuisines": ["Korean"], "name_any": ["chicken"]}]
    assert topic_matches({"cuisine": "Korean", "name": "Seoul Chicken"}, rules)
    assert not topic_matches({"cuisine": "Chicken", "name": "Seoul Chicken"}, rules)
    assert not topic_matches({"cuisine": "Korean", "name": "Seoul Grill"}, rules)
    assert not topic_matches({"cuisine": "Korean", "name": "x"}, [{}])


def test_openings_are_deduplicated_to_the_earliest_date() -> None:
    rows = [
        opening("1", "2026-05-03T00:00:00.000", name="Old name"),
        opening("1", "2026-03-01T00:00:00.000", name="New name"),
        opening("2", "1900-01-01T00:00:00.000"),
        {"camis": "", "first_prepermit": "2026-01-01"},
    ]
    result = normalize_openings(rows)
    assert [(row["camis"], row["opened"].isoformat()) for row in result] == [
        ("2", "1900-01-01"),
        ("1", "2026-03-01"),
    ]


# --- signals ----------------------------------------------------------------------------


def _openings(
    recent_topic: int, recent_other: int, prior_topic: int, prior_other: int
) -> list[dict]:
    rows = []
    counter = 0
    for count, day, cuisine in (
        (recent_topic, "2026-06-15", "Thai"),
        (recent_other, "2026-06-15", "Pizza"),
        (prior_topic, "2025-06-15", "Thai"),
        (prior_other, "2025-06-15", "Pizza"),
    ):
        for _ in range(count):
            counter += 1
            rows.append(opening(str(counter), day, cuisine))
    return normalize_openings(rows)


def test_supply_signal_compares_shares_not_counts() -> None:
    # Both windows lose restaurants, but Thai's share rises from 10% to 20%.
    rows = _openings(recent_topic=20, recent_other=80, prior_topic=10, prior_other=90)
    signal = supply_signal(rows, [{"cuisines": ["Thai"]}], AS_OF, TOPICS)
    assert signal["recent_count"] == 20 and signal["prior_count"] == 10
    assert signal["value"] == pytest.approx(2.0)
    assert signal["status"] == "up"
    assert len(signal["series"]) == TOPICS["windows"]["series_months"]
    assert signal["examples"][0]["name"] == "Somewhere"


def test_supply_signal_is_not_measured_below_the_minimum() -> None:
    rows = _openings(recent_topic=5, recent_other=80, prior_topic=4, prior_other=90)
    signal = supply_signal(rows, [{"cuisines": ["Thai"]}], AS_OF, TOPICS)
    assert signal["value"] is None and signal["status"] is None


def _news_payload(recent: int, prior: int) -> dict:
    windows = news_windows(AS_OF, 42)

    def items(count: int, day: date, tag: str) -> list[dict]:
        return [
            {
                "title": f"{tag} {index}",
                "url": "https://example.com",
                "publisher": "Eater NY",
                "published_at": f"{day.isoformat()}T12:00:00+00:00",
            }
            for index in range(count)
        ]

    return {
        "query": "thai NYC",
        "windows": {
            "recent": {
                "start": windows["recent"][0].isoformat(),
                "end": windows["recent"][1].isoformat(),
                "items": items(recent, date(2026, 11, 20), "r")
                + items(1, date(2026, 1, 1), "outside"),
            },
            "prior": {
                "start": windows["prior"][0].isoformat(),
                "end": windows["prior"][1].isoformat(),
                "items": items(prior, date(2026, 9, 25), "p"),
            },
        },
    }


def test_news_signal_counts_only_in_window_and_smooths() -> None:
    signal = news_signal(_news_payload(recent=9, prior=4), TOPICS)
    assert signal["recent_count"] == 9 and signal["prior_count"] == 4
    assert signal["value"] == pytest.approx(2.0)
    assert signal["status"] == "up"
    assert len(signal["headlines"]) == 5
    assert sum(week["count"] for week in signal["series"]) == 13
    assert news_signal(_news_payload(recent=2, prior=1), TOPICS)["value"] is None
    assert news_signal(None, TOPICS) is None


def test_interest_signal_is_year_over_year() -> None:
    items = []
    for offset in range(1, 40):
        month = add_months(date(2026, 12, 1), -offset)
        views = 2000 if month.year == 2026 and month.month in (9, 10, 11) else 1000
        items.append({"month": f"{month.year}-{month.month:02d}", "views": views})
    signal = interest_signal(
        {"article": "Matcha", "status": "loaded", "items": items}, AS_OF, TOPICS
    )
    assert signal["recent_views"] == 6000 and signal["prior_views"] == 3000
    assert signal["status"] == "up"
    assert signal["article_url"].endswith("/Matcha")
    assert (
        interest_signal({"article": "X", "status": "not_found", "items": []}, AS_OF, TOPICS) is None
    )


# --- RSS and policy ---------------------------------------------------------------------


def test_parse_news_rss_reads_items() -> None:
    rss = (
        "<rss><channel><item><title>Matcha spot opens - Eater NY</title><link>https://n.example/a</link>"
        "<pubDate>Mon, 23 Nov 2026 14:00:00 GMT</pubDate>"
        "<source url='https://ny.eater.com'>Eater NY</source></item>"
        "</channel></rss>"
    )
    [item] = parse_news_rss(rss)
    assert item["publisher"] == "Eater NY"
    assert item["published_at"].startswith("2026-11-23")


def test_policy_summary_groups_relevant_documents_by_theme() -> None:
    config = load_public_config()
    documents = [
        {
            "title": "Rules Relating to Restaurant Surcharges",
            "summary": None,
            "source": "city_record_rules",
            "agency": "DCWP",
            "published_date": date(2026, 6, 1),
            "comment_deadline": None,
            "policy_stage": "adopted",
            "url": "https://x/1",
            "is_restaurant_relevant": True,
        },
        {
            "title": "Outdoor dining: roadway cafe siting",
            "summary": "Sidewalk cafe rules for restaurants",
            "source": "city_record_rules",
            "agency": "DOT",
            "published_date": date(2026, 10, 1),
            "comment_deadline": date(2026, 12, 20),
            "policy_stage": "proposed",
            "url": "https://x/2",
            "is_restaurant_relevant": True,
        },
        {
            "title": "Parking permit rules",
            "summary": None,
            "source": "city_record_rules",
            "agency": "DOT",
            "published_date": date(2026, 6, 1),
            "comment_deadline": None,
            "policy_stage": "adopted",
            "url": "https://x/3",
            "is_restaurant_relevant": False,
        },
        {
            "title": "Restaurant surcharge notice",
            "summary": None,
            "source": "federal_register",
            "agency": "FTC",
            "published_date": date(2025, 6, 1),
            "comment_deadline": None,
            "policy_stage": "notice",
            "url": "https://x/4",
            "is_restaurant_relevant": True,
        },
    ]
    summary = policy_summary(
        documents, config, {"outdoor_dining_sidewalk": "Outdoor dining"}, AS_OF
    )
    themes = {theme["id"]: theme for theme in summary["themes"]}
    assert summary["documents_12m"] == 2
    assert themes["pricing_fees_disclosure"]["documents_12m"] == 1
    assert themes["pricing_fees_disclosure"]["documents_prior_12m"] == 1
    outdoor = themes["outdoor_dining_sidewalk"]
    assert outdoor["label"] == "Outdoor dining"
    assert outdoor["open_for_comment"] == 1
    assert outdoor["latest"][0]["comment_deadline"] == "2026-12-20"
    assert {"term": "surcharge", "documents": 1} in summary["top_terms"]
    assert "licensing_permits" not in themes  # the irrelevant parking rule is not counted


# --- end to end -------------------------------------------------------------------------


def _write_snapshot(root: Path, run_id: str, files: dict[str, object], manifest: dict) -> Path:
    directory = root / "2026-12-01" / run_id
    directory.mkdir(parents=True)
    for name, value in files.items():
        (directory / f"{name}.json").write_text(json.dumps(value), "utf-8")
        manifest["sources"][name].update(
            file_name=f"{name}.json", sha256=sha256_file(directory / f"{name}.json")
        )
    (directory / "source_manifest.json").write_text(json.dumps(manifest), "utf-8")
    return directory


def test_build_board_end_to_end(tmp_path: Path) -> None:
    rows = []
    for index in range(30):
        rows.append(
            opening(
                f"t{index}", "2026-07-01" if index < 20 else "2025-07-01", "Thai", f"Thai {index}"
            )
        )
    for index in range(200):
        rows.append(
            opening(
                f"p{index}",
                "2026-07-01" if index < 100 else "2025-07-01",
                "Pizza",
                f"Matcha {index}" if index % 10 == 0 else f"Pie {index}",
            )
        )
    news = {"cuisine_thai": _news_payload(8, 4)}
    run_id = "20261201T120000Z"
    topics = {**TOPICS, "cuisine_topics": {**TOPICS["cuisine_topics"], "top_n": 2, "exclude": []}}
    board_dir = _write_snapshot(
        tmp_path / "board",
        run_id,
        {
            "dohmh_openings": rows,
            "news": news,
            "wikipedia": {},
            "discovery": [
                {
                    "id": "eater_ny",
                    "publisher": "Eater NY",
                    "status": "loaded",
                    "items": [
                        {
                            "title": "Matcha lines wrap around the block",
                            "url": "https://e/1",
                            "published_at": "2026-11-28T12:00:00+00:00",
                            "publisher": "Eater NY",
                        }
                    ],
                },
                {
                    "id": "news:matcha:recent",
                    "status": "loaded",
                    "items": [
                        {
                            "title": "Where to drink matcha in Brooklyn - Gothamist",
                            "url": "https://g/1",
                            "published_at": "2026-11-25T12:00:00+00:00",
                            "publisher": "Gothamist",
                        }
                    ],
                },
            ],
            "ai_summary": {"status": "not_configured"},
        },
        {
            "board_version": 1,
            "run_id": run_id,
            "extracted_at_utc": datetime(2026, 12, 1, 12, tzinfo=UTC).isoformat(),
            "topics": ["cuisine_thai", "cuisine_pizza", "matcha_cafe", "ramen"],
            "sources": {
                "dohmh_openings": {},
                "news": {},
                "wikipedia": {},
                "discovery": {},
                "ai_summary": {},
            },
        },
    )
    board = build_board(board_dir, None, topics=topics)
    by_id = {topic["id"]: topic for topic in board["topics"]}
    assert by_id["cuisine_thai"]["verdict"] == "rising"
    assert by_id["cuisine_thai"]["signals"]["news"]["status"] == "up"
    assert "ramen" not in by_id  # no ramen openings and no news: left off the board
    assert board["pulse"]["openings"]["last_12m"] == 120
    assert board["pulse"]["taxable_sales"] is None
    assert board["policy"]["themes"] == []
    discovered = {row["id"]: row for row in board["discovery"]["topics"]}
    assert discovered["matcha"]["status"] == "new"
    assert discovered["matcha"]["watchlist_id"] == "matcha_cafe"
    assert board["discovery"]["summary"]["written_by"] == "template"
    assert board["discovery"]["feeds"] == [
        {"id": "eater_ny", "publisher": "Eater NY", "status": "loaded"}
    ]
    assert {source["id"] for source in board["sources"]} >= {
        "dohmh_openings",
        "google_news",
        "wikipedia_pageviews",
    }


def test_validate_board_rejects_a_board_without_topics() -> None:
    with pytest.raises(MarketBoardError):
        validate_board(
            {
                "board_version": 1,
                "as_of": "x",
                "thresholds": {},
                "pulse": {},
                "topics": [],
                "policy": {},
                "sources": [],
            }
        )


def test_news_and_interest_are_judged_against_the_board_median() -> None:
    from src.market_trend_board import relative_to_board

    signals = [{"value": v, "status": None} for v in (0.5, 0.5, 0.5, 0.6, 0.25)] + [None]
    assert relative_to_board(signals, 1.15, 0.87) == 0.5
    assert [s["status"] for s in signals[:5]] == ["flat", "flat", "flat", "up", "down"]
    assert signals[3]["raw_value"] == 0.6 and signals[3]["value"] == 1.2
    few = [{"value": 0.5, "status": None}] * 3
    assert relative_to_board(few, 1.15, 0.87) is None


def test_policy_exclusions_drop_non_restaurant_federal_notices() -> None:
    from src.market_trend_board import policy_excluded

    exclude = {
        "agencies": ["Indian Affairs Bureau"],
        "title_patterns": ["Agency Information Collection Activities"],
    }
    tribal = {"agency": "Interior Department; Indian Affairs Bureau", "title": "Liquor Code"}
    paperwork = {"agency": "FDA", "title": "Agency Information Collection Activities; Comment"}
    city = {"agency": "Consumer and Worker Protection", "title": "Rules on Restaurant Surcharges"}
    assert policy_excluded(tribal, exclude)
    assert policy_excluded(paperwork, exclude)
    assert not policy_excluded(city, exclude)
    assert not policy_excluded(tribal, None)


def test_daily_views_roll_up_to_whole_months_only() -> None:
    from src.market_trend_board import monthly_from_daily

    daily = [{"timestamp": f"202611{day:02d}00", "views": 10} for day in range(1, 31)]
    daily.append({"timestamp": "2026120100", "views": 99})
    months = monthly_from_daily(daily)
    assert months == [
        {"month": "2026-11", "views": 300, "days": 30},
        {"month": "2026-12", "views": 99, "days": 1},
    ]


def test_interest_signal_steps_back_past_a_partial_month() -> None:
    items = []
    for offset in range(1, 40):
        month = add_months(date(2026, 12, 1), -offset)
        days = 29 if (month.year, month.month) == (2026, 11) else 31
        recent = (month.year, month.month) in ((2026, 8), (2026, 9), (2026, 10))
        items.append(
            {
                "month": f"{month.year}-{month.month:02d}",
                "views": 2000 if recent else 1000,
                "days": days,
            }
        )
    # November 2026 is a day short, so the window steps back to August-October.
    signal = interest_signal({"article": "X", "status": "loaded", "items": items}, AS_OF, TOPICS)
    assert signal["recent_months"] == ["2026-08", "2026-09", "2026-10"]
    assert signal["prior_months"] == ["2025-08", "2025-09", "2025-10"]
    assert signal["value"] == 2.0
