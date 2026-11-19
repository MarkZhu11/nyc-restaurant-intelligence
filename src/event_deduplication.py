"""Business-event clustering separate from document and topic deduplication."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import date
from typing import Any

from src.attention_signals import classify_event, pair_similarity
from src.candidate_normalization import normalize_phrase

ENTITY_PATTERN = re.compile(
    r"\b[A-Z][A-Za-z0-9’'&-]+"
    r"(?:\s+(?:(?:de|del|di|la|le|of)\s+)?[A-Z][A-Za-z0-9’'&-]+){1,3}\b"
)
GENERIC_ENTITIES = {
    "new york",
    "new york city",
    "york city",
    "new jersey",
    "what now new york",
    "lower east side",
    "west village",
    "union square",
}


def _published_day(document: dict[str, Any]) -> date | None:
    value = document.get("published_at")
    return None if not value else date.fromisoformat(value[:10])


def _entity_phrases(document: dict[str, Any]) -> set[str]:
    combined = f"{document['title']}. {document.get('summary') or ''}"
    phrases: set[str] = set()
    for match in ENTITY_PATTERN.findall(combined):
        normalized = normalize_phrase(match)
        tokens = normalized.split()
        candidates = {normalized}
        if len(tokens) > 2:
            candidates.add(" ".join(tokens[-2:]))
        phrases.update(
            value
            for value in candidates
            if value not in GENERIC_ENTITIES and not value.startswith(("a ", "an ", "the "))
        )
    return phrases


def cluster_business_events(
    documents: list[dict[str, Any]],
    mentions: list[dict[str, Any]],
    *,
    similarity_threshold: float = 0.24,
    maximum_day_gap: int = 14,
) -> dict[str, Any]:
    """Cluster cross-publisher reports without collapsing publisher evidence."""

    relevant_ids = {row["document_id"] for row in mentions}
    rows = [
        row
        for row in documents
        if row["document_id"] in relevant_ids and row.get("is_document_representative", True)
    ]
    rows.sort(key=lambda row: row["document_id"])
    if not rows:
        return {"event_clusters": [], "document_event_ids": {}}
    topics_by_document: dict[str, set[str]] = defaultdict(set)
    for mention in mentions:
        topics_by_document[mention["document_id"]].add(mention["candidate_id"])
    event_labels = []
    entity_phrases = []
    for row in rows:
        event_type = classify_event(row["title"])[0]
        if event_type == "other":
            event_type = classify_event(f"{row['title']} {row.get('summary') or ''}")[0]
        event_labels.append(event_type)
        entity_phrases.append(_entity_phrases(row))
    similarities = pair_similarity([row["title"] for row in rows], "char_trigram_jaccard")
    parent = list(range(len(rows)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[max(left_root, right_root)] = min(left_root, right_root)

    for (left, right), similarity in similarities.items():
        if event_labels[left] != event_labels[right]:
            continue
        left_day, right_day = _published_day(rows[left]), _published_day(rows[right])
        if left_day and right_day and abs((left_day - right_day).days) > maximum_day_gap:
            continue
        shared_topics = (
            topics_by_document[rows[left]["document_id"]]
            & topics_by_document[rows[right]["document_id"]]
        )
        shared_entities = entity_phrases[left] & entity_phrases[right]
        required = similarity_threshold if event_labels[left] != "other" else 0.38
        if shared_topics and (similarity >= required or bool(shared_entities)):
            union(left, right)

    groups: dict[int, list[int]] = defaultdict(list)
    for index in range(len(rows)):
        groups[find(index)].append(index)
    clusters: list[dict[str, Any]] = []
    document_event_ids: dict[str, str] = {}
    for members in groups.values():
        document_ids = sorted(rows[index]["document_id"] for index in members)
        event_type = event_labels[members[0]]
        dates = [_published_day(rows[index]) for index in members]
        event_date = min((value for value in dates if value), default=None)
        shared_entities = set.intersection(*(entity_phrases[index] for index in members))
        entity = max(shared_entities, key=len) if shared_entities else None
        event_signature = entity or document_ids[0]
        event_id = hashlib.sha256(
            f"event|{event_type}|{event_signature}|{event_date}".encode()
        ).hexdigest()
        publishers = sorted(
            {
                publisher
                for index in members
                for publisher in rows[index].get("cluster_publishers", [rows[index]["publisher"]])
            }
        )
        source_families = sorted(
            {
                family
                for index in members
                for family in rows[index].get(
                    "cluster_source_families", [rows[index]["source_family"]]
                )
            }
        )
        candidate_ids = sorted(
            {
                candidate_id
                for document_id in document_ids
                for candidate_id in topics_by_document[document_id]
            }
        )
        cluster = {
            "event_cluster_id": event_id,
            "event_type": event_type,
            "entity": entity,
            "geography": "NYC",
            "event_date": None if event_date is None else event_date.isoformat(),
            "document_ids": document_ids,
            "candidate_ids": candidate_ids,
            "publishers": publishers,
            "source_families": source_families,
            "document_count": len(document_ids),
        }
        clusters.append(cluster)
        for document_id in document_ids:
            document_event_ids[document_id] = event_id
    clusters.sort(key=lambda row: row["event_cluster_id"])
    return {"event_clusters": clusters, "document_event_ids": document_event_ids}
