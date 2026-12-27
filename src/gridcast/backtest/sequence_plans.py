"""Plans for the models that need PyTorch: statistical, neural and pretrained."""

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from pathlib import Path

from gridcast.backtest.pipeline import backtest_dir, store_forecasts
from gridcast.backtest.protocol import Period
from gridcast.backtest.sequence_run import Maker, SequencePlan, load_series, run_sequence
from gridcast.models.foundation import (
    CARDS,
    CONTEXT,
    TUNING_SETTINGS,
    Chronos2,
    TimesFM25,
    TiRex2,
)
from gridcast.models.neural import CONTEXT as NEURAL_CONTEXT
from gridcast.models.neural import NeuralModel, describe
from gridcast.models.sequence import SequenceModel, Series
from gridcast.models.statistical import ETS_FORM, StatisticalModel

CHRONOS_CONTEXT = 1024
STATISTICAL_CONTEXT = 1344
# The first tuning learns from everything stored before this day; its forecasts feed the hybrids.
FIRST_TUNED_DAY = date(2020, 12, 13)


def _loaded_once(load: Callable[[], SequenceModel]) -> Maker:
    """Share one pretrained model between folds: it never learns from the series."""
    cache: list[SequenceModel] = []

    def make(_series: Sequence[Series], _before: date) -> SequenceModel:
        if not cache:
            cache.append(load())
        return cache[0]

    return make


def _neural(kind: str) -> SequencePlan:
    return SequencePlan(
        lambda series, before: NeuralModel(kind).fit(series, before),
        NEURAL_CONTEXT, 28, settings=describe(kind),
    )  # fmt: skip


_CHRONOS = CARDS["chronos2"].revision
SEQUENCE: Mapping[str, SequencePlan] = {
    "mstl": SequencePlan(_loaded_once(lambda: StatisticalModel("mstl")), STATISTICAL_CONTEXT, 28),
    "ets": SequencePlan(
        _loaded_once(lambda: StatisticalModel("ets")), STATISTICAL_CONTEXT, 28, settings=ETS_FORM
    ),
    "chronos2": SequencePlan(
        _loaded_once(Chronos2), CHRONOS_CONTEXT, 28, whole_history=True, settings=_CHRONOS
    ),
    "chronos2_tuned": SequencePlan(
        Chronos2.tuned,
        CHRONOS_CONTEXT,
        182,
        first_build=FIRST_TUNED_DAY,
        settings=f"{_CHRONOS} {TUNING_SETTINGS}",
    ),
    "timesfm25": SequencePlan(
        _loaded_once(TimesFM25), CONTEXT, 28, settings=CARDS["timesfm25"].revision
    ),
    "tirex2": SequencePlan(_loaded_once(TiRex2), CONTEXT, 28, settings=CARDS["tirex2"].revision),
    **{kind: _neural(kind) for kind in ("gru", "nhits", "tft")},
}


def run_sequence_models(
    root: Path, period: Period, history: Period, names: Sequence[str] = tuple(SEQUENCE)
) -> None:
    """Backtest the chosen sequence models and store their forecasts.

    ``history`` is the span of the models that are replayed over every stored day.
    """
    series = load_series(root, period.end)
    for name in names:
        plan = SEQUENCE[name]
        span = (
            history if plan.whole_history else Period(plan.first_build or period.start, period.end)
        )
        table = run_sequence(name, plan, series, span, backtest_dir(root) / "folds")
        store_forecasts(root, name, table)
