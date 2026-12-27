"""Pretrained time-series models used without training, or fine-tuned on Spanish demand."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import torch
from huggingface_hub import snapshot_download

from gridcast.models.sequence import COVARIATES, Array, Series, Window


@dataclass(frozen=True, slots=True)
class ModelCard:
    """Pinned origin of a pretrained model."""

    repository: str
    revision: str
    license: str
    released: str


CARDS = {
    "chronos2": ModelCard(
        "amazon/chronos-2", "915ec4364a8c2ad819c5cbfaf17fb092943969b0", "Apache-2.0", "2025-10-30"
    ),
    "timesfm25": ModelCard(
        "google/timesfm-2.5-200m-pytorch",
        "1d952420fba87f3c6dee4f240de0f1a0fbc790e3",
        "Apache-2.0",
        "2025-09-02",
    ),
    "tirex2": ModelCard(
        "NX-AI/TiRex-2", "352636173653592b6dceb3fbeee9224ca97952a9", "Apache-2.0", "2026-06-16"
    ),
}
CONTEXT = 2048
TIREX_BATCH = 32  # takes 2.6 GB of video memory; the library default of 512 cannot fit in 8 GB
TUNING_CONTEXT = 672
TUNING_HORIZON = 40
TUNING_RATE = 1e-5
TUNING_STEPS = 4500
TUNING_BATCH = 60
TUNING_SETTINGS = f"{TUNING_CONTEXT} {TUNING_HORIZON} {TUNING_RATE} {TUNING_STEPS} {TUNING_BATCH}"
MEDIAN = 0.5


def _device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


def _local_copy(card: ModelCard) -> str:
    """Download the pinned revision once and return its folder."""
    return str(
        snapshot_download(
            card.repository, revision=card.revision, allow_patterns=["*.json", "*.safetensors"]
        )
    )


def _covariate_dict(matrix: Array) -> dict[str, Array]:
    return {name: matrix[:, i] for i, name in enumerate(COVARIATES)}


def chronos_input(item: Window, *, covariates: bool = True) -> dict[str, Any]:
    """Return a window in the input format of Chronos-2."""
    if not covariates:
        return {"target": item.context}
    return {
        "target": item.context,
        "past_covariates": _covariate_dict(item.past_covariates),
        "future_covariates": _covariate_dict(item.future_covariates),
    }


class Chronos2:
    """Amazon Chronos-2 with weather and calendar covariates."""

    def __init__(self, path: str | None = None, *, covariates: bool = True) -> None:
        from chronos import Chronos2Pipeline  # noqa: PLC0415 - optional dependency

        card = CARDS["chronos2"]
        self.covariates = covariates
        self.pipeline = Chronos2Pipeline.from_pretrained(
            path or card.repository,
            revision=None if path else card.revision,
            device_map=_device(),
            dtype=torch.float32,
        )

    @classmethod
    def tuned(cls, series: Sequence[Series], before: date) -> "Chronos2":
        """Fine-tune the pretrained weights on the hours before local day ``before``."""
        model = cls()
        inputs = []
        for item in series:
            end = datetime(before.year, before.month, before.day, tzinfo=item.start.tzinfo)
            stop = item.position(end - timedelta(hours=2))
            # Gaps and abnormal hours stay empty here, so the model never learns a filled value.
            target = np.where(item.observed[:stop], item.demand[:stop], np.nan)
            inputs.append(
                {
                    "target": target.astype(np.float32),
                    "past_covariates": _covariate_dict(item.covariates[:stop]),
                    "future_covariates": dict.fromkeys(COVARIATES),
                }
            )
        with TemporaryDirectory() as folder:
            model.pipeline = model.pipeline.fit(
                inputs,
                prediction_length=TUNING_HORIZON,
                context_length=TUNING_CONTEXT,
                learning_rate=TUNING_RATE,
                num_steps=TUNING_STEPS,
                batch_size=TUNING_BATCH,
                bf16=torch.cuda.is_available(),
                output_dir=folder,
                remove_printer_callback=True,
                disable_tqdm=True,
                save_strategy="no",
                seed=7,
            )
        return model

    def predict(self, windows: Sequence[Window]) -> list[Array]:
        """Forecast windows of equal horizon together."""
        out: list[Array] = [np.empty(0, np.float32)] * len(windows)
        for horizon in sorted({w.horizon for w in windows}):
            index = [i for i, w in enumerate(windows) if w.horizon == horizon]
            quantiles, _ = self.pipeline.predict_quantiles(
                [chronos_input(windows[i], covariates=self.covariates) for i in index],
                prediction_length=horizon,
                quantile_levels=[MEDIAN],
            )
            for i, values in zip(index, quantiles, strict=True):
                out[i] = values[0, :, 0].float().cpu().numpy()
        return out


class TimesFM25:
    """Google TimesFM 2.5; the series only, without covariates."""

    def __init__(self) -> None:
        import timesfm  # noqa: PLC0415 - optional dependency

        card = CARDS["timesfm25"]
        self.model = timesfm.TimesFM_2p5_200M_torch.from_pretrained(
            card.repository, revision=card.revision
        )
        self.model.compile(
            timesfm.ForecastConfig(
                max_context=CONTEXT,
                max_horizon=128,
                normalize_inputs=True,
                per_core_batch_size=64,
                use_continuous_quantile_head=True,
                infer_is_positive=True,
                fix_quantile_crossing=True,
            )
        )

    def predict(self, windows: Sequence[Window]) -> list[Array]:
        """Forecast every window up to the longest horizon and cut each one to size."""
        longest = max(w.horizon for w in windows)
        median_index = 5
        _, quantiles = self.model.forecast(horizon=longest, inputs=[w.context for w in windows])
        return [
            np.asarray(quantiles[i, : w.horizon, median_index], np.float32)
            for i, w in enumerate(windows)
        ]


class TiRex2:
    """NXAI TiRex-2 with weather and calendar covariates."""

    def __init__(self) -> None:
        from tirex2 import load_model  # noqa: PLC0415 - optional dependency

        self.model = load_model(_local_copy(CARDS["tirex2"]), device=_device())

    def predict(self, windows: Sequence[Window]) -> list[Array]:
        """Forecast windows of equal horizon together."""
        from tirex2 import TimeseriesType  # noqa: PLC0415 - optional dependency

        out: list[Array] = [np.empty(0, np.float32)] * len(windows)
        median_index = 4
        for horizon in sorted({w.horizon for w in windows}):
            index = [i for i, w in enumerate(windows) if w.horizon == horizon]
            batch = [
                TimeseriesType(
                    target=torch.from_numpy(windows[i].context.copy())[None],
                    past_covariates=None,
                    future_covariates=torch.from_numpy(
                        np.vstack([windows[i].past_covariates, windows[i].future_covariates]).T
                    ),
                )
                for i in index
            ]
            # The library compiles one layer, which needs Triton; that package has no Windows build.
            with torch.compiler.set_stance("force_eager"):
                paths = self.model.forecast(
                    batch,
                    prediction_length=horizon,
                    output_type="numpy",
                    batch_size=TIREX_BATCH,
                )
            for i, path in zip(index, paths, strict=True):
                out[i] = np.asarray(path[0, median_index], np.float32)
        return out
