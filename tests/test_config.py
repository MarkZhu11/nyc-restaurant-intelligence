from pathlib import Path

from src.config import get_settings
from src.schema_contract import CAMIS_DUCKDB_TYPE, CAMIS_PANDAS_DTYPE


def test_dataset_and_api_url() -> None:
    settings = get_settings()

    assert settings.dataset_id == "43nn-pn8j"
    assert settings.api_resource_url.endswith("/43nn-pn8j.json")
    assert settings.api_metadata_url.endswith("/api/views/43nn-pn8j")
    assert settings.csv_export_url.startswith("https://data.cityofnewyork.us/")


def test_output_paths_stay_inside_project() -> None:
    settings = get_settings()

    paths = (
        settings.raw_data_dir,
        settings.staging_data_dir,
        settings.processed_data_dir,
        settings.attention_raw_data_dir,
        settings.attention_staging_data_dir,
        settings.reports_dir,
        settings.duckdb_path,
    )
    assert all(isinstance(path, Path) for path in paths)
    assert all(path.is_relative_to(settings.project_root) for path in paths)


def test_camis_is_declared_as_text_identifier() -> None:
    assert CAMIS_PANDAS_DTYPE == "string"
    assert CAMIS_DUCKDB_TYPE == "VARCHAR"


def test_census_key_strips_smart_quotes_copied_from_rich_text(monkeypatch) -> None:
    key = "a" * 40
    monkeypatch.setenv("CENSUS_API_KEY", f"“{key}“")

    assert get_settings().census_api_key == key
