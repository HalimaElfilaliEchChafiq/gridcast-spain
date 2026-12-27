"""Plans for the models that need PyTorch: statistical, neural and pretrained."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from gridcast.backtest.pipeline import backtest_dir, store_forecasts
from gridcast.backtest.protocol import Period
from gridcast.backtest.sequence_run import load_series, run_sequence
from gridcast.models.foundation import CONTEXT, Chronos2, TimesFM25, TiRex2
from gridcast.models.neural import CONTEXT as NEURAL_CONTEXT
from gridcast.models.neural import NeuralModel
from gridcast.models.sequence import SequenceModel, Series
from gridcast.models.statistical import StatisticalModel

CHRONOS_CONTEXT = 1024
STATISTICAL_CONTEXT = 1344
Maker = Callable[[Sequence[Series], date], SequenceModel]


@dataclass(frozen=True, slots=True)
class SequencePlan:
    """How to build a sequence model, what it sees and how many days one build serves.

    A model whose forecasts become a feature needs forecasts of older days too: the whole history
    when it never learns, or a number of ``earlier_builds``, each trained on the days before it.
    """

    make: Maker
    context_hours: int
    refit_days: int
    whole_history: bool = False
    earlier_builds: int = 0


def _loaded_once(load: Callable[[], SequenceModel]) -> Maker:
    """Share one pretrained model between folds: it never learns from the series."""
    cache: list[SequenceModel] = []

    def make(_series: Sequence[Series], _before: date) -> SequenceModel:
        if not cache:
            cache.append(load())
        return cache[0]

    return make


def _neural(kind: str) -> Maker:
    return lambda series, before: NeuralModel(kind).fit(series, before)


SEQUENCE: Mapping[str, SequencePlan] = {
    "mstl": SequencePlan(_loaded_once(lambda: StatisticalModel("mstl")), STATISTICAL_CONTEXT, 28),
    "ets": SequencePlan(_loaded_once(lambda: StatisticalModel("ets")), STATISTICAL_CONTEXT, 28),
    "chronos2": SequencePlan(_loaded_once(Chronos2), CHRONOS_CONTEXT, 28, whole_history=True),
    "chronos2_tuned": SequencePlan(Chronos2.tuned, CHRONOS_CONTEXT, 182, earlier_builds=8),
    "timesfm25": SequencePlan(_loaded_once(TimesFM25), CONTEXT, 28),
    "tirex2": SequencePlan(_loaded_once(TiRex2), CONTEXT, 28),
    "gru": SequencePlan(_neural("gru"), NEURAL_CONTEXT, 28),
    "nhits": SequencePlan(_neural("nhits"), NEURAL_CONTEXT, 28),
    "tft": SequencePlan(_neural("tft"), NEURAL_CONTEXT, 28),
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
        earlier = Period(
            period.start - timedelta(days=plan.earlier_builds * plan.refit_days), period.end
        )
        span = history if plan.whole_history else earlier
        table = run_sequence(
            name, plan.make, series, span, backtest_dir(root) / "folds",
            plan.context_hours, plan.refit_days,
        )  # fmt: skip
        store_forecasts(root, name, table)
