"""Minimal local check for the project setup. This script does not call the API."""

from __future__ import annotations

from src.config import get_settings
from src.schema_contract import CAMIS_PANDAS_DTYPE


def main() -> None:
    settings = get_settings()
    print(f"Dataset: {settings.dataset_id}")
    print(f"API: {settings.api_resource_url}")
    print(f"Raw directory: {settings.raw_data_dir}")
    print(f"CAMIS dtype: {CAMIS_PANDAS_DTYPE}")
    print("Setup check passed.")


if __name__ == "__main__":
    main()
