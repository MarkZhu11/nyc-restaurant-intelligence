"""Central configuration for the NYC restaurant inspection pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    """Paths and source settings shared by pipeline modules."""

    dataset_id: str = "43nn-pn8j"
    request_timeout_seconds: int = 60
    project_root: Path = PROJECT_ROOT

    @property
    def api_resource_url(self) -> str:
        return f"https://data.cityofnewyork.us/resource/{self.dataset_id}.json"

    @property
    def csv_export_url(self) -> str:
        return (
            "https://data.cityofnewyork.us/api/views/"
            f"{self.dataset_id}/rows.csv?accessType=DOWNLOAD"
        )

    @property
    def api_metadata_url(self) -> str:
        return f"https://data.cityofnewyork.us/api/views/{self.dataset_id}"

    @property
    def raw_data_dir(self) -> Path:
        return self.project_root / "data" / "raw"

    @property
    def staging_data_dir(self) -> Path:
        return self.project_root / "data" / "staging"

    @property
    def processed_data_dir(self) -> Path:
        return self.project_root / "data" / "processed"

    @property
    def reports_dir(self) -> Path:
        return self.project_root / "reports"

    @property
    def duckdb_path(self) -> Path:
        return self.processed_data_dir / "nyc_restaurant_inspections.duckdb"

    @property
    def app_token(self) -> str | None:
        return os.getenv("NYC_OPEN_DATA_APP_TOKEN") or None


def get_settings() -> Settings:
    """Return the immutable project settings."""

    return Settings()
