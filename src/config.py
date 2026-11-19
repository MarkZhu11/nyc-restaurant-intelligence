"""Central configuration for the NYC restaurant inspection pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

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
    def enrichment_raw_data_dir(self) -> Path:
        return self.project_root / "data" / "enrichment" / "raw"

    @property
    def enrichment_staging_data_dir(self) -> Path:
        return self.project_root / "data" / "enrichment" / "staging"

    @property
    def attention_raw_data_dir(self) -> Path:
        return self.project_root / "data" / "attention" / "raw"

    @property
    def attention_staging_data_dir(self) -> Path:
        return self.project_root / "data" / "attention" / "staging"

    @property
    def reports_dir(self) -> Path:
        return self.project_root / "reports"

    @property
    def duckdb_path(self) -> Path:
        return self.processed_data_dir / "nyc_restaurant_inspections.duckdb"

    @property
    def app_token(self) -> str | None:
        return os.getenv("NYC_OPEN_DATA_APP_TOKEN") or None

    @property
    def census_api_key(self) -> str | None:
        value = os.getenv("CENSUS_API_KEY")
        if not value:
            return None
        # Copying a key from rich text can wrap it in Unicode smart quotes,
        # which dotenv intentionally preserves and Census rejects as invalid.
        normalized = value.strip().strip("\"'“”‘’")
        return normalized or None

    @property
    def supabase_project_url(self) -> str | None:
        return os.getenv("SUPABASE_PROJECT_URL") or None

    @property
    def supabase_publishable_key(self) -> str | None:
        return os.getenv("SUPABASE_PUBLISHABLE_KEY") or None

    @property
    def supabase_db_url(self) -> str | None:
        return os.getenv("SUPABASE_DB_URL") or None


def get_settings() -> Settings:
    """Return the immutable project settings."""

    load_dotenv(PROJECT_ROOT / ".env", override=False)
    return Settings()
