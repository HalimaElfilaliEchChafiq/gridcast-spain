"""HTTP API of the forecasting service."""

from collections.abc import Awaitable, Callable
from datetime import date
from functools import lru_cache
from http import HTTPStatus
from pathlib import Path
from typing import Annotated

import numpy as np
import structlog
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from gridcast.serving import schemas as s
from gridcast.serving.repository import (
    NotPublishedError,
    Repository,
    open_repository,
    published_at,
)
from gridcast.serving.scenario import ScenarioEngine
from gridcast.settings import get_settings
from gridcast.zones import ZONES

log = structlog.get_logger()

EVENING_HOURS = range(18, 23)
CACHE_SECONDS = 300
COMPRESS_FROM_BYTES = 1000
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
}


def published_dir() -> Path:
    """Return the folder with the published forecasts."""
    return get_settings().data_dir / "app"


def repository() -> Repository:
    """Return the published forecasts, or a clear 503 when there are none yet."""
    try:
        return open_repository(published_dir())
    except FileNotFoundError as error:
        raise HTTPException(503, str(error)) from error


@lru_cache(maxsize=1)
def _engine(root: Path, _stamp: int) -> ScenarioEngine:
    return ScenarioEngine.load(root)


def scenario_engine() -> ScenarioEngine:
    """Return the shared scenario engine."""
    return _engine(published_dir(), published_at(published_dir()))


Repo = Annotated[Repository, Depends(repository)]
Engine = Annotated[ScenarioEngine, Depends(scenario_engine)]

app = FastAPI(
    title="GridCast Spain",
    version="1.0.0",
    description="Day-ahead electricity demand forecasts for every Spanish system.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
app.add_middleware(GZipMiddleware, minimum_size=COMPRESS_FROM_BYTES, compresslevel=5)


@app.middleware("http")
async def add_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Add security headers everywhere and short caching to read requests."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/docs"):
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
    if request.url.path.startswith("/api/"):
        readable = request.method == "GET" and response.status_code == HTTPStatus.OK
        live = request.url.path == "/api/health" or not readable
        policy = "no-store" if live else f"public, max-age={CACHE_SECONDS}"
        response.headers.setdefault("Cache-Control", policy)
    elif request.url.path.startswith("/assets/") and response.status_code == HTTPStatus.OK:
        # The name of a built file changes with its content.
        response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
    return response


@app.exception_handler(NotPublishedError)
async def not_published(_: Request, error: NotPublishedError) -> JSONResponse:
    """Answer 404 with the reason."""
    return JSONResponse({"detail": str(error)}, status_code=404)


def known_zone(zone: str) -> str:
    """Reject zone names that do not exist."""
    if zone not in ZONES:
        raise HTTPException(404, f"Unknown zone '{zone}'. Known zones: {', '.join(ZONES)}")
    return zone


ZoneKey = Annotated[str, Depends(known_zone)]


@app.get("/api/health")
def health(repo: Repo) -> dict[str, str]:
    """Report that the service has forecasts to serve."""
    return {"status": "ok", "newest_day": str(repo.span[1])}


@app.get("/api/zones")
def zones(repo: Repo) -> list[s.ZoneInfo]:
    """List the electricity systems."""
    return repo.zones()


@app.get("/api/overview")
def overview(repo: Repo, day: date | None = None) -> s.Overview:
    """Compare all zones on one day; the newest one by default."""
    return repo.overview(day or repo.span[1])


@app.get("/api/forecast/{zone}")
def forecast(zone: ZoneKey, repo: Repo, day: date | None = None) -> s.DayForecast:
    """Return one day-ahead forecast with its intervals."""
    return repo.day(zone, day or repo.span[1])


@app.get("/api/models")
def models(repo: Repo) -> list[str]:
    """List the models with stored backtest forecasts."""
    return repo.models()


@app.get("/api/leaderboard")
def leaderboard(repo: Repo) -> list[s.ModelScore]:
    """Return the scores of every model in every zone."""
    return repo.leaderboard()


@app.get("/api/backtest/{zone}")
def backtest(
    zone: ZoneKey,
    repo: Repo,
    model: Annotated[str, Query(max_length=40)] = "ensemble",
    start: date | None = None,
    end: date | None = None,
) -> s.Backtest:
    """Explain where one model is wrong."""
    first, last = repo.span
    return repo.backtest(zone, model, start or first, end or last)


@app.get("/api/quality/{zone}")
def quality(zone: ZoneKey, repo: Repo) -> s.Quality:
    """Return the completeness of the history of one zone."""
    return repo.zone_quality(zone)


@app.post("/api/scenario")
def scenario(request: s.ScenarioRequest, repo: Repo, engine: Engine) -> s.Scenario:
    """Answer a what-if question."""
    zone = known_zone(request.zone)
    table = repo.day_table(zone, request.day)
    ratio = engine.ratio(zone, request.day, request.temperature_change, holiday=request.holiday)
    if ratio is None:
        raise HTTPException(404, f"No scenario inputs for '{zone}' on {request.day}")
    base = table["q0.5"].to_numpy()
    changed = base * ratio
    evening = np.isin(table["hour"].to_numpy(), EVENING_HOURS)
    return s.Scenario(
        zone=zone,
        day=request.day,
        hours=table["ts"].to_list(),
        base=base.tolist(),
        changed=changed.tolist(),
        peak_change=float(changed.max() - base.max()),
        energy_change=float(changed.sum() / base.sum() - 1) * 100,
        evening_peak_change=float(changed[evening].max() - base[evening].max()),
    )


class Dashboard(StaticFiles):
    """The built dashboard; unknown paths open the app, which has its own router."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        """Return the file, or the app itself for the address of a page."""
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as error:
            is_page = "." not in path.rsplit("/", 1)[-1] and not path.startswith("api")
            if error.status_code != status.HTTP_404_NOT_FOUND or not is_page:
                raise
            return await super().get_response("index.html", scope)


def mount_dashboard(target: FastAPI, folder: Path) -> None:
    """Serve the built dashboard next to the API when it exists."""
    if (folder / "index.html").is_file():
        target.mount("/", Dashboard(directory=folder, html=True), name="dashboard")


mount_dashboard(app, get_settings().dashboard_dir)
