"""Topic-agnostic ingestion for the NYC restaurant trend discovery sampling frame."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests

from src.attention_signals import (
    _canonical_json,
    _http_get,
    _sha256_bytes,
    normalize_title,
    parse_feed,
)
from src.weekly_market_trends import completed_week_bounds

CONFIG_PATH = Path("config/discovery_sources.json")
RAW_ROOT = Path("data/discovery/raw")
DISCOVERY_INGESTION_VERSION = 1


class DiscoveryIngestionError(RuntimeError):
    """Raised when a discovery snapshot cannot satisfy its reproducibility contract."""


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DiscoveryIngestionError(f"Cannot read valid JSON: {path}") from exc
    if not isinstance(value, dict):
        raise DiscoveryIngestionError(f"Expected object in {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def load_discovery_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    config = _read_json(path)
    if config.get("version") != DISCOVERY_INGESTION_VERSION:
        raise DiscoveryIngestionError("Unsupported discovery source configuration")
    sources = config.get("sources", [])
    source_ids = [row.get("source_id") for row in sources]
    if not source_ids or len(source_ids) != len(set(source_ids)):
        raise DiscoveryIngestionError("Discovery sources require unique source_id values")
    if any("trend_id" in row or "query" in row for row in sources):
        raise DiscoveryIngestionError("Discovery sources must not bind to trend IDs or topics")
    frame_id = config.get("sampling_frame", {}).get("sampling_frame_id")
    if not frame_id:
        raise DiscoveryIngestionError("Discovery config requires sampling_frame_id")
    return config


def sampling_frame_hash(config: dict[str, Any]) -> str:
    stable_sources = [
        {
            key: source[key]
            for key in (
                "source_id",
                "url",
                "source_family",
                "publisher",
                "scope",
                "geography",
                "geography_is_intrinsic",
                "restaurant_scope_is_intrinsic",
                "cadence",
            )
        }
        for source in sorted(config["sources"], key=lambda row: row["source_id"])
    ]
    payload = {
        "sampling_frame_id": config["sampling_frame"]["sampling_frame_id"],
        "sources": stable_sources,
    }
    return _sha256_bytes(_canonical_json(payload).encode())


def _contains_term(text: str, terms: list[str]) -> bool:
    normalized = f" {normalize_title(text)} "
    return any(f" {normalize_title(term)} " in normalized for term in terms)


def assess_relevance(
    document: dict[str, Any], source: dict[str, Any], config: dict[str, Any]
) -> dict[str, Any]:
    text = f"{document['title']} {document.get('summary') or ''}"
    geography_confidence = (
        0.98
        if source["geography_is_intrinsic"]
        else 0.90
        if _contains_term(text, config["relevance"]["nyc_terms"])
        else 0.20
    )
    restaurant_confidence = (
        0.96
        if source["restaurant_scope_is_intrinsic"]
        else 0.88
        if _contains_term(text, config["relevance"]["restaurant_terms"])
        else 0.20
    )
    relevant = (
        geography_confidence >= config["relevance"]["minimum_geography_confidence"]
        and restaurant_confidence >= config["relevance"]["minimum_restaurant_confidence"]
    )
    return {
        **document,
        "source_family": source["source_family"],
        "publisher": source["publisher"],
        "sampling_frame_id": config["sampling_frame"]["sampling_frame_id"],
        "geography": source["geography"],
        "geography_confidence": geography_confidence,
        "restaurant_relevance_confidence": restaurant_confidence,
        "discovery_eligible": relevant,
    }


def _document_clusters(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mark exact document duplicates while retaining every source record."""

    parent = list(range(len(documents)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[max(left_root, right_root)] = min(left_root, right_root)

    seen: dict[tuple[str, str], int] = {}
    for index, row in enumerate(documents):
        keys = (
            ("url", row["url"]),
            ("content", row["content_hash"]),
            ("title", normalize_title(row["title"])),
        )
        for key in keys:
            if key in seen:
                union(index, seen[key])
            else:
                seen[key] = index

    groups: dict[int, list[int]] = defaultdict(list)
    for index in range(len(documents)):
        groups[find(index)].append(index)
    result: list[dict[str, Any]] = []
    for members in groups.values():
        members.sort(
            key=lambda index: (documents[index]["source_id"], documents[index]["document_id"])
        )
        representative = members[0]
        cluster_id = hashlib.sha256(
            "|".join(sorted(documents[index]["document_id"] for index in members)).encode()
        ).hexdigest()
        duplicate_publishers = sorted({documents[index]["publisher"] for index in members})
        duplicate_source_families = sorted({documents[index]["source_family"] for index in members})
        for index in members:
            result.append(
                {
                    **documents[index],
                    "document_cluster_id": cluster_id,
                    "is_document_representative": index == representative,
                    "document_duplicate_count": len(members) - 1,
                    "cluster_publishers": duplicate_publishers,
                    "cluster_source_families": duplicate_source_families,
                }
            )
    return sorted(result, key=lambda row: row["document_id"])


def extract_discovery_snapshot(
    config: dict[str, Any],
    *,
    raw_root: Path = RAW_ROOT,
    now: datetime | None = None,
    session: requests.Session | None = None,
    timeout: int = 45,
) -> Path:
    fetched_at = (now or datetime.now(UTC)).astimezone(UTC)
    snapshot_id = fetched_at.strftime("%Y%m%dT%H%M%SZ")
    snapshot_dir = raw_root / snapshot_id
    snapshot_dir.mkdir(parents=True, exist_ok=False)
    http = session or requests.Session()
    documents: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    for source in config["sources"]:
        try:
            response = _http_get(http, source["url"], timeout)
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
            assessed = [assess_relevance(row, source, config) for row in parsed]
            documents.extend(assessed)
            sources.append(
                {
                    "source_id": source["source_id"],
                    "source_family": source["source_family"],
                    "publisher": source["publisher"],
                    "status": "ok",
                    "http_status": response.status_code,
                    "response_sha256": _sha256_bytes(response.content),
                    "document_count": len(parsed),
                    "eligible_document_count": sum(row["discovery_eligible"] for row in assessed),
                }
            )
        except Exception as exc:
            sources.append(
                {
                    "source_id": source["source_id"],
                    "source_family": source["source_family"],
                    "publisher": source["publisher"],
                    "status": "unavailable",
                    "error_type": type(exc).__name__,
                    "document_count": 0,
                    "eligible_document_count": 0,
                }
            )
    clustered = _document_clusters(documents)
    payload = {"documents": clustered}
    expected = len(sources)
    successful = sum(row["status"] == "ok" for row in sources)
    week_start, week_end = completed_week_bounds(
        fetched_at, config["schedule"]["completed_week_timezone"]
    )
    manifest = {
        "snapshot_id": snapshot_id,
        "fetched_at": fetched_at.isoformat(),
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "config_version": config["version"],
        "pipeline_version": config["pipeline_version"],
        "sampling_frame_id": config["sampling_frame"]["sampling_frame_id"],
        "sampling_frame_hash": sampling_frame_hash(config),
        "sampling_completeness": successful / expected if expected else 0.0,
        "expected_source_count": expected,
        "successful_source_count": successful,
        "sources": sources,
        "documents_sha256": _sha256_bytes(_canonical_json(payload).encode()),
        "storage_policy": (
            "title, URL, date, hashes, relevance metadata, and <=500-character summary"
        ),
    }
    _write_json(snapshot_dir / "documents.json", payload)
    _write_json(snapshot_dir / "manifest.json", manifest)
    return snapshot_dir


def load_discovery_snapshot(snapshot_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    payload = _read_json(snapshot_dir / "documents.json")
    manifest = _read_json(snapshot_dir / "manifest.json")
    actual = _sha256_bytes(_canonical_json(payload).encode())
    if actual != manifest.get("documents_sha256"):
        raise DiscoveryIngestionError("Discovery source snapshot hash mismatch")
    return payload["documents"], manifest


def find_latest_discovery_snapshot(raw_root: Path = RAW_ROOT) -> Path:
    paths = sorted(path for path in raw_root.iterdir() if path.is_dir())
    if not paths:
        raise DiscoveryIngestionError(f"No discovery snapshots under {raw_root}")
    return paths[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--raw-root", type=Path, default=RAW_ROOT)
    args = parser.parse_args()
    snapshot = extract_discovery_snapshot(
        load_discovery_config(args.config), raw_root=args.raw_root
    )
    print(json.dumps({"snapshot": str(snapshot)}, indent=2))


if __name__ == "__main__":
    main()
