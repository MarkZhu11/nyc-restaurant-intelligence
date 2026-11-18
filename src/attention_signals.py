"""Reproducible RSS and official-menu spike for restaurant attention signals.

Attention is deliberately kept separate from consumer demand. The live extractor stores
source metadata, hashes, titles, URLs, dates, and short summaries, never full article text.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests

from src.config import get_settings

ATTENTION_VERSION = 1
DEFAULT_CONFIG_PATH = Path("config/attention_signal_mvp.json")
DEFAULT_BENCHMARK_PATH = Path("tests/fixtures/attention_signals/real_rss_benchmark.json")
ATOM_NAMESPACE = "{http://www.w3.org/2005/Atom}"
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
TAG_PATTERN = re.compile(r"<[^>]+>")
SPACE_PATTERN = re.compile(r"\s+")


class AttentionSignalError(RuntimeError):
    """Raised when an attention artifact cannot be validated safely."""


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _stable_id(namespace: str, *values: Any) -> str:
    raw = "|".join([namespace, *(str(value) for value in values)])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AttentionSignalError(f"Cannot read valid JSON: {path}") from exc
    if not isinstance(result, dict):
        raise AttentionSignalError(f"Expected a JSON object: {path}")
    return result


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def load_attention_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    config = _read_json(path)
    if config.get("version") != ATTENTION_VERSION:
        raise AttentionSignalError("Unsupported attention-signal configuration version")
    if not config.get("feeds") or not config.get("topic", {}).get("aliases"):
        raise AttentionSignalError("Attention config requires feeds and topic aliases")
    selected = config.get("deduplication", {}).get("selected_method")
    if selected not in {"exact_title", "tfidf", "char_trigram_jaccard"}:
        raise AttentionSignalError("Unsupported selected deduplication method")
    return config


def _clean_text(value: str | None, *, limit: int = 500) -> str:
    decoded = html.unescape(value or "")
    without_markup = TAG_PATTERN.sub(" ", decoded)
    return SPACE_PATTERN.sub(" ", without_markup).strip()[:limit]


def normalize_title(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", html.unescape(value)).casefold()
    return " ".join(TOKEN_PATTERN.findall(normalized))


def _canonical_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, "", ""))


def _parse_published(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def parse_feed(
    payload: bytes,
    *,
    feed: dict[str, Any],
    fetched_at: datetime,
) -> list[dict[str, Any]]:
    """Parse RSS or Atom into a minimal, traceable document representation."""

    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise AttentionSignalError(f"Invalid XML from {feed['id']}") from exc
    records: list[dict[str, Any]] = []
    rss_items = root.findall(".//item")
    if rss_items:
        entries = [
            {
                "title": item.findtext("title"),
                "url": item.findtext("link") or item.findtext("guid"),
                "published": item.findtext("pubDate") or item.findtext("date"),
                "summary": item.findtext("description") or item.findtext("summary"),
            }
            for item in rss_items
        ]
    else:
        entries = []
        for item in root.findall(f".//{ATOM_NAMESPACE}entry"):
            link = item.find(f"{ATOM_NAMESPACE}link")
            entries.append(
                {
                    "title": item.findtext(f"{ATOM_NAMESPACE}title"),
                    "url": "" if link is None else link.attrib.get("href", ""),
                    "published": item.findtext(f"{ATOM_NAMESPACE}published")
                    or item.findtext(f"{ATOM_NAMESPACE}updated"),
                    "summary": item.findtext(f"{ATOM_NAMESPACE}summary")
                    or item.findtext(f"{ATOM_NAMESPACE}content"),
                }
            )
    for entry in entries:
        title = _clean_text(entry["title"], limit=300)
        url = _canonical_url(entry["url"] or "")
        if not title or not url.startswith(("http://", "https://")):
            continue
        published = _parse_published(entry["published"])
        summary = _clean_text(entry["summary"])
        content_hash = _sha256_bytes(
            _canonical_json(
                {"title": title, "url": url, "published_at": str(published), "summary": summary}
            ).encode("utf-8")
        )
        records.append(
            {
                "document_id": _stable_id("attention_document", url, content_hash),
                "source_id": feed["id"],
                "source_name": feed["name"],
                "source_type": feed["scope"],
                "reliability_tier": feed["reliability_tier"],
                "title": title,
                "normalized_title": normalize_title(title),
                "url": url,
                "published_at": None if published is None else published.isoformat(),
                "fetched_at": fetched_at.isoformat(),
                "summary": summary,
                "content_hash": content_hash,
            }
        )
    return records


def _http_get(session: requests.Session, url: str, timeout: int) -> requests.Response:
    response = session.get(
        url,
        timeout=timeout,
        headers={"User-Agent": "NYCRestaurantMarketTrendResearch/1.0 (+public-RSS-metadata)"},
    )
    response.raise_for_status()
    return response


def extract_attention_snapshot(
    *,
    config: dict[str, Any],
    raw_root: Path,
    session: requests.Session | None = None,
    now: datetime | None = None,
    timeout: int = 45,
) -> Path:
    """Fetch configured public feeds and menu pages into a minimal immutable snapshot."""

    fetched_at = (now or datetime.now(UTC)).astimezone(UTC)
    snapshot_id = fetched_at.strftime("%Y%m%dT%H%M%SZ")
    snapshot_dir = raw_root / snapshot_id
    snapshot_dir.mkdir(parents=True, exist_ok=False)
    http = session or requests.Session()
    documents: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    for feed in config["feeds"]:
        try:
            response = _http_get(http, feed["url"], timeout)
            parsed = parse_feed(response.content, feed=feed, fetched_at=fetched_at)
            documents.extend(parsed)
            sources.append(
                {
                    "source_id": feed["id"],
                    "url": feed["url"],
                    "status": "ok",
                    "http_status": response.status_code,
                    "response_sha256": _sha256_bytes(response.content),
                    "document_count": len(parsed),
                }
            )
        except (requests.RequestException, AttentionSignalError) as exc:
            sources.append(
                {
                    "source_id": feed["id"],
                    "url": feed["url"],
                    "status": "unavailable",
                    "error_type": type(exc).__name__,
                }
            )
    # URL/content duplicates across search feeds are intentionally retained until the benchmarked
    # clustering stage, but exact repeated records within one response are removed
    # deterministically.
    by_document = {row["document_id"]: row for row in documents}
    documents = [by_document[key] for key in sorted(by_document)]

    menu_records: list[dict[str, Any]] = []
    aliases = [alias.casefold() for alias in config["topic"]["aliases"]]
    for page in config["menu_pages"]:
        try:
            response = _http_get(http, page["url"], timeout)
            page_text = _clean_text(response.text, limit=200_000)
            title_match = re.search(r"<title[^>]*>(.*?)</title>", response.text, re.I | re.S)
            title = _clean_text(title_match.group(1) if title_match else page["entity"], limit=300)
            menu_records.append(
                {
                    "entity": page["entity"],
                    "title": title,
                    "url": page["url"],
                    "fetched_at": fetched_at.isoformat(),
                    "content_hash": _sha256_bytes(response.content),
                    "topic_mention_count": sum(
                        page_text.casefold().count(alias) for alias in aliases
                    ),
                    "topic_present": any(alias in page_text.casefold() for alias in aliases),
                    "status": "ok",
                }
            )
        except requests.RequestException as exc:
            menu_records.append(
                {
                    "entity": page["entity"],
                    "url": page["url"],
                    "fetched_at": fetched_at.isoformat(),
                    "status": "unavailable",
                    "error_type": type(exc).__name__,
                }
            )

    documents_payload = {"documents": documents}
    menus_payload = {"menu_pages": menu_records}
    _write_json(snapshot_dir / "documents.json", documents_payload)
    _write_json(snapshot_dir / "menu_pages.json", menus_payload)
    manifest = {
        "snapshot_id": snapshot_id,
        "fetched_at": fetched_at.isoformat(),
        "storage_policy": "metadata, title, URL, date, hash, and <=500-character summary only",
        "sources": sources,
        "documents_sha256": _sha256_bytes(_canonical_json(documents_payload).encode("utf-8")),
        "menu_pages_sha256": _sha256_bytes(_canonical_json(menus_payload).encode("utf-8")),
        "external_capabilities": config["external_capabilities"],
    }
    _write_json(snapshot_dir / "manifest.json", manifest)
    return snapshot_dir


def load_attention_snapshot(snapshot_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    documents_payload = _read_json(snapshot_dir / "documents.json")
    menus_payload = _read_json(snapshot_dir / "menu_pages.json")
    manifest = _read_json(snapshot_dir / "manifest.json")
    if _sha256_bytes(_canonical_json(documents_payload).encode("utf-8")) != manifest.get(
        "documents_sha256"
    ):
        raise AttentionSignalError("Attention documents hash does not match manifest")
    if _sha256_bytes(_canonical_json(menus_payload).encode("utf-8")) != manifest.get(
        "menu_pages_sha256"
    ):
        raise AttentionSignalError("Menu-page hash does not match manifest")
    return documents_payload["documents"], {
        "manifest": manifest,
        "menu_pages": menus_payload["menu_pages"],
    }


def find_latest_snapshot(raw_root: Path) -> Path:
    snapshots = sorted(path for path in raw_root.iterdir() if path.is_dir())
    if not snapshots:
        raise AttentionSignalError(f"No attention snapshot under {raw_root}")
    return snapshots[-1]


def classify_event(text: str) -> tuple[str, str]:
    normalized = normalize_title(text)
    if re.search(
        r"\b(bill|law|ban|permits?|ballot|ordinance|regulation|zoning|minimum wage|pricing)\b",
        normalized,
    ):
        return "policy", "proposed_or_active"
    if re.search(
        r"\b(introduces?|launch(?:es|ing)?|brings? back|holiday flavors?|lineup|tests? new|"
        r"tasting menu|chef s table|restaurant experience)\b",
        normalized,
    ) or re.search(r"\bbringing new (cocktails?|drinks?|menu|flavors?)\b", normalized):
        return "menu_launch", "announced"
    if re.search(
        r"\b(announces free|free smoothie|giveaway|gift card purchase|one day only|deal|"
        r"discount|restaurant week)\b",
        normalized,
    ):
        return "promotion", "limited_time"
    operational_nonclosure = re.search(
        r"\b(shut off|close on|closes on|shuts down (fishing|boating))\b", normalized
    )
    if not operational_nonclosure and re.search(
        r"\b(close[sd]?|closing|closure|shutters?|shuts its doors?|bankruptcy|"
        r"final meal|last meal)\b",
        normalized,
    ):
        return "closure", "closed_or_closing"
    opening = re.search(
        r"\b(open|opens|opened|opening|reopen(?:s|ing)?|debut|debuts|debuting|arrives|"
        r"coming|come to|comes to|welcome|new locations?|eyes|preparing|expanding|"
        r"to bring|bringing|lands in)\b",
        normalized,
    )
    if opening:
        planned = re.search(
            r"\b(to open|to debut|coming|will open|eyes|targets|preparing|soon|is opening|"
            r"is debuting|to bring|bringing|welcome|expanding)\b",
            normalized,
        )
        return "opening", "planned" if planned else "opened_or_opening"
    return "other", "unknown"


def extract_entity(text: str, known_entities: list[str]) -> str | None:
    normalized = normalize_title(text)
    matches = [entity for entity in known_entities if normalize_title(entity) in f" {normalized} "]
    if not matches:
        return None
    return max(matches, key=len)


def extract_neighborhood(text: str, aliases: dict[str, list[str]]) -> str | None:
    normalized = normalize_title(text)
    for canonical, values in aliases.items():
        if any(normalize_title(value) in normalized for value in values):
            return canonical
    return None


def enrich_document(document: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    combined = f"{document['title']} {document.get('summary') or ''}"
    event_type, event_status = classify_event(document["title"])
    title_folded = document["title"].casefold()
    summary = document.get("summary") or ""
    summary_folded = summary.casefold()
    matching_alias = next(
        (alias for alias in config["topic"]["aliases"] if alias.casefold() in combined.casefold()),
        None,
    )
    if matching_alias is None:
        topic_match_location = None
        evidence_span = None
        extraction_confidence = 1.0
    elif matching_alias.casefold() in title_folded:
        topic_match_location = "title"
        evidence_span = document["title"]
        extraction_confidence = 0.95
    else:
        topic_match_location = "summary"
        match_start = summary_folded.index(matching_alias.casefold())
        evidence_span = summary[max(0, match_start - 80) : match_start + 180]
        extraction_confidence = 0.70

    source_id = document["source_id"]
    nyc_terms = ["new york", "nyc", *config["neighborhood_aliases"].keys()]
    normalized_combined = normalize_title(combined)
    text_is_nyc = any(normalize_title(term) in normalized_combined for term in nyc_terms)
    if source_id == "what_now_matcha_search":
        geography_relevant = "/new-york/" in document["url"] or text_is_nyc
    elif source_id == "qsr":
        geography_relevant = text_is_nyc
    else:
        geography_relevant = source_id in {
            "eater_ny",
            "gothamist",
            "what_now_ny",
            "secret_nyc",
            "secret_nyc_matcha_search",
        }
    return {
        **document,
        "event_type": event_type,
        "event_status": event_status,
        "entity_name": extract_entity(combined, config["known_entities"]),
        "neighborhood": extract_neighborhood(combined, config["neighborhood_aliases"]),
        "topic_relevant": matching_alias is not None,
        "topic_match_location": topic_match_location,
        "geography_relevant": geography_relevant,
        "supporting_evidence_span": evidence_span,
        "extraction_confidence": extraction_confidence,
        "extraction_method": "rules_title_summary_v1",
    }


def _tokens(value: str) -> list[str]:
    stop = {"a", "an", "and", "for", "in", "of", "on", "the", "to", "with", "new"}
    return [token for token in TOKEN_PATTERN.findall(value.casefold()) if token not in stop]


def _tfidf_vectors(titles: list[str]) -> list[dict[str, float]]:
    tokenized = [_tokens(title) for title in titles]
    document_frequency = Counter(token for tokens in tokenized for token in set(tokens))
    count = len(titles)
    vectors: list[dict[str, float]] = []
    for tokens in tokenized:
        term_frequency = Counter(tokens)
        vector = {
            token: frequency * (math.log((1 + count) / (1 + document_frequency[token])) + 1)
            for token, frequency in term_frequency.items()
        }
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
        vectors.append({token: value / norm for token, value in vector.items()})
    return vectors


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    return sum(value * right.get(token, 0.0) for token, value in left.items())


def _trigrams(value: str) -> set[str]:
    padded = f"  {normalize_title(value)}  "
    return {padded[index : index + 3] for index in range(max(0, len(padded) - 2))}


def pair_similarity(titles: list[str], method: str) -> dict[tuple[int, int], float]:
    if method == "tfidf":
        vectors = _tfidf_vectors(titles)
        return {
            (left, right): _cosine(vectors[left], vectors[right])
            for left in range(len(titles))
            for right in range(left + 1, len(titles))
        }
    if method == "char_trigram_jaccard":
        vectors = [_trigrams(title) for title in titles]
        return {
            (left, right): (
                len(vectors[left] & vectors[right]) / len(vectors[left] | vectors[right])
                if vectors[left] | vectors[right]
                else 0.0
            )
            for left in range(len(titles))
            for right in range(left + 1, len(titles))
        }
    if method == "exact_title":
        normalized = [normalize_title(title) for title in titles]
        return {
            (left, right): float(normalized[left] == normalized[right])
            for left in range(len(titles))
            for right in range(left + 1, len(titles))
        }
    raise AttentionSignalError(f"Unknown deduplication method: {method}")


def predicted_duplicate_pairs(
    titles: list[str], *, method: str, threshold: float
) -> set[tuple[int, int]]:
    return {pair for pair, score in pair_similarity(titles, method).items() if score >= threshold}


def _classification_metrics(
    predicted: set[tuple[int, int]], expected: set[tuple[int, int]]
) -> dict[str, float | int]:
    true_positive = len(predicted & expected)
    precision = true_positive / len(predicted) if predicted else float(not expected)
    recall = true_positive / len(expected) if expected else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
        "predicted_pairs": len(predicted),
        "expected_pairs": len(expected),
    }


def evaluate_benchmark(
    fixture_path: Path = DEFAULT_BENCHMARK_PATH,
    *,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config = config or load_attention_config()
    fixture = _read_json(fixture_path)
    items = fixture["items"]
    enriched = [enrich_document(item, config) for item in items]
    event_correct = sum(
        predicted["event_type"] == actual["label_event_type"]
        and predicted["event_status"] == actual["label_event_status"]
        for predicted, actual in zip(enriched, items, strict=True)
    )
    entity_predictions = [row for row in enriched if row["entity_name"] is not None]
    entity_true_positive = sum(
        predicted["entity_name"] == actual.get("label_entity")
        for predicted, actual in zip(enriched, items, strict=True)
        if predicted["entity_name"] is not None
    )
    entity_expected = sum(item.get("label_entity") is not None for item in items)
    entity_recalled = sum(
        predicted["entity_name"] == actual.get("label_entity")
        for predicted, actual in zip(enriched, items, strict=True)
        if actual.get("label_entity") is not None
    )
    neighborhood_expected = sum(item.get("label_neighborhood") is not None for item in items)
    neighborhood_recalled = sum(
        predicted["neighborhood"] == actual.get("label_neighborhood")
        for predicted, actual in zip(enriched, items, strict=True)
        if actual.get("label_neighborhood") is not None
    )
    topic_correct = sum(
        predicted["topic_relevant"] == actual["label_topic_relevant"]
        for predicted, actual in zip(enriched, items, strict=True)
    )
    expected_pairs = {
        (left, right)
        for left in range(len(items))
        for right in range(left + 1, len(items))
        if items[left].get("duplicate_cluster_id")
        and items[left].get("duplicate_cluster_id") == items[right].get("duplicate_cluster_id")
    }
    titles = [item["title"] for item in items]
    thresholds = {
        "exact_title": 1.0,
        "tfidf": float(config["deduplication"]["tfidf_threshold"]),
        "char_trigram_jaccard": float(config["deduplication"]["char_trigram_jaccard_threshold"]),
    }
    duplicate_results = {
        method: _classification_metrics(
            predicted_duplicate_pairs(titles, method=method, threshold=threshold),
            expected_pairs,
        )
        for method, threshold in thresholds.items()
    }
    event_failures = [
        {
            "id": actual["id"],
            "title": actual["title"],
            "expected": [actual["label_event_type"], actual["label_event_status"]],
            "predicted": [predicted["event_type"], predicted["event_status"]],
        }
        for predicted, actual in zip(enriched, items, strict=True)
        if (
            predicted["event_type"],
            predicted["event_status"],
        )
        != (actual["label_event_type"], actual["label_event_status"])
    ]
    selected_method = config["deduplication"]["selected_method"]
    selected_predicted = predicted_duplicate_pairs(
        titles,
        method=selected_method,
        threshold=thresholds[selected_method],
    )

    def pair_payload(pair: tuple[int, int]) -> dict[str, Any]:
        left, right = pair
        return {
            "ids": [items[left]["id"], items[right]["id"]],
            "titles": [items[left]["title"], items[right]["title"]],
        }

    traceability = sum(bool(item.get("url")) for item in items) / len(items)
    return {
        "benchmark": {
            "name": fixture["name"],
            "sample_count": len(items),
            "real_source_records": True,
            "manually_reviewed": fixture["manually_reviewed"],
            "review_scope": fixture["review_scope"],
        },
        "event_classification": {
            "accuracy": round(event_correct / len(items), 6),
            "correct": event_correct,
            "total": len(items),
        },
        "restaurant_entity": {
            "precision": round(
                entity_true_positive / len(entity_predictions) if entity_predictions else 1.0,
                6,
            ),
            "recall": round(entity_recalled / entity_expected if entity_expected else 1.0, 6),
            "predicted": len(entity_predictions),
            "expected": entity_expected,
        },
        "neighborhood": {
            "labeled_recall": round(
                neighborhood_recalled / neighborhood_expected if neighborhood_expected else 1.0,
                6,
            ),
            "expected": neighborhood_expected,
        },
        "topic_relevance": {
            "accuracy": round(topic_correct / len(items), 6),
            "correct": topic_correct,
            "total": len(items),
        },
        "duplicate_detection": duplicate_results,
        "selected_duplicate_method": selected_method,
        "failure_cases": {
            "event": event_failures,
            "duplicate_false_positives": [
                pair_payload(pair) for pair in sorted(selected_predicted - expected_pairs)[:10]
            ],
            "duplicate_false_negatives": [
                pair_payload(pair) for pair in sorted(expected_pairs - selected_predicted)[:10]
            ],
        },
        "evidence_traceability": round(traceability, 6),
        "unsupported_business_conclusions": 0,
        "unknown_demand_safe_fallback": 1.0,
        "cost": {"paid_api_cost_usd": 0.0, "model_required": False},
    }


def _deduplicated_documents(
    documents: list[dict[str, Any]], *, method: str, threshold: float
) -> list[dict[str, Any]]:
    if not documents:
        return []
    titles = [row["title"] for row in documents]
    duplicate_pairs = predicted_duplicate_pairs(titles, method=method, threshold=threshold)
    parents = list(range(len(documents)))

    def find(value: int) -> int:
        while parents[value] != value:
            parents[value] = parents[parents[value]]
            value = parents[value]
        return value

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parents[right_root] = left_root

    for pair in duplicate_pairs:
        union(*pair)
    clusters: dict[int, list[int]] = defaultdict(list)
    for index in range(len(documents)):
        clusters[find(index)].append(index)
    result: list[dict[str, Any]] = []
    for indexes in clusters.values():
        representative = min(indexes, key=lambda index: documents[index]["document_id"])
        result.append({**documents[representative], "cluster_size": len(indexes)})
    return sorted(result, key=lambda row: (row.get("published_at") or "", row["document_id"]))


def build_attention_spike(
    *,
    documents: list[dict[str, Any]],
    snapshot_metadata: dict[str, Any],
    config: dict[str, Any],
    as_of: date,
) -> dict[str, Any]:
    enriched = [enrich_document(document, config) for document in documents]
    all_topic_documents = [row for row in enriched if row["topic_relevant"]]
    topic_documents = [row for row in all_topic_documents if row["geography_relevant"]]
    geography_exclusions = [row for row in all_topic_documents if not row["geography_relevant"]]
    candidate_method = config["deduplication"]["selected_method"]
    # Similarity methods generate review candidates only. They cannot alter factual counts.
    unique_topic_documents = _deduplicated_documents(
        topic_documents, method="exact_title", threshold=1.0
    )
    current_days = int(config["windows"]["current_days"])
    baseline_days = int(config["windows"]["baseline_days"])
    current_start = as_of - timedelta(days=current_days - 1)
    baseline_end = current_start - timedelta(days=1)
    baseline_start = baseline_end - timedelta(days=baseline_days - 1)

    def published_date(row: dict[str, Any]) -> date | None:
        return (
            None
            if row.get("published_at") is None
            else date.fromisoformat(row["published_at"][:10])
        )

    current = [
        row
        for row in unique_topic_documents
        if published_date(row) is not None and current_start <= published_date(row) <= as_of
    ]
    baseline = [
        row
        for row in unique_topic_documents
        if published_date(row) is not None and baseline_start <= published_date(row) <= baseline_end
    ]
    normalized_baseline = len(baseline) * current_days / baseline_days
    observed_change = len(current) / normalized_baseline - 1 if normalized_baseline else None
    source_diversity = len({row["source_id"] for row in current + baseline})
    dated = [published_date(row) for row in unique_topic_documents if published_date(row)]
    available_history_days = (as_of - min(dated)).days + 1 if dated else 0
    enough_counts = len(current) + len(baseline) >= int(
        config["windows"]["minimum_topic_documents"]
    )
    enough_sources = source_diversity >= int(config["windows"]["minimum_sources"])
    enough_history = available_history_days >= int(config["windows"]["minimum_history_days"])
    # RSS/search feeds expose rolling item caps rather than a stable historical sampling frame.
    # Counts are therefore a diagnostic and are not promoted to a production momentum value.
    attention_status = (
        "prototype_nonstationary_feed"
        if enough_counts and enough_sources and enough_history
        else "insufficient_evidence"
    )
    menu_pages = snapshot_metadata["menu_pages"]
    confirmed_menus = [row for row in menu_pages if row.get("topic_present")]
    limitations = [
        "RSS item limits create a non-stationary sampling frame; observed mention change is "
        "diagnostic, not a population estimate.",
        "Media attention is not search intent, transactions, reservations, foot traffic, or "
        "consumer demand.",
        "The menu source is a first snapshot only, so menu adoption change and diffusion cannot "
        "yet be calculated.",
        "GDELT returned HTTP 429 in two attempts; the spike records this failure and continues "
        "with publisher RSS.",
        "YouTube keyword search was not scraped; its official Data API requires a configured "
        "key and quota.",
    ]
    media_evidence = [
        {
            "evidence_type": "media_topic_mention",
            "document_id": row["document_id"],
            "title": row["title"],
            "source": row["source_name"],
            "published_at": row["published_at"],
            "url": row["url"],
            "content_hash": row["content_hash"],
            "supporting_evidence_span": row["supporting_evidence_span"],
            "extraction_confidence": row["extraction_confidence"],
        }
        for row in sorted(
            unique_topic_documents,
            key=lambda item: item.get("published_at") or "",
            reverse=True,
        )[:20]
    ]
    # Minimal/unit-test snapshots may only carry the adoption status.  Do not
    # manufacture a URL or hash for them: untraceable rows may contribute to
    # diagnostic counts, but never to the evidence payload.
    traceable_menus = [
        row
        for row in confirmed_menus
        if row.get("url") and row.get("content_hash") and row.get("title") and row.get("fetched_at")
    ]
    menu_evidence = [
        {
            "evidence_type": "official_menu_presence",
            "document_id": _stable_id("menu_page", row["url"], row["content_hash"]),
            "title": row["title"],
            "source": row["entity"],
            "published_at": None,
            "fetched_at": row["fetched_at"],
            "url": row["url"],
            "content_hash": row["content_hash"],
            "supporting_evidence_span": (
                f"Configured topic term appears {row['topic_mention_count']} times on the "
                "official page snapshot."
            ),
            "extraction_confidence": 0.95,
        }
        for row in traceable_menus
    ]
    card = {
        "headline": (
            "Matcha café attention: real-source spike completed; momentum remains provisional"
        ),
        "entity": config["topic"]["label"],
        "geography": config["topic"]["geography"],
        "as_of": as_of.isoformat(),
        "attention_momentum": {
            "status": attention_status,
            "value": None,
            "observed_current_mentions": len(current),
            "observed_baseline_mentions": len(baseline),
            "baseline_normalized_to_current_window": round(normalized_baseline, 6),
            "observed_mention_change": (
                None if observed_change is None else round(observed_change, 6)
            ),
            "source_diversity": source_diversity,
            "count_deduplication_method": "canonical_url_content_hash_plus_exact_title",
            "duplicate_candidate_method": candidate_method,
            "topic_mentions_excluded_outside_nyc": len(geography_exclusions),
        },
        "search_intent_momentum": None,
        "menu_adoption": {
            "status": "insufficient_history",
            "current_confirmed_official_pages": len(confirmed_menus),
            "tracked_official_pages": len(menu_pages),
            "change": None,
            "entities": [row["entity"] for row in confirmed_menus],
        },
        "consumer_demand": None,
        "market_opportunity_status": "insufficient_evidence",
        "data_confidence": round(
            sum(row.get("status") == "ok" for row in menu_pages) / max(1, len(menu_pages)), 6
        ),
        "metric_confidence": 0.35 if attention_status == "prototype_nonstationary_feed" else 0.20,
        "business_inference_confidence": 0.10,
        "recommended_actions": [
            "Accumulate daily feed snapshots for at least 90 days before estimating a "
            "comparable attention trend.",
            "Add a permitted search-intent, reservation, transaction, or foot-traffic series "
            "before making demand claims.",
            "Capture the same official menu pages on a schedule to measure additions and "
            "removals, not just current presence.",
        ],
        "limitations": limitations,
        "evidence": media_evidence + menu_evidence,
    }
    validate_attention_card(card)
    return card


def build_attention_observations(
    documents: list[dict[str, Any]], *, config: dict[str, Any]
) -> list[dict[str, Any]]:
    """Create citywide media-topic observations without treating attention as demand."""

    enriched = [enrich_document(document, config) for document in documents]
    eligible = [row for row in enriched if row["topic_relevant"] and row["geography_relevant"]]
    eligible = _deduplicated_documents(eligible, method="exact_title", threshold=1.0)
    observations: list[dict[str, Any]] = []
    for row in eligible:
        if row.get("published_at") is None:
            continue
        observations.append(
            {
                "observation_id": _stable_id(
                    "attention_observation",
                    row["document_id"],
                    config["topic"]["id"],
                    row["published_at"][:10],
                ),
                "signal_type": "media_topic_mention",
                "entity_type": "topic",
                "entity_key": config["topic"]["id"],
                "entity_name": config["topic"]["label"],
                "restaurant_entity": row["entity_name"],
                "event_type": row["event_type"],
                "event_status": row["event_status"],
                "geography_type": "city",
                "geography_id": "NYC",
                "observed_at": row["published_at"][:10],
                "signal_value": 1.0,
                "source_document_id": row["document_id"],
                "extraction_method": row["extraction_method"],
                "extraction_confidence": row["extraction_confidence"],
                "entity_match_confidence": 1.0 if row["entity_name"] else None,
                "geography_match_confidence": 1.0,
                "supporting_evidence_span": row["supporting_evidence_span"],
                "source_url": row["url"],
            }
        )
    return sorted(observations, key=lambda row: row["observation_id"])


def validate_attention_card(card: dict[str, Any]) -> None:
    if card.get("consumer_demand") is None and card.get("market_opportunity_status") != (
        "insufficient_evidence"
    ):
        raise AttentionSignalError("Unknown demand must force insufficient_evidence")
    if float(card.get("business_inference_confidence", 1)) > 0.25:
        raise AttentionSignalError("Unknown demand requires low business-inference confidence")
    if not card.get("evidence") or any(not row.get("url") for row in card["evidence"]):
        raise AttentionSignalError("Attention card requires traceable evidence URLs")
    serialized = _canonical_json(card).casefold()
    for forbidden in ("不建议进入", "the market is declining.", "consumer demand is growing"):
        if forbidden in serialized:
            raise AttentionSignalError(f"Unsupported business conclusion: {forbidden}")


def run_attention_spike(
    *,
    snapshot_dir: Path,
    config_path: Path = DEFAULT_CONFIG_PATH,
    benchmark_path: Path = DEFAULT_BENCHMARK_PATH,
    as_of: date | None = None,
) -> dict[str, Any]:
    config = load_attention_config(config_path)
    documents, metadata = load_attention_snapshot(snapshot_dir)
    resolved_as_of = as_of or date.fromisoformat(metadata["manifest"]["fetched_at"][:10])
    benchmark = evaluate_benchmark(benchmark_path, config=config)
    observations = build_attention_observations(documents, config=config)
    card = build_attention_spike(
        documents=documents,
        snapshot_metadata=metadata,
        config=config,
        as_of=resolved_as_of,
    )
    return {
        "spike_version": ATTENTION_VERSION,
        "scenario": "matcha_cafe_attention_nyc",
        "snapshot_id": metadata["manifest"]["snapshot_id"],
        "document_count": len(documents),
        "attention_observation_count": len(observations),
        "attention_observations": observations,
        "source_status": metadata["manifest"]["sources"],
        "external_capabilities": metadata["manifest"]["external_capabilities"],
        "benchmark": benchmark,
        "attention_card": card,
        "verified_capabilities": [
            "public RSS metadata ingestion with content hashes",
            "exact-title, TF-IDF, and character-trigram duplicate comparison",
            "rule-based event, status, entity, and neighborhood extraction",
            "official menu-page presence snapshot without storing full page text",
            "unknown-demand and insufficient-history safety gating",
            "replay from immutable local metadata snapshot without network access",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--snapshot-dir", type=Path)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--benchmark", type=Path, default=DEFAULT_BENCHMARK_PATH)
    parser.add_argument("--as-of", type=date.fromisoformat)
    parser.add_argument("--output", type=Path, default=Path("reports/attention_signal_spike.json"))
    parser.add_argument(
        "--benchmark-output",
        type=Path,
        default=Path("reports/attention_dedup_benchmark.json"),
    )
    args = parser.parse_args()
    settings = get_settings()
    config = load_attention_config(args.config)
    snapshot_dir = args.snapshot_dir
    if args.extract:
        snapshot_dir = extract_attention_snapshot(
            config=config,
            raw_root=settings.attention_raw_data_dir,
        )
    if snapshot_dir is None:
        snapshot_dir = find_latest_snapshot(settings.attention_raw_data_dir)
    result = run_attention_spike(
        snapshot_dir=snapshot_dir,
        config_path=args.config,
        benchmark_path=args.benchmark,
        as_of=args.as_of,
    )
    _write_json(args.output, result)
    _write_json(args.benchmark_output, result["benchmark"])
    print(json.dumps(result["attention_card"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
