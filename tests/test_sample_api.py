import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from src.config import Settings
from src.sample_api import (
    DEFAULT_ORDER,
    SampleDownloadError,
    fetch_sample,
    save_sample,
)


def _response(payload: object, *, url: str = "https://example.test/query") -> Mock:
    response = Mock()
    response.url = url
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def test_fetch_sample_sends_pagination_order_timeout_and_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NYC_OPEN_DATA_APP_TOKEN", "test-token")
    session = Mock()
    session.get.return_value = _response([{"camis": "12345678"}])
    settings = Settings(request_timeout_seconds=15)

    rows, resolved_url = fetch_sample(
        limit=100,
        offset=200,
        settings=settings,
        session=session,
    )

    assert rows == [{"camis": "12345678"}]
    assert resolved_url == "https://example.test/query"
    session.get.assert_called_once_with(
        settings.api_resource_url,
        params={"$limit": 100, "$offset": 200, "$order": DEFAULT_ORDER},
        headers={
            "Accept": "application/json",
            "User-Agent": "nyc-restaurant-data-pipeline/0.1",
            "X-App-Token": "test-token",
        },
        timeout=15,
    )


def test_fetch_sample_wraps_http_errors() -> None:
    session = Mock()
    session.get.side_effect = requests.Timeout("request timed out")

    with pytest.raises(SampleDownloadError, match="request failed"):
        fetch_sample(limit=100, session=session)


def test_fetch_sample_rejects_invalid_json_shape() -> None:
    session = Mock()
    session.get.return_value = _response({"unexpected": "object"})

    with pytest.raises(SampleDownloadError, match="unexpected JSON structure"):
        fetch_sample(limit=100, session=session)


@pytest.mark.parametrize(
    ("limit", "offset"),
    [(0, 0), (50_001, 0), (100, -1)],
)
def test_fetch_sample_validates_bounds(limit: int, offset: int) -> None:
    with pytest.raises(ValueError):
        fetch_sample(limit=limit, offset=offset)


def test_save_sample_writes_rows_and_metadata(tmp_path: Path) -> None:
    sample_path, metadata_path = save_sample(
        rows=[{"camis": "01234567"}],
        output_path=tmp_path / "sample.json",
        source_url="https://example.test/query",
        limit=1,
        offset=0,
        order=DEFAULT_ORDER,
    )

    assert json.loads(sample_path.read_text(encoding="utf-8"))[0]["camis"] == "01234567"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert metadata["row_count"] == 1
    assert metadata["requested_limit"] == 1
    assert len(metadata["sha256"]) == 64
