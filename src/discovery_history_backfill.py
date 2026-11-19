"""Build and optionally publish 12 real weekly general-frame Discovery snapshots."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from datetime import time as datetime_time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests

from src.attention_signals import (
    AttentionSignalError,
    _canonical_json,
    _sha256_bytes,
    normalize_title,
    parse_feed,
)
from src.candidate_extraction import extract_candidate_mentions
from src.candidate_normalization import TopicNormalizer
from src.candidate_weekly_metrics import build_candidate_weekly_report
from src.config import get_settings
from src.discovery_ingestion import _document_clusters
from src.publish_trend_discovery import publish_discovery_report

CONFIG_PATH = Path("config/discovery_history_sources.json")
RAW_ROOT = Path("data/discovery/history")
STAGING_ROOT = Path("data/discovery/staging/history")
SUMMARY_PATH = Path("reports/discovery_history_backfill.json")
PUBLISH_SUMMARY_PATH = Path("reports/supabase_discovery_history_publish_report.json")
BACKFILL_VERSION = 1


class DiscoveryHistoryError(RuntimeError):
    """Raised when historical general-frame data is invalid or irreproducible."""


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DiscoveryHistoryError(f"Cannot read valid JSON: {path}") from exc
    if not isinstance(value, dict):
        raise DiscoveryHistoryError(f"Expected JSON object: {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def load_history_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    config = _read_json(path)
    if config.get("version") != BACKFILL_VERSION:
        raise DiscoveryHistoryError("Unsupported Discovery history config version")
    sources = config.get("sources", [])
    if not sources or len({row.get("source_id") for row in sources}) != len(sources):
        raise DiscoveryHistoryError("Historical sources require unique source IDs")
    if any("trend_id" in row for row in sources):
        raise DiscoveryHistoryError("Historical Discovery sources cannot bind trend IDs")
    if config.get("provider", {}).get("adapter") not in {
        "gdelt_doc_v2",
        "google_news_rss",
    }:
        raise DiscoveryHistoryError("Unsupported historical provider adapter")
    if int(config["sampling_frame"]["history_weeks"]) < 12:
        raise DiscoveryHistoryError("Historical Discovery requires at least 12 weeks")
    return config


def history_sampling_frame_hash(config: dict[str, Any]) -> str:
    payload = {
        "sampling_frame_id": config["sampling_frame"]["sampling_frame_id"],
        "maximum_records_per_query": config["sampling_frame"]["maximum_records_per_query"],
        "provider_adapter": config["provider"]["adapter"],
        "provider_endpoint": config["provider"]["endpoint"],
        "sources": [
            {key: source[key] for key in ("source_id", "source_family", "scope", "query")}
            for source in sorted(config["sources"], key=lambda row: row["source_id"])
        ],
    }
    return _sha256_bytes(_canonical_json(payload).encode())


def _stable_id(namespace: str, *values: Any) -> str:
    return hashlib.sha256(
        "|".join([namespace, *(str(value) for value in values)]).encode()
    ).hexdigest()


def _canonical_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, "", ""))


def _clean_title(value: str) -> str:
    return " ".join(html.unescape(value or "").split())[:300]


def _parse_seen_date(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except (TypeError, ValueError) as exc:
        raise DiscoveryHistoryError(f"Invalid GDELT seendate: {value!r}") from exc


def _article_document(
    article: dict[str, Any],
    source: dict[str, Any],
    *,
    fetched_at: datetime,
    frame_id: str,
) -> dict[str, Any] | None:
    title = _clean_title(str(article.get("title") or ""))
    url = _canonical_url(str(article.get("url") or ""))
    if not title or not url.startswith(("http://", "https://")):
        return None
    published = _parse_seen_date(str(article.get("seendate") or ""))
    publisher = str(article.get("domain") or urlsplit(url).netloc).casefold()
    content_hash = _sha256_bytes(
        _canonical_json(
            {"title": title, "url": url, "published_at": published.isoformat()}
        ).encode()
    )
    return {
        "document_id": _stable_id("gdelt_document", url, content_hash),
        "source_id": source["source_id"],
        "source_name": f"GDELT · {publisher}",
        "source_type": source["scope"],
        "source_family": source["source_family"],
        "publisher": publisher,
        "sampling_frame_id": frame_id,
        "reliability_tier": source["reliability_tier"],
        "title": title,
        "normalized_title": normalize_title(title),
        "url": url,
        "published_at": published.isoformat(),
        "fetched_at": fetched_at.isoformat(),
        "summary": "",
        "content_hash": content_hash,
        "geography": "NYC",
        "geography_confidence": 0.82,
        "restaurant_relevance_confidence": 0.82,
        "discovery_eligible": True,
    }


def _google_news_documents(
    response: requests.Response,
    source: dict[str, Any],
    *,
    fetched_at: datetime,
    frame_id: str,
    week_start: date,
    week_end: date,
) -> list[dict[str, Any]]:
    parsed = parse_feed(
        response.content,
        feed={
            "id": source["source_id"],
            "name": source["name"],
            "scope": source["scope"],
            "reliability_tier": source["reliability_tier"],
        },
        fetched_at=fetched_at,
    )
    documents: list[dict[str, Any]] = []
    for document in parsed:
        if not document.get("published_at"):
            continue
        published = date.fromisoformat(str(document["published_at"])[:10])
        if not week_start <= published <= week_end:
            continue
        title = document["title"]
        publisher = "Google News"
        if " - " in title:
            title, publisher = title.rsplit(" - ", 1)
            title = title.strip()
            publisher = publisher.strip()
        content_hash = _sha256_bytes(
            _canonical_json(
                {
                    "title": title,
                    "url": document["url"],
                    "published_at": document["published_at"],
                    "summary": document.get("summary") or "",
                }
            ).encode()
        )
        documents.append(
            {
                **document,
                "document_id": _stable_id(
                    "google_news_general_document", document["url"], content_hash
                ),
                "title": title,
                "normalized_title": normalize_title(title),
                "content_hash": content_hash,
                "source_family": source["source_family"],
                "publisher": publisher,
                "sampling_frame_id": frame_id,
                "geography": "NYC",
                "geography_confidence": 0.86,
                "restaurant_relevance_confidence": 0.86,
                "discovery_eligible": True,
            }
        )
    return documents


def _week_ranges(last_completed_week_start: date, count: int) -> list[tuple[date, date]]:
    first = last_completed_week_start - timedelta(weeks=count - 1)
    return [
        (first + timedelta(weeks=index), first + timedelta(weeks=index, days=6))
        for index in range(count)
    ]


def _gdelt_timestamp(day: date, *, end: bool) -> str:
    value = datetime.combine(
        day,
        datetime_time(23, 59, 59) if end else datetime_time(0, 0, 0),
        tzinfo=UTC,
    )
    return value.strftime("%Y%m%d%H%M%S")


def extract_history_bundle(
    config: dict[str, Any],
    *,
    last_completed_week_start: date,
    raw_root: Path = RAW_ROOT,
    session: requests.Session | None = None,
    fetched_at: datetime | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Path:
    """Fetch every week independently and retain provider responses by hash."""

    fetched_at = (fetched_at or datetime.now(UTC)).astimezone(UTC)
    backfill_id = fetched_at.strftime("%Y%m%dT%H%M%SZ")
    root = raw_root / backfill_id
    root.mkdir(parents=True, exist_ok=False)
    http = session or requests.Session()
    provider = config["provider"]
    frame = config["sampling_frame"]
    frame_hash = history_sampling_frame_hash(config)
    weeks: list[dict[str, Any]] = []
    request_number = 0
    for week_start, week_end in _week_ranges(
        last_completed_week_start, int(frame["history_weeks"])
    ):
        documents: list[dict[str, Any]] = []
        source_status: list[dict[str, Any]] = []
        for source in config["sources"]:
            if request_number:
                sleep(float(provider["minimum_request_interval_seconds"]))
            request_number += 1
            if provider["adapter"] == "google_news_rss":
                params = {
                    "q": (
                        f"{source['query']} after:{week_start.isoformat()} "
                        f"before:{(week_end + timedelta(days=1)).isoformat()}"
                    ),
                    "hl": "en-US",
                    "gl": "US",
                    "ceid": "US:en",
                }
            else:
                params = {
                    "query": source["query"],
                    "mode": "ArtList",
                    "format": "json",
                    "sort": "DateDesc",
                    "maxrecords": int(frame["maximum_records_per_query"]),
                    "startdatetime": _gdelt_timestamp(week_start, end=False),
                    "enddatetime": _gdelt_timestamp(week_end, end=True),
                }
            response: requests.Response | None = None
            error: Exception | None = None
            for attempt in range(1, int(provider["maximum_retries"]) + 1):
                try:
                    response = http.get(
                        provider["endpoint"],
                        params=params,
                        timeout=int(provider["timeout_seconds"]),
                        headers={
                            "User-Agent": (
                                "NYCRestaurantMarketTrendResearch/1.0 "
                                "(+historical-general-news-metadata)"
                            )
                        },
                    )
                    if response.status_code == 429:
                        sleep(float(provider["minimum_request_interval_seconds"]))
                        continue
                    response.raise_for_status()
                    break
                except (requests.RequestException, ValueError) as exc:
                    error = exc
                    response = None
                    if attempt < int(provider["maximum_retries"]):
                        sleep(float(provider["minimum_request_interval_seconds"]))
            if response is None:
                source_status.append(
                    {
                        "source_id": source["source_id"],
                        "source_family": source["source_family"],
                        "publisher": provider["name"],
                        "status": "unavailable",
                        "error_type": type(error).__name__ if error else "rate_limited",
                        "document_count": 0,
                        "eligible_document_count": 0,
                        "sampling_fraction": 0.0,
                    }
                )
                continue
            try:
                if provider["adapter"] == "google_news_rss":
                    parsed = _google_news_documents(
                        response,
                        source,
                        fetched_at=fetched_at,
                        frame_id=frame["sampling_frame_id"],
                        week_start=week_start,
                        week_end=week_end,
                    )
                    raw_result_count = len(parsed)
                else:
                    payload = response.json()
                    articles = payload.get("articles", [])
                    if not isinstance(articles, list):
                        raise DiscoveryHistoryError("GDELT articles payload is not a list")
                    parsed = [
                        document
                        for article in articles
                        if (
                            document := _article_document(
                                article,
                                source,
                                fetched_at=fetched_at,
                                frame_id=frame["sampling_frame_id"],
                            )
                        )
                        is not None
                    ]
                    raw_result_count = len(articles)
            except (ValueError, DiscoveryHistoryError, AttentionSignalError) as exc:
                source_status.append(
                    {
                        "source_id": source["source_id"],
                        "source_family": source["source_family"],
                        "publisher": provider["name"],
                        "status": "unavailable",
                        "error_type": type(exc).__name__,
                        "document_count": 0,
                        "eligible_document_count": 0,
                        "sampling_fraction": 0.0,
                    }
                )
                continue
            documents.extend(parsed)
            saturated = raw_result_count >= int(frame["maximum_records_per_query"])
            sampling_fraction = float(frame["saturated_query_completeness"]) if saturated else 1.0
            source_status.append(
                {
                    "source_id": source["source_id"],
                    "source_family": source["source_family"],
                    "publisher": provider["name"],
                    "status": "ok",
                    "http_status": response.status_code,
                    "response_sha256": _sha256_bytes(response.content),
                    "document_count": len(parsed),
                    "eligible_document_count": len(parsed),
                    "result_saturated": saturated,
                    "sampling_fraction": sampling_fraction,
                }
            )
        by_document = {row["document_id"]: row for row in documents}
        clustered = _document_clusters([by_document[key] for key in sorted(by_document)])
        payload = {"documents": clustered}
        successful = sum(row["status"] == "ok" for row in source_status)
        completeness = sum(row["sampling_fraction"] for row in source_status) / len(source_status)
        snapshot_id = f"{provider['adapter']}-{week_start.isoformat()}"
        manifest = {
            "snapshot_id": snapshot_id,
            "fetched_at": fetched_at.isoformat(),
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "config_version": config["version"],
            "pipeline_version": config["pipeline_version"],
            "provider_name": provider["name"],
            "provider_adapter": provider["adapter"],
            "sampling_frame_id": frame["sampling_frame_id"],
            "sampling_frame_hash": frame_hash,
            "sampling_completeness": round(completeness, 6),
            "expected_source_count": len(source_status),
            "successful_source_count": successful,
            "sources": source_status,
            "documents_sha256": _sha256_bytes(_canonical_json(payload).encode()),
            "storage_policy": (
                "article title, aggregator URL, observed date, publisher, and hashes only"
            ),
        }
        week_dir = root / week_start.isoformat()
        _write_json(week_dir / "documents.json", payload)
        _write_json(week_dir / "manifest.json", manifest)
        weeks.append(
            {
                "week_start": week_start.isoformat(),
                "week_end": week_end.isoformat(),
                "path": week_start.isoformat(),
                "document_count": len(clustered),
                "sampling_completeness": manifest["sampling_completeness"],
            }
        )
        print(
            json.dumps(
                {
                    "week_start": week_start.isoformat(),
                    "documents": len(clustered),
                    "sampling_completeness": manifest["sampling_completeness"],
                }
            ),
            flush=True,
        )
    index = {
        "backfill_version": BACKFILL_VERSION,
        "backfill_id": backfill_id,
        "fetched_at": fetched_at.isoformat(),
        "sampling_frame_id": frame["sampling_frame_id"],
        "sampling_frame_hash": frame_hash,
        "weeks": weeks,
    }
    index["manifest_hash"] = _sha256_bytes(_canonical_json(index).encode())
    _write_json(root / "index.json", index)
    return root


def load_history_bundle(root: Path) -> list[tuple[list[dict[str, Any]], dict[str, Any]]]:
    index = _read_json(root / "index.json")
    expected = index.get("manifest_hash")
    unhashed = {key: value for key, value in index.items() if key != "manifest_hash"}
    actual = _sha256_bytes(_canonical_json(unhashed).encode())
    if expected != actual:
        raise DiscoveryHistoryError("Historical bundle manifest hash mismatch")
    weeks = []
    for week in index["weeks"]:
        payload = _read_json(root / week["path"] / "documents.json")
        manifest = _read_json(root / week["path"] / "manifest.json")
        if _sha256_bytes(_canonical_json(payload).encode()) != manifest["documents_sha256"]:
            raise DiscoveryHistoryError(f"Historical week hash mismatch: {week['week_start']}")
        weeks.append((payload["documents"], manifest))
    return weeks


def _cohort_registry(
    all_documents: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, date]]:
    normalizer = TopicNormalizer.from_files()
    extracted = extract_candidate_mentions(all_documents, normalizer)
    known = _read_json(Path("config/known_topic_registry.json"))["topics"]
    known_ids = {row["candidate_id"] for row in known}
    registry = {row["candidate_id"]: dict(row) for row in known}
    for topic in extracted["candidate_topics"]:
        current = registry.get(topic["candidate_id"])
        if current:
            current["aliases"] = sorted(
                set([*current.get("aliases", []), *topic.get("aliases", [])])
            )
            continue
        registry[topic["candidate_id"]] = {
            "candidate_id": topic["candidate_id"],
            "label": topic["canonical_label"],
            "candidate_type": topic["candidate_type"],
            "status": topic["status"],
            "trend_id": topic.get("promoted_trend_id"),
            "aliases": topic["aliases"],
        }
    mention_dates: dict[str, dict[str, date]] = defaultdict(dict)
    for mention in extracted["mentions"]:
        if not mention.get("published_at"):
            continue
        observed = date.fromisoformat(str(mention["published_at"])[:10])
        mention_dates[mention["candidate_id"]][mention["document_id"]] = observed
    minimum = int(
        _read_json(Path("config/topic_taxonomy.json"))["unknown_phrase_extraction"][
            "minimum_unique_documents"
        ]
    )
    active_from: dict[str, date] = {}
    for candidate_id in list(registry):
        dates = sorted(mention_dates.get(candidate_id, {}).values())
        if candidate_id not in known_ids and len(dates) < minimum:
            del registry[candidate_id]
            continue
        if not dates:
            continue
        registry[candidate_id]["first_seen_at"] = dates[0].isoformat()
        active_from[candidate_id] = dates[min(minimum, len(dates)) - 1]
    return sorted(registry.values(), key=lambda row: row["candidate_id"]), active_from


def build_history_reports(
    bundle_root: Path,
    *,
    staging_root: Path = STAGING_ROOT,
    summary_path: Path = SUMMARY_PATH,
) -> dict[str, Any]:
    weeks = load_history_bundle(bundle_root)
    all_documents = [document for documents, _ in weeks for document in documents]
    cohort, active_from = _cohort_registry(all_documents)
    taxonomy = _read_json(Path("config/topic_taxonomy.json"))
    normalizer = TopicNormalizer(taxonomy, {"version": 1, "topics": cohort})
    output_root = staging_root / bundle_root.name
    history: dict[str, list[dict[str, Any]]] = defaultdict(list)
    report_paths: list[str] = []
    week_summaries: list[dict[str, Any]] = []
    known_registry = _read_json(Path("config/known_topic_registry.json"))["topics"]
    known_ids = {row["candidate_id"] for row in known_registry}
    for documents, manifest in weeks:
        week_end = date.fromisoformat(manifest["week_end"])
        active = [
            row
            for row in cohort
            if row["candidate_id"] in known_ids
            or active_from.get(row["candidate_id"], date.max) <= week_end
        ]
        report = build_candidate_weekly_report(
            documents,
            manifest,
            history_by_candidate=dict(history),
            normalizer=normalizer,
            tracked_candidates=active,
            history_source=(f"{manifest['provider_adapter']}_history_backfill_previous_weeks"),
        )
        report_path = output_root / f"{manifest['week_start']}.json"
        _write_json(report_path, report)
        report_paths.append(str(report_path))
        for metric in report["candidate_weekly_metrics"]:
            history[metric["candidate_id"]].append(metric)
        week_summaries.append(
            {
                "week_start": manifest["week_start"],
                "week_end": manifest["week_end"],
                "document_count": report["document_count"],
                "eligible_document_count": report["eligible_document_count"],
                "sampling_completeness": report["sampling_completeness"],
                "metric_count": len(report["candidate_weekly_metrics"]),
                "candidate_card_count": len(report["candidate_cards"]),
            }
        )
    final_evaluations = {
        row["candidate_id"]: row
        for row in json.loads(Path(report_paths[-1]).read_text(encoding="utf-8"))[
            "trend_evaluations"
        ]
    }
    summary = {
        "backfill_version": BACKFILL_VERSION,
        "backfill_id": bundle_root.name,
        "sampling_frame_id": weeks[0][1]["sampling_frame_id"],
        "sampling_frame_hash": weeks[0][1]["sampling_frame_hash"],
        "week_count": len(weeks),
        "first_week_start": weeks[0][1]["week_start"],
        "last_week_end": weeks[-1][1]["week_end"],
        "document_count": len(all_documents),
        "cohort_candidate_count": len(cohort),
        "candidate_history_weeks": {
            candidate_id: len(metrics) for candidate_id, metrics in sorted(history.items())
        },
        "zero_mention_metric_count": sum(
            metric["unique_document_count"] == 0
            for metrics in history.values()
            for metric in metrics
        ),
        "final_evaluations": final_evaluations,
        "weeks": week_summaries,
        "report_paths": report_paths,
        "limitations": [
            "Historical news coverage measures editorial attention, not consumer demand.",
            (
                "Aggregator result caps and ranking can omit documents; "
                "saturation lowers completeness."
            ),
            "Historical queries are one source family, so source-family validation cannot pass.",
            (
                "Candidate cohort zero weeks before first observation are not backfilled "
                "retrospectively."
            ),
        ],
    }
    summary["summary_hash"] = _sha256_bytes(_canonical_json(summary).encode())
    _write_json(summary_path, summary)
    return summary


def publish_history_reports(
    summary: dict[str, Any],
    *,
    database_url: str,
    output_path: Path = PUBLISH_SUMMARY_PATH,
) -> dict[str, Any]:
    expected = summary.get("summary_hash")
    unhashed = {key: value for key, value in summary.items() if key != "summary_hash"}
    actual = _sha256_bytes(_canonical_json(unhashed).encode())
    if expected != actual:
        raise DiscoveryHistoryError("Historical report summary hash mismatch")
    results = [
        publish_discovery_report(Path(report_path), database_url)
        for report_path in summary["report_paths"]
    ]
    payload = {
        "backfill_id": summary["backfill_id"],
        "sampling_frame_id": summary["sampling_frame_id"],
        "published_week_count": len(results),
        "already_published_count": sum(result.already_published for result in results),
        "run_ids": [result.run_id for result in results],
        "metric_count": sum(result.metric_count for result in results),
        "card_count": sum(result.card_count for result in results),
    }
    _write_json(output_path, payload)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--last-completed-week-start", type=date.fromisoformat)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--summary", type=Path, default=SUMMARY_PATH)
    args = parser.parse_args()
    config = load_history_config(args.config)
    if args.bundle:
        bundle = args.bundle
    else:
        last_week = args.last_completed_week_start
        if last_week is None:
            today = datetime.now(UTC).date()
            this_monday = today - timedelta(days=today.weekday())
            last_week = this_monday - timedelta(days=7)
        bundle = extract_history_bundle(config, last_completed_week_start=last_week)
    summary = build_history_reports(bundle, summary_path=args.summary)
    payload: dict[str, Any] = {
        "bundle": str(bundle),
        "summary": str(args.summary),
        "week_count": summary["week_count"],
        "document_count": summary["document_count"],
        "candidate_count": summary["cohort_candidate_count"],
        "zero_mention_metric_count": summary["zero_mention_metric_count"],
    }
    if args.publish:
        payload["publication"] = publish_history_reports(
            summary, database_url=get_settings().supabase_db_url
        )
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
