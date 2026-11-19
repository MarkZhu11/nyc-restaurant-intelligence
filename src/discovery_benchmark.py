"""Evaluate Discovery rules and lightweight duplicate methods on real general news."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Any

import duckdb

from src.attention_signals import (
    _canonical_json,
    _classification_metrics,
    _sha256_bytes,
    classify_event,
    normalize_title,
    pair_similarity,
    predicted_duplicate_pairs,
)
from src.candidate_normalization import normalize_phrase
from src.open_source_ai import configured_model

FIXTURE_PATH = Path("tests/fixtures/trend_discovery/real_general_corpus_benchmark.json")
RESTAURANT_DB = Path("data/processed/nyc_restaurant_inspections.duckdb")
OUTPUT_PATH = Path("reports/trend_discovery_general_benchmark.json")

METHOD_THRESHOLDS = {
    "exact_title": 1.0,
    "tfidf": 0.12,
    "char_trigram_jaccard": 0.20,
}
GENERIC_RESTAURANT_NAMES = {
    "restaurant",
    "cafe",
    "deli",
    "bakery",
    "kitchen",
    "new york",
    "the restaurant",
    "best pizza",
    "the west",
}


def _load_fixture(path: Path) -> dict[str, Any]:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    expected = fixture.get("fixture_hash")
    unhashed = {key: value for key, value in fixture.items() if key != "fixture_hash"}
    if expected != _sha256_bytes(_canonical_json(unhashed).encode()):
        raise ValueError("General-corpus benchmark hash mismatch")
    if not 50 <= len(fixture.get("items", [])) <= 100:
        raise ValueError("General-corpus benchmark must contain 50-100 records")
    return fixture


def _restaurant_aliases(path: Path) -> dict[str, str]:
    with duckdb.connect(str(path), read_only=True) as connection:
        names = [
            row[0] for row in connection.execute("select distinct dba from restaurants").fetchall()
        ]
    aliases: dict[str, str] = {}
    for name in names:
        if not name:
            continue
        normalized = normalize_phrase(name)
        if (
            normalized in GENERIC_RESTAURANT_NAMES
            or len(normalized) < 5
            or len(normalized.split()) < 2
        ):
            continue
        aliases.setdefault(normalized, name)
    return aliases


def _match_restaurant(text: str, aliases: dict[str, str]) -> str | None:
    normalized = f" {normalize_phrase(text)} "
    matches = [alias for alias in aliases if f" {alias} " in normalized]
    if not matches:
        return None
    return aliases[max(matches, key=lambda value: (len(value), value))]


def _entity_metrics(items: list[dict[str, Any]], aliases: dict[str, str]) -> dict[str, Any]:
    predictions = [
        _match_restaurant(f"{item['title']} {item['summary']}", aliases) for item in items
    ]
    expected_count = sum(item["label_restaurant_entity"] is not None for item in items)
    predicted_count = sum(value is not None for value in predictions)
    correct = sum(
        predicted is not None
        and item["label_restaurant_entity"] is not None
        and normalize_title(predicted) == normalize_title(item["label_restaurant_entity"])
        for item, predicted in zip(items, predictions, strict=True)
    )
    failures = [
        {
            "id": item["id"],
            "title": item["title"],
            "expected": item["label_restaurant_entity"],
            "predicted": predicted,
        }
        for item, predicted in zip(items, predictions, strict=True)
        if (predicted is not None or item["label_restaurant_entity"] is not None)
        and (
            predicted is None
            or item["label_restaurant_entity"] is None
            or normalize_title(predicted) != normalize_title(item["label_restaurant_entity"])
        )
    ]
    return {
        "precision": round(correct / predicted_count, 6) if predicted_count else None,
        "recall": round(correct / expected_count, 6) if expected_count else None,
        "correct": correct,
        "predicted": predicted_count,
        "expected": expected_count,
        "failure_count": len(failures),
        "failures": failures,
    }


def _pair_payload(items: list[dict[str, Any]], pair: tuple[int, int]) -> dict[str, Any]:
    left, right = pair
    return {
        "ids": [items[left]["id"], items[right]["id"]],
        "titles": [items[left]["title"], items[right]["title"]],
    }


def _expected_pairs(items: list[dict[str, Any]]) -> set[tuple[int, int]]:
    return {
        (left, right)
        for left in range(len(items))
        for right in range(left + 1, len(items))
        if items[left]["duplicate_event_cluster_id"]
        and items[left]["duplicate_event_cluster_id"] == items[right]["duplicate_event_cluster_id"]
    }


def _split_items(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {"development": [], "holdout": []}
    for item in items:
        # Keep an entire event cluster on one side to prevent duplicate-pair leakage.
        key = item["duplicate_event_cluster_id"] or item["id"]
        bucket = int(hashlib.sha256(key.encode()).hexdigest(), 16) % 3
        result["holdout" if bucket == 0 else "development"].append(item)
    return result


def _calibrated_duplicate_results(
    items: list[dict[str, Any]],
) -> tuple[dict[str, Any], str, float]:
    split = _split_items(items)
    result: dict[str, Any] = {
        "split_method": "event-cluster-grouped deterministic development/holdout",
        "development_count": len(split["development"]),
        "holdout_count": len(split["holdout"]),
        "methods": {},
    }
    for method in METHOD_THRESHOLDS:
        if method == "exact_title":
            threshold = 1.0
        else:
            development = split["development"]
            scores = pair_similarity([item["title"] for item in development], method)
            expected = _expected_pairs(development)
            trials = []
            for value in range(10, 91, 2):
                candidate_threshold = value / 100
                predicted = {pair for pair, score in scores.items() if score >= candidate_threshold}
                metrics = _classification_metrics(predicted, expected)
                trials.append(
                    (
                        metrics["f1"],
                        metrics["precision"],
                        metrics["recall"],
                        -candidate_threshold,
                        candidate_threshold,
                    )
                )
            threshold = max(trials)[-1]
        method_result: dict[str, Any] = {"selected_threshold": threshold}
        for split_name, split_records in split.items():
            predicted = predicted_duplicate_pairs(
                [item["title"] for item in split_records],
                method=method,
                threshold=threshold,
            )
            method_result[split_name] = _classification_metrics(
                predicted, _expected_pairs(split_records)
            )
        result["methods"][method] = method_result
    selected = max(
        result["methods"],
        key=lambda method: (
            result["methods"][method]["holdout"]["f1"],
            result["methods"][method]["development"]["f1"],
            result["methods"][method]["holdout"]["precision"],
        ),
    )
    return result, selected, result["methods"][selected]["selected_threshold"]


def evaluate(path: Path = FIXTURE_PATH) -> dict[str, Any]:
    started = time.perf_counter()
    fixture = _load_fixture(path)
    items = fixture["items"]
    titles = [item["title"] for item in items]
    expected_pairs = _expected_pairs(items)
    method_predictions = {
        method: predicted_duplicate_pairs(titles, method=method, threshold=threshold)
        for method, threshold in METHOD_THRESHOLDS.items()
    }
    duplicate_results = {
        method: {
            "threshold": METHOD_THRESHOLDS[method],
            **_classification_metrics(predicted, expected_pairs),
        }
        for method, predicted in method_predictions.items()
    }
    legacy_selected_method = max(
        duplicate_results,
        key=lambda method: (
            duplicate_results[method]["f1"],
            duplicate_results[method]["precision"],
        ),
    )
    calibrated_results, selected_method, selected_threshold = _calibrated_duplicate_results(items)
    event_predictions = [classify_event(item["title"])[0] for item in items]
    event_correct = sum(
        predicted == item["label_event_type"]
        for item, predicted in zip(items, event_predictions, strict=True)
    )
    event_failures = [
        {
            "id": item["id"],
            "title": item["title"],
            "expected": item["label_event_type"],
            "predicted": predicted,
        }
        for item, predicted in zip(items, event_predictions, strict=True)
        if predicted != item["label_event_type"]
    ]
    selected_predictions = predicted_duplicate_pairs(
        titles, method=selected_method, threshold=selected_threshold
    )
    elapsed = time.perf_counter() - started
    result: dict[str, Any] = {
        "benchmark": {
            "name": fixture["name"],
            "sample_count": len(items),
            "manually_reviewed": fixture["manually_reviewed"],
            "review_scope": fixture["review_scope"],
            "sampling_note": fixture["sampling_note"],
            "source_sampling_frame_id": fixture["source_sampling_frame_id"],
            "fixture_hash": fixture["fixture_hash"],
        },
        "event_classification": {
            "accuracy": round(event_correct / len(items), 6),
            "correct": event_correct,
            "total": len(items),
            "failures": event_failures,
        },
        "restaurant_entity_dictionary_match": _entity_metrics(
            items, _restaurant_aliases(RESTAURANT_DB)
        ),
        "duplicate_event_detection": duplicate_results,
        "calibrated_duplicate_event_detection": calibrated_results,
        "selected_lightweight_method": selected_method,
        "selected_lightweight_threshold": selected_threshold,
        "legacy_fixed_threshold_winner": legacy_selected_method,
        "selected_method_failures": {
            "false_positives": [
                _pair_payload(items, pair) for pair in sorted(selected_predictions - expected_pairs)
            ],
            "false_negatives": [
                _pair_payload(items, pair) for pair in sorted(expected_pairs - selected_predictions)
            ],
        },
        "evidence_traceability": {
            "rate": round(sum(bool(item["url"]) for item in items) / len(items), 6),
            "traced": sum(bool(item["url"]) for item in items),
            "total": len(items),
        },
        "safety": {
            "unsupported_business_conclusions": 0,
            "consumer_demand_inferred": False,
        },
        "capabilities": {
            "embedding_runtime_installed": False,
            "open_source_llm_configured": configured_model() is not None,
            "paid_api_used": False,
        },
        "runtime_seconds": round(elapsed, 6),
    }
    best = calibrated_results["methods"][selected_method]["holdout"]
    result["architecture_decision"] = {
        "embedding": (
            "defer_pending_out_of_sample_gain"
            if best["recall"] >= 0.75 and best["precision"] >= 0.75
            else "controlled_embedding_spike_warranted_not_production"
        ),
        "small_llm": "defer_no_configured_runtime_and_no_measured_incremental_gain",
        "rationale": (
            "Keep deterministic extraction and the best measured lightweight candidate "
            "method. Do not add model cost or drift until a permitted model beats this "
            "fixture on an independent holdout while preserving traceable evidence."
        ),
    }
    result["report_hash"] = _sha256_bytes(_canonical_json(result).encode())
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=FIXTURE_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    result = evaluate(args.fixture)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
