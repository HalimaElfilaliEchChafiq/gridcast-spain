# syntax=docker/dockerfile:1.10
# One image for every service: the API with the dashboard, the data job and the scheduler.

FROM node:24-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6 AS web
WORKDIR /web
RUN npm install --global pnpm@11.13.1
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM ghcr.io/astral-sh/uv:0.13.7-python3.12-trixie-slim@sha256:d4a752dd52f42e0c508bb0b6a912f15922bb32e42f66af30671c3fdc0d759f21 AS python
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-default-groups --no-install-project
COPY src/ src/
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-default-groups --no-editable

FROM python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS runtime
RUN apt-get update \
  && apt-get install --yes --no-install-recommends libgomp1 \
  && rm -rf /var/lib/apt/lists/* \
  && useradd --create-home --uid 10001 gridcast \
  && install --directory --owner=gridcast /data
WORKDIR /app
COPY --from=python /app/.venv /app/.venv
COPY --from=web /web/dist /app/dashboard
ENV PATH=/app/.venv/bin:$PATH \
  PYTHONUNBUFFERED=1 \
  GRIDCAST_DATA_DIR=/data \
  GRIDCAST_DASHBOARD_DIR=/app/dashboard
USER 10001
EXPOSE 8410
HEALTHCHECK --interval=10s --timeout=4s --start-period=20s --retries=6 \
  CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8410/api/health', timeout=3)"]
CMD ["gridcast", "serve", "--host", "0.0.0.0"]
