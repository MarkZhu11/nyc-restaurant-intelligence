"""Read-only HTTP API and local dashboard server for validated Trend Cards."""

from __future__ import annotations

import argparse
import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from src.deployment_config import load as load_deployment
from src.publish_trend_discovery import validate_discovery_report

DEFAULT_CARD_PATH = Path("reports/two_sided_trend_card.json")
DEFAULT_WEEKLY_PATH = Path("reports/weekly_market_trends.json")
DEFAULT_DISCOVERY_PATH = Path("reports/trend_discovery.json")
DEFAULT_STATIC_DIR = Path("sites/market-trend-dashboard/dist")
SUPABASE_ORIGIN = load_deployment().supabase_url


def _read_card(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not value.get("card_id"):
        raise ValueError(f"Invalid Trend Card: {path}")
    return value


def _read_weekly(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not value.get("run_id"):
        raise ValueError(f"Invalid weekly trend report: {path}")
    return value


def _read_discovery(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Invalid discovery report: {path}")
    validate_discovery_report(value)
    return value


def resolve_request(
    method: str,
    raw_path: str,
    card_path: Path = DEFAULT_CARD_PATH,
    static_dir: Path = DEFAULT_STATIC_DIR,
    weekly_path: Path = DEFAULT_WEEKLY_PATH,
    discovery_path: Path = DEFAULT_DISCOVERY_PATH,
) -> tuple[HTTPStatus, str, bytes]:
    """Resolve a request without opening a socket so routing is deterministic and testable."""

    if method not in {"GET", "HEAD"}:
        body = json.dumps({"error": "read_only_api"}, sort_keys=True).encode("utf-8")
        return HTTPStatus.METHOD_NOT_ALLOWED, "application/json; charset=utf-8", body
    path = urlsplit(raw_path).path
    if path == "/health":
        body = json.dumps(
            {"status": "ok", "service": "market-trend-read-api", "version": "1"},
            sort_keys=True,
        ).encode("utf-8")
        return HTTPStatus.OK, "application/json; charset=utf-8", body
    if path in {"/api/v1/trends/two-sided", "/api/v1/trends/two-sided/"}:
        try:
            body = json.dumps(_read_card(card_path), ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
        except (OSError, ValueError, json.JSONDecodeError):
            body = json.dumps({"error": "trend_card_unavailable"}, sort_keys=True).encode("utf-8")
            return HTTPStatus.SERVICE_UNAVAILABLE, "application/json; charset=utf-8", body
        return HTTPStatus.OK, "application/json; charset=utf-8", body
    if path in {"/api/v1/discovery", "/api/v1/discovery/"}:
        try:
            report = _read_discovery(discovery_path)
            body = json.dumps(report["candidate_cards"], ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
            return HTTPStatus.OK, "application/json; charset=utf-8", body
        except (OSError, ValueError, json.JSONDecodeError):
            body = json.dumps({"error": "trend_discovery_unavailable"}).encode("utf-8")
            return HTTPStatus.SERVICE_UNAVAILABLE, "application/json; charset=utf-8", body
    if path.startswith("/api/v1/discovery/"):
        candidate_id = path.removeprefix("/api/v1/discovery/").rstrip("/")
        try:
            report = _read_discovery(discovery_path)
            payload = next(
                (row for row in report["candidate_cards"] if row["candidate_id"] == candidate_id),
                None,
            )
            if payload is None:
                body = json.dumps({"error": "candidate_not_found"}).encode("utf-8")
                return HTTPStatus.NOT_FOUND, "application/json; charset=utf-8", body
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            return HTTPStatus.OK, "application/json; charset=utf-8", body
        except (OSError, ValueError, json.JSONDecodeError):
            body = json.dumps({"error": "trend_discovery_unavailable"}).encode("utf-8")
            return HTTPStatus.SERVICE_UNAVAILABLE, "application/json; charset=utf-8", body
    if path in {"/api/v1/trends", "/api/v1/trends/"}:
        try:
            report = _read_weekly(weekly_path)
            latest = {row["trend_id"]: row for row in report["cards"]}
            payload = [
                {**definition, "latest_card": latest.get(definition["trend_id"])}
                for definition in report["trend_definitions"]
            ]
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            return HTTPStatus.OK, "application/json; charset=utf-8", body
        except (OSError, ValueError, json.JSONDecodeError):
            body = json.dumps({"error": "weekly_trends_unavailable"}).encode("utf-8")
            return HTTPStatus.SERVICE_UNAVAILABLE, "application/json; charset=utf-8", body
    if path.startswith("/api/v1/trends/"):
        parts = [part for part in path.split("/") if part]
        trend_id = parts[3] if len(parts) >= 4 else ""
        try:
            report = _read_weekly(weekly_path)
            cards = [row for row in report["cards"] if row["trend_id"] == trend_id]
            payload: Any = cards if len(parts) == 5 and parts[4] == "history" else None
            if payload is None:
                payload = cards[-1] if cards else None
            if payload is None:
                body = json.dumps({"error": "trend_not_found"}).encode("utf-8")
                return HTTPStatus.NOT_FOUND, "application/json; charset=utf-8", body
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            return HTTPStatus.OK, "application/json; charset=utf-8", body
        except (OSError, ValueError, json.JSONDecodeError):
            body = json.dumps({"error": "weekly_trends_unavailable"}).encode("utf-8")
            return HTTPStatus.SERVICE_UNAVAILABLE, "application/json; charset=utf-8", body
    if path.startswith("/api/"):
        body = json.dumps({"error": "not_found"}, sort_keys=True).encode("utf-8")
        return HTTPStatus.NOT_FOUND, "application/json; charset=utf-8", body

    resolved_static = static_dir.resolve()
    relative = "index.html" if path in {"", "/"} else path.lstrip("/")
    candidate = (resolved_static / relative).resolve()
    if (
        resolved_static not in candidate.parents and candidate != resolved_static
    ) or not candidate.is_file():
        body = json.dumps({"error": "not_found"}, sort_keys=True).encode("utf-8")
        return HTTPStatus.NOT_FOUND, "application/json; charset=utf-8", body
    return (
        HTTPStatus.OK,
        mimetypes.guess_type(candidate.name)[0] or "application/octet-stream",
        candidate.read_bytes(),
    )


def make_handler(
    card_path: Path = DEFAULT_CARD_PATH,
    static_dir: Path = DEFAULT_STATIC_DIR,
    weekly_path: Path = DEFAULT_WEEKLY_PATH,
    discovery_path: Path = DEFAULT_DISCOVERY_PATH,
) -> type[BaseHTTPRequestHandler]:
    """Build a handler bound to explicit, testable data and asset paths."""

    class TrendRequestHandler(BaseHTTPRequestHandler):
        server_version = "RestaurantTrendAPI/1.0"

        def _headers(self, status: HTTPStatus, content_type: str, length: int) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; connect-src 'self' "
                f"{SUPABASE_ORIGIN}; img-src 'self' data:; "
                "style-src 'self'; script-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()

        def _route(self, *, include_body: bool) -> None:
            status, content_type, body = resolve_request(
                self.command,
                self.path,
                card_path,
                static_dir,
                weekly_path,
                discovery_path,
            )
            self._headers(status, content_type, len(body))
            if include_body:
                self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            self._route(include_body=True)

        def do_HEAD(self) -> None:  # noqa: N802
            self._route(include_body=False)

        def _method_not_allowed(self) -> None:
            self._route(include_body=True)

        do_POST = _method_not_allowed
        do_PUT = _method_not_allowed
        do_PATCH = _method_not_allowed
        do_DELETE = _method_not_allowed

        def log_message(self, format: str, *args: object) -> None:
            return

    return TrendRequestHandler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--card", type=Path, default=DEFAULT_CARD_PATH)
    parser.add_argument("--weekly", type=Path, default=DEFAULT_WEEKLY_PATH)
    parser.add_argument("--discovery", type=Path, default=DEFAULT_DISCOVERY_PATH)
    parser.add_argument("--static-dir", type=Path, default=DEFAULT_STATIC_DIR)
    args = parser.parse_args()
    server = ThreadingHTTPServer(
        (args.host, args.port),
        make_handler(args.card, args.static_dir, args.weekly, args.discovery),
    )
    print(f"Market Trend dashboard: http://{args.host}:{server.server_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
