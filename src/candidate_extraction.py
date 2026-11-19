"""Hybrid known-entity and unknown-phrase extraction for discovery documents."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from src.attention_signals import classify_event
from src.candidate_normalization import TopicNormalizer, normalize_phrase

TOKEN_PATTERN = re.compile(r"[a-z0-9À-ɏ]+", re.IGNORECASE)
DEFAULT_TAXONOMY_PATH = Path("config/topic_taxonomy.json")
GENERIC_TOKENS = {
    "a",
    "an",
    "and",
    "at",
    "best",
    "by",
    "for",
    "from",
    "in",
    "into",
    "new",
    "of",
    "on",
    "or",
    "the",
    "this",
    "to",
    "with",
    "york",
    "nyc",
}
BRAND_CONNECTORS = {"di", "del"}


class CandidateExtractionError(RuntimeError):
    """Raised when candidate extraction inputs or outputs are invalid."""


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CandidateExtractionError(f"Cannot read taxonomy: {path}") from exc
    if not isinstance(value, dict):
        raise CandidateExtractionError("Topic taxonomy must be a JSON object")
    return value


def _candidate_mention_id(document_id: str, candidate_id: str, span: str) -> str:
    return hashlib.sha256(f"{document_id}|{candidate_id}|{span}".encode()).hexdigest()


def _evidence_span(text: str, alias: str, radius: int = 100) -> str:
    folded, needle = text.casefold(), alias.casefold()
    start = folded.find(needle)
    if start < 0:
        return text[:240]
    return text[max(0, start - radius) : start + len(alias) + radius][:300]


def _alias_in_text(alias: str, text: str) -> bool:
    normalized_alias = normalize_phrase(alias)
    normalized_text = f" {normalize_phrase(text)} "
    return bool(normalized_alias) and f" {normalized_alias} " in normalized_text


def _unknown_type(head: str) -> str:
    if head in {"bar", "cafe", "café", "counter", "hall", "restaurant", "shop"}:
        return "business_format"
    if head == "menu":
        return "menu_pricing"
    return "dish_beverage"


def _unknown_phrases(text: str, taxonomy: dict[str, Any]) -> set[tuple[str, str]]:
    settings = taxonomy["unknown_phrase_extraction"]
    heads = {normalize_phrase(value) for value in settings["food_or_format_heads"]}
    stop_phrases = {normalize_phrase(value) for value in settings["stop_phrases"]}
    # Normalize ampersands before tokenization so a phrase discovered as
    # ``bar and restaurant`` can be matched by the same alias logic later.
    tokens = [token.casefold() for token in TOKEN_PATTERN.findall(normalize_phrase(text))]
    phrases: set[tuple[str, str]] = set()
    for size in settings["ngram_sizes"]:
        for start in range(len(tokens) - size + 1):
            chunk = tokens[start : start + size]
            phrase = " ".join(chunk)
            if chunk[-1] not in heads or phrase in stop_phrases:
                continue
            if chunk[0] in BRAND_CONNECTORS or any(
                token in BRAND_CONNECTORS for token in chunk[1:-1]
            ):
                continue
            if sum(token not in GENERIC_TOKENS for token in chunk) < 2:
                continue
            phrases.add((phrase, _unknown_type(chunk[-1])))
    return phrases


def extract_candidate_mentions(
    documents: list[dict[str, Any]],
    normalizer: TopicNormalizer,
    *,
    taxonomy: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Extract known aliases and repeated unknown n-grams from representative documents."""

    taxonomy = taxonomy or _read_json(DEFAULT_TAXONOMY_PATH)
    eligible = [
        row
        for row in documents
        if row.get("discovery_eligible") and row.get("is_document_representative", True)
    ]
    candidate_topics: dict[str, dict[str, Any]] = {}
    mentions: dict[tuple[str, str], dict[str, Any]] = {}

    for document in eligible:
        title = document["title"]
        summary = document.get("summary") or ""
        combined = f"{title} {summary}"
        for alias in normalizer.known_aliases():
            resolved = normalizer.resolve(
                alias,
                "dish_beverage",
                match_method="taxonomy_alias_v1",
                confidence=0.96,
            )
            search_text = title if resolved.candidate_type == "business_event" else combined
            if not _alias_in_text(alias, search_text):
                continue
            in_title = _alias_in_text(alias, title)
            if resolved.candidate_type == "business_event":
                classified_event = classify_event(title)[0]
                canonical_event = normalize_phrase(resolved.canonical_label)
                if canonical_event == "opening" and classified_event != "opening":
                    continue
                if canonical_event == "closure" and classified_event != "closure":
                    continue
                if canonical_event == "expansion" and not any(
                    token in normalize_phrase(title)
                    for token in ("expand", "expansion", "new location", "additional location")
                ):
                    continue
            confidence = 0.96 if in_title else 0.78
            span_source = title if in_title else summary
            span = _evidence_span(span_source, alias)
            candidate_topics.setdefault(
                resolved.candidate_id,
                {
                    "candidate_id": resolved.candidate_id,
                    "canonical_label": resolved.canonical_label,
                    "candidate_type": resolved.candidate_type,
                    "status": resolved.status,
                    "promoted_trend_id": resolved.promoted_trend_id,
                    "aliases": set(),
                },
            )["aliases"].add(alias)
            mentions[(document["document_id"], resolved.candidate_id)] = {
                "mention_id": _candidate_mention_id(
                    document["document_id"], resolved.candidate_id, span
                ),
                "document_id": document["document_id"],
                "candidate_id": resolved.candidate_id,
                "evidence_span": span,
                "extraction_method": resolved.match_method,
                "confidence": confidence,
                "published_at": document.get("published_at"),
                "publisher": document["publisher"],
                "source_family": document["source_family"],
                "geography": document["geography"],
            }

    unknown_documents: dict[tuple[str, str], set[str]] = defaultdict(set)
    unknown_spans: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for document in eligible:
        combined = f"{document['title']} {document.get('summary') or ''}"
        for phrase, candidate_type in _unknown_phrases(combined, taxonomy):
            if phrase in normalizer.alias_index:
                continue
            key = (phrase, candidate_type)
            unknown_documents[key].add(document["document_id"])
            unknown_spans[key][document["document_id"]] = _evidence_span(combined, phrase)

    minimum = int(taxonomy["unknown_phrase_extraction"]["minimum_unique_documents"])
    by_id = {row["document_id"]: row for row in eligible}
    for (phrase, candidate_type), document_ids in unknown_documents.items():
        if len(document_ids) < minimum:
            continue
        resolved = normalizer.resolve(
            phrase,
            candidate_type,
            match_method="repeated_context_ngram_v1",
            confidence=min(0.80, 0.55 + 0.05 * len(document_ids)),
        )
        candidate_topics.setdefault(
            resolved.candidate_id,
            {
                "candidate_id": resolved.candidate_id,
                "canonical_label": resolved.canonical_label,
                "candidate_type": resolved.candidate_type,
                "status": resolved.status,
                "promoted_trend_id": resolved.promoted_trend_id,
                "aliases": set(),
            },
        )["aliases"].add(phrase)
        for document_id in document_ids:
            document = by_id[document_id]
            span = unknown_spans[(phrase, candidate_type)][document_id]
            mentions.setdefault(
                (document_id, resolved.candidate_id),
                {
                    "mention_id": _candidate_mention_id(document_id, resolved.candidate_id, span),
                    "document_id": document_id,
                    "candidate_id": resolved.candidate_id,
                    "evidence_span": span,
                    "extraction_method": resolved.match_method,
                    "confidence": resolved.confidence,
                    "published_at": document.get("published_at"),
                    "publisher": document["publisher"],
                    "source_family": document["source_family"],
                    "geography": document["geography"],
                },
            )

    topic_rows = [{**row, "aliases": sorted(row["aliases"])} for row in candidate_topics.values()]
    topic_rows.sort(key=lambda row: (row["candidate_type"], row["canonical_label"]))
    mention_rows = sorted(mentions.values(), key=lambda row: row["mention_id"])
    return {"candidate_topics": topic_rows, "mentions": mention_rows}
