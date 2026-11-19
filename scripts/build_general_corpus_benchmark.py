"""Materialize the manually reviewed, real general-corpus Discovery benchmark."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.attention_signals import _canonical_json, _sha256_bytes
from src.discovery_history_backfill import load_history_bundle

DEFAULT_BUNDLE = Path("data/discovery/history/20261118T053731Z")
DEFAULT_OUTPUT = Path("tests/fixtures/trend_discovery/real_general_corpus_benchmark.json")

# Labels were assigned by reviewing the retained title, short summary, publisher, date,
# and URL. The sample intentionally contains same-event clusters and similar-title hard
# negatives; it must not be used to estimate real-world event prevalence.
LABELS: dict[int, tuple[str, str | None, str | None]] = {
    23: ("policy", "outdoor_dining_law", None),
    24: ("policy", "outdoor_dining_law", None),
    28: ("policy", "outdoor_dining_law", None),
    36: ("policy", "outdoor_dining_law", None),
    39: ("policy", "outdoor_dining_law", None),
    42: ("policy", "outdoor_dining_law", None),
    75: ("other", "sixty_dollar_bread", None),
    101: ("other", "sixty_dollar_bread", None),
    122: ("other", "sixty_dollar_bread", None),
    129: ("other", "sixty_dollar_bread", None),
    250: ("other", "sixty_dollar_bread", None),
    382: ("other", "dog_steak_reaction", None),
    407: ("other", "dog_steak_reaction", None),
    448: ("other", "dog_steak_reaction", None),
    453: ("other", "dog_steak_reaction", None),
    290: ("policy", "outdoor_dining_permit_delays", None),
    307: ("policy", "outdoor_dining_permit_delays", None),
    336: ("opening", "magnolia_staten_island", "Magnolia Bakery"),
    381: ("opening", "magnolia_staten_island", "Magnolia Bakery"),
    112: ("other", "nyc_bakery_run", "Eleven Madison Park"),
    228: ("other", "nyc_bakery_run", "Eleven Madison Park"),
    190: ("other", "restaurant_cost_pressure", None),
    191: ("other", "restaurant_cost_pressure", None),
    107: ("opening", "cafe_des_artistes_reopening", "Café des Artistes"),
    110: ("opening", "cafe_des_artistes_reopening", "Café des Artistes"),
    240: ("menu_launch", "mcdonalds_tasting_menu", "McDonald's"),
    277: ("menu_launch", "mcdonalds_tasting_menu", "McDonald's"),
    278: ("menu_launch", "mcdonalds_tasting_menu", "McDonald's"),
    222: ("opening", "udon_shin_flatiron", "Udon Shin"),
    229: ("opening", "udon_shin_flatiron", "Udon Shin"),
    220: ("opening", "daniel_humm_restaurant", None),
    248: ("opening", "daniel_humm_restaurant", None),
    204: ("other", "britney_spears_lunch", None),
    213: ("other", "britney_spears_lunch", None),
    209: ("promotion", "jalen_brunson_discount", None),
    230: ("promotion", "jalen_brunson_discount", "Sei Less"),
    59: ("other", "clove_lakes_sewage", None),
    76: ("other", "clove_lakes_sewage", None),
    315: ("closure", "upper_east_side_final_meal", None),
    281: ("closure", "upper_east_side_final_meal", None),
    79: ("promotion", "zero_waste_restaurant_week", None),
    99: ("promotion", "zero_waste_restaurant_week", None),
    413: ("opening", "nyc_restaurant_las_vegas", None),
    429: ("opening", "nyc_restaurant_las_vegas", None),
    124: ("other", None, None),
    297: ("other", None, None),
    365: ("other", None, None),
    391: ("other", None, None),
    19: ("other", None, None),
    120: ("other", None, None),
    115: ("other", None, None),
    288: ("other", None, None),
    358: ("other", None, None),
    269: ("other", None, None),
    280: ("other", None, None),
    15: ("other", None, None),
    147: ("other", None, None),
    18: ("other", None, None),
    354: ("other", None, None),
    270: ("policy", None, None),
}


def build_fixture(bundle: Path) -> dict[str, Any]:
    weeks = load_history_bundle(bundle)
    documents = [document for weekly, _ in weeks for document in weekly]
    items = []
    for index, (event_type, cluster_id, entity) in LABELS.items():
        document = documents[index]
        items.append(
            {
                "id": f"general-{index:03d}",
                "source_document_id": document["document_id"],
                "title": document["title"],
                "summary": document.get("summary") or "",
                "url": document["url"],
                "publisher": document["publisher"],
                "published_at": document["published_at"],
                "label_event_type": event_type,
                "duplicate_event_cluster_id": cluster_id,
                "label_restaurant_entity": entity,
            }
        )
    payload: dict[str, Any] = {
        "version": 1,
        "name": "real_general_nyc_restaurant_news_2026_q3_q4",
        "manually_reviewed": True,
        "review_scope": (
            "60 real records from topic-agnostic NYC restaurant queries, manually labeled "
            "from retained title/summary metadata for event type, same-event cluster, and "
            "strict restaurant entity."
        ),
        "sampling_note": (
            "Stratified, duplicate-enriched feasibility sample with similar-title hard "
            "negatives; not a prevalence estimate and not an independent holdout set."
        ),
        "source_sampling_frame_id": weeks[0][1]["sampling_frame_id"],
        "source_bundle_manifest_hash": json.loads(
            (bundle / "index.json").read_text(encoding="utf-8")
        )["manifest_hash"],
        "items": items,
    }
    payload["fixture_hash"] = _sha256_bytes(_canonical_json(payload).encode())
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    payload = build_fixture(args.bundle)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(args.output), "sample_count": len(payload["items"])}))


if __name__ == "__main__":
    main()
