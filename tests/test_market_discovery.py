from __future__ import annotations

import json
from datetime import date

import pytest

from src import market_discovery as d

AS_OF = date(2026, 12, 1)
SETTINGS = {
    "recent_days": 14,
    "baseline_days": 28,
    "min_articles": 2,
    "min_publishers": 2,
    "growing_at": 1.5,
    "top_n": 12,
    "openings_weeks": 8,
    "ai_headline_limit": 50,
    "head_words": ["chocolate", "burger", "latte", "bar", "cafe"],
    "single_words": ["matcha", "hot pot"],
    "generic_words": ["new", "best", "nyc", "the", "a", "in", "opens", "brooklyn"],
    "stop_phrases": ["the bar"],
}


def _item(title: str, day: str, publisher: str) -> dict:
    return {
        "title": title,
        "url": f"https://n.example/{abs(hash(title))}",
        "published_at": f"{day}T12:00:00+00:00",
        "publisher": publisher,
    }


def _documents() -> list[dict]:
    recent = [
        ("Dubai chocolate bars sell out in Brooklyn", "2026-11-28", "Eater NY"),
        ("Where to find Dubai chocolate in NYC", "2026-11-25", "Secret NYC"),
        ("A Dubai chocolate latte arrives in SoHo", "2026-11-20", "Time Out"),
        ("Matcha cafe opens in the East Village", "2026-11-29", "Eater NY"),
        ("Matcha cafe line wraps around the block", "2026-11-22", "Gothamist"),
        ("Smash burger spot opens in Astoria", "2026-11-27", "Eater NY"),
        ("Smash burger chain expands", "2026-11-26", "Eater NY"),
        ("Hot pot buffet opens in Flushing", "2026-11-24", "What Now New York"),
    ]
    baseline = [
        ("Matcha cafe trend keeps growing", "2026-11-05", "Eater NY"),
        ("Hot pot spots for winter", "2026-11-01", "Gothamist"),
        ("Fall menus across the city", "2026-10-28", "Eater NY"),
        ("Pizza week returns", "2026-10-25", "Gothamist"),
    ]
    batch = {"id": "test", "items": [_item(*row) for row in recent + baseline]}
    return d.collect_documents([batch], AS_OF, SETTINGS)


def test_parse_feed_reads_rss_and_atom() -> None:
    rss = (
        "<rss><channel><item><title>Matcha bar opens - Eater NY</title><link>https://a</link>"
        "<pubDate>Mon, 23 Nov 2026 14:00:00 GMT</pubDate><source url='x'>Eater NY</source>"
        "</item></channel></rss>"
    )
    atom = (
        "<feed xmlns='http://www.w3.org/2005/Atom'><entry><title>Ube latte</title>"
        "<link href='https://b'/><published>2026-11-24T10:00:00-05:00</published></entry></feed>"
    )
    assert d.parse_feed(rss)[0]["publisher"] == "Eater NY"
    entry = d.parse_feed(atom, "Eater NY")[0]
    assert entry["url"] == "https://b" and entry["published_at"].startswith("2026-11-24T15:00")


def test_collect_documents_drops_duplicates_and_old_items_and_publisher_suffix() -> None:
    batch = {
        "id": "x",
        "items": [
            _item("Matcha cafe opens - Eater NY", "2026-11-28", "Eater NY"),
            _item("Matcha cafe opens", "2026-11-27", "Gothamist"),
            _item("Too old", "2026-09-01", "Eater NY"),
        ],
    }
    docs = d.collect_documents([batch], AS_OF, SETTINGS)
    assert [doc["title"] for doc in docs] == ["Matcha cafe opens"]
    assert docs[0]["window"] == "recent"


def test_phrase_candidates_need_a_food_word_and_a_specific_word() -> None:
    found = d.phrase_candidates(_documents(), SETTINGS)
    assert "dubai chocolate" in found and len(found["dubai chocolate"]) >= 2
    assert "matcha" in found and "hot pot" in found
    assert "the bar" not in found and "new burger" not in found


def test_measure_compares_shares_not_raw_counts() -> None:
    docs = _documents()
    matcha = d.measure("matcha", docs, AS_OF)
    assert matcha["articles_2w"] == 2 and matcha["articles_baseline"] == 1
    assert matcha["articles_week"] == 1
    assert matcha["growth"] == pytest.approx((2 / 8) / (1 / 4), rel=1e-3)
    assert d.classify_candidate(d.measure("dubai chocolate", docs, AS_OF), SETTINGS) == "new"


def test_rank_requires_two_publishers_and_drops_nested_duplicates() -> None:
    rows = d.rank_candidates(_documents(), AS_OF, SETTINGS)
    names = [row["name"] for row in rows]
    assert "smash burger" not in names  # one publisher only
    assert "dubai chocolate" in names
    assert not ("matcha cafe" in names and "matcha" in names)
    assert rows[0]["status"] in ("new", "growing")


def test_ai_output_is_kept_only_when_its_terms_are_in_the_cited_headlines() -> None:
    docs = _documents()
    ids = {doc["title"]: doc["id"] for doc in docs}
    payload = {
        "summary_en": "Dubai chocolate is everywhere.",
        "summary_zh": "迪拜巧克力到处都是。",
        "trends": [
            {
                "name": "Dubai chocolate",
                "match_terms": ["dubai chocolate"],
                "headline_ids": [
                    ids["Dubai chocolate bars sell out in Brooklyn"],
                    ids["Where to find Dubai chocolate in NYC"],
                ],
                "why_en": "Three outlets covered it.",
                "why_zh": "三家媒体报道。",
            },
            {
                "name": "Invented trend",
                "match_terms": ["space tacos"],
                "headline_ids": [ids["Pizza week returns"], "h999"],
            },
        ],
    }
    checked = d.validate_ai(payload, docs)
    assert [trend["name"] for trend in checked["trends"]] == ["Dubai chocolate"]
    assert d.validate_ai({"summary_en": "x", "trends": payload["trends"][1:]}, docs) is None
    assert d.validate_ai("not json", docs) is None


def test_ai_summary_without_a_model_is_recorded_not_raised(monkeypatch) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert d.ai_summary(_documents(), [], AS_OF, SETTINGS, session=None) == {
        "status": "not_configured"
    }
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    assert d.llm_settings()["url"] == d.GITHUB_MODELS_URL
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example.com/openai/v1")
    assert d.llm_settings()["url"] == "https://api.example.com/openai/v1/chat/completions"


def test_build_discovery_falls_back_to_a_template_summary() -> None:
    openings = [{"name": "MATCHA HOUSE", "opened": date(2026, 11, 10)}]
    watch = [
        {"id": "matcha_cafe", "label": "Matcha cafés", "match_rules": [{"name_any": ["matcha"]}]}
    ]
    board = d.build_discovery(_documents(), None, openings, watch, AS_OF, SETTINGS)
    assert board["summary"]["written_by"] == "template"
    assert "articles" in board["summary"]["summary_en"]
    matcha = next(row for row in board["topics"] if "matcha" in row["name"])
    assert matcha["new_places"] == 1 and matcha["watchlist_id"] == "matcha_cafe"
    assert board["documents"]["recent"] == 8


def test_is_nyc_keeps_nyc_titles_and_outlets_only() -> None:
    nyc = {"terms": ["nyc", "brooklyn"], "publishers": ["Eater NY"]}
    assert (
        d.is_nyc({"title": "10 Must-Try Restaurants in Houston", "publisher": "KHOU"}, nyc) is False
    )
    assert d.is_nyc({"title": "Smash burgers take over Brooklyn", "publisher": "KHOU"}, nyc)
    assert d.is_nyc({"title": "A new pasta bar", "publisher": "Eater NY"}, nyc)
    assert d.is_nyc({"title": "Anything", "publisher": "X"}, None)


def test_parse_json_reply_tolerates_fences_and_prose() -> None:
    assert d.parse_json_reply('```json\n{"a": 1}\n```') == {"a": 1}
    assert d.parse_json_reply('Here you go: {"a": {"b": 2}} Thanks') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        d.parse_json_reply("no json here")


class _FakeResponse:
    def __init__(self, status: int, payload=None, location: str | None = None) -> None:
        self.status_code = status
        self._payload = payload
        self.headers = {"Location": location} if location else {}
        self.is_redirect = location is not None
        self.text = "OK"

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self) -> None:
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs["allow_redirects"]))
        if len(self.calls) == 1:
            return _FakeResponse(301, location="/v2/chat/completions")
        reply = {"choices": [{"message": {"content": '{"summary_en": "ok", "trends": []}'}}]}
        return _FakeResponse(200, reply)


def test_call_llm_keeps_the_post_across_a_redirect() -> None:
    session = _FakeSession()
    settings = {
        "url": "https://models.example/inference/chat/completions",
        "key": "k",
        "model": "m",
    }
    assert d.call_llm("prompt", settings, session) == {"summary_en": "ok", "trends": []}
    assert session.calls == [
        ("https://models.example/inference/chat/completions", False),
        ("https://models.example/v2/chat/completions", False),
    ]


class _HealthPage(_FakeResponse):
    def json(self):
        raise ValueError("not json")


class _FallbackSession:
    def __init__(self, reply: dict) -> None:
        self.urls = []
        self.reply = reply

    def post(self, url, **kwargs):
        self.urls.append((url, kwargs["json"]["model"]))
        if url == d.GITHUB_MODELS_URL:
            return _HealthPage(200)
        content = json.dumps(self.reply)
        return _FakeResponse(200, {"choices": [{"message": {"content": content}}]})


def test_ai_summary_tries_the_fallback_endpoint(monkeypatch, capsys) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    docs = _documents()
    ids = [doc["id"] for doc in docs if "Dubai" in doc["title"] and doc["window"] == "recent"]
    reply = {
        "summary_en": "Dubai chocolate is everywhere.",
        "summary_zh": "迪拜巧克力到处都是。",
        "trends": [
            {"name": "Dubai chocolate", "match_terms": ["dubai chocolate"], "headline_ids": ids}
        ],
    }
    session = _FallbackSession(reply)
    result = d.ai_summary(docs, [], AS_OF, SETTINGS, session)
    fallback_url, fallback_model = d.GITHUB_MODELS_FALLBACK
    assert session.urls == [(d.GITHUB_MODELS_URL, d.DEFAULT_MODEL), (fallback_url, fallback_model)]
    assert result["status"] == "ok" and result["model"] == fallback_model
    assert [trend["name"] for trend in result["trends"]] == ["Dubai chocolate"]
    log = capsys.readouterr().out
    assert '"host": "models.github.ai"' in log and "secret-token" not in log
