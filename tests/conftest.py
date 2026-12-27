"""Shared fixtures."""

import pytest

from gridcast.settings import Settings
from tests.synthetic import write_published_grid


@pytest.fixture(scope="session")
def published(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """Return settings that point at a complete, published data folder."""
    return write_published_grid(tmp_path_factory.mktemp("data"))
