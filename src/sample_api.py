"""Small-sample experiments against the NYC Open Data API."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests

from src.config import Settings, get_settings

DEFAULT_ORDER = (
    "camis ASC, inspection_date ASC, inspection_type ASC, violation_code ASC, record_date ASC"
)
MAX_SAMPLE_LIMIT = 50_000


class SampleDownloadError(RuntimeError):
    """Raised when a sample request or response is invalid."""


def fetch_sample(
    *,
    limit: int,
    offset: int = 0,
    order: str = DEFAULT_ORDER,
    settings: Settings | None = None,
    session: requests.Session | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Fetch a bounded JSON sample and return its rows and resolved URL."""

    if not 1 <= limit <= MAX_SAMPLE_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_SAMPLE_LIMIT}")
    if offset < 0:
        raise ValueError("offset must be non-negative")
    if not order.strip():
        raise ValueError("order must not be blank")

    resolved_settings = settings or get_settings()
    http = session or requests.Session()
    headers = {
        "Accept": "application/json",
        "User-Agent": "nyc-restaurant-data-pipeline/0.1",
    }
    if resolved_settings.app_token:
        headers["X-App-Token"] = resolved_settings.app_token

    params = {
        "$limit": limit,
        "$offset": offset,
        "$order": order,
    }

    try:
        response = http.get(
            resolved_settings.api_resource_url,
            params=params,
            headers=headers,
            timeout=resolved_settings.request_timeout_seconds,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise SampleDownloadError(
            f"NYC Open Data request failed for limit={limit}, offset={offset}: {exc}"
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise SampleDownloadError("NYC Open Data returned invalid JSON") from exc

    if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
        raise SampleDownloadError("NYC Open Data returned an unexpected JSON structure")
    if len(payload) > limit:
        raise SampleDownloadError(f"API returned {len(payload)} rows for requested limit {limit}")

    return payload, response.url


def save_sample(
    *,
    rows: list[dict[str, Any]],
    output_path: Path,
    source_url: str,
    limit: int,
    offset: int,
    order: str,
) -> tuple[Path, Path]:
    """Save sample rows and a small audit sidecar."""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    output_path.write_text(serialized, encoding="utf-8")

    metadata_path = output_path.with_suffix(".metadata.json")
    metadata = {
        "fetched_at_utc": datetime.now(UTC).isoformat(),
        "source_url": source_url,
        "requested_limit": limit,
        "requested_offset": offset,
        "order": order,
        "row_count": len(rows),
        "sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
    }
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output_path, metadata_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, required=True)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--order", default=DEFAULT_ORDER)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    rows, source_url = fetch_sample(
        limit=args.limit,
        offset=args.offset,
        order=args.order,
    )
    sample_path, metadata_path = save_sample(
        rows=rows,
        output_path=args.output,
        source_url=source_url,
        limit=args.limit,
        offset=args.offset,
        order=args.order,
    )
    print(f"Saved {len(rows)} rows to {sample_path}")
    print(f"Metadata: {metadata_path}")


if __name__ == "__main__":
    main()
