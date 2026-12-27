"""Compare the processor with the graphics card on the same work.

Run it in the training environment: ``.venv-train/Scripts/python.exe scripts/bench_hardware.py``.
Every measurement runs in a fresh process, and the first use of a model is not counted.
"""

import json
import os
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

DAY = date(2026, 7, 6)
STEPS = 150
WARM_UP_STEPS = 5
DAYS = 28


def measure(name: str) -> dict[str, float]:
    """Return the seconds one task takes on the hardware this process can see."""
    import torch  # noqa: PLC0415 - only the measuring process loads PyTorch

    from gridcast.backtest.sequence_run import load_series  # noqa: PLC0415
    from gridcast.models.foundation import Chronos2  # noqa: PLC0415
    from gridcast.models.neural import NeuralModel  # noqa: PLC0415
    from gridcast.models.sequence import window  # noqa: PLC0415
    from gridcast.timeutil import date_range  # noqa: PLC0415

    end = DAY + timedelta(days=DAYS)
    if os.environ.get("CUDA_VISIBLE_DEVICES") != "-1" and not torch.cuda.is_available():
        sys.exit("No NVIDIA card can be used, so there is nothing to compare.")
    series = load_series(Path("data"), end)
    if name == "chronos2":
        model = Chronos2()
        windows = [window(s, day, 1024) for s in series for day in date_range(DAY, end)]
        model.predict(windows[:4])
        began = time.perf_counter()
        model.predict(windows)
    else:
        # A processor without 16-bit arithmetic has to emulate it, so it works with 32 bits.
        options = {} if torch.cuda.is_available() else {"precision": "32-true"}
        NeuralModel(name, max_steps=WARM_UP_STEPS, overrides=options).fit(series, DAY)
        began = time.perf_counter()
        NeuralModel(name, max_steps=STEPS, overrides=options).fit(series, DAY)
    seconds = time.perf_counter() - began
    memory = torch.cuda.max_memory_allocated() / 2**30 if torch.cuda.is_available() else 0.0
    return {"seconds": round(seconds, 1), "video_memory_gb": round(memory, 1)}


def main() -> None:
    """Measure every task on both kinds of hardware and print one line each."""
    names = sys.argv[1:] or ["chronos2", "nhits", "tft"]
    for name in names:
        for hardware, visible in (("card", None), ("processor", "-1")):
            environment = dict(os.environ)
            if visible is not None:
                environment["CUDA_VISIBLE_DEVICES"] = visible
            answer = subprocess.run(  # noqa: S603 - runs this file again
                [sys.executable, __file__, "--measure", name],
                env=environment, stdout=subprocess.PIPE, text=True, check=True,
            )  # fmt: skip
            result = json.loads(answer.stdout.strip().splitlines()[-1])
            print(f"{name:10} {hardware:10} {result['seconds']:8.1f} s", end="")
            print(f"  {result['video_memory_gb']} GB of video memory" if visible is None else "")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--measure"]:
        print(json.dumps(measure(sys.argv[2])))
    else:
        main()
