"""Typed configuration, read from the environment and an optional ``.env`` file."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings; every field has a default that works without any key."""

    model_config = SettingsConfigDict(env_prefix="GRIDCAST_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    esios_token: SecretStr | None = None
    curve_base_url: str = "https://demanda.ree.es"
    download_workers: int = 4
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings."""
    return Settings()
