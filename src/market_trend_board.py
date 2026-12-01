"""Market Trends board: free-source trend signals and a policy keyword summary.

The board answers two questions with public data only:

* Which cuisines and restaurant concepts are heating up or cooling down in NYC?
  Each topic gets three signals, each compared with its own baseline:

  - **New openings** (supply): the topic's share of new restaurants in the last 12 months
    divided by its share in the 12 months before. New restaurants are DOHMH establishments
    whose first pre-permit inspection falls in the window. The DOHMH file only keeps
    restaurants that are still open, so older windows lose more closed restaurants; a share
    ratio cancels that bias because it hits every topic alike.
  - **News coverage** (attention): Google News articles in the last 6 weeks divided by the
    6 weeks before, from the free RSS search with date operators.
  - **Public interest**: English Wikipedia page views in the last 3 complete months divided
    by the same months a year earlier (Wikimedia REST API, free, no key). It replaces Google
    Trends, which has no free official API.

  A signal is "up", "flat" or "down" against thresholds in ``config/market_trend_topics.json``.
  The verdict is "rising" when more signals are up than down, "cooling" for the reverse, and
  "steady" otherwise. Thresholds are shown on the page so users can check every call.

* What is restaurant policy focused on? City Record rule notices, Federal Register documents
  and (with a free token) NYC Council matters are classified with the Stage 21 keyword
  dictionary and summarised as themes, keyword counts and the latest documents.

Extract writes an immutable bundle with per-file hashes; build writes one static JSON file
(``reports/market_trend_board.json``) that the site bundles. Nothing is written to Supabase.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import requests

from src import market_discovery as discovery
from src.config import PROJECT_ROOT
from src.public_context import (
    build_policy_documents,
    build_taxable_sales,
    extract_public_context,
    latest_source_snapshot,
    load_source_snapshot,
)
from src.public_context import load_config as load_public_context_config
from src.snapshot import sha256_file

BOARD_VERSION = 1
TOPICS_PATH = PROJECT_ROOT / "config" / "market_trend_topics.json"
RAW_ROOT = PROJECT_ROOT / "data" / "market_board" / "raw"
PUBLIC_CONTEXT_RAW_ROOT = PROJECT_ROOT / "data" / "public_context" / "raw"
DEFAULT_OUTPUT = PROJECT_ROOT / "reports" / "market_trend_board.json"
USER_AGENT = "nyc-restaurant-intelligence/1.0 (market-trend-board; open-source research tool)"

DOHMH_URL = "https://data.cityofnewyork.us/resource/43nn-pn8j.json"
NEWS_URL = "https://news.google.com/rss/search"
WIKI_URL = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/"
    "all-access/user/{article}/daily/{start}/{end}"
)
PUBLIC_CONTEXT_SOURCES = {
    "nys_taxable_sales",
    "sla_active_licenses",
    "city_record_rules",
    "federal_register",
    "nyc_council_legislation",
}
NEWS_CAP = 100
VERDICTS = ("rising", "steady", "cooling")
SIGNALS = ("supply", "news", "interest")


class MarketBoardError(RuntimeError):
    """Raised when a source or the board contract cannot be satisfied."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def load_topics(path: Path = TOPICS_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", "utf-8")


def _parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value)
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def month_start(day: date) -> date:
    return day.replace(day=1)


def add_months(day: date, months: int) -> date:
    index = day.year * 12 + (day.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def ratio(recent: float, prior: float) -> float | None:
    if prior <= 0:
        return None
    return round(recent / prior, 4)


def classify(value: float | None, up: float, down: float) -> str | None:
    """Turn a ratio into up / flat / down; ``None`` when the signal is not measured."""

    if value is None:
        return None
    if value >= up:
        return "up"
    if value <= down:
        return "down"
    return "flat"


MIN_AGREEING = 2  # a trend needs two independent sources moving the same way


def verdict(statuses: list[str | None]) -> dict[str, Any]:
    measured = [status for status in statuses if status is not None]
    ups = measured.count("up")
    downs = measured.count("down")
    if ups >= MIN_AGREEING and ups > downs:
        call = "rising"
    elif downs >= MIN_AGREEING and downs > ups:
        call = "cooling"
    else:
        call = "steady"
    return {
        "verdict": call,
        "signals_up": ups,
        "signals_down": downs,
        "signals_measured": len(measured),
    }


def name_matches(name: str, terms: list[str]) -> bool:
    lowered = (name or "").lower()
    return any(
        re.search(r"(?<![a-z0-9])" + re.escape(term.lower()), lowered) is not None for term in terms
    )


def topic_matches(opening: dict[str, Any], rules: list[dict[str, Any]]) -> bool:
    """A rule matches when every condition it names holds; a topic matches when any rule does."""

    for rule in rules:
        cuisines = rule.get("cuisines")
        terms = rule.get("name_any")
        if cuisines and opening.get("cuisine") not in cuisines:
            continue
        if terms and not name_matches(opening.get("name") or "", terms):
            continue
        if cuisines or terms:
            return True
    return False


# ---------------------------------------------------------------------------
# Extract
# ---------------------------------------------------------------------------


def _get(
    session: requests.Session, url: str, *, params: Any = None, attempts: int = 5
) -> requests.Response:
    """GET with backoff; honours Retry-After on 429 so free APIs are not hammered."""

    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            response = session.get(url, params=params, timeout=90)
            if response.status_code == 404:
                return response
            if response.status_code == 429 and attempt < attempts:
                wait = response.headers.get("Retry-After")
                time.sleep(min(60, int(wait)) if wait and wait.isdigit() else 5 * attempt)
                continue
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last = exc
            if attempt < attempts:
                time.sleep(2**attempt)
    raise MarketBoardError(f"Request failed after {attempts} attempts: {url}") from last


def extract_dohmh_openings(
    session: requests.Session,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One row per establishment with its first pre-permit inspection date."""

    where = "inspection_type like 'Pre-permit%' AND inspection_date > '2000-01-01T00:00:00'"
    params = {
        "$select": "camis,dba,cuisine_description,boro,min(inspection_date) AS first_prepermit",
        "$where": where,
        "$group": "camis,dba,cuisine_description,boro",
        "$order": "camis",
        "$limit": "100000",
    }
    rows = _get(session, DOHMH_URL, params=params).json()
    if not isinstance(rows, list) or not rows:
        raise MarketBoardError("DOHMH openings query returned no rows")
    if len(rows) >= 100000:
        raise MarketBoardError("DOHMH openings query hit its row limit; raise it deliberately")
    return rows, {"request": {"url": DOHMH_URL, **params}}


def parse_news_rss(text: str) -> list[dict[str, Any]]:
    root = ET.fromstring(text)
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        published = item.findtext("pubDate")
        source = item.find("source")
        try:
            published_at = (
                parsedate_to_datetime(published).astimezone(UTC).isoformat() if published else None
            )
        except (TypeError, ValueError):
            published_at = None
        items.append(
            {
                "title": title,
                "url": link,
                "published_at": published_at,
                "publisher": (source.text or "").strip() if source is not None else None,
            }
        )
    return items


def news_windows(as_of: date, days: int) -> dict[str, tuple[date, date]]:
    """Two equal windows ending the day before ``as_of`` (end date exclusive)."""

    return {
        "recent": (as_of - timedelta(days=days), as_of),
        "prior": (as_of - timedelta(days=2 * days), as_of - timedelta(days=days)),
    }


def extract_news(
    session: requests.Session, query: str, windows: dict[str, tuple[date, date]]
) -> dict[str, Any]:
    result: dict[str, Any] = {"query": query, "status": "loaded", "windows": {}}
    for name, (start, end) in windows.items():
        q = f"{query} after:{start.isoformat()} before:{end.isoformat()}"
        params = {"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"}
        try:
            response = _get(session, NEWS_URL, params=params)
            items = parse_news_rss(response.text) if response.status_code == 200 else []
        except (MarketBoardError, ET.ParseError):
            result["status"] = "unavailable"
            return result
        result["windows"][name] = {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "request_query": q,
            "items": items,
        }
        time.sleep(1.0)
    return result


def extract_wikipedia(
    session: requests.Session, article: str, start: date, end: date
) -> dict[str, Any]:
    url = WIKI_URL.format(
        article=requests.utils.quote(article, safe=""),
        start=start.strftime("%Y%m%d00"),
        end=end.strftime("%Y%m%d00"),
    )
    try:
        response = _get(session, url)
    except MarketBoardError:
        return {"article": article, "status": "unavailable", "items": []}
    finally:
        time.sleep(1.5)
    if response.status_code == 404:
        return {"article": article, "status": "not_found", "items": []}
    return {
        "article": article,
        "status": "loaded",
        "url": url,
        "items": monthly_from_daily(response.json().get("items", [])),
    }


def monthly_from_daily(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sum daily views per month and record how many days each month covers.

    Daily data is used because the monthly endpoint quietly returns a partial month at the
    edge of the requested range, which made the latest month look like a collapse.
    """

    views: Counter[str] = Counter()
    days: Counter[str] = Counter()
    for item in items:
        month = f"{item['timestamp'][:4]}-{item['timestamp'][4:6]}"
        views[month] += int(item["views"])
        days[month] += 1
    return [{"month": m, "views": views[m], "days": days[m]} for m in sorted(views)]


def _days_in_month(month: str) -> int:
    first = date(int(month[:4]), int(month[5:7]), 1)
    return (add_months(first, 1) - first).days


def candidate_topics(
    topics: dict[str, Any], openings: list[dict[str, Any]], as_of: date
) -> list[dict[str, Any]]:
    """Concept topics from config plus the cuisines with the most openings in 24 months."""

    window_start = add_months(month_start(as_of), -2 * topics["windows"]["openings_months"])
    counts = Counter(
        row["cuisine"]
        for row in normalize_openings(openings)
        if row["cuisine"] and window_start <= row["opened"] < month_start(as_of)
    )
    settings = topics["cuisine_topics"]
    overrides = settings.get("overrides", {})
    chosen = [
        cuisine
        for cuisine, _ in counts.most_common()
        if cuisine not in set(settings.get("exclude", []))
    ][: int(settings["top_n"])]
    result = []
    for cuisine in chosen:
        override = overrides.get(cuisine, {})
        result.append(
            {
                "id": "cuisine_" + re.sub(r"[^a-z0-9]+", "_", cuisine.lower()).strip("_"),
                "label": override.get("label", cuisine),
                "kind": "cuisine",
                "rules": [{"cuisines": [cuisine]}],
                "news": override.get("news", f"{cuisine} restaurant NYC"),
                "wikipedia": override.get("wikipedia"),
                "dohmh_cuisine": cuisine,
            }
        )
    for concept in topics["concept_topics"]:
        result.append({**concept, "kind": "concept"})
    return result


def extract_discovery_batches(
    session: requests.Session, as_of: date, settings: dict[str, Any]
) -> list[dict[str, Any]]:
    """Fetch the media feeds and broad news searches; a failing feed is recorded, not fatal."""

    batches: list[dict[str, Any]] = []
    for feed in settings["feeds"]:
        batch = {"id": feed["id"], "publisher": feed["publisher"], "url": feed["url"]}
        try:
            response = _get(session, feed["url"], attempts=3)
            items = (
                discovery.parse_feed(response.text, feed["publisher"])
                if response.status_code == 200
                else []
            )
            batches.append({**batch, "status": "loaded", "items": items})
        except (MarketBoardError, ET.ParseError):
            batches.append({**batch, "status": "unavailable", "items": []})
    windows = discovery.discovery_windows(as_of, settings)
    for query in settings["news_queries"]:
        payload = extract_news(session, query, windows)
        for name, window in payload.get("windows", {}).items():
            batches.append(
                {
                    "id": f"news:{query}:{name}",
                    "url": NEWS_URL,
                    "status": payload["status"],
                    "items": window["items"],
                }
            )
    return batches


def extract_board_sources(
    *,
    output_root: Path = RAW_ROOT,
    topics: dict[str, Any] | None = None,
    session: requests.Session | None = None,
    now: datetime | None = None,
) -> Path:
    topics = topics or load_topics()
    moment = (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    as_of = moment.date()
    run_id = moment.strftime("%Y%m%dT%H%M%SZ")
    parent = output_root / moment.strftime("%Y-%m-%d")
    final_dir = parent / run_id
    incomplete = parent / f".{run_id}.incomplete"
    incomplete.mkdir(parents=True)
    owned = session is None
    http = session or requests.Session()
    http.headers.update({"User-Agent": USER_AGENT})
    try:
        sources: dict[str, Any] = {}
        openings, facts = extract_dohmh_openings(http)
        _write_json(incomplete / "dohmh_openings.json", openings)
        sources["dohmh_openings"] = {**facts, "row_count": len(openings)}

        chosen = candidate_topics(topics, openings, as_of)
        windows = news_windows(as_of, int(topics["windows"]["news_days"]))
        news = {
            topic["id"]: extract_news(http, topic["news"], windows)
            for topic in chosen
            if topic.get("news")
        }
        _write_json(incomplete / "news.json", news)
        sources["news"] = {"topics": len(news), "url": NEWS_URL}

        end = month_start(as_of)
        start = add_months(end, -(int(topics["windows"]["series_months"]) + 12))
        wiki = {
            topic["id"]: extract_wikipedia(
                http, topic["wikipedia"], start, as_of - timedelta(days=1)
            )
            for topic in chosen
            if topic.get("wikipedia")
        }
        _write_json(incomplete / "wikipedia.json", wiki)
        sources["wikipedia"] = {"topics": len(wiki), "url": "https://wikimedia.org/api/rest_v1/"}

        batches = extract_discovery_batches(http, as_of, topics["discovery"])
        _write_json(incomplete / "discovery.json", batches)
        sources["discovery"] = {
            "feeds": len(topics["discovery"]["feeds"]),
            "queries": len(topics["discovery"]["news_queries"]),
        }
        documents = discovery.collect_documents(
            batches, as_of, topics["discovery"], topics.get("nyc_filter")
        )
        measured = discovery.rank_candidates(documents, as_of, topics["discovery"])
        ai = discovery.ai_summary(documents, measured, as_of, topics["discovery"], http)
        _write_json(incomplete / "ai_summary.json", ai)
        sources["ai_summary"] = {"status": ai["status"], "model": ai.get("model")}

        for name in (
            "dohmh_openings.json",
            "news.json",
            "wikipedia.json",
            "discovery.json",
            "ai_summary.json",
        ):
            key = name.removesuffix(".json")
            sources[key].update(sha256=sha256_file(incomplete / name), file_name=name)
        _write_json(
            incomplete / "source_manifest.json",
            {
                "board_version": BOARD_VERSION,
                "run_id": run_id,
                "extracted_at_utc": moment.isoformat(),
                "topics": [topic["id"] for topic in chosen],
                "sources": sources,
            },
        )
        incomplete.rename(final_dir)
        return final_dir
    except Exception:
        shutil.rmtree(incomplete, ignore_errors=True)
        raise
    finally:
        if owned:
            http.close()


def load_board_snapshot(snapshot_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    manifest = json.loads((snapshot_dir / "source_manifest.json").read_text(encoding="utf-8"))
    payloads = {}
    for name, entry in manifest["sources"].items():
        path = snapshot_dir / entry["file_name"]
        if sha256_file(path) != entry["sha256"]:
            raise MarketBoardError(f"Hash mismatch for {path}")
        payloads[name] = json.loads(path.read_text(encoding="utf-8"))
    return manifest, payloads


def latest_snapshot(root: Path) -> Path:
    candidates = sorted(
        path for path in root.glob("*/*") if path.is_dir() and not path.name.startswith(".")
    )
    if not candidates:
        raise FileNotFoundError(f"No snapshot under {root}")
    return candidates[-1]


# ---------------------------------------------------------------------------
# Build: trend signals
# ---------------------------------------------------------------------------


def normalize_openings(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate the grouped DOHMH rows to one opening per CAMIS (earliest date)."""

    by_camis: dict[str, dict[str, Any]] = {}
    for row in rows:
        camis = str(row.get("camis") or "").strip()
        opened = _parse_date(row.get("first_prepermit") or row.get("opened"))
        if not camis or opened is None:
            continue
        record = {
            "camis": camis,
            "name": (row.get("dba") or row.get("name") or "").strip(),
            "cuisine": (row.get("cuisine_description") or row.get("cuisine") or "").strip() or None,
            "borough": (row.get("boro") or row.get("borough") or "").strip() or None,
            "opened": opened,
        }
        current = by_camis.get(camis)
        if current is None or opened < current["opened"]:
            by_camis[camis] = record
    return sorted(by_camis.values(), key=lambda item: (item["opened"], item["camis"]))


def monthly_series(dates: list[date], first: date, months: int) -> list[dict[str, Any]]:
    counts = Counter(month_key(day) for day in dates)
    return [
        {
            "month": month_key(add_months(first, offset)),
            "count": counts.get(month_key(add_months(first, offset)), 0),
        }
        for offset in range(months)
    ]


def supply_signal(
    openings: list[dict[str, Any]], rules: list[dict[str, Any]], as_of: date, topics: dict[str, Any]
) -> dict[str, Any]:
    span = int(topics["windows"]["openings_months"])
    settings = topics["thresholds"]["supply"]
    end = month_start(as_of)
    recent_start = add_months(end, -span)
    prior_start = add_months(end, -2 * span)
    in_recent = [row for row in openings if recent_start <= row["opened"] < end]
    in_prior = [row for row in openings if prior_start <= row["opened"] < recent_start]
    topic_recent = [row for row in in_recent if topic_matches(row, rules)]
    topic_prior = [row for row in in_prior if topic_matches(row, rules)]
    recent_share = len(topic_recent) / len(in_recent) if in_recent else 0.0
    prior_share = len(topic_prior) / len(in_prior) if in_prior else 0.0
    enough = len(topic_recent) + len(topic_prior) >= int(settings["min_openings"])
    value = ratio(recent_share, prior_share) if enough else None
    series_months = int(topics["windows"]["series_months"])
    matched_all = [row for row in openings if topic_matches(row, rules)]
    return {
        "value": value,
        "status": classify(value, settings["up"], settings["down"]),
        "recent_count": len(topic_recent),
        "prior_count": len(topic_prior),
        "recent_share": round(recent_share, 5),
        "prior_share": round(prior_share, 5),
        "recent_window": [recent_start.isoformat(), end.isoformat()],
        "prior_window": [prior_start.isoformat(), recent_start.isoformat()],
        "series": monthly_series(
            [row["opened"] for row in matched_all], add_months(end, -series_months), series_months
        ),
        "examples": [
            {
                "name": row["name"],
                "borough": row["borough"],
                "opened": row["opened"].isoformat(),
                "camis": row["camis"],
            }
            for row in sorted(topic_recent, key=lambda item: item["opened"], reverse=True)[:5]
        ],
    }


def _news_items_in(
    items: list[dict[str, Any]], start: date, end: date, nyc: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    kept = []
    seen = set()
    for item in items:
        published = _parse_date(item.get("published_at"))
        key = (item.get("title") or "").lower()
        if published is None or not (start <= published < end) or key in seen:
            continue
        if not discovery.is_nyc(item, nyc):
            continue
        seen.add(key)
        kept.append(item)
    return kept


def news_signal(payload: dict[str, Any] | None, topics: dict[str, Any]) -> dict[str, Any] | None:
    if not payload or payload.get("status", "loaded") != "loaded":
        return None
    settings = topics["thresholds"]["news"]
    windows = payload["windows"]
    recent_w, prior_w = windows["recent"], windows["prior"]
    nyc = topics.get("nyc_filter")
    recent = _news_items_in(
        recent_w["items"], _parse_date(recent_w["start"]), _parse_date(recent_w["end"]), nyc
    )
    prior = _news_items_in(
        prior_w["items"], _parse_date(prior_w["start"]), _parse_date(prior_w["end"]), nyc
    )
    enough = len(recent) + len(prior) >= int(settings["min_articles"])
    # +1 smoothing keeps a topic that went from 0 to a few articles finite and comparable.
    value = round((len(recent) + 1) / (len(prior) + 1), 4) if enough else None
    capped = len(recent_w["items"]) >= NEWS_CAP or len(prior_w["items"]) >= NEWS_CAP
    weekly = Counter()
    first = _parse_date(prior_w["start"])
    for item in recent + prior:
        published = _parse_date(item["published_at"])
        weekly[(published - first).days // 7] += 1
    weeks = ((_parse_date(recent_w["end"]) - first).days + 6) // 7
    return {
        "value": value,
        "status": classify(value, settings["up"], settings["down"]),
        "recent_count": len(recent),
        "prior_count": len(prior),
        "week_count": sum(
            1
            for item in recent
            if _parse_date(item["published_at"]) >= _parse_date(recent_w["end"]) - timedelta(days=7)
        ),
        "window_days": (_parse_date(recent_w["end"]) - _parse_date(recent_w["start"])).days,
        "capped": capped,
        "query": payload["query"],
        "recent_window": [recent_w["start"], recent_w["end"]],
        "prior_window": [prior_w["start"], prior_w["end"]],
        "series": [
            {
                "week_start": (first + timedelta(days=7 * index)).isoformat(),
                "count": weekly.get(index, 0),
            }
            for index in range(weeks)
        ],
        "headlines": [
            {key: item.get(key) for key in ("title", "publisher", "published_at", "url")}
            for item in sorted(recent, key=lambda row: row["published_at"], reverse=True)[:5]
        ],
    }


def interest_signal(
    payload: dict[str, Any] | None, as_of: date, topics: dict[str, Any]
) -> dict[str, Any] | None:
    if not payload or payload.get("status") != "loaded":
        return None
    settings = topics["thresholds"]["interest"]
    span = int(topics["windows"]["interest_months"])
    # Only whole months count; "days" is absent in older bundles fetched month by month.
    views = {
        item["month"]: item["views"]
        for item in payload["items"]
        if item.get("days", _days_in_month(item["month"])) >= _days_in_month(item["month"])
    }
    # Wikimedia publishes a day late, so on the 1st last month may still be one day short:
    # step back to the latest whole month (at most once) instead of dropping the signal.
    end = month_start(as_of)
    if month_key(add_months(end, -1)) not in views:
        end = add_months(end, -1)
    recent_months = [month_key(add_months(end, -offset)) for offset in range(1, span + 1)]
    prior_months = [month_key(add_months(end, -offset - 12)) for offset in range(1, span + 1)]
    if not all(month in views for month in recent_months + prior_months):
        return None
    recent_total = sum(views[month] for month in recent_months)
    prior_total = sum(views[month] for month in prior_months)
    value = (
        ratio(recent_total, prior_total)
        if prior_total >= int(settings["min_prior_views"])
        else None
    )
    series_months = int(topics["windows"]["series_months"])
    return {
        "value": value,
        "status": classify(value, settings["up"], settings["down"]),
        "recent_views": recent_total,
        "prior_views": prior_total,
        "recent_months": sorted(recent_months),
        "prior_months": sorted(prior_months),
        "article": payload["article"],
        "article_url": f"https://en.wikipedia.org/wiki/{payload['article']}",
        "series": [
            {
                "month": month_key(add_months(end, -offset)),
                "views": views.get(month_key(add_months(end, -offset))),
            }
            for offset in range(series_months, 0, -1)
        ],
    }


MIN_TOPICS_FOR_BASELINE = 5


def relative_to_board(signals: list[dict[str, Any] | None], up: float, down: float) -> float | None:
    """Re-express each topic's raw ratio against the board median and reclassify it.

    Wikipedia traffic and Google News volume drift for reasons unrelated to food (bot
    filtering, AI answers, how far back the news index reaches). Those shifts hit every
    topic alike, so dividing by the median topic's ratio cancels them, the same way the
    openings signal uses a share of all new restaurants. Returns the baseline used.
    """

    measured = [s for s in signals if s and s.get("value") is not None]
    if len(measured) < MIN_TOPICS_FOR_BASELINE:
        return None
    baseline = statistics.median(s["value"] for s in measured)
    if baseline <= 0:
        return None
    for signal in measured:
        signal["raw_value"] = signal["value"]
        signal["board_baseline"] = round(baseline, 4)
        signal["value"] = round(signal["value"] / baseline, 4)
        signal["status"] = classify(signal["value"], up, down)
    return round(baseline, 4)


def build_topics(
    openings: list[dict[str, Any]],
    news: dict[str, Any],
    wiki: dict[str, Any],
    topic_defs: list[dict[str, Any]],
    as_of: date,
    topics: dict[str, Any],
) -> list[dict[str, Any]]:
    measured = [
        (
            topic,
            {
                "supply": supply_signal(openings, topic["rules"], as_of, topics),
                "news": news_signal(news.get(topic["id"]), topics),
                "interest": interest_signal(wiki.get(topic["id"]), as_of, topics),
            },
        )
        for topic in topic_defs
    ]
    for key in ("news", "interest"):
        settings = topics["thresholds"][key]
        relative_to_board(
            [signals[key] for _, signals in measured], settings["up"], settings["down"]
        )
    rows = []
    for topic, signals in measured:
        statuses = [signal["status"] if signal else None for signal in signals.values()]
        summary = verdict(statuses)
        if summary["signals_measured"] == 0:
            continue  # nothing to judge: leave the topic off instead of a blank row
        rows.append(
            {
                "id": topic["id"],
                "label": topic["label"],
                "kind": topic["kind"],
                "dohmh_cuisine": topic.get("dohmh_cuisine"),
                "match_rules": topic["rules"],
                **summary,
                "signals": signals,
            }
        )
    order = {"rising": 0, "steady": 1, "cooling": 2}
    return sorted(
        rows,
        key=lambda row: (
            order[row["verdict"]],
            -(row["signals_up"] - row["signals_down"]),
            -(row["signals"]["supply"]["recent_count"]),
            row["label"],
        ),
    )


# ---------------------------------------------------------------------------
# Build: market pulse
# ---------------------------------------------------------------------------


def taxable_sales_pulse(rows: list[dict[str, Any]], run_id: str) -> dict[str, Any] | None:
    records = [
        row
        for row in build_taxable_sales(rows, run_id)
        if row["jurisdiction"] == "NY CITY" and row["naics_industry_group"] == "7225"
    ]
    records.sort(key=lambda row: row["period_start"])
    if not records:
        return None
    series = [
        {
            "period_start": row["period_start"].isoformat(),
            "period_end": row["period_end"].isoformat(),
            "label": f"{row['sales_tax_year']} Q{row['sales_tax_quarter']}",
            "taxable_sales": row["taxable_sales"],
            "yoy_change": row["yoy_change"],
            "status": row["data_status"],
        }
        for row in records[-12:]
    ]
    latest = series[-1]
    trailing = records[-4:]
    prior = records[-8:-4]
    trailing_total = sum(row["taxable_sales"] or 0 for row in trailing)
    prior_total = sum(row["taxable_sales"] or 0 for row in prior)
    return {
        "series": series,
        "latest": latest,
        "trailing_4q_total": trailing_total,
        "trailing_4q_change": ratio(trailing_total, prior_total)
        and round(trailing_total / prior_total - 1, 4),
        "industry": "NAICS 7225 Restaurants and other eating places",
    }


def openings_pulse(
    openings: list[dict[str, Any]], as_of: date, topics: dict[str, Any]
) -> dict[str, Any]:
    months = int(topics["windows"]["series_months"])
    end = month_start(as_of)
    first = add_months(end, -months)
    span = int(topics["windows"]["openings_months"])
    recent = sum(1 for row in openings if add_months(end, -span) <= row["opened"] < end)
    prior = sum(
        1
        for row in openings
        if add_months(end, -2 * span) <= row["opened"] < add_months(end, -span)
    )
    by_borough = Counter(
        row["borough"]
        for row in openings
        if add_months(end, -span) <= row["opened"] < end and row["borough"]
    )
    return {
        "series": monthly_series(
            [row["opened"] for row in openings if row["opened"] >= first], first, months
        ),
        "last_12m": recent,
        "prior_12m": prior,
        "by_borough_last_12m": dict(by_borough.most_common()),
    }


def liquor_pulse(
    rows: list[dict[str, Any]], public_config: dict[str, Any], as_of: date, topics: dict[str, Any]
) -> dict[str, Any] | None:
    if not rows:
        return None
    food = set(public_config["sla_food_service_descriptions"])
    dates = [
        _parse_date(row.get("originalissuedate"))
        for row in rows
        if (row.get("description") or "").strip() in food
    ]
    dates = [day for day in dates if day is not None]
    months = int(topics["windows"]["series_months"])
    end = month_start(as_of)
    span = int(topics["windows"]["openings_months"])
    recent = sum(1 for day in dates if add_months(end, -span) <= day < end)
    prior = sum(1 for day in dates if add_months(end, -2 * span) <= day < add_months(end, -span))
    return {
        "series": monthly_series(
            [day for day in dates if day >= add_months(end, -months)],
            add_months(end, -months),
            months,
        ),
        "last_12m": recent,
        "prior_12m": prior,
        "active_food_service_licenses": len(dates),
    }


# ---------------------------------------------------------------------------
# Build: policy keyword summary
# ---------------------------------------------------------------------------


def _term_count(text: str, term: str) -> int:
    pattern = r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?:s|es)?(?![a-z0-9])"
    return len(re.findall(pattern, text.lower()))


def policy_excluded(doc: dict[str, Any], exclude: dict[str, Any] | None) -> bool:
    """True for keyword hits that are not about NYC restaurants (see ``policy_exclude``)."""

    if not exclude:
        return False
    agency = (doc.get("agency") or "").lower()
    if any(name.lower() in agency for name in exclude.get("agencies", [])):
        return True
    title = doc.get("title") or ""
    return any(
        re.search(pattern, title, re.IGNORECASE) for pattern in exclude.get("title_patterns", [])
    )


def policy_summary(
    documents: list[dict[str, Any]],
    public_config: dict[str, Any],
    labels: dict[str, str],
    as_of: date,
    exclude: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Themes, keyword counts and latest documents for restaurant-relevant policy records."""

    recent_start = as_of - timedelta(days=365)
    prior_start = as_of - timedelta(days=730)
    relevant = [
        doc
        for doc in documents
        if doc.get("is_restaurant_relevant")
        and doc.get("published_date")
        and not policy_excluded(doc, exclude)
    ]
    themes = []
    overall: Counter[str] = Counter()
    for theme, terms in public_config["policy_topics"].items():
        recent_docs = []
        prior_count = 0
        term_docs: Counter[str] = Counter()
        for doc in relevant:
            published = _parse_date(doc["published_date"])
            text = " ".join(part for part in (doc.get("title"), doc.get("summary")) if part)
            hits = [term for term in terms if _term_count(text, term)]
            if not hits:
                continue
            if recent_start <= published <= as_of:
                recent_docs.append(doc)
                term_docs.update(hits)
            elif prior_start <= published < recent_start:
                prior_count += 1
        overall.update(term_docs)
        if not recent_docs and not prior_count:
            continue
        open_comments = [
            doc
            for doc in recent_docs
            if doc.get("comment_deadline") and _parse_date(doc["comment_deadline"]) >= as_of
        ]
        themes.append(
            {
                "id": theme,
                "label": labels.get(theme, theme.replace("_", " ")),
                "documents_12m": len(recent_docs),
                "documents_prior_12m": prior_count,
                "top_terms": [
                    {"term": term, "documents": count} for term, count in term_docs.most_common(5)
                ],
                "open_for_comment": len(open_comments),
                "latest": [
                    {
                        "title": doc["title"],
                        "agency": doc.get("agency"),
                        "source": doc["source"],
                        "stage": doc.get("policy_stage"),
                        "published_date": _parse_date(doc["published_date"]).isoformat(),
                        "comment_deadline": doc["comment_deadline"].isoformat()
                        if isinstance(doc.get("comment_deadline"), date)
                        else doc.get("comment_deadline"),
                        "url": doc.get("url"),
                    }
                    for doc in sorted(
                        recent_docs,
                        key=lambda item: _parse_date(item["published_date"]),
                        reverse=True,
                    )[:3]
                ],
            }
        )
    themes.sort(key=lambda item: (-item["documents_12m"], item["label"]))
    recent_relevant = [
        doc for doc in relevant if recent_start <= _parse_date(doc["published_date"]) <= as_of
    ]
    by_source = Counter(doc["source"] for doc in recent_relevant)
    return {
        "window": [recent_start.isoformat(), as_of.isoformat()],
        "documents_12m": len(recent_relevant),
        "documents_by_source_12m": dict(by_source),
        "top_terms": [
            {"term": term, "documents": count} for term, count in overall.most_common(15)
        ],
        "themes": themes,
    }


# ---------------------------------------------------------------------------
# Build: whole board
# ---------------------------------------------------------------------------


def build_board(
    board_dir: Path,
    public_dir: Path | None,
    *,
    topics: dict[str, Any] | None = None,
    public_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    topics = topics or load_topics()
    public_config = public_config or load_public_context_config()
    manifest, payloads = load_board_snapshot(board_dir)
    extracted_at = datetime.fromisoformat(manifest["extracted_at_utc"])
    as_of = extracted_at.date()
    openings = normalize_openings(payloads["dohmh_openings"])
    topic_defs = [
        topic
        for topic in candidate_topics(topics, payloads["dohmh_openings"], as_of)
        if topic["id"] in manifest["topics"]
    ]
    topic_rows = build_topics(
        openings, payloads["news"], payloads["wikipedia"], topic_defs, as_of, topics
    )

    discovery_board = None
    if "discovery" in payloads:
        settings = topics["discovery"]
        documents_found = discovery.collect_documents(
            payloads["discovery"], as_of, settings, topics.get("nyc_filter")
        )
        discovery_board = discovery.build_discovery(
            documents_found,
            payloads.get("ai_summary"),
            openings,
            topic_rows,
            as_of,
            settings,
        )
        discovery_board["feeds"] = [
            {"id": batch["id"], "publisher": batch.get("publisher"), "status": batch["status"]}
            for batch in payloads["discovery"]
            if not batch["id"].startswith("news:")
        ]

    public_manifest: dict[str, Any] = {"sources": {}}
    public_payloads: dict[str, Any] = {}
    if public_dir is not None:
        public_manifest, public_payloads = load_source_snapshot(public_dir)
    documents = build_policy_documents(public_payloads, public_config, manifest["run_id"])

    pulse = {
        "taxable_sales": taxable_sales_pulse(
            public_payloads.get("nys_taxable_sales", []), manifest["run_id"]
        ),
        "openings": openings_pulse(openings, as_of, topics),
        "liquor_licenses": liquor_pulse(
            public_payloads.get("sla_active_licenses", []), public_config, as_of, topics
        ),
    }
    policy = policy_summary(
        documents,
        public_config,
        topics.get("policy_theme_labels", {}),
        as_of,
        exclude=topics.get("policy_exclude"),
    )

    public_date = (public_manifest.get("extracted_at_utc") or "")[:10] or None
    psrc = public_manifest.get("sources", {})

    def public_source(key: str, **extra: Any) -> dict[str, Any]:
        entry = psrc.get(key, {})
        return {
            "id": key,
            "status": entry.get("status", "not_loaded"),
            "as_of": public_date,
            "records": entry.get("row_count"),
            "url": entry.get("landing_page")
            or public_config["sources"].get(key, {}).get("landing_page"),
            "publisher": entry.get("publisher")
            or public_config["sources"].get(key, {}).get("publisher"),
            **extra,
        }

    sources = [
        {
            "id": "dohmh_openings",
            "title": "DOHMH Restaurant Inspection Results (first pre-permit inspection)",
            "publisher": "NYC Department of Health and Mental Hygiene",
            "url": "https://data.cityofnewyork.us/d/43nn-pn8j",
            "as_of": as_of.isoformat(),
            "records": len(openings),
            "status": "loaded",
            "used_for": "New openings by month, by cuisine and by name keyword",
        },
        {
            "id": "google_news",
            "title": "Google News RSS search",
            "publisher": "Google News",
            "url": "https://news.google.com/",
            "as_of": as_of.isoformat(),
            "records": sum(
                len(window["items"])
                for topic in payloads["news"].values()
                for window in topic["windows"].values()
            ),
            "status": "loaded",
            "used_for": "Watchlist news coverage, last 2 weeks vs the 2 weeks before; "
            "Discover headlines from broad searches",
        },
        {
            "id": "wikipedia_pageviews",
            "title": "Wikimedia Pageviews API (English Wikipedia, user traffic)",
            "publisher": "Wikimedia Foundation",
            "url": "https://wikimedia.org/api/rest_v1/",
            "as_of": as_of.isoformat(),
            "records": sum(len(item.get("items", [])) for item in payloads["wikipedia"].values()),
            "status": "loaded",
            "used_for": "Public interest per topic (worldwide), last 3 months vs a year earlier",
        },
        *(
            [
                {
                    "id": "food_media_rss",
                    "title": "NYC food media RSS feeds",
                    "publisher": ", ".join(
                        feed["publisher"]
                        for feed in discovery_board["feeds"]
                        if feed["status"] == "loaded"
                    ),
                    "url": "https://ny.eater.com/",
                    "as_of": as_of.isoformat(),
                    "records": discovery_board["documents"]["recent"]
                    + discovery_board["documents"]["baseline"],
                    "status": "loaded",
                    "used_for": "Discover: headlines from the last 6 weeks",
                }
            ]
            if discovery_board
            else []
        ),
        *(
            [
                {
                    "id": "ai_summary",
                    "title": f"AI weekly summary ({discovery_board['summary']['model']})",
                    "publisher": discovery_board["summary"].get("provider") or "AI model",
                    "url": discovery_board["summary"].get("provider_url")
                    or "https://github.com/marketplace/models",
                    "as_of": as_of.isoformat(),
                    "records": len(discovery_board["topics"]),
                    "status": "loaded",
                    "used_for": "Discover: the written summary; every claim links to headlines",
                }
            ]
            if discovery_board and discovery_board["summary"]["written_by"] == "ai"
            else []
        ),
        public_source(
            "nys_taxable_sales",
            title="NYS Taxable Sales and Purchases, quarterly",
            used_for="NYC restaurant taxable sales (NAICS 7225) by quarter",
        ),
        public_source(
            "sla_active_licenses",
            title="NYS Liquor Authority active licenses",
            used_for="New food-service liquor licenses by month",
        ),
        public_source(
            "city_record_rules",
            title="City Record Online: agency rule notices",
            used_for="Policy keyword summary (NYC agencies)",
        ),
        public_source(
            "federal_register",
            title="Federal Register documents API",
            used_for="Policy keyword summary (federal rules and notices)",
        ),
        public_source(
            "nyc_council_legislation",
            title="NYC Council Legistar Web API",
            used_for="Policy keyword summary (Council bills); needs a free token",
        ),
    ]
    board = {
        "board_version": BOARD_VERSION,
        "run_id": manifest["run_id"],
        "generated_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "as_of": as_of.isoformat(),
        "thresholds": topics["thresholds"],
        "min_agreeing_signals": MIN_AGREEING,
        "board_baselines": {
            key: next(
                (
                    row["signals"][key]["board_baseline"]
                    for row in topic_rows
                    if row["signals"][key] and "board_baseline" in row["signals"][key]
                ),
                None,
            )
            for key in ("news", "interest")
        },
        "windows": topics["windows"],
        "pulse": pulse,
        "discovery": discovery_board,
        "topics": topic_rows,
        "policy": policy,
        "sources": sources,
    }
    validate_board(board)
    return board


def validate_board(board: dict[str, Any]) -> None:
    """Contract the page relies on: fail before an unusable file is published."""

    for key in ("board_version", "as_of", "thresholds", "pulse", "topics", "policy", "sources"):
        if key not in board:
            raise MarketBoardError(f"Board is missing {key}")
    if not board["topics"]:
        raise MarketBoardError("Board has no topics")
    for topic in board["topics"]:
        if topic["verdict"] not in VERDICTS:
            raise MarketBoardError(f"Unknown verdict for {topic['id']}")
        if set(topic["signals"]) != set(SIGNALS):
            raise MarketBoardError(f"Topic {topic['id']} must carry all three signal slots")
        if topic["signals_measured"] < 1:
            raise MarketBoardError(f"Topic {topic['id']} has no measured signal")
    ids = {source["id"] for source in board["sources"]}
    for needed in ("dohmh_openings", "google_news", "wikipedia_pageviews"):
        if needed not in ids:
            raise MarketBoardError(f"Source list is missing {needed}")
    for source in board["sources"]:
        if not source.get("url"):
            raise MarketBoardError(f"Source {source['id']} has no link")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--extract", action="store_true", help="Fetch fresh sources first")
    parser.add_argument("--skip-public-context", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    topics = load_topics()
    if args.extract:
        board_dir = extract_board_sources(topics=topics)
        public_dir = None
        if not args.skip_public_context:
            public_dir = extract_public_context(
                output_root=PUBLIC_CONTEXT_RAW_ROOT,
                only=PUBLIC_CONTEXT_SOURCES,
                app_token=os.environ.get("SOCRATA_APP_TOKEN"),
                legistar_token=os.environ.get("NYC_COUNCIL_LEGISTAR_TOKEN"),
            )
    else:
        board_dir = latest_snapshot(RAW_ROOT)
        public_dir = (
            None if args.skip_public_context else latest_source_snapshot(PUBLIC_CONTEXT_RAW_ROOT)
        )
    board = build_board(board_dir, public_dir, topics=topics)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(board, ensure_ascii=False, indent=1, default=str) + "\n", "utf-8"
    )
    print(
        json.dumps(
            {
                "output": str(args.output),
                "as_of": board["as_of"],
                "topics": len(board["topics"]),
                "verdicts": dict(Counter(topic["verdict"] for topic in board["topics"])),
                "policy_documents_12m": board["policy"]["documents_12m"],
                "discovery": {
                    "documents": (board["discovery"] or {}).get("documents"),
                    "feeds": (board["discovery"] or {}).get("feeds"),
                    "summary": (board["discovery"] or {}).get("summary"),
                    "topics": [
                        (row["name"], row["status"], row["articles_2w"], row["found_by"])
                        for row in (board["discovery"] or {}).get("topics", [])
                    ],
                },
                "cuisines_seen": dict(
                    Counter(
                        row["cuisine"]
                        for row in normalize_openings(
                            load_board_snapshot(board_dir)[1]["dohmh_openings"]
                        )
                    ).most_common(60)
                ),
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
