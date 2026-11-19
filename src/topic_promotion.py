"""Audited human review actions for Trend Discovery candidates."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from src.candidate_normalization import normalize_phrase
from src.config import get_settings
from src.publish_supabase import SupabasePublishError, validate_database_url

ALLOWED_ACTIONS = {
    "accept_and_monitor",
    "reject",
    "merge",
    "rename",
    "add_alias",
    "change_entity_type",
    "mark_one_off_event",
}
ALLOWED_TYPES = {
    "cuisine",
    "dish_beverage",
    "business_format",
    "menu_pricing",
    "business_event",
    "policy_cost",
}


class TopicPromotionError(RuntimeError):
    """Raised when a review action is invalid or cannot be audited."""


@dataclass(frozen=True)
class PromotionResult:
    candidate_id: str
    action: str
    previous_status: str
    new_status: str
    promoted_trend_id: str | None


def _trend_id(label: str, candidate_id: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", normalize_phrase(label)).strip("_")
    if len(slug) < 3:
        slug = f"topic_{hashlib.sha256(candidate_id.encode()).hexdigest()[:12]}"
    return slug[:64]


def _require(value: str | None, label: str) -> str:
    if not value or not value.strip():
        raise TopicPromotionError(f"{label} is required")
    return value.strip()


def review_candidate(
    database_url: str,
    *,
    candidate_id: str,
    action: str,
    reviewed_by: str,
    reason: str,
    value: str | None = None,
) -> PromotionResult:
    if action not in ALLOWED_ACTIONS:
        raise TopicPromotionError(f"Unsupported review action: {action}")
    reviewed_by = _require(reviewed_by, "reviewed_by")
    reason = _require(reason, "reason")
    try:
        with (
            psycopg.connect(
                validate_database_url(database_url),
                autocommit=False,
                connect_timeout=15,
                application_name="nyc-topic-promotion-review",
                prepare_threshold=None,
                sslmode="require",
            ) as connection,
            connection.cursor() as cursor,
        ):
            row = cursor.execute(
                """select canonical_label, candidate_type, status, review_status,
                          promoted_trend_id
                   from private_market_trends.candidate_topics
                   where candidate_id = %s
                   for update""",
                (candidate_id,),
            ).fetchone()
            if row is None:
                raise TopicPromotionError(f"Unknown candidate: {candidate_id}")
            label, candidate_type, previous_status, _, promoted_trend_id = row
            new_status = previous_status
            review_status = "needs_review"
            metadata: dict[str, Any] = {"action": action}

            if action == "accept_and_monitor":
                aliases = [
                    alias_row[0]
                    for alias_row in cursor.execute(
                        """select alias
                           from private_market_trends.candidate_topic_aliases
                           where candidate_id = %s
                           order by confidence desc, alias""",
                        (candidate_id,),
                    ).fetchall()
                ]
                promoted_trend_id = promoted_trend_id or _trend_id(label, candidate_id)
                cursor.execute(
                    """insert into private_market_trends.trend_definitions (
                        trend_id, label, description, entity_type, aliases,
                        default_geographies, enabled_signals, minimum_history_weeks,
                        config_version, active, updated_at
                    ) values (
                        %s,%s,%s,%s,%s,'["NYC"]'::jsonb,
                        '["attention_momentum"]'::jsonb,12,1,true,now()
                    ) on conflict (trend_id) do update set
                        label = excluded.label,
                        description = excluded.description,
                        entity_type = excluded.entity_type,
                        aliases = excluded.aliases,
                        active = true,
                        updated_at = now()""",
                    (
                        promoted_trend_id,
                        label,
                        f"Human-reviewed discovery topic: {label}.",
                        candidate_type,
                        Jsonb(sorted(set([label, *aliases]))),
                    ),
                )
                new_status = "monitored_topic"
                review_status = "accepted"
            elif action in {"reject", "mark_one_off_event"}:
                new_status = "rejected"
                review_status = "rejected"
                metadata["one_off_event"] = action == "mark_one_off_event"
            elif action == "merge":
                target = _require(value, "merge target candidate_id")
                if target == candidate_id:
                    raise TopicPromotionError("A candidate cannot be merged into itself")
                target_exists = cursor.execute(
                    "select 1 from private_market_trends.candidate_topics where candidate_id = %s",
                    (target,),
                ).fetchone()
                if target_exists is None:
                    raise TopicPromotionError(f"Unknown merge target: {target}")
                cursor.execute(
                    """update private_market_trends.candidate_topics
                       set status = 'merged', review_status = 'merged',
                           merged_into_candidate_id = %s, updated_at = now()
                       where candidate_id = %s""",
                    (target, candidate_id),
                )
                new_status = "merged"
                review_status = "merged"
                metadata["merged_into_candidate_id"] = target
            elif action == "rename":
                label = _require(value, "new label")
                cursor.execute(
                    """update private_market_trends.candidate_topics
                       set canonical_label = %s, normalized_label = %s,
                           review_status = 'needs_review', updated_at = now()
                       where candidate_id = %s""",
                    (label, normalize_phrase(label), candidate_id),
                )
                metadata["new_label"] = label
            elif action == "add_alias":
                alias = _require(value, "alias")
                cursor.execute(
                    """insert into private_market_trends.candidate_topic_aliases (
                        candidate_id, alias, normalized_alias, match_method, confidence
                    ) values (%s,%s,%s,'human_review',1.0)
                    on conflict (candidate_id, normalized_alias) do update set
                        alias = excluded.alias,
                        match_method = excluded.match_method,
                        confidence = excluded.confidence""",
                    (candidate_id, alias, normalize_phrase(alias)),
                )
                metadata["alias"] = alias
            elif action == "change_entity_type":
                new_type = _require(value, "candidate type")
                if new_type not in ALLOWED_TYPES:
                    raise TopicPromotionError(f"Unsupported candidate type: {new_type}")
                cursor.execute(
                    """update private_market_trends.candidate_topics
                       set candidate_type = %s, review_status = 'needs_review',
                           updated_at = now()
                       where candidate_id = %s""",
                    (new_type, candidate_id),
                )
                metadata["new_candidate_type"] = new_type

            if action != "merge":
                cursor.execute(
                    """update private_market_trends.candidate_topics
                       set status = %s, review_status = %s, promoted_trend_id = %s,
                           updated_at = now()
                       where candidate_id = %s""",
                    (new_status, review_status, promoted_trend_id, candidate_id),
                )
            cursor.execute(
                """insert into private_market_trends.trend_promotion_log (
                    candidate_id, previous_status, new_status, reason,
                    reviewed_by, metadata
                ) values (%s,%s,%s,%s,%s,%s)""",
                (
                    candidate_id,
                    previous_status,
                    new_status,
                    reason,
                    reviewed_by,
                    Jsonb(metadata),
                ),
            )
            return PromotionResult(
                candidate_id,
                action,
                previous_status,
                new_status,
                promoted_trend_id,
            )
    except psycopg.Error as exc:
        raise SupabasePublishError(f"Candidate review failed: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate_id")
    parser.add_argument("action", choices=sorted(ALLOWED_ACTIONS))
    parser.add_argument("--reviewed-by", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--value")
    args = parser.parse_args()
    result = review_candidate(
        get_settings().supabase_db_url,
        candidate_id=args.candidate_id,
        action=args.action,
        reviewed_by=args.reviewed_by,
        reason=args.reason,
        value=args.value,
    )
    print(json.dumps(asdict(result), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
