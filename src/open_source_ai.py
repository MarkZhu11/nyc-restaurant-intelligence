"""Optional local/open-source LLM extraction with strict evidence-span validation."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

import requests

ALLOWED_EVENT_TYPES = {"opening", "closure", "menu_launch", "promotion", "policy", "other"}
ALLOWED_EVENT_STATUS = {
    "planned",
    "opened_or_opening",
    "closed_or_closing",
    "announced",
    "limited_time",
    "proposed_or_active",
    "unknown",
}


@dataclass(frozen=True)
class OpenSourceExtraction:
    event_type: str
    event_status: str
    restaurant: str | None
    neighborhood: str | None
    supporting_span: str
    confidence: float
    model: str


class OpenSourceAIError(RuntimeError):
    """Raised when optional model output violates the extraction contract."""


def configured_model() -> tuple[str, str] | None:
    base_url = os.getenv("OPEN_SOURCE_LLM_BASE_URL", "").rstrip("/")
    model = os.getenv("OPEN_SOURCE_LLM_MODEL", "")
    return (base_url, model) if base_url and model else None


def extract_ambiguous_event(
    title: str,
    summary: str,
    *,
    base_url: str,
    model: str,
    session: requests.Session | None = None,
    timeout: int = 45,
) -> OpenSourceExtraction:
    """Call an OpenAI-compatible local model; never accept unsupported spans."""

    source_text = f"{title}\n{summary}".strip()
    response = (session or requests.Session()).post(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        timeout=timeout,
        headers={"Content-Type": "application/json"},
        json={
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Extract one restaurant-market event. Return JSON only with event_type, "
                        "event_status, restaurant, neighborhood, supporting_span, confidence. "
                        "supporting_span must be copied exactly from the supplied text. Use other/"
                        "unknown rather than guessing."
                    ),
                },
                {"role": "user", "content": source_text},
            ],
        },
    )
    response.raise_for_status()
    payload = response.json()
    try:
        raw = payload["choices"][0]["message"]["content"]
        value: dict[str, Any] = json.loads(raw)
        event_type = value["event_type"]
        event_status = value["event_status"]
        span = value["supporting_span"].strip()
        confidence = float(value["confidence"])
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise OpenSourceAIError("Model did not return the required JSON contract") from exc
    if event_type not in ALLOWED_EVENT_TYPES or event_status not in ALLOWED_EVENT_STATUS:
        raise OpenSourceAIError("Model returned an unsupported event label")
    if not span or span not in source_text:
        raise OpenSourceAIError("Model evidence span is not present in the source text")
    if not 0 <= confidence <= 1:
        raise OpenSourceAIError("Model confidence is outside [0, 1]")
    return OpenSourceExtraction(
        event_type=event_type,
        event_status=event_status,
        restaurant=value.get("restaurant") or None,
        neighborhood=value.get("neighborhood") or None,
        supporting_span=span,
        confidence=confidence,
        model=model,
    )
