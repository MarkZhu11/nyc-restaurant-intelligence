"""Discover tab: find new food, drink and restaurant-format topics from this week's news.

Discovery works on real-time windows, not on a fixed topic list:

* **Documents** are headlines from NYC food media RSS feeds and from broad Google News
  searches ("new restaurant NYC", "NYC food trend", ...). Broad searches run over two
  windows: the last 14 days and the 4 weeks before (the baseline).
* **Candidates** are short phrases that end in a food or format word ("dubai chocolate",
  "matcha bar", "smash burger") and appear in at least two headlines from two publishers
  in the last 14 days. An AI model may add candidates too, but only phrases it can show in
  at least two of the supplied headlines are kept.
* **Measurement** is deterministic. For each candidate: articles this week, articles in the
  last 2 weeks, publishers, and the share of all fetched headlines that mention it in the
  last 2 weeks versus the baseline. A share is used because a broad search returns a capped
  number of items per window, so raw counts are not comparable across windows.
* **AI weekly summary** is written by a free model (GitHub Models through the workflow's own
  token by default, or any OpenAI-compatible endpoint). It only sees the headlines and the
  measured candidates, must cite headline ids, and is dropped if it cites anything else.
  Without a model, a plain template summary is used, so the page never depends on AI.
"""

from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

GITHUB_MODELS_URL = "https://models.github.ai/inference/chat/completions"
DEFAULT_MODEL = "openai/gpt-4.1-mini"
# Older GitHub Models address; it takes the same GITHUB_TOKEN and is tried when the first fails.
GITHUB_MODELS_FALLBACK = ("https://models.inference.ai.azure.com/chat/completions", "gpt-4o-mini")
ATOM = "{http://www.w3.org/2005/Atom}"
TOKEN = re.compile(r"[a-z0-9][a-z0-9'’-]*")


# ---------------------------------------------------------------------------
# Feeds
# ---------------------------------------------------------------------------


def _iso(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    try:
        return parsedate_to_datetime(value).astimezone(UTC).isoformat()
    except (TypeError, ValueError, IndexError):
        pass
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat()


def parse_feed(text: str, publisher: str | None = None) -> list[dict[str, Any]]:
    """Read RSS 2.0 or Atom into title / url / published_at / publisher rows."""

    root = ET.fromstring(text)
    rows = []
    for item in root.iter("item"):
        source = item.find("source")
        rows.append(
            {
                "title": (item.findtext("title") or "").strip(),
                "url": (item.findtext("link") or "").strip(),
                "published_at": _iso(item.findtext("pubDate")),
                "publisher": (source.text or "").strip() if source is not None else publisher,
            }
        )
    for entry in root.iter(f"{ATOM}entry"):
        link = entry.find(f"{ATOM}link")
        rows.append(
            {
                "title": (entry.findtext(f"{ATOM}title") or "").strip(),
                "url": link.get("href", "") if link is not None else "",
                "published_at": _iso(
                    entry.findtext(f"{ATOM}published") or entry.findtext(f"{ATOM}updated")
                ),
                "publisher": publisher,
            }
        )
    return [row for row in rows if row["title"]]


def clean_title(title: str, publisher: str | None) -> str:
    """Google News appends " - Publisher" to every title; drop it so it is not a phrase."""

    if publisher and title.endswith(f" - {publisher}"):
        return title[: -len(publisher) - 3].strip()
    return re.sub(r"\s+-\s+[^-]{2,40}$", "", title).strip()


def is_nyc(item: dict[str, Any], nyc: dict[str, Any] | None) -> bool:
    """True when the title names an NYC place or the publisher is an NYC outlet."""

    if not nyc:
        return True
    publisher = (item.get("publisher") or "").strip().lower()
    if publisher and publisher in {name.lower() for name in nyc["publishers"]}:
        return True
    title = (item.get("title") or "").lower().replace("’", "'")
    return any(phrase_pattern(term).search(title) for term in nyc["terms"])


def discovery_windows(as_of: date, settings: dict[str, Any]) -> dict[str, tuple[date, date]]:
    recent_days = int(settings["recent_days"])
    base_days = int(settings["baseline_days"])
    return {
        "recent": (as_of - timedelta(days=recent_days), as_of),
        "baseline": (
            as_of - timedelta(days=recent_days + base_days),
            as_of - timedelta(days=recent_days),
        ),
    }


def collect_documents(
    batches: list[dict[str, Any]],
    as_of: date,
    settings: dict[str, Any],
    nyc: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Merge every fetched batch, drop duplicates, non-NYC news and anything outside the windows.

    NYC outlet feeds are kept whole; broad news searches keep only NYC items.
    """

    windows = discovery_windows(as_of, settings)
    start, end = windows["baseline"][0], windows["recent"][1]
    seen: set[str] = set()
    documents = []
    for batch in batches:
        for item in batch.get("items", []):
            published = item.get("published_at")
            if not published:
                continue
            if str(batch.get("id", "")).startswith("news:") and not is_nyc(item, nyc):
                continue
            day = datetime.fromisoformat(published).date()
            if not (start <= day < end):
                continue
            title = clean_title(item["title"], item.get("publisher"))
            key = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
            if not key or key in seen:
                continue
            seen.add(key)
            documents.append(
                {
                    "id": f"h{len(documents) + 1}",
                    "title": title,
                    "publisher": item.get("publisher") or batch.get("publisher") or "",
                    "published_at": published,
                    "day": day.isoformat(),
                    "url": item.get("url"),
                    "window": "recent" if day >= windows["recent"][0] else "baseline",
                    "feed": batch.get("id"),
                }
            )
    return sorted(documents, key=lambda row: row["published_at"], reverse=True)


# ---------------------------------------------------------------------------
# Candidates and measurement
# ---------------------------------------------------------------------------


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text.lower().replace("’", "'"))


def _singular(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("es") and token[-3] in "hsx":
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Whole-word match that also accepts a plural last word ("smash burgers")."""

    words = [re.escape(word) for word in phrase.lower().split()]
    if not words:
        return re.compile(r"(?!x)x")
    words[-1] = f"{words[-1]}(?:s|es)?"
    return re.compile(r"(?<![a-z0-9])" + r"[\s-]+".join(words) + r"(?![a-z0-9])")


def phrase_candidates(
    documents: list[dict[str, Any]], settings: dict[str, Any]
) -> dict[str, set[str]]:
    """Phrases ending in a food or format word, seen in recent headlines: phrase -> doc ids."""

    heads = {_singular(word) for word in settings["head_words"]}
    single = {word.lower() for word in settings.get("single_words", []) if " " not in word}
    multi = [word.lower() for word in settings.get("single_words", []) if " " in word]
    generic = {word.lower() for word in settings["generic_words"]}
    stop = {phrase.lower() for phrase in settings["stop_phrases"]}
    found: dict[str, set[str]] = defaultdict(set)
    for doc in documents:
        if doc["window"] != "recent":
            continue
        words = tokens(doc["title"])
        for phrase in multi:
            if phrase_pattern(phrase).search(doc["title"].lower()):
                found[phrase].add(doc["id"])
        for index, word in enumerate(words):
            base = _singular(word)
            if base in single:
                found[base].add(doc["id"])
            if base not in heads:
                continue
            for size in (2, 3):
                start = index - size + 1
                if start < 0:
                    continue
                chunk = words[start:index] + [base]
                if chunk[0] in generic or any(re.fullmatch(r"\d+|'s", token) for token in chunk):
                    continue
                if sum(token not in generic for token in chunk[:-1]) < 1:
                    continue
                phrase = " ".join(chunk)
                if phrase in stop:
                    continue
                found[phrase].add(doc["id"])
    return found


def measure(
    phrase: str,
    documents: list[dict[str, Any]],
    as_of: date,
    match_terms: list[str] | None = None,
) -> dict[str, Any]:
    patterns = [phrase_pattern(term) for term in (match_terms or [phrase])]
    week_start = (as_of - timedelta(days=7)).isoformat()
    totals = {"recent": 0, "baseline": 0}
    hits: dict[str, list[dict[str, Any]]] = {"recent": [], "baseline": []}
    for doc in documents:
        totals[doc["window"]] += 1
        if any(pattern.search(doc["title"].lower()) for pattern in patterns):
            hits[doc["window"]].append(doc)
    recent, baseline = hits["recent"], hits["baseline"]
    share_recent = len(recent) / totals["recent"] if totals["recent"] else 0.0
    share_base = len(baseline) / totals["baseline"] if totals["baseline"] else 0.0
    growth = round(share_recent / share_base, 3) if share_base else None
    return {
        "articles_2w": len(recent),
        "articles_week": sum(1 for doc in recent if doc["day"] >= week_start),
        "articles_baseline": len(baseline),
        "publishers": sorted({doc["publisher"] for doc in recent if doc["publisher"]}),
        "share_2w": round(share_recent, 5),
        "share_baseline": round(share_base, 5),
        "growth": growth,
        "headlines": [
            {key: doc[key] for key in ("id", "title", "publisher", "published_at", "url")}
            for doc in recent[:5]
        ],
    }


def classify_candidate(measured: dict[str, Any], settings: dict[str, Any]) -> str:
    if measured["articles_baseline"] == 0:
        return "new"
    if measured["growth"] is not None and measured["growth"] >= float(settings["growing_at"]):
        return "growing"
    return "ongoing"


def _score(measured: dict[str, Any], status: str) -> float:
    lift = {"new": 3.0, "growing": min(measured["growth"] or 1.0, 5.0), "ongoing": 1.0}[status]
    return round(measured["articles_2w"] * lift + len(measured["publishers"]), 3)


def _openings_with(phrase: str, openings: list[dict[str, Any]], as_of: date, weeks: int) -> int:
    pattern = phrase_pattern(phrase)
    start = as_of - timedelta(weeks=weeks)
    return sum(
        1
        for row in openings
        if row["opened"] >= start
        and pattern.search((row.get("name") or row.get("dba") or "").lower())
    )


def rank_candidates(
    documents: list[dict[str, Any]],
    as_of: date,
    settings: dict[str, Any],
    ai_trends: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Measure every phrase and AI trend, keep the ones with real spread, best first."""

    min_docs = int(settings["min_articles"])
    min_publishers = int(settings["min_publishers"])
    pool: dict[str, dict[str, Any]] = {}
    for phrase, ids in phrase_candidates(documents, settings).items():
        if len(ids) >= min_docs:
            pool[phrase] = {"name": phrase, "match_terms": [phrase], "found_by": "headlines"}
    for trend in ai_trends or []:
        key = trend["match_terms"][0].lower()
        pool[key] = {
            "name": trend["name"],
            "match_terms": trend["match_terms"],
            "found_by": "ai",
            "why_en": trend.get("why_en"),
            "why_zh": trend.get("why_zh"),
        }
    rows = []
    for key, candidate in pool.items():
        measured = measure(key, documents, as_of, candidate["match_terms"])
        if measured["articles_2w"] < min_docs or len(measured["publishers"]) < min_publishers:
            continue
        status = classify_candidate(measured, settings)
        rows.append(
            {
                "id": re.sub(r"[^a-z0-9]+", "_", key).strip("_"),
                **candidate,
                **measured,
                "status": status,
                "score": _score(measured, status),
            }
        )
    rows.sort(key=lambda row: (-row["score"], row["name"]))
    kept: list[dict[str, Any]] = []
    for row in rows:
        ids = {headline["id"] for headline in row["headlines"]}
        # A phrase inside a stronger one ("matcha" vs "matcha latte") with the same
        # headlines is the same story; keep the stronger row only.
        if any(
            ids <= {headline["id"] for headline in other["headlines"]}
            and (row["name"] in other["name"] or other["name"] in row["name"])
            for other in kept
        ):
            continue
        kept.append(row)
    shown = [row for row in kept if row["status"] != "ongoing"]
    shown += [row for row in kept if row["status"] == "ongoing"]
    return shown[: int(settings["top_n"])]


def attach_openings(
    rows: list[dict[str, Any]], openings: list[dict[str, Any]], as_of: date, weeks: int
) -> None:
    for row in rows:
        row["new_places"] = max(
            _openings_with(term, openings, as_of, weeks) for term in row["match_terms"]
        )


def watchlist_links(rows: list[dict[str, Any]], topics: list[dict[str, Any]]) -> None:
    """Point a discovery row to the watchlist topic it already belongs to, if any."""

    for row in rows:
        row["watchlist_id"] = None
        names = " ".join(row["match_terms"]).lower()
        for topic in topics:
            words = [topic["label"].lower()]
            for rule in topic.get("match_rules", []):
                words += [term.lower() for term in rule.get("name_any", [])]
            if any(phrase_pattern(word).search(names) for word in words if word):
                row["watchlist_id"] = topic["id"]
                break


# ---------------------------------------------------------------------------
# AI weekly summary
# ---------------------------------------------------------------------------


def llm_settings() -> dict[str, str] | None:
    """OpenAI-compatible endpoint: LLM_* variables, else GitHub Models via GITHUB_TOKEN."""

    key = os.getenv("LLM_API_KEY") or os.getenv("GITHUB_TOKEN")
    if not key:
        return None
    base = os.getenv("LLM_BASE_URL", "").rstrip("/")
    url = f"{base}/chat/completions" if base else GITHUB_MODELS_URL
    fallbacks = []
    if not base:
        fallback_url, fallback_model = GITHUB_MODELS_FALLBACK
        fallbacks.append({"url": fallback_url, "model": fallback_model})
    return {
        "url": url,
        "key": key,
        "model": os.getenv("LLM_MODEL") or DEFAULT_MODEL,
        "provider": "GitHub Models" if not base else base.split("/")[2],
        "provider_url": "https://github.com/marketplace/models" if not base else base,
        "fallbacks": fallbacks,
    }


SYSTEM_PROMPT = (
    "You are a food-market analyst for New York City restaurant owners. You only use the "
    "headlines and numbers you are given. Never invent places, numbers or events. Reply with "
    "JSON only."
)


def build_prompt(
    documents: list[dict[str, Any]], candidates: list[dict[str, Any]], as_of: date, limit: int
) -> str:
    recent = [doc for doc in documents if doc["window"] == "recent"][:limit]
    lines = [f"{doc['id']} | {doc['day']} | {doc['publisher']} | {doc['title']}" for doc in recent]
    measured = [
        f"- {row['name']}: {row['articles_2w']} articles in 2 weeks "
        f"({row['articles_week']} this week), status {row['status']}"
        for row in candidates[:20]
    ]
    return (
        f"Today is {as_of.isoformat()}. Below are NYC food headlines from the last 14 days "
        "(id | date | publisher | title) and phrases our counter already measured.\n\n"
        "HEADLINES\n" + "\n".join(lines) + "\n\nMEASURED PHRASES\n" + "\n".join(measured) + "\n\n"
        "Task: name up to 6 food, drink or restaurant-format trends that a new restaurant owner "
        "in NYC should know about this week. Prefer specific dishes, drinks, ingredients and "
        "formats over generic words like 'restaurant' or a single restaurant's name. For each "
        "trend give: name (2 to 4 words), match_terms (1 to 3 exact lowercase phrases that "
        "appear word for word in the cited titles), headline_ids (at least 2 ids from the "
        "list), why_en (one sentence) and why_zh (the same sentence in Simplified Chinese). "
        "Then write summary_en (2 to 3 sentences on what is moving this week) and summary_zh "
        '(the same in Simplified Chinese). Return JSON: {"summary_en": str, "summary_zh": '
        'str, "trends": [{"name": str, "match_terms": [str], "headline_ids": [str], '
        '"why_en": str, "why_zh": str}]}'
    )


def validate_ai(payload: Any, documents: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Keep only trends whose terms really appear in at least two cited headlines."""

    if not isinstance(payload, dict):
        return None
    by_id = {doc["id"]: doc for doc in documents if doc["window"] == "recent"}
    trends = []
    for trend in payload.get("trends") or []:
        if not isinstance(trend, dict):
            continue
        terms = [
            str(term).lower().strip()
            for term in trend.get("match_terms") or []
            if isinstance(term, str) and 2 < len(term.strip()) <= 40
        ][:3]
        cited = [by_id[i] for i in trend.get("headline_ids") or [] if i in by_id]
        supported = [
            doc
            for doc in cited
            if any(phrase_pattern(term).search(doc["title"].lower()) for term in terms)
        ]
        if not terms or len(supported) < 2 or not str(trend.get("name") or "").strip():
            continue
        trends.append(
            {
                "name": str(trend["name"]).strip()[:60],
                "match_terms": terms,
                "headline_ids": [doc["id"] for doc in supported],
                "why_en": str(trend.get("why_en") or "").strip()[:300],
                "why_zh": str(trend.get("why_zh") or "").strip()[:200],
            }
        )
    summary_en = str(payload.get("summary_en") or "").strip()
    summary_zh = str(payload.get("summary_zh") or "").strip()
    if not trends or not summary_en:
        return None
    return {
        "summary_en": summary_en[:800],
        "summary_zh": summary_zh[:500],
        "trends": trends[:6],
    }


def call_llm(prompt: str, settings: dict[str, str], session: requests.Session) -> Any:
    body = {
        "model": settings["model"],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {settings['key']}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    url = settings["url"]
    # requests turns a POST into a GET when it follows a 301/302, which reaches a health
    # page ("OK") instead of the model. Follow redirects by hand and keep the POST.
    for _ in range(4):
        response = session.post(url, timeout=120, headers=headers, json=body, allow_redirects=False)
        if not response.is_redirect:
            break
        url = urljoin(url, response.headers["Location"])
    response.raise_for_status()
    try:
        content = response.json()["choices"][0]["message"]["content"]
    except ValueError as exc:
        raise LlmResponseError(response, url) from exc
    return parse_json_reply(content)


class LlmResponseError(ValueError):
    """The endpoint answered, but not with the expected chat-completion JSON."""

    def __init__(self, response: Any, url: str) -> None:
        self.status = response.status_code
        self.body = response.text[:300]
        headers = getattr(response, "headers", {}) or {}
        # Response metadata only, to tell a proxy or health page from the model service.
        self.meta = {
            "host": urlparse(url).netloc,
            "content_type": headers.get("Content-Type"),
            "server": headers.get("Server"),
            "request_id": headers.get("x-github-request-id") or headers.get("x-request-id"),
        }
        super().__init__(f"HTTP {self.status}: {self.body}")


def parse_json_reply(content: str) -> Any:
    """Models sometimes wrap JSON in prose or code fences; take the outermost object."""

    text = (content or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"model reply has no JSON object: {text[:200]!r}")
    return json.loads(text[start : end + 1])


def ai_summary(
    documents: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    as_of: date,
    settings: dict[str, Any],
    session: requests.Session,
) -> dict[str, Any]:
    """Ask the model once; record why when it is skipped so the page can say so plainly."""

    model = llm_settings()
    if model is None:
        return {"status": "not_configured"}
    prompt = build_prompt(documents, candidates, as_of, int(settings["ai_headline_limit"]))
    attempts = [model] + [{**model, **extra} for extra in model.get("fallbacks", [])]
    payload, detail = None, {}
    for attempt in attempts:
        try:
            payload = call_llm(prompt, attempt, session)
        except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
            detail = _failure_detail(exc, attempt)
            print(f"AI summary skipped: {json.dumps(detail)}")
            continue
        model = attempt
        break
    if payload is None:
        return detail
    checked = validate_ai(payload, documents)
    if checked is None:
        print(f"AI summary rejected: {json.dumps(payload)[:600]}")
        return {"status": "rejected", "model": model["model"], "provider": model["provider"]}
    return {
        "status": "ok",
        "model": model["model"],
        "provider": model["provider"],
        "provider_url": model["provider_url"],
        "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        **checked,
    }


def _failure_detail(exc: Exception, model: dict[str, Any]) -> dict[str, Any]:
    """Status and the start of the body only; the request (with the key) is never stored."""

    detail = {
        "status": "failed",
        "model": model["model"],
        "provider": model["provider"],
        "host": urlparse(model["url"]).netloc,
        "error": type(exc).__name__,
    }
    response = getattr(exc, "response", None)
    if isinstance(exc, LlmResponseError):
        detail.update(http_status=exc.status, body=exc.body, **exc.meta)
    elif response is not None:
        detail.update(http_status=response.status_code, body=response.text[:300])
    else:
        detail.update(message=str(exc)[:300])
    return detail


def template_summary(rows: list[dict[str, Any]]) -> dict[str, str]:
    """Plain summary used when no AI text is available."""

    top = [row for row in rows if row["status"] in ("new", "growing")][:3] or rows[:3]
    if not top:
        return {
            "summary_en": "No food topic spread across several publishers in the last two weeks.",
            "summary_zh": "近两周没有在多家媒体同时出现的餐饮新话题。",
        }
    en = ", ".join(f"{row['name']} ({row['articles_2w']} articles)" for row in top)
    zh = "、".join(f"{row['name']}（{row['articles_2w']} 篇）" for row in top)
    return {
        "summary_en": f"Most talked-about food topics in the last two weeks: {en}.",
        "summary_zh": f"近两周讨论最多的餐饮话题：{zh}。",
    }


def build_discovery(
    documents: list[dict[str, Any]],
    ai: dict[str, Any] | None,
    openings: list[dict[str, Any]],
    watch_topics: list[dict[str, Any]],
    as_of: date,
    settings: dict[str, Any],
) -> dict[str, Any]:
    ai = ai or {"status": "not_configured"}
    rows = rank_candidates(
        documents, as_of, settings, ai.get("trends") if ai.get("status") == "ok" else None
    )
    attach_openings(rows, openings, as_of, int(settings["openings_weeks"]))
    watchlist_links(rows, watch_topics)
    windows = discovery_windows(as_of, settings)
    summary = (
        {"summary_en": ai["summary_en"], "summary_zh": ai.get("summary_zh") or ""}
        if ai.get("status") == "ok"
        else template_summary(rows)
    )
    return {
        "windows": {
            name: [start.isoformat(), end.isoformat()] for name, (start, end) in windows.items()
        },
        "documents": {
            "recent": sum(doc["window"] == "recent" for doc in documents),
            "baseline": sum(doc["window"] == "baseline" for doc in documents),
            "publishers": len({doc["publisher"] for doc in documents if doc["publisher"]}),
        },
        "summary": {
            **summary,
            "written_by": "ai" if ai.get("status") == "ok" else "template",
            "model": ai.get("model"),
            "provider": ai.get("provider"),
            "provider_url": ai.get("provider_url"),
            "ai_status": ai.get("status"),
        },
        "topics": rows,
    }
