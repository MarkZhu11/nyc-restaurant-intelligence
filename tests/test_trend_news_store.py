from __future__ import annotations

from datetime import date

import pytest

from src import trend_news_store as store
from src.market_trend_board import news_windows

AS_OF = date(2026, 12, 1)
TOPICS = {
    "nyc_filter": {"terms": ["nyc", "brooklyn"], "publishers": ["Eater NY"]},
    "discovery": {"recent_days": 14, "baseline_days": 28},
}
BOARD = {
    "discovery": {
        "topics": [
            {"name": "dubai chocolate", "match_terms": ["dubai chocolate"]},
            {"name": "matcha", "match_terms": ["matcha"]},
        ]
    }
}


def _item(title: str, day: str, publisher: str = "Eater NY", url: str | None = None) -> dict:
    return {
        "title": title,
        "url": url if url is not None else f"https://n.example/{abs(hash(title))}",
        "published_at": f"{day}T12:00:00+00:00",
        "publisher": publisher,
    }


def _payloads() -> dict:
    windows = news_windows(AS_OF, 14)
    return {
        "discovery": [
            {
                "id": "eater_ny",
                "items": [
                    _item("Dubai chocolate bars sell out in Brooklyn", "2026-11-28"),
                    _item("Matcha cafe opens - Eater NY", "2026-11-25"),
                    _item("Pizza week returns", "2026-10-25"),
                    _item("Way too old", "2026-01-01"),
                    _item("No link here", "2026-11-26", url="javascript:void(0)"),
                ],
            }
        ],
        "news": {
            "thai": {
                "status": "loaded",
                "query": "thai NYC",
                "windows": {
                    "recent": {
                        "start": windows["recent"][0].isoformat(),
                        "end": windows["recent"][1].isoformat(),
                        "items": [
                            # Same headline as a Discover item: one row, both tags.
                            _item("Dubai chocolate bars sell out in Brooklyn", "2026-11-28"),
                            _item("Thai spot opens in NYC", "2026-11-27", "Some Blog"),
                            _item("Thai spot opens in Dallas", "2026-11-27", "Dallas News"),
                            _item("Thai news from last year in NYC", "2025-11-27", "Some Blog"),
                        ],
                    },
                    "prior": {
                        "start": windows["prior"][0].isoformat(),
                        "end": windows["prior"][1].isoformat(),
                        "items": [],
                    },
                },
            },
            "ramen": {"status": "unavailable"},
        },
    }


def test_build_rows_dedupes_tags_and_filters() -> None:
    rows = store.build_rows(_payloads(), BOARD, AS_OF, TOPICS)
    by_title = {row["title"]: row for row in rows}
    assert set(by_title) == {
        "Dubai chocolate bars sell out in Brooklyn",
        "Matcha cafe opens",
        "Pizza week returns",
        "Thai spot opens in NYC",
    }
    dubai = by_title["Dubai chocolate bars sell out in Brooklyn"]
    assert dubai["discover_topics"] == ["dubai chocolate"]
    assert dubai["watch_topics"] == ["thai"]
    assert dubai["source_feed"] == "eater_ny"
    assert by_title["Matcha cafe opens"]["discover_topics"] == ["matcha"]
    assert by_title["Thai spot opens in NYC"]["source_feed"] == "watchlist:thai"
    assert all(len(row["article_id"]) == 64 for row in rows)
    assert [row["published_at"] for row in rows] == sorted(
        (row["published_at"] for row in rows), reverse=True
    )


def test_article_id_ignores_case_and_punctuation() -> None:
    assert store.article_id("Matcha Cafe Opens!") == store.article_id("matcha cafe opens")


def test_build_rows_without_a_board_still_stores_untagged_headlines() -> None:
    rows = store.build_rows(_payloads(), None, AS_OF, TOPICS)
    assert len(rows) == 4
    assert not any(row["discover_topics"] for row in rows)


class _Response:
    def __init__(self, status: int, payload: dict) -> None:
        self.status_code = status
        self._payload = payload
        self.text = str(payload)

    def json(self) -> dict:
        return self._payload


class _Session:
    def __init__(self, status: int = 200) -> None:
        self.calls: list[dict] = []
        self.status = status

    def post(self, url: str, **kwargs) -> _Response:
        self.calls.append({"url": url, **kwargs})
        rows = kwargs["json"]["p_rows"]
        return _Response(
            self.status,
            {"inserted": len(rows), "updated": 0, "pruned": 1, "total": 7},
        )


def test_store_rows_batches_and_sums(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "BATCH_SIZE", 2)
    rows = store.build_rows(_payloads(), BOARD, AS_OF, TOPICS)
    session = _Session()
    totals = store.store_rows(
        rows, "run1", supabase_url="https://x.supabase.co/", service_key="k", session=session
    )
    assert len(session.calls) == 2
    assert session.calls[0]["url"] == "https://x.supabase.co/rest/v1/rpc/ingest_trend_news"
    assert session.calls[0]["headers"]["Authorization"] == "Bearer k"
    assert totals == {"inserted": 4, "updated": 0, "pruned": 2, "total": 7}


def test_store_rows_prunes_even_without_rows() -> None:
    session = _Session()
    store.store_rows([], "run1", supabase_url="https://x", service_key="k", session=session)
    assert session.calls[0]["json"]["p_rows"] == []


def test_store_rows_raises_on_http_error() -> None:
    with pytest.raises(store.TrendNewsStoreError):
        store.store_rows(
            [], "run1", supabase_url="https://x", service_key="k", session=_Session(401)
        )


def test_main_without_credentials_is_a_dry_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.setattr(
        store, "load_inputs", lambda snapshot, board: ("run1", AS_OF, _payloads(), BOARD)
    )
    monkeypatch.setattr(store, "load_topics", lambda: TOPICS)
    assert store.main(["--snapshot", "unused"]) == 0
    out = capsys.readouterr().out
    assert '"stored": false' in out and '"rows": 4' in out
