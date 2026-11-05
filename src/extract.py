"""Download and validate an immutable full CSV snapshot from NYC Open Data."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests

from src.config import Settings, get_settings
from src.snapshot import CSVValidationError, inspect_csv

LOGGER = logging.getLogger(__name__)
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_SECONDS = 1.0
DOWNLOAD_CHUNK_BYTES = 1024 * 1024


class ExtractError(RuntimeError):
    """Raised when the snapshot cannot be downloaded."""


class SnapshotValidationError(ExtractError):
    """Raised when a downloaded snapshot fails validation."""


@dataclass(frozen=True)
class SnapshotResult:
    snapshot_id: str
    snapshot_dir: Path
    csv_path: Path
    metadata_path: Path
    row_count: int
    sha256: str


@dataclass(frozen=True)
class DownloadResult:
    file_size_bytes: int
    sha256: str
    row_count: int
    columns: list[str]
    record_date_summary: dict[str, Any]
    response_headers: dict[str, str]


def _headers(settings: Settings) -> dict[str, str]:
    headers = {
        "Accept": "text/csv, application/json",
        "User-Agent": "nyc-restaurant-data-pipeline/0.1",
    }
    if settings.app_token:
        headers["X-App-Token"] = settings.app_token
    return headers


def fetch_source_row_count(
    *,
    settings: Settings,
    session: requests.Session,
    max_attempts: int,
    backoff_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Return the current source row count using a bounded aggregate query."""

    params = {"$select": "count(*) as row_count"}
    for attempt in range(1, max_attempts + 1):
        response: Any | None = None
        try:
            response = session.get(
                settings.api_resource_url,
                params=params,
                headers=_headers(settings),
                timeout=settings.request_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            return int(payload[0]["row_count"])
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
            if attempt == max_attempts:
                raise ExtractError(
                    f"Failed to read source row count after {max_attempts} attempts: {exc}"
                ) from exc
            delay = backoff_seconds * (2 ** (attempt - 1))
            LOGGER.warning(
                "Source count attempt %s/%s failed; retrying in %.1fs: %s",
                attempt,
                max_attempts,
                delay,
                exc,
            )
            sleep(delay)
        finally:
            if response is not None and callable(getattr(response, "close", None)):
                response.close()
    raise AssertionError("unreachable")


def fetch_source_revision(
    *,
    settings: Settings,
    session: requests.Session,
    max_attempts: int,
    backoff_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Return the small set of source-revision fields used for provenance."""

    for attempt in range(1, max_attempts + 1):
        response: Any | None = None
        try:
            response = session.get(
                settings.api_metadata_url,
                headers=_headers(settings),
                timeout=settings.request_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("id") != settings.dataset_id:
                raise ValueError("unexpected dataset metadata response")
            return {
                "dataset_id": payload["id"],
                "rows_updated_at": payload.get("rowsUpdatedAt"),
                "view_last_modified": payload.get("viewLastModified"),
                "publication_date": payload.get("publicationDate"),
            }
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            if attempt == max_attempts:
                raise ExtractError(
                    f"Failed to read source revision after {max_attempts} attempts: {exc}"
                ) from exc
            delay = backoff_seconds * (2 ** (attempt - 1))
            LOGGER.warning(
                "Source revision attempt %s/%s failed; retrying in %.1fs: %s",
                attempt,
                max_attempts,
                delay,
                exc,
            )
            sleep(delay)
        finally:
            if response is not None and callable(getattr(response, "close", None)):
                response.close()
    raise AssertionError("unreachable")


def _selected_response_headers(response: Any) -> dict[str, str]:
    headers = getattr(response, "headers", {}) or {}
    selected = {}
    for header_name in ("ETag", "Last-Modified", "Content-Length", "Content-Type"):
        value = headers.get(header_name)
        if value is not None:
            selected[header_name.lower().replace("-", "_")] = str(value)
    return selected


def download_csv_with_retries(
    *,
    settings: Settings,
    session: requests.Session,
    destination: Path,
    max_attempts: int,
    backoff_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
) -> DownloadResult:
    """Download and structurally validate the full CSV within each retry attempt."""

    for attempt in range(1, max_attempts + 1):
        response: Any | None = None
        destination.unlink(missing_ok=True)
        try:
            LOGGER.info("Downloading full CSV snapshot, attempt %s/%s", attempt, max_attempts)
            response = session.get(
                settings.csv_export_url,
                headers=_headers(settings),
                timeout=settings.request_timeout_seconds,
                stream=True,
            )
            response.raise_for_status()
            response_headers = _selected_response_headers(response)
            digest = hashlib.sha256()
            size_bytes = 0
            with destination.open("xb") as output:
                for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_BYTES):
                    if not chunk:
                        continue
                    output.write(chunk)
                    digest.update(chunk)
                    size_bytes += len(chunk)
            if size_bytes == 0:
                raise SnapshotValidationError("Downloaded CSV is empty")
            try:
                csv_inspection = inspect_csv(destination)
            except CSVValidationError as exc:
                raise SnapshotValidationError(str(exc)) from exc
            return DownloadResult(
                file_size_bytes=size_bytes,
                sha256=digest.hexdigest(),
                row_count=csv_inspection.row_count,
                columns=csv_inspection.columns,
                record_date_summary={
                    "minimum": csv_inspection.record_date_min,
                    "maximum": csv_inspection.record_date_max,
                    "unique_values": csv_inspection.record_date_unique,
                    "invalid_values": csv_inspection.invalid_record_dates,
                },
                response_headers=response_headers,
            )
        except (requests.RequestException, OSError, SnapshotValidationError) as exc:
            destination.unlink(missing_ok=True)
            if attempt == max_attempts:
                raise ExtractError(
                    f"CSV download failed after {max_attempts} attempts: {exc}"
                ) from exc
            delay = backoff_seconds * (2 ** (attempt - 1))
            LOGGER.warning(
                "CSV download attempt %s/%s failed; retrying in %.1fs: %s",
                attempt,
                max_attempts,
                delay,
                exc,
            )
            sleep(delay)
        finally:
            if response is not None and callable(getattr(response, "close", None)):
                response.close()
    raise AssertionError("unreachable")


def validate_csv(path: Path) -> tuple[int, list[str]]:
    """Validate the source header and count complete CSV records."""

    try:
        inspection = inspect_csv(path)
    except CSVValidationError as exc:
        raise SnapshotValidationError(str(exc)) from exc
    return inspection.row_count, inspection.columns


def download_snapshot(
    *,
    output_root: Path | None = None,
    settings: Settings | None = None,
    session: requests.Session | None = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
    now: datetime | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> SnapshotResult:
    """Download, validate, and atomically finalize one immutable snapshot."""

    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    if backoff_seconds < 0:
        raise ValueError("backoff_seconds must be non-negative")

    resolved_settings = settings or get_settings()
    http = session or requests.Session()
    started_at = (now or datetime.now(UTC)).astimezone(UTC)
    snapshot_id = started_at.strftime("%Y%m%dT%H%M%SZ")
    root = output_root or resolved_settings.raw_data_dir
    date_dir = root / started_at.strftime("%Y-%m-%d")
    snapshot_dir = date_dir / snapshot_id
    working_dir = date_dir / f".{snapshot_id}.incomplete"
    if snapshot_dir.exists() or working_dir.exists():
        raise FileExistsError(f"Snapshot path already exists: {snapshot_dir}")
    date_dir.mkdir(parents=True, exist_ok=True)
    working_dir.mkdir(exist_ok=False)

    temporary_csv = working_dir / "restaurant_inspections.csv.part"
    working_csv = working_dir / "restaurant_inspections.csv"
    working_metadata = working_dir / "snapshot_metadata.json"
    temporary_metadata = working_dir / "snapshot_metadata.json.part"

    try:
        source_count_before = fetch_source_row_count(
            settings=resolved_settings,
            session=http,
            max_attempts=max_attempts,
            backoff_seconds=backoff_seconds,
            sleep=sleep,
        )
        source_revision_before = fetch_source_revision(
            settings=resolved_settings,
            session=http,
            max_attempts=max_attempts,
            backoff_seconds=backoff_seconds,
            sleep=sleep,
        )
        download = download_csv_with_retries(
            settings=resolved_settings,
            session=http,
            destination=temporary_csv,
            max_attempts=max_attempts,
            backoff_seconds=backoff_seconds,
            sleep=sleep,
        )
        source_count_after = fetch_source_row_count(
            settings=resolved_settings,
            session=http,
            max_attempts=max_attempts,
            backoff_seconds=backoff_seconds,
            sleep=sleep,
        )
        source_revision_after = fetch_source_revision(
            settings=resolved_settings,
            session=http,
            max_attempts=max_attempts,
            backoff_seconds=backoff_seconds,
            sleep=sleep,
        )

        source_changed_during_download = (
            source_count_before != source_count_after
            or source_revision_before != source_revision_after
        )
        if source_changed_during_download:
            raise SnapshotValidationError(
                "Source count or revision changed during download; refusing to publish a "
                "potentially inconsistent snapshot"
            )

        count_matches_source = download.row_count in {source_count_before, source_count_after}
        if not count_matches_source:
            raise SnapshotValidationError(
                "Downloaded row count does not match the source count before or after download: "
                f"downloaded={download.row_count}, before={source_count_before}, "
                f"after={source_count_after}"
            )

        temporary_csv.rename(working_csv)
        completed_at = datetime.now(UTC)
        metadata = {
            "manifest_version": 1,
            "snapshot_id": snapshot_id,
            "dataset_id": resolved_settings.dataset_id,
            "source_page_url": (
                "https://data.cityofnewyork.us/Health/"
                "DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j"
            ),
            "download_url": resolved_settings.csv_export_url,
            "query_parameters": {"accessType": "DOWNLOAD"},
            "started_at_utc": started_at.isoformat(),
            "completed_at_utc": completed_at.isoformat(),
            "file_name": working_csv.name,
            "file_size_bytes": download.file_size_bytes,
            "sha256": download.sha256,
            "row_count": download.row_count,
            "column_count": len(download.columns),
            "columns": download.columns,
            "record_date_summary": download.record_date_summary,
            "source_row_count_before": source_count_before,
            "source_row_count_after": source_count_after,
            "source_revision_before": source_revision_before,
            "source_revision_after": source_revision_after,
            "source_changed_during_download": source_changed_during_download,
            "row_count_matches_source": count_matches_source,
            "download_response_headers": download.response_headers,
            "request_timeout_seconds": resolved_settings.request_timeout_seconds,
            "max_attempts": max_attempts,
            "backoff_seconds": backoff_seconds,
        }
        temporary_metadata.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_metadata.rename(working_metadata)
        working_dir.rename(snapshot_dir)

        final_csv = snapshot_dir / working_csv.name
        metadata_path = snapshot_dir / working_metadata.name
        LOGGER.info(
            "Snapshot complete: %s rows, %s bytes, sha256=%s",
            download.row_count,
            download.file_size_bytes,
            download.sha256,
        )
        return SnapshotResult(
            snapshot_id=snapshot_id,
            snapshot_dir=snapshot_dir,
            csv_path=final_csv,
            metadata_path=metadata_path,
            row_count=download.row_count,
            sha256=download.sha256,
        )
    except Exception:
        if working_dir.exists():
            shutil.rmtree(working_dir)
        raise


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=None)
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    parser.add_argument("--backoff-seconds", type=float, default=DEFAULT_BACKOFF_SECONDS)
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = parse_args()
    result = download_snapshot(
        output_root=args.output_root,
        max_attempts=args.max_attempts,
        backoff_seconds=args.backoff_seconds,
    )
    print(f"Snapshot: {result.snapshot_id}")
    print(f"CSV: {result.csv_path}")
    print(f"Metadata: {result.metadata_path}")
    print(f"Rows: {result.row_count}")
    print(f"SHA-256: {result.sha256}")


if __name__ == "__main__":
    main()
