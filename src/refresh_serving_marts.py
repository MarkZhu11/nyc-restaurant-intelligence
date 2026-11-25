"""Refresh the precomputed serving marts in Supabase after a data load.

Run after each core snapshot, enrichment, 311 or outdoor compliance load:

    python -m src.refresh_serving_marts            # both marts
    python -m src.refresh_serving_marts --only outdoor

* ``mart_restaurant_risk_current`` feeds the neighborhood risk triage list.
* ``mart_outdoor_dining_candidates`` feeds the outdoor dining candidate list.

Each mart refreshes in its own transaction with a 15-minute statement timeout, so a
failure leaves the previous copy in place. Needs ``SUPABASE_DB_URL``.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from typing import Any

import psycopg

from src.config import get_settings
from src.publish_supabase import validate_database_url

MARTS = {
    "risk": "refresh_restaurant_risk_current",
    "outdoor": "refresh_outdoor_dining_candidates",
}


def _connect(database_url: str) -> psycopg.Connection[Any]:
    return psycopg.connect(
        validate_database_url(database_url),
        autocommit=False,
        connect_timeout=15,
        application_name="nyc-restaurant-refresh-marts",
        prepare_threshold=None,
        sslmode="require",
    )


def refresh(
    database_url: str,
    names: list[str],
    *,
    connect: Callable[[str], psycopg.Connection[Any]] = _connect,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in names:
        function = MARTS[name]
        started = time.perf_counter()
        with connect(database_url) as connection, connection.cursor() as cursor:
            cursor.execute("set local statement_timeout = '15min'")
            cursor.execute(f"select public.{function}()")
            rows = int(cursor.fetchone()[0])
            connection.commit()
        result[name] = {
            "function": function,
            "rows": rows,
            "seconds": round(time.perf_counter() - started, 2),
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=sorted(MARTS), action="append")
    args = parser.parse_args()
    settings = get_settings()
    names = args.only or list(MARTS)
    print(json.dumps(refresh(settings.supabase_db_url or "", names), indent=2))


if __name__ == "__main__":
    main()
