"""Typed configuration, read from the environment and an optional ``.env`` file."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings; every field has a default that works without any key."""

    model_config = SettingsConfigDict(
        env_prefix="GRIDCAST_", env_file=".env", extra="ignore", env_ignore_empty=True
    )

    data_dir: Path = Path("data")
    dashboard_dir: Path = Path("web/dist")
    curve_base_url: str = "https://demanda.ree.es"
    download_workers: int = 4
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings."""
    return Settings()
