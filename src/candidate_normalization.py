"""Canonical topic and alias handling for discovery candidates."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

TAXONOMY_PATH = Path("config/topic_taxonomy.json")
REGISTRY_PATH = Path("config/known_topic_registry.json")
SPACE_PATTERN = re.compile(r"\s+")
NON_WORD_PATTERN = re.compile(r"[^\w\s-]", re.UNICODE)


class CandidateNormalizationError(RuntimeError):
    """Raised when candidate configuration is internally inconsistent."""


@dataclass(frozen=True)
class NormalizedCandidate:
    candidate_id: str
    canonical_label: str
    candidate_type: str
    status: str
    promoted_trend_id: str | None
    matched_alias: str
    match_method: str
    confidence: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_phrase(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold().replace("&", " and ")
    normalized = NON_WORD_PATTERN.sub(" ", normalized).replace("-", " ")
    return SPACE_PATTERN.sub(" ", normalized).strip()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CandidateNormalizationError(f"Cannot read candidate configuration: {path}") from exc
    if not isinstance(value, dict):
        raise CandidateNormalizationError(f"Expected object in {path}")
    return value


def _generated_candidate_id(candidate_type: str, normalized_label: str) -> str:
    digest = hashlib.sha256(f"{candidate_type}|{normalized_label}".encode()).hexdigest()[:24]
    return f"candidate_{digest}"


class TopicNormalizer:
    """Resolve known aliases first and assign stable IDs to new phrases."""

    def __init__(
        self,
        taxonomy: dict[str, Any],
        registry: dict[str, Any],
    ) -> None:
        if taxonomy.get("version") != 1 or registry.get("version") != 1:
            raise CandidateNormalizationError("Unsupported taxonomy or registry version")
        self.candidate_types = set(taxonomy.get("candidate_types", []))
        if not self.candidate_types:
            raise CandidateNormalizationError("Candidate taxonomy requires candidate types")
        self.alias_index: dict[str, dict[str, Any]] = {}
        for topic in taxonomy.get("known_topics", []):
            self._add_topic(topic, status="new_candidate", candidate_id=None, promoted=None)
        for topic in registry.get("topics", []):
            promoted = topic.get("trend_id")
            self._add_topic(
                {
                    "canonical_label": topic["label"],
                    "candidate_type": topic["candidate_type"],
                    "aliases": topic["aliases"],
                },
                status=topic["status"],
                candidate_id=topic["candidate_id"],
                promoted=promoted,
                override=True,
            )

    @classmethod
    def from_files(
        cls,
        taxonomy_path: Path = TAXONOMY_PATH,
        registry_path: Path = REGISTRY_PATH,
    ) -> TopicNormalizer:
        return cls(_read_json(taxonomy_path), _read_json(registry_path))

    def _add_topic(
        self,
        topic: dict[str, Any],
        *,
        status: str,
        candidate_id: str | None,
        promoted: str | None,
        override: bool = False,
    ) -> None:
        candidate_type = topic["candidate_type"]
        if candidate_type not in self.candidate_types:
            raise CandidateNormalizationError(f"Unknown candidate type: {candidate_type}")
        canonical_label = topic["canonical_label"]
        normalized_label = normalize_phrase(canonical_label)
        resolved_id = candidate_id or _generated_candidate_id(candidate_type, normalized_label)
        payload = {
            "candidate_id": resolved_id,
            "canonical_label": canonical_label,
            "candidate_type": candidate_type,
            "status": status,
            "promoted_trend_id": promoted,
        }
        aliases = {canonical_label, *topic.get("aliases", [])}
        for alias in aliases:
            normalized_alias = normalize_phrase(alias)
            existing = self.alias_index.get(normalized_alias)
            if existing and existing != payload and not override:
                raise CandidateNormalizationError(
                    f"Alias {alias!r} maps to multiple canonical candidates"
                )
            self.alias_index[normalized_alias] = payload

    def known_aliases(self) -> list[str]:
        return sorted(self.alias_index, key=lambda value: (-len(value), value))

    def resolve(
        self,
        label: str,
        candidate_type: str,
        *,
        match_method: str,
        confidence: float,
    ) -> NormalizedCandidate:
        normalized = normalize_phrase(label)
        known = self.alias_index.get(normalized)
        if known:
            return NormalizedCandidate(
                **known,
                matched_alias=label,
                match_method=match_method,
                confidence=confidence,
            )
        if candidate_type not in self.candidate_types:
            raise CandidateNormalizationError(f"Unknown candidate type: {candidate_type}")
        return NormalizedCandidate(
            candidate_id=_generated_candidate_id(candidate_type, normalized),
            canonical_label=" ".join(word.capitalize() for word in normalized.split()),
            candidate_type=candidate_type,
            status="new_candidate",
            promoted_trend_id=None,
            matched_alias=label,
            match_method=match_method,
            confidence=confidence,
        )
