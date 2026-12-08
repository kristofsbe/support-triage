# support-triage — common commands. `just` lists them.
set dotenv-load := false
export COMPOSE_IGNORE_ORPHANS := "true"

obs := "-f docker-compose.yml -f docker-compose.observability.yml"
py := "uv run --project backend"

default:
    @just --list

# --- setup -------------------------------------------------------------------------------

# Create .env from .env.example and merge keys from ~/.config/ai-demos/.env (never printed)
env:
    @test -f .env || cp .env.example .env
    @{{py}} python -m app.cli env ~/.config/ai-demos/.env .env

# Check keys, services, seed, cassettes and eval setup
doctor:
    @{{py}} python -m app.cli doctor

# --- stack -------------------------------------------------------------------------------

# Whole app stack in Docker (api, worker, beat, web + Postgres, Redis, Mailpit)
up:
    docker compose up -d --build
    @echo "web http://localhost:3100 · api http://localhost:8100/docs · mailpit http://localhost:8125"

# Only Postgres, Redis and Mailpit (for local dev with `just dev-*`)
up-infra:
    docker compose up -d postgres redis mailpit

# Self-hosted Langfuse on http://localhost:3101 (admin@calora.example / calora-local-admin)
up-obs:
    docker compose {{obs}} up -d langfuse-web langfuse-worker

down:
    docker compose {{obs}} down

logs service="worker":
    docker compose logs -f {{service}}

migrate:
    cd backend && uv run alembic upgrade head

# Load the CRM seed and embed the knowledge base (idempotent)
seed:
    @if docker compose ps --status running api 2>/dev/null | grep -q api; then \
        docker compose exec -T api python -m app.cli seed; \
    else \
        cd backend && uv run alembic upgrade head && uv run python -m app.cli seed; \
    fi

# Delete all tickets/events/cases (keeps CRM + KB)
reset:
    cd backend && uv run python -m app.cli reset

# Play the 20-email demo script (one every 2 s)
play-demo:
    cd backend && uv run python -m app.cli play-demo

dev-api:
    cd backend && uv run uvicorn app.api.main:app --reload --port 8100

dev-worker:
    cd backend && uv run celery -A app.worker.celery_app worker -l INFO -c 4 -Q triage,celery

dev-beat:
    cd backend && uv run celery -A app.worker.celery_app beat -l INFO --schedule=/tmp/celerybeat-schedule

dev-web:
    cd web && pnpm dev

# The Docker API image has its own copy of evals/, so editing runs the API locally (LABEL_EDITING=true) and
# writes evals/dataset/ in this repo. Ctrl-C restores the Docker api container.

# Label review screen at http://localhost:3100/labels (editable; Ctrl-C to stop)
labels:
    #!/usr/bin/env bash
    set -euo pipefail
    restore() { docker compose start api >/dev/null 2>&1 && echo "Docker api container restarted"; }
    if docker compose ps --status running api 2>/dev/null | grep -q api; then
        docker compose stop api
        trap restore EXIT
    fi
    echo "Label review: http://localhost:3100/labels  (API on :8100 with LABEL_EDITING=true; Ctrl-C to stop)"
    cd backend && LABEL_EDITING=true uv run alembic upgrade head && LABEL_EDITING=true uv run uvicorn app.api.main:app --port 8100

# --- quality -----------------------------------------------------------------------------

test:
    cd backend && uv run pytest -q

# Integration tests against the running Compose services (Postgres, Redis, Mailpit)
test-int:
    cd backend && uv run pytest -q -m integration tests/integration

test-web:
    cd web && pnpm test

e2e:
    cd web && pnpm e2e

lint:
    cd backend && uv run ruff check . && uv run ruff format --check .
    cd backend && uv run pyright
    cd web && pnpm lint && pnpm typecheck

fmt:
    cd backend && uv run ruff format . && uv run ruff check --fix .
    cd web && pnpm format

gen-api:
    cd web && pnpm gen:api

gitleaks:
    gitleaks git --redact --no-banner .

# --- LLM, cassettes and evals ------------------------------------------------------------

# Rebuild cassettes/synthetic from the hand-written fixtures (no key needed)
synth-cassettes:
    {{py}} python -m app.cli synth-cassettes

# Record real cassettes (needs ANTHROPIC_API_KEY): default setup on the eval set + the demo script
record mode="record":
    {{py}} python -m app.evals.run --setup default --mode {{mode}}
    {{py}} python -m app.evals.run --setup default --dataset demo --mode {{mode}} --no-judge

# One eval setup: just eval default | sonnet | haiku | openrouter-openai | openrouter-gemini | rules
eval setup="default" mode="record":
    {{py}} python -m app.evals.run --setup {{setup}} --mode {{mode}}

# Smoke subset (12 emails), replay/fake, no key needed — what CI runs
eval-smoke:
    {{py}} python -m app.evals.run --setup default --subset smoke --mode replay --lexical --no-judge --out-dir /tmp/support-triage-evals --fail-on-safety-miss

# Every setup in sequence (record mode: only missing cassettes cost money; re-runs are free)
eval-all mode="record":
    {{py}} python -m app.evals.run --setup all --mode {{mode}}

# Screenshots + README GIF with Playwright (stack must be up, demo mode on)
media:
    cd backend && uv run python -m app.cli reset
    cd web && pnpm media
