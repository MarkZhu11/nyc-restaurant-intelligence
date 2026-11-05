import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from src.config import Settings
from src.extract import (
    ExtractError,
    SnapshotValidationError,
    download_csv_with_retries,
    download_snapshot,
    validate_csv,
)
from src.schema_contract import SOURCE_CSV_COLUMNS
from src.snapshot import find_latest_snapshot, validate_complete_snapshot


class FakeResponse:
    def __init__(
        self,
        *,
        payload: object | None = None,
        content: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> None:
        self._payload = payload
        self._content = content
        self.headers = headers or {}
        self.closed = False

    def raise_for_status(self) -> None:
        return None

    def json(self) -> object:
        return self._payload

    def iter_content(self, chunk_size: int) -> list[bytes]:
        return [
            self._content[index : index + chunk_size]
            for index in range(0, len(self._content), chunk_size)
        ]

    def close(self) -> None:
        self.closed = True


def _csv_bytes(row_count: int = 2) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(SOURCE_CSV_COLUMNS)
    for index in range(row_count):
        row = [f"value-{index}-{column}" for column in range(len(SOURCE_CSV_COLUMNS))]
        row[0] = f"{index + 1:08d}"
        writer.writerow(row)
    return output.getvalue().encode("utf-8")


def _source_revision(rows_updated_at: int = 1793397869) -> dict[str, object]:
    return {
        "id": "43nn-pn8j",
        "rowsUpdatedAt": rows_updated_at,
        "viewLastModified": 1793746817,
        "publicationDate": 1760715821,
    }


def test_download_snapshot_from_empty_directory(tmp_path: Path) -> None:
    csv_content = _csv_bytes(2)
    session = Mock()
    session.get.side_effect = [
        FakeResponse(payload=[{"row_count": "2"}]),
        FakeResponse(payload=_source_revision()),
        FakeResponse(
            content=csv_content,
            headers={"ETag": '"abc"', "Content-Type": "text/csv"},
        ),
        FakeResponse(payload=[{"row_count": "2"}]),
        FakeResponse(payload=_source_revision()),
    ]
    settings = Settings(project_root=tmp_path)

    result = download_snapshot(
        output_root=tmp_path / "raw",
        settings=settings,
        session=session,
        now=datetime(2026, 11, 4, 12, 30, tzinfo=UTC),
        sleep=lambda _: None,
    )

    assert result.csv_path.exists()
    assert result.metadata_path.exists()
    assert result.row_count == 2
    assert result.snapshot_dir == tmp_path / "raw" / "2026-11-04" / "20261104T123000Z"
    metadata = json.loads(result.metadata_path.read_text(encoding="utf-8"))
    assert metadata["row_count"] == 2
    assert metadata["column_count"] == 27
    assert metadata["source_row_count_before"] == 2
    assert metadata["source_row_count_after"] == 2
    assert metadata["row_count_matches_source"] is True
    assert metadata["record_date_summary"]["invalid_values"] == 2
    assert metadata["source_revision_before"] == metadata["source_revision_after"]
    assert metadata["download_response_headers"]["etag"] == '"abc"'
    assert len(metadata["sha256"]) == 64
    assert validate_complete_snapshot(result.snapshot_dir).sha256 == result.sha256
    assert find_latest_snapshot(tmp_path / "raw") == result.csv_path
    assert not any(result.snapshot_dir.parent.glob("*.incomplete"))


def test_csv_download_retries_after_timeout(tmp_path: Path) -> None:
    destination = tmp_path / "snapshot.csv.part"
    session = Mock()
    session.get.side_effect = [
        requests.Timeout("timed out"),
        FakeResponse(content=_csv_bytes(1)),
    ]

    result = download_csv_with_retries(
        settings=Settings(project_root=tmp_path),
        session=session,
        destination=destination,
        max_attempts=2,
        backoff_seconds=0,
        sleep=lambda _: None,
    )

    assert destination.exists()
    assert result.file_size_bytes == destination.stat().st_size
    assert result.row_count == 1
    assert len(result.sha256) == 64
    assert session.get.call_count == 2


def test_csv_download_removes_partial_file_after_final_failure(tmp_path: Path) -> None:
    destination = tmp_path / "snapshot.csv.part"
    session = Mock()
    session.get.side_effect = requests.Timeout("timed out")

    with pytest.raises(ExtractError, match="failed after 2 attempts"):
        download_csv_with_retries(
            settings=Settings(project_root=tmp_path),
            session=session,
            destination=destination,
            max_attempts=2,
            backoff_seconds=0,
            sleep=lambda _: None,
        )

    assert not destination.exists()


def test_validate_csv_rejects_wrong_header(tmp_path: Path) -> None:
    path = tmp_path / "wrong.csv"
    path.write_text("CAMIS,DBA\n1,Example\n", encoding="utf-8")

    with pytest.raises(SnapshotValidationError, match="27-column contract"):
        validate_csv(path)


def test_csv_download_retries_after_malformed_nonempty_response(tmp_path: Path) -> None:
    destination = tmp_path / "snapshot.csv.part"
    session = Mock()
    session.get.side_effect = [
        FakeResponse(content=b"CAMIS,DBA\n1,Example\n"),
        FakeResponse(content=_csv_bytes(1)),
    ]

    result = download_csv_with_retries(
        settings=Settings(project_root=tmp_path),
        session=session,
        destination=destination,
        max_attempts=2,
        backoff_seconds=0,
        sleep=lambda _: None,
    )

    assert result.row_count == 1
    assert session.get.call_count == 2


def test_snapshot_removes_new_directory_when_source_count_mismatches(tmp_path: Path) -> None:
    session = Mock()
    session.get.side_effect = [
        FakeResponse(payload=[{"row_count": "3"}]),
        FakeResponse(payload=_source_revision()),
        FakeResponse(content=_csv_bytes(2)),
        FakeResponse(payload=[{"row_count": "3"}]),
        FakeResponse(payload=_source_revision()),
    ]
    output_root = tmp_path / "raw"

    with pytest.raises(SnapshotValidationError, match="does not match"):
        download_snapshot(
            output_root=output_root,
            settings=Settings(project_root=tmp_path),
            session=session,
            now=datetime(2026, 11, 4, 12, 30, tzinfo=UTC),
            sleep=lambda _: None,
        )

    assert not (output_root / "2026-11-04" / "20261104T123000Z").exists()


def test_snapshot_rejects_source_revision_change_during_download(tmp_path: Path) -> None:
    session = Mock()
    session.get.side_effect = [
        FakeResponse(payload=[{"row_count": "2"}]),
        FakeResponse(payload=_source_revision(1)),
        FakeResponse(content=_csv_bytes(2)),
        FakeResponse(payload=[{"row_count": "2"}]),
        FakeResponse(payload=_source_revision(2)),
    ]
    output_root = tmp_path / "raw"

    with pytest.raises(SnapshotValidationError, match="Source count or revision changed"):
        download_snapshot(
            output_root=output_root,
            settings=Settings(project_root=tmp_path),
            session=session,
            now=datetime(2026, 11, 4, 12, 30, tzinfo=UTC),
            sleep=lambda _: None,
        )

    assert not (output_root / "2026-11-04" / "20261104T123000Z").exists()


def test_snapshot_refuses_to_overwrite_existing_directory(tmp_path: Path) -> None:
    existing = tmp_path / "raw" / "2026-11-04" / "20261104T123000Z"
    existing.mkdir(parents=True)

    with pytest.raises(FileExistsError, match="already exists"):
        download_snapshot(
            output_root=tmp_path / "raw",
            settings=Settings(project_root=tmp_path),
            session=Mock(),
            now=datetime(2026, 11, 4, 12, 30, tzinfo=UTC),
        )


@pytest.mark.parametrize(
    ("max_attempts", "backoff_seconds"),
    [(0, 1.0), (1, -0.1)],
)
def test_snapshot_validates_retry_settings(
    tmp_path: Path, max_attempts: int, backoff_seconds: float
) -> None:
    with pytest.raises(ValueError):
        download_snapshot(
            output_root=tmp_path,
            max_attempts=max_attempts,
            backoff_seconds=backoff_seconds,
        )
