from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import requests

from src.candidate_extraction import extract_candidate_mentions
from src.candidate_normalization import TopicNormalizer
from src.candidate_weekly_metrics import build_candidate_weekly_report
from src.discovery_benchmark import evaluate as evaluate_general_benchmark
from src.discovery_history_backfill import (
    build_history_reports,
    extract_history_bundle,
    load_history_config,
)
from src.discovery_ingestion import (
    assess_relevance,
    extract_discovery_snapshot,
    load_discovery_config,
    load_discovery_snapshot,
    sampling_frame_hash,
)
from src.event_deduplication import cluster_business_events
from src.publish_supabase import SupabasePublishError
from src.publish_trend_discovery import _validate_report
from src.trend_evaluation import evaluate_trend_history


def _discovery_document(
    identifier: str,
    title: str,
    *,
    publisher: str = "Publisher A",
    source_family: str = "editorial_news",
    published_at: str = "2026-11-12T12:00:00+00:00",
) -> dict[str, object]:
    return {
        "document_id": hashlib.sha256(identifier.encode()).hexdigest(),
        "source_id": publisher.lower().replace(" ", "_"),
        "source_name": publisher,
        "source_type": "nyc_restaurant_media",
        "source_family": source_family,
        "publisher": publisher,
        "sampling_frame_id": "test_general_v1",
        "reliability_tier": "B_editorial",
        "title": title,
        "normalized_title": title.casefold(),
        "url": f"https://example.com/{identifier}",
        "published_at": published_at,
        "fetched_at": "2026-11-16T11:00:00+00:00",
        "summary": f"A New York City restaurant report about {title}",
        "content_hash": hashlib.sha256(title.encode()).hexdigest(),
        "geography": "NYC",
        "geography_confidence": 0.98,
        "restaurant_relevance_confidence": 0.96,
        "discovery_eligible": True,
        "document_cluster_id": hashlib.sha256(f"cluster-{identifier}".encode()).hexdigest(),
        "is_document_representative": True,
        "document_duplicate_count": 0,
        "cluster_publishers": [publisher],
        "cluster_source_families": [source_family],
    }


def _metric(
    week_start: date,
    events: int,
    *,
    frame_hash: str = "a" * 64,
    completeness: float = 1.0,
) -> dict[str, object]:
    return {
        "candidate_id": "blind_topic",
        "week_start": week_start.isoformat(),
        "week_end": (week_start + timedelta(days=6)).isoformat(),
        "sampling_frame_id": "general_v1",
        "sampling_frame_hash": frame_hash,
        "mention_count": events,
        "unique_document_count": events,
        "unique_event_count": events,
        "unique_publisher_count": 2,
        "source_family_count": 2,
        "duplicate_concentration": 0.0,
        "sampling_completeness": completeness,
    }


def test_discovery_config_has_no_topic_bound_sources() -> None:
    config = load_discovery_config()
    assert config["sources"]
    assert all("trend_id" not in source and "query" not in source for source in config["sources"])
    assert config["sampling_frame"]["sampling_frame_id"] == "nyc_restaurant_editorial_v1"


def test_history_config_is_topic_agnostic_and_requires_twelve_weeks() -> None:
    config = load_history_config()
    assert config["sampling_frame"]["history_weeks"] >= 12
    assert all("trend_id" not in source for source in config["sources"])
    serialized = json.dumps(config["sources"]).casefold()
    assert all(topic not in serialized for topic in ("matcha", "omakase", "korean fried"))


@pytest.mark.skipif(
    not Path("data/processed/nyc_restaurant_inspections.duckdb").exists(),
    reason="needs the local DuckDB mart (data/ is not committed)",
)
def test_real_general_corpus_benchmark_meets_safety_and_precision_gates() -> None:
    result = evaluate_general_benchmark()
    assert result["benchmark"]["sample_count"] == 60
    assert result["benchmark"]["manually_reviewed"] is True
    assert result["event_classification"]["accuracy"] >= 0.85
    assert result["restaurant_entity_dictionary_match"]["precision"] >= 0.90
    assert result["evidence_traceability"]["rate"] == 1.0
    assert result["safety"]["unsupported_business_conclusions"] == 0
    assert result["safety"]["consumer_demand_inferred"] is False
    assert result["selected_lightweight_method"] == "tfidf"
    holdout = result["calibrated_duplicate_event_detection"]["methods"]["tfidf"]["holdout"]
    assert holdout["recall"] >= 0.75
    assert result["architecture_decision"]["embedding"] == "defer_pending_out_of_sample_gain"


def test_sampling_frame_hash_changes_when_source_membership_changes() -> None:
    config = load_discovery_config()
    original = sampling_frame_hash(config)
    changed = {**config, "sources": config["sources"][:-1]}
    assert sampling_frame_hash(changed) != original


def test_relevance_keeps_ingestion_topic_agnostic() -> None:
    config = load_discovery_config()
    source = config["sources"][1]
    relevant = assess_relevance(
        {
            "title": "A Brooklyn restaurant adds an ube latte",
            "summary": "The cafe menu launched this week.",
        },
        source,
        config,
    )
    irrelevant = assess_relevance(
        {"title": "Subway service changes", "summary": "Weekend train work."},
        source,
        config,
    )
    assert relevant["discovery_eligible"] is True
    assert irrelevant["discovery_eligible"] is False
    assert "trend_id" not in relevant


def test_blind_unknown_phrase_is_rediscovered_without_registry_alias() -> None:
    taxonomy = json.loads(Path("config/topic_taxonomy.json").read_text(encoding="utf-8"))
    taxonomy["known_topics"] = [
        row for row in taxonomy["known_topics"] if row["canonical_label"] != "Ube latte"
    ]
    normalizer = TopicNormalizer(taxonomy, {"version": 1, "topics": []})
    documents = [
        _discovery_document("a", "A new ube latte lands at a Brooklyn cafe"),
        _discovery_document(
            "b",
            "Queens bakery launches its ube latte",
            publisher="Publisher B",
            source_family="local_news",
        ),
    ]
    result = extract_candidate_mentions(documents, normalizer, taxonomy=taxonomy)
    ube = [row for row in result["candidate_topics"] if row["canonical_label"] == "Ube Latte"]
    assert len(ube) == 1
    assert ube[0]["status"] == "new_candidate"
    assert ube[0]["candidate_type"] == "dish_beverage"
    assert sum(row["candidate_id"] == ube[0]["candidate_id"] for row in result["mentions"]) == 2


def test_restaurant_brand_is_not_misclassified_as_unknown_dish() -> None:
    taxonomy = json.loads(Path("config/topic_taxonomy.json").read_text(encoding="utf-8"))
    normalizer = TopicNormalizer(taxonomy, {"version": 1, "topics": []})
    documents = [
        _discovery_document("brand-a", "Bacio di Latte will open in the West Village"),
        _discovery_document(
            "brand-b",
            "Bacio di Latte debuts a New York City store",
            publisher="Publisher B",
            source_family="trade_media",
        ),
    ]
    result = extract_candidate_mentions(documents, normalizer, taxonomy=taxonomy)
    labels = {row["canonical_label"] for row in result["candidate_topics"]}
    assert "Bacio Di Latte" not in labels
    assert "Di Latte" not in labels
    assert "Opening" in labels


def test_unknown_phrase_with_ampersand_remains_matchable_across_weeks() -> None:
    taxonomy = json.loads(Path("config/topic_taxonomy.json").read_text(encoding="utf-8"))
    normalizer = TopicNormalizer(taxonomy, {"version": 1, "topics": []})
    documents = [
        _discovery_document("bar-a", "A new Brooklyn bar & restaurant opens"),
        _discovery_document(
            "bar-b",
            "Queens bar and restaurant adds dinner",
            publisher="Publisher B",
        ),
    ]
    result = extract_candidate_mentions(documents, normalizer, taxonomy=taxonomy)
    topic = next(
        row for row in result["candidate_topics"] if row["canonical_label"] == "Bar And Restaurant"
    )
    registry = {
        "version": 1,
        "topics": [
            {
                "candidate_id": topic["candidate_id"],
                "label": topic["canonical_label"],
                "candidate_type": topic["candidate_type"],
                "status": "watching",
                "aliases": topic["aliases"],
            }
        ],
    }
    later = extract_candidate_mentions(
        [_discovery_document("bar-c", "Another NYC bar & restaurant opens")],
        TopicNormalizer(taxonomy, registry),
        taxonomy=taxonomy,
    )
    assert topic["candidate_id"] in {row["candidate_id"] for row in later["mentions"]}


def test_event_dedup_counts_two_publishers_as_one_business_event() -> None:
    documents = [
        _discovery_document("a", "Cafe Aurora opens a new Brooklyn bakery cafe"),
        _discovery_document(
            "b",
            "Cafe Aurora debuts its Brooklyn bakery cafe",
            publisher="Publisher B",
            source_family="local_news",
        ),
    ]
    mentions = [
        {"document_id": row["document_id"], "candidate_id": "bakery_cafe"} for row in documents
    ]
    result = cluster_business_events(documents, mentions, similarity_threshold=0.15)
    assert len(result["event_clusters"]) == 1
    assert result["event_clusters"][0]["document_count"] == 2
    assert len(result["event_clusters"][0]["publishers"]) == 2


def test_event_dedup_uses_shared_brand_when_headlines_are_dissimilar() -> None:
    left = _discovery_document(
        "voodoo-a",
        "Portland's Very Late-Night Doughnuts Come to NYC",
        published_at="2026-11-10T12:00:00+00:00",
    )
    left["summary"] = "Portland's Voodoo Doughnut is finally opening in Union Square."
    right = _discovery_document(
        "voodoo-b",
        "New York City Is Getting a Doughnut Shop With a Hot Dog-Inspired Creation",
        publisher="Publisher B",
        source_family="local_news",
        published_at="2026-11-16T12:00:00+00:00",
    )
    right["summary"] = "Voodoo Doughnut is opening a new store in New York City."
    mentions = [
        {"document_id": row["document_id"], "candidate_id": "doughnut_shop"}
        for row in (left, right)
    ]
    result = cluster_business_events([left, right], mentions)
    assert len(result["event_clusters"]) == 1
    assert result["event_clusters"][0]["entity"] == "voodoo doughnut"


def test_twelve_comparable_weeks_can_validate_attention_trend() -> None:
    start = date(2026, 8, 24)
    metrics = [
        _metric(start + timedelta(weeks=index), 1 if index < 8 else 3) for index in range(12)
    ]
    result = evaluate_trend_history(metrics)
    assert result["comparable_weeks"] == 12
    assert result["trend_status"] == "validated_attention_trend"
    assert result["growth"] == 2.0
    assert result["persistence"] == 1.0
    assert result["trend_confidence"] > 0.8


def test_missing_week_prevents_twelve_week_validation() -> None:
    start = date(2026, 8, 24)
    metrics = [
        _metric(start + timedelta(weeks=index), 1 if index < 8 else 3)
        for index in range(12)
        if index != 7
    ]
    result = evaluate_trend_history(metrics)
    assert result["comparable_weeks"] == 4
    assert result["trend_status"] != "validated_attention_trend"
    assert "requires_12_consecutive_weeks" in result["failure_reasons"]


def test_sampling_frame_change_resets_comparable_history() -> None:
    start = date(2026, 8, 24)
    metrics = [
        _metric(
            start + timedelta(weeks=index),
            1 if index < 8 else 3,
            frame_hash="a" * 64 if index < 8 else "b" * 64,
        )
        for index in range(12)
    ]
    result = evaluate_trend_history(metrics)
    assert result["comparable_weeks"] == 4
    assert result["trend_status"] == "sampling_frame_changed"
    assert "sampling_frame_changed" in result["failure_reasons"]


def test_feed_outage_cannot_validate_or_manufacture_decline() -> None:
    start = date(2026, 8, 24)
    metrics = [
        _metric(
            start + timedelta(weeks=index),
            1 if index < 8 else 3,
            completeness=0.4 if index == 11 else 1.0,
        )
        for index in range(12)
    ]
    result = evaluate_trend_history(metrics)
    assert result["trend_status"] != "validated_attention_trend"
    assert "current_window_sampling_incomplete" in result["failure_reasons"]


def test_candidate_report_keeps_discovery_score_separate_from_confidence() -> None:
    documents = [
        _discovery_document("a", "A new ube latte lands at a Brooklyn cafe"),
        _discovery_document(
            "b",
            "Queens bakery launches an ube latte",
            publisher="Publisher B",
            source_family="local_news",
        ),
    ]
    manifest = {
        "snapshot_id": "20261116T110000Z",
        "week_start": "2026-11-09",
        "week_end": "2026-11-15",
        "sampling_frame_id": "test_general_v1",
        "sampling_frame_hash": "a" * 64,
        "sampling_completeness": 1.0,
        "documents_sha256": "b" * 64,
        "sources": [],
    }
    report = build_candidate_weekly_report(documents, manifest)
    card = next(row for row in report["candidate_cards"] if row["canonical_label"] == "Ube latte")
    assert card["discovery_score"] > 0
    assert card["trend_confidence"] < 0.8
    assert card["lifecycle_status"] != "validated_attention_trend"
    assert len(card["candidate_card_id"]) == 64


def test_discovery_report_manifest_fails_closed_after_tampering() -> None:
    report = json.loads(Path("reports/trend_discovery.json").read_text(encoding="utf-8"))
    _validate_report(report)
    report["sampling_completeness"] = 0.1
    with pytest.raises(SupabasePublishError, match="manifest hash"):
        _validate_report(report)


def test_tracked_candidate_emits_zero_metric_when_absent_this_week() -> None:
    manifest = {
        "snapshot_id": "20261116T110000Z",
        "week_start": "2026-11-09",
        "week_end": "2026-11-15",
        "sampling_frame_id": "test_general_v1",
        "sampling_frame_hash": "a" * 64,
        "sampling_completeness": 1.0,
        "documents_sha256": "b" * 64,
        "sources": [],
    }
    tracked = {
        "candidate_id": "tracked_ube",
        "label": "Ube latte",
        "candidate_type": "dish_beverage",
        "status": "watching",
        "trend_id": None,
        "aliases": ["ube latte"],
    }
    report = build_candidate_weekly_report(
        [],
        manifest,
        tracked_candidates=[tracked],
        history_source="test_registry",
    )
    assert report["candidate_weekly_metrics"][0]["candidate_id"] == "tracked_ube"
    assert report["candidate_weekly_metrics"][0]["unique_document_count"] == 0
    assert report["candidate_weekly_metrics"][0]["unique_event_count"] == 0
    assert report["candidate_topics"][0]["observed_in_run"] is False
    assert report["history_source"] == "test_registry"


def test_discovery_ingestion_is_idempotent_in_content_and_records_partial_source(
    tmp_path: Path,
) -> None:
    rss = b"""<rss><channel><item><title>Brooklyn cafe launches ube latte</title>
    <link>https://example.com/ube</link>
    <pubDate>Thu, 12 Nov 2026 12:00:00 +0000</pubDate>
    <description>New York City restaurant menu.</description></item></channel></rss>"""

    class Response:
        status_code = 200
        content = rss

        @staticmethod
        def raise_for_status() -> None:
            return None

    class Session:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, *_: object, **__: object) -> Response:
            self.calls += 1
            if self.calls == 2:
                raise requests.Timeout("simulated feed outage")
            return Response()

    config = load_discovery_config()
    config["sources"] = config["sources"][:2]
    snapshot = extract_discovery_snapshot(
        config,
        raw_root=tmp_path,
        session=Session(),
        now=datetime(2026, 11, 16, 11, tzinfo=UTC),
    )
    documents, manifest = load_discovery_snapshot(snapshot)
    assert len(documents) == 1
    assert manifest["sampling_completeness"] == 0.5
    assert [row["status"] for row in manifest["sources"]] == ["ok", "unavailable"]


def test_real_history_shape_emits_twelve_weeks_and_zero_mentions(tmp_path: Path) -> None:
    class Response:
        status_code = 200

        def __init__(self, content: bytes) -> None:
            self.content = content

        @staticmethod
        def raise_for_status() -> None:
            return None

    class Session:
        def get(self, _: str, **kwargs: object) -> Response:
            params = kwargs["params"]
            assert isinstance(params, dict)
            query = str(params["q"])
            start_text = query.split("after:", 1)[1].split()[0]
            published = datetime.fromisoformat(start_text).replace(hour=12, tzinfo=UTC)
            week = published.strftime("%Y%m%d")
            is_cafe = query.startswith("NYC")
            title = (
                "Brooklyn cafe adds an ube latte"
                if is_cafe
                else "New York restaurant opens a Korean dining room"
            )
            suffix = "cafe" if is_cafe else "restaurant"
            rss = f"""<rss><channel><item>
            <title>{title} - {suffix}.example</title>
            <link>https://publisher.example/{week}/{suffix}</link>
            <pubDate>{published.strftime("%a, %d %b %Y %H:%M:%S +0000")}</pubDate>
            <description>New York City restaurant coverage.</description>
            </item></channel></rss>""".encode()
            return Response(rss)

    config = load_history_config()
    bundle = extract_history_bundle(
        config,
        last_completed_week_start=date(2026, 11, 9),
        raw_root=tmp_path / "raw",
        session=Session(),
        fetched_at=datetime(2026, 11, 18, 12, tzinfo=UTC),
        sleep=lambda _: None,
    )
    summary = build_history_reports(
        bundle,
        staging_root=tmp_path / "staging",
        summary_path=tmp_path / "summary.json",
    )
    assert summary["week_count"] == 12
    assert summary["first_week_start"] == "2026-08-24"
    assert summary["last_week_end"] == "2026-11-15"
    assert summary["candidate_history_weeks"]["matcha_cafe"] == 12
    assert summary["zero_mention_metric_count"] >= 36
    assert all(row["sampling_completeness"] == 1.0 for row in summary["weeks"])
    assert {row["sampling_frame_id"] for row in summary["final_evaluations"].values()} == {
        "google_news_nyc_restaurant_general_v1"
    }
