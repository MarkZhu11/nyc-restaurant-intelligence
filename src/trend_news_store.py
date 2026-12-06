"""Store the Market Trends headlines in Supabase so signed-in users can download them.

Reads one Market trend board raw bundle (``data/market_board/raw/<day>/<run_id>``) and the
board built from it, and sends every NYC headline in the bundle to
``public.ingest_trend_news()``:

* Discover feed and broad-search headlines, deduplicated exactly as the Discover tab does
  (``market_discovery.collect_documents``), tagged with the Discover topics they match.
* Watchlist news-search headlines (NYC items only), tagged with the Watchlist topic id.

Only title, publisher, link, publication time and topic tags are stored, never article text.
The RPC merges tags across runs and deletes rows older than ``--keep-days``.

Needs ``SUPABASE_URL`` and ``SUPABASE_SERVICE_ROLE_KEY``. Without them the command prints
what it would send and exits 0, so the daily board never fails because of this step.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import requests

from src import market_discovery as discovery
from src.market_trend_board import (
    DEFAULT_OUTPUT as BOARD_PATH,
)
from src.market_trend_board import (
    RAW_ROOT,
    _news_items_in,
    _parse_date,
    latest_snapshot,
    load_board_snapshot,
    load_topics,
)

RPC_NAME = "ingest_trend_news"
DEFAULT_KEEP_DAYS = 90  # owner decision 2026-12-06: keep a rolling 3 months
BATCH_SIZE = 500


class TrendNewsStoreError(RuntimeError):
    """Raised when the news rows cannot be built or stored."""


def article_key(title: str) -> str:
    """The Discover tab's duplicate key: lower-case title with punctuation collapsed."""

    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def article_id(title: str) -> str:
    return hashlib.sha256(article_key(title).encode("utf-8")).hexdigest()


def _http_url(value: Any) -> str | None:
    url = str(value or "").strip()
    return url if re.match(r"^https?://", url, re.IGNORECASE) else None


def _discover_tags(title: str, discover_topics: list[dict[str, Any]]) -> list[str]:
    lowered = title.lower().replace("’", "'")
    return sorted(
        {
            row["name"]
            for row in discover_topics
            if any(
                discovery.phrase_pattern(term).search(lowered)
                for term in row.get("match_terms") or [row["name"]]
            )
        }
    )


def build_rows(
    payloads: dict[str, Any],
    board: dict[str, Any] | None,
    as_of: date,
    topics: dict[str, Any],
) -> list[dict[str, Any]]:
    """One row per article for ``ingest_trend_news``; later sources only add tags."""

    nyc = topics.get("nyc_filter")
    discover_topics = ((board or {}).get("discovery") or {}).get("topics") or []
    rows: dict[str, dict[str, Any]] = {}

    def add(item: dict[str, Any], feed: str | None, watch_topic: str | None = None) -> None:
        title = discovery.clean_title(str(item.get("title") or ""), item.get("publisher"))
        url = _http_url(item.get("url"))
        published = item.get("published_at")
        if not title or not url or not published or not article_key(title):
            return
        key = article_id(title)
        row = rows.get(key)
        if row is None:
            row = rows[key] = {
                "article_id": key,
                "title": title,
                "publisher": str(item.get("publisher") or ""),
                "url": url,
                "published_at": published,
                "source_feed": feed,
                "discover_topics": _discover_tags(title, discover_topics),
                "watch_topics": [],
            }
        if watch_topic and watch_topic not in row["watch_topics"]:
            row["watch_topics"].append(watch_topic)

    if "discovery" in payloads:
        for doc in discovery.collect_documents(
            payloads["discovery"], as_of, topics["discovery"], nyc
        ):
            add(doc, doc.get("feed"))

    for topic_id, payload in sorted((payloads.get("news") or {}).items()):
        if not payload or payload.get("status", "loaded") != "loaded":
            continue
        for window in (payload.get("windows") or {}).values():
            # Same filter as the Watchlist news signal: inside the window, NYC only.
            start, end = _parse_date(window.get("start")), _parse_date(window.get("end"))
            if start is None or end is None:
                continue
            for item in _news_items_in(window.get("items") or [], start, end, nyc):
                add(item, f"watchlist:{topic_id}", topic_id)

    for row in rows.values():
        row["watch_topics"].sort()
    return sorted(
        rows.values(), key=lambda row: (row["published_at"], row["article_id"]), reverse=True
    )


def load_inputs(
    snapshot_dir: Path, board_path: Path
) -> tuple[str, date, dict[str, Any], dict[str, Any] | None]:
    manifest, payloads = load_board_snapshot(snapshot_dir)
    as_of = datetime.fromisoformat(manifest["extracted_at_utc"]).date()
    board = None
    if board_path.exists():
        board = json.loads(board_path.read_text(encoding="utf-8"))
        if board.get("run_id") not in (None, manifest["run_id"]):
            # A board from another run would tag headlines with the wrong topics.
            board = None
    return manifest["run_id"], as_of, payloads, board


def store_rows(
    rows: list[dict[str, Any]],
    run_id: str,
    *,
    supabase_url: str,
    service_key: str,
    keep_days: int = DEFAULT_KEEP_DAYS,
    session: requests.Session | None = None,
) -> dict[str, int]:
    """Send rows in batches; prune runs with the last batch (an empty batch if no rows)."""

    http = session or requests.Session()
    endpoint = f"{supabase_url.rstrip('/')}/rest/v1/rpc/{RPC_NAME}"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
    }
    totals = {"inserted": 0, "updated": 0, "pruned": 0, "total": 0}
    batches = [rows[i : i + BATCH_SIZE] for i in range(0, len(rows), BATCH_SIZE)] or [[]]
    for batch in batches:
        response = http.post(
            endpoint,
            headers=headers,
            json={"p_run_id": run_id, "p_rows": batch, "p_keep_days": keep_days},
            timeout=60,
        )
        if response.status_code >= 300:
            raise TrendNewsStoreError(
                f"{RPC_NAME} returned {response.status_code}: {response.text[:300]}"
            )
        result = response.json()
        for key in ("inserted", "updated", "pruned"):
            totals[key] += int(result.get(key) or 0)
        totals["total"] = int(result.get("total") or 0)
    return totals


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--snapshot", type=Path, help="Raw board bundle (default: latest)")
    parser.add_argument("--board", type=Path, default=BOARD_PATH)
    parser.add_argument("--keep-days", type=int, default=DEFAULT_KEEP_DAYS)
    parser.add_argument("--dry-run", action="store_true", help="Build rows, send nothing")
    args = parser.parse_args(argv)

    snapshot = args.snapshot or latest_snapshot(RAW_ROOT)
    run_id, as_of, payloads, board = load_inputs(snapshot, args.board)
    rows = build_rows(payloads, board, as_of, load_topics())
    summary: dict[str, Any] = {
        "run_id": run_id,
        "rows": len(rows),
        "tagged_discover": sum(bool(row["discover_topics"]) for row in rows),
        "tagged_watchlist": sum(bool(row["watch_topics"]) for row in rows),
    }

    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if args.dry_run or not (url and key):
        summary["stored"] = False
        summary["reason"] = (
            "dry run" if args.dry_run else "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY not set"
        )
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    summary.update(
        store_rows(rows, run_id, supabase_url=url, service_key=key, keep_days=args.keep_days)
    )
    summary["stored"] = True
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
