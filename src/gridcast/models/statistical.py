"""Classic statistical models, refitted from scratch for every issued forecast."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from statsforecast import StatsForecast
from statsforecast.models import MSTL, AutoETS

from gridcast.models.sequence import Array, Window

DAY, WEEK = 24, 168
# Errors free, no trend, multiplicative season. Left free, the season is often dropped, and the
# forecast becomes a flat line.
ETS_FORM = "ZNM"
_MODELS: dict[str, Callable[[], Any]] = {
    "mstl": lambda: MSTL(season_length=[DAY, WEEK]),
    "ets": lambda: AutoETS(season_length=DAY, model=ETS_FORM),
}
_CONTEXT_WEEKS = {"mstl": 8, "ets": 3}


@dataclass(frozen=True, slots=True)
class StatisticalModel:
    """MSTL or AutoETS behind the same window interface as the other sequence models."""

    kind: str
    jobs: int = 8

    def predict(self, windows: Sequence[Window]) -> list[Array]:
        """Fit one model per window and return its forecast path."""
        length = _CONTEXT_WEEKS[self.kind] * WEEK
        keys = [f"{i:06d}" for i in range(len(windows))]
        contexts = [w.context[-length:] for w in windows]
        frame = pd.DataFrame(
            {
                "unique_id": np.repeat(keys, [len(c) for c in contexts]),
                "ds": np.concatenate([np.arange(len(c)) for c in contexts]),
                "y": np.concatenate(contexts),
            }
        )
        horizon = max(w.horizon for w in windows)
        model = _MODELS[self.kind]()
        runner = StatsForecast(models=[model], freq=1, n_jobs=self.jobs)
        output = runner.forecast(df=frame, h=horizon).sort_values(["unique_id", "ds"])
        paths = output[str(model)].to_numpy().reshape(len(windows), horizon)
        return [paths[i, : w.horizon].astype(np.float32) for i, w in enumerate(windows)]
