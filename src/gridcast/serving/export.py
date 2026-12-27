"""Writes every answer of the API as a file, for hosting the dashboard without a server."""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import structlog
from fastapi.encoders import jsonable_encoder

from gridcast.serving.repository import Repository
from gridcast.serving.scenario import ScenarioEngine
from gridcast.timeutil import date_range

log = structlog.get_logger()

EXPORT_DAYS = 90
WARMER_STEPS = range(-8, 9, 2)
RATIO_DIGITS = 4


def _write(folder: Path, name: str, answer: Any) -> None:
    path = folder / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jsonable_encoder(answer), separators=(",", ":")), encoding="utf-8")


def export_static(source: Path, target: Path, days: int = EXPORT_DAYS) -> int:
    """Write the newest ``days`` days to ``target`` and return the number of files.

    Scenarios are stored as hourly factors on a grid of temperature changes; the dashboard
    interpolates between them.
    """
    repository, engine = Repository(source), ScenarioEngine.load(source)
    first, last = repository.span
    first = max(first, last - timedelta(days=days - 1))
    zones = [zone.key for zone in repository.zones()]
    _write(target, "zones", repository.zones())
    _write(target, "leaderboard", repository.leaderboard())
    for zone in zones:
        _write(target, f"quality/{zone}", repository.zone_quality(zone))
        for model in repository.models():
            answer = repository.backtest(zone, model, *repository.span)
            _write(target, f"backtest/{zone}/{model}", answer)
    for day in date_range(first, last + timedelta(days=1)):
        overview = repository.overview(day).model_copy(update={"first_day": first})
        _write(target, f"overview/{day}", overview)
        if day == last:
            _write(target, "overview/latest", overview)
        for zone in zones:
            _write(target, f"forecast/{zone}/{day}", repository.day(zone, day))
            factors = {
                f"{warmer}{'h' if holiday else ''}": ratio.round(RATIO_DIGITS).tolist()
                for holiday in (False, True)
                for warmer in WARMER_STEPS
                if (ratio := engine.ratio(zone, day, warmer, holiday=holiday)) is not None
            }
            _write(target, f"scenario/{zone}/{day}", factors)
    count = sum(1 for _ in target.rglob("*.json"))
    log.info("exported", files=count, first=str(first), last=str(last))
    return count
