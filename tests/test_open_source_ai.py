from __future__ import annotations

import json

import pytest

from src.open_source_ai import OpenSourceAIError, extract_ambiguous_event


class _Response:
    def __init__(self, value: dict[str, object]) -> None:
        self.value = value

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, object]:
        return self.value


class _Session:
    def __init__(self, content: dict[str, object]) -> None:
        self.content = content

    def post(self, *args, **kwargs) -> _Response:
        return _Response({"choices": [{"message": {"content": json.dumps(self.content)}}]})


def test_open_source_extraction_requires_a_verbatim_span() -> None:
    result = extract_ambiguous_event(
        "A new tasting counter is coming to SoHo",
        "The restaurant plans to open next spring.",
        base_url="http://localhost:11434",
        model="local-test",
        session=_Session(
            {
                "event_type": "opening",
                "event_status": "planned",
                "restaurant": None,
                "neighborhood": "SoHo",
                "supporting_span": "plans to open next spring",
                "confidence": 0.8,
            }
        ),
    )
    assert result.event_status == "planned"
    assert result.supporting_span == "plans to open next spring"


def test_open_source_extraction_rejects_unsupported_claims() -> None:
    with pytest.raises(OpenSourceAIError, match="not present"):
        extract_ambiguous_event(
            "Restaurant profile",
            "No opening date was announced.",
            base_url="http://localhost:11434",
            model="local-test",
            session=_Session(
                {
                    "event_type": "opening",
                    "event_status": "planned",
                    "restaurant": None,
                    "neighborhood": None,
                    "supporting_span": "will open tomorrow",
                    "confidence": 0.9,
                }
            ),
        )
