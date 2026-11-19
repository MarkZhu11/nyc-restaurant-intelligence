import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
import requests

from src.attention_signals import (
    DEFAULT_BENCHMARK_PATH,
    AttentionSignalError,
    build_attention_observations,
    build_attention_spike,
    classify_event,
    evaluate_benchmark,
    extract_attention_snapshot,
    load_attention_config,
    load_attention_snapshot,
    normalize_title,
    parse_feed,
    validate_attention_card,
)


def _feed() -> dict[str, str]:
    return {
        "id": "test",
        "name": "Test Publisher",
        "scope": "test_feed",
        "reliability_tier": "B_editorial",
    }


def _document(
    identifier: str,
    title: str,
    published_at: str,
    *,
    source_id: str = "eater_ny",
) -> dict[str, object]:
    url = f"https://example.com/{identifier}"
    content_hash = hashlib.sha256(title.encode()).hexdigest()
    return {
        "document_id": hashlib.sha256(identifier.encode()).hexdigest(),
        "source_id": source_id,
        "source_name": source_id,
        "source_type": "test_feed",
        "reliability_tier": "B_editorial",
        "title": title,
        "normalized_title": normalize_title(title),
        "url": url,
        "published_at": published_at,
        "fetched_at": "2026-11-15T12:00:00+00:00",
        "summary": "",
        "content_hash": content_hash,
    }


def test_rss_and_atom_parsing_preserves_traceability_and_limits_summary() -> None:
    rss = b"""<?xml version="1.0"?><rss><channel><item>
      <title>Shogun Matcha is Opening</title>
      <link>https://example.com/story?utm_source=rss</link>
      <pubDate>Fri, 13 Nov 2026 12:00:00 +0000</pubDate>
      <description><![CDATA[<p>Matcha opening.</p>]]></description>
    </item></channel></rss>"""
    atom = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>Eater Award Winners</title>
      <link href="https://example.com/awards"/>
      <published>2026-11-10T12:00:00Z</published><summary>Awards.</summary></entry>
    </feed>"""
    fetched_at = datetime(2026, 11, 15, tzinfo=UTC)

    rss_rows = parse_feed(rss, feed=_feed(), fetched_at=fetched_at)
    atom_rows = parse_feed(atom, feed=_feed(), fetched_at=fetched_at)

    assert rss_rows[0]["url"] == "https://example.com/story"
    assert rss_rows[0]["summary"] == "Matcha opening."
    assert rss_rows[0]["content_hash"]
    assert atom_rows[0]["published_at"] == "2026-11-10T12:00:00+00:00"


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Shogun Matcha is Opening a Brick-and-Mortar Location", ("opening", "planned")),
        ("Potbelly Opens in Burleson", ("opening", "opened_or_opening")),
        ("Gong cha Launches Tea-ramisu Latte", ("menu_launch", "announced")),
        ("A Hoboken Pizza Spot Closes After 11 Years", ("closure", "closed_or_closing")),
    ],
)
def test_event_status_rules_distinguish_planned_opened_menu_and_closure(
    title: str, expected: tuple[str, str]
) -> None:
    assert classify_event(title) == expected


def test_real_67_record_benchmark_meets_spike_acceptance_targets() -> None:
    result = evaluate_benchmark(DEFAULT_BENCHMARK_PATH)

    assert result["benchmark"]["sample_count"] == 67
    assert result["benchmark"]["real_source_records"] is True
    assert result["benchmark"]["manually_reviewed"] is True
    assert result["restaurant_entity"]["precision"] >= 0.90
    assert result["event_classification"]["accuracy"] >= 0.85
    assert result["duplicate_detection"]["char_trigram_jaccard"]["recall"] >= 0.75
    assert result["evidence_traceability"] == 1.0
    assert result["unsupported_business_conclusions"] == 0
    assert result["unknown_demand_safe_fallback"] == 1.0
    assert (
        result["duplicate_detection"]["exact_title"]["recall"]
        < result["duplicate_detection"]["char_trigram_jaccard"]["recall"]
    )
    assert (
        result["duplicate_detection"]["char_trigram_jaccard"]["f1"]
        > result["duplicate_detection"]["tfidf"]["f1"]
    )


def test_attention_card_keeps_attention_menu_and_demand_semantically_separate() -> None:
    config = load_attention_config()
    documents = [
        _document("current-a", "Shogun Matcha is Opening", "2026-11-13T12:00:00+00:00"),
        _document(
            "current-b",
            "Matcha café guide for NYC",
            "2026-11-01T12:00:00+00:00",
            source_id="gothamist",
        ),
        _document("baseline-a", "Matcha menu launches", "2026-09-01T12:00:00+00:00"),
        _document("baseline-b", "Matcha drinks expand", "2026-08-15T12:00:00+00:00"),
        _document("older-a", "Matcha café profile", "2026-07-01T12:00:00+00:00"),
        _document("older-b", "Matcha tasting menu", "2026-06-01T12:00:00+00:00"),
    ]
    metadata = {
        "menu_pages": [
            {"entity": "Matchaful", "status": "ok", "topic_present": True},
            {"entity": "12 Matcha", "status": "ok", "topic_present": True},
        ]
    }

    first = build_attention_spike(
        documents=documents,
        snapshot_metadata=metadata,
        config=config,
        as_of=date(2026, 11, 15),
    )
    second = build_attention_spike(
        documents=documents,
        snapshot_metadata=metadata,
        config=config,
        as_of=date(2026, 11, 15),
    )

    assert first == second
    assert first["consumer_demand"] is None
    assert first["search_intent_momentum"] is None
    assert first["attention_momentum"]["value"] is None
    assert first["attention_momentum"]["duplicate_candidate_method"] == ("char_trigram_jaccard")
    assert first["attention_momentum"]["count_deduplication_method"].endswith("exact_title")
    assert first["attention_momentum"]["topic_mentions_excluded_outside_nyc"] == 0
    assert first["menu_adoption"]["status"] == "insufficient_history"
    assert first["market_opportunity_status"] == "insufficient_evidence"
    assert first["business_inference_confidence"] <= 0.25
    assert all(item["url"] for item in first["evidence"])
    validate_attention_card(first)

    observations = build_attention_observations(documents, config=config)
    assert observations
    assert all(row["signal_type"] == "media_topic_mention" for row in observations)
    assert all(row["source_url"] for row in observations)
    assert all(row["supporting_evidence_span"] for row in observations)


def test_global_topic_search_hit_is_not_misattributed_to_nyc() -> None:
    config = load_attention_config()
    atlanta = _document(
        "atlanta",
        "Shogun Matcha is Opening a Brick-and-Mortar Location",
        "2026-11-13T12:00:00+00:00",
        source_id="what_now_matcha_search",
    )
    atlanta["url"] = "https://whatnow.com/atlanta/restaurants/shogun-matcha/"
    nyc = _document(
        "nyc",
        "A matcha guide for New York City",
        "2026-11-12T12:00:00+00:00",
        source_id="what_now_matcha_search",
    )
    nyc["url"] = "https://whatnow.com/new-york/restaurants/matcha-guide/"
    card = build_attention_spike(
        documents=[atlanta, nyc],
        snapshot_metadata={
            "menu_pages": [{"entity": "Matchaful", "status": "ok", "topic_present": True}]
        },
        config=config,
        as_of=date(2026, 11, 15),
    )

    assert card["attention_momentum"]["topic_mentions_excluded_outside_nyc"] == 1
    assert all("atlanta" not in item["url"] for item in card["evidence"])


def test_snapshot_hash_mismatch_fails_closed(tmp_path: Path) -> None:
    documents = {"documents": []}
    menus = {"menu_pages": []}
    (tmp_path / "documents.json").write_text(json.dumps(documents), encoding="utf-8")
    (tmp_path / "menu_pages.json").write_text(json.dumps(menus), encoding="utf-8")
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "documents_sha256": "wrong",
                "menu_pages_sha256": "wrong",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(AttentionSignalError, match="hash"):
        load_attention_snapshot(tmp_path)


def test_one_unavailable_feed_does_not_break_other_source_ingestion(tmp_path: Path) -> None:
    rss = b"""<rss><channel><item><title>Matcha opens in NYC</title>
    <link>https://example.com/matcha</link>
    <pubDate>Fri, 13 Nov 2026 12:00:00 +0000</pubDate>
    <description>Matcha cafe.</description></item></channel></rss>"""

    class Response:
        status_code = 200
        content = rss
        text = "<html><title>Official Matcha Menu</title>matcha latte</html>"

        @staticmethod
        def raise_for_status() -> None:
            return None

    class Session:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, *_: object, **__: object) -> Response:
            self.calls += 1
            if self.calls == 2:
                raise requests.Timeout("simulated unavailable feed")
            return Response()

    config = load_attention_config()
    config["feeds"] = [config["feeds"][0], config["feeds"][1]]
    config["menu_pages"] = [config["menu_pages"][0]]
    snapshot = extract_attention_snapshot(
        config=config,
        raw_root=tmp_path,
        session=Session(),
        now=datetime(2026, 11, 15, 12, tzinfo=UTC),
    )
    documents, metadata = load_attention_snapshot(snapshot)

    assert len(documents) == 1
    statuses = {row["source_id"]: row["status"] for row in metadata["manifest"]["sources"]}
    assert statuses[config["feeds"][0]["id"]] == "ok"
    assert statuses[config["feeds"][1]["id"]] == "unavailable"
