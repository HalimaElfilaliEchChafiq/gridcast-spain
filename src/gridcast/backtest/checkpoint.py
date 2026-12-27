"""Finished backtest folds on disk, each tied to the data and the settings that produced it."""

import hashlib
import re
import time
from collections.abc import Callable
from pathlib import Path

import polars as pl
import structlog

from gridcast.backtest.protocol import Fold

log = structlog.get_logger()

# Raise it when a change in the features or in a model's code makes finished folds wrong.
RESULTS_VERSION = 1
_ADDRESS = re.compile(r" at 0x[0-9a-fA-F]+")


def fingerprint(*parts: object) -> str:
    """Return a short digest of everything a fold depends on: data as bytes, settings as text."""
    digest = hashlib.sha256(str(RESULTS_VERSION).encode())
    for part in parts:
        digest.update(part if isinstance(part, bytes) else _ADDRESS.sub("", repr(part)).encode())
    return digest.hexdigest()[:12]


def fold_forecast(
    folder: Path, name: str, fold: Fold, key: str, compute: Callable[[], pl.DataFrame]
) -> pl.DataFrame:
    """Return the stored forecast of a fold, or compute and store it.

    A changed history, correction or setting changes ``key``, so an outdated file is never read.
    """
    path = folder / name / f"{fold.start}_{fold.end}_{key}.parquet"
    if not path.exists():
        began = time.perf_counter()
        result = compute()
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".tmp")
        result.write_parquet(partial)
        partial.replace(path)
        seconds = round(time.perf_counter() - began, 1)
        log.info("fold_done", model=name, start=str(fold.start), seconds=seconds)
    return pl.read_parquet(path)
