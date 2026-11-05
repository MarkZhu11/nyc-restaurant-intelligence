"""Deterministic logical identifiers for snapshot-scoped relational models."""

from __future__ import annotations

import hashlib
import json


def _surrogate_id(prefix: str, values: list[str]) -> str:
    normalized = [value.strip() for value in values]
    if any(not value for value in normalized):
        raise ValueError("Surrogate key components must be non-blank")
    canonical = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
    return prefix + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def inspection_id(camis: str, inspection_date: str, inspection_type: str) -> str:
    """Return a stable logical Inspection ID from the validated candidate key."""

    return _surrogate_id("insp_", [camis, inspection_date, inspection_type])


def violation_id(inspection_identifier: str, violation_code: str) -> str:
    """Return a stable Violation ID after inspection-plus-code uniqueness validation."""

    return _surrogate_id("viol_", [inspection_identifier, violation_code])
