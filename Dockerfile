# syntax=docker/dockerfile:1

# The web pages. Node is only needed to build them, so it isn't in the final image.
FROM node:22-slim AS web
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first: this layer is cached until pyproject.toml or uv.lock changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# Then the project itself.
COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev

# What the web app shows: its pages, the setups to compare, and the eval results.
COPY configs ./configs
COPY evals/scoreboard.json ./evals/
COPY --from=web /web/out ./web/out

# Don't run as root.
RUN useradd --create-home appuser && mkdir -p /app/data && chown -R appuser /app/data
USER appuser

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1
CMD ["uvicorn", "applypilot.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
