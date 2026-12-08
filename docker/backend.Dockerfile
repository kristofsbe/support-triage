# Backend image: API, Celery worker and beat (same image, different commands).
FROM python:3.13-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH PYDANTIC_AI_NO_BANNER=1
WORKDIR /srv/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev
# Data, prompts' companions and cassettes live next to the backend (REPO_ROOT = /srv)
COPY data/ /srv/data/
COPY evals/ /srv/evals/
COPY cassettes/ /srv/cassettes/
RUN useradd --create-home --uid 1000 app && mkdir -p /cache/fastembed && chown -R app /cache /srv
USER app
EXPOSE 8100
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8100"]
