"""Integration fixtures: a separate `triage_test` database on the Compose Postgres, a dedicated Celery
queue (so a dev worker on the same Redis never steals test tasks), the API in-process (ASGI), and real
Celery worker subprocesses that tests can kill."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import pytest

BACKEND = Path(__file__).resolve().parents[2]
ADMIN_DSN = os.environ.get("TEST_PG_ADMIN_DSN", "postgresql://triage:triage@localhost:5441/postgres")
TEST_DB = "triage_test"
QUEUE = f"triage-test-{os.getpid()}"
CASSETTES = Path(f"/tmp/support-triage-it-cassettes-{os.getpid()}")

TEST_ENV = {
    "DATABASE_URL": f"postgresql+asyncpg://triage:triage@localhost:5441/{TEST_DB}",
    "REDIS_URL": "redis://localhost:6391/0",
    "CELERY_QUEUE": QUEUE,
    "BROKER_VISIBILITY_TIMEOUT": "5",
    "BROKER_RESTORE_INTERVAL": "1",
    "BROKER_RESTORE_THROTTLE": "1",
    "LLM_MODE": "replay",  # the worker only replays cassettes that each test pre-records (no network)
    "CASSETTE_DIR": str(CASSETTES),
    "DEMO_MODE": "true",
    "SMTP_HOST": "localhost",
    "SMTP_PORT": "1125",
    "MAILPIT_API_URL": "http://localhost:8125",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
    "LOG_JSON": "false",
    "PYDANTIC_AI_NO_BANNER": "1",
}
os.environ.update(TEST_ENV)

from app.core.settings import get_settings  # noqa: E402

get_settings.cache_clear()


def _run(cmd: list[str], env: dict[str, str] | None = None) -> None:
    subprocess.run(cmd, cwd=BACKEND, env={**os.environ, **(env or {})}, check=True, capture_output=True)


@pytest.fixture(scope="session")
def test_database() -> str:
    async def create() -> None:
        conn = await asyncpg.connect(ADMIN_DSN)
        try:
            exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB)
            if not exists:
                await conn.execute(f'CREATE DATABASE "{TEST_DB}"')
        finally:
            await conn.close()

    asyncio.run(create())
    _run(["uv", "run", "alembic", "upgrade", "head"])
    _run(["uv", "run", "python", "-m", "app.cli", "seed"])
    return TEST_ENV["DATABASE_URL"]


class Worker:
    def __init__(self, extra_env: dict[str, str] | None = None) -> None:
        env = {**os.environ, **TEST_ENV, **(extra_env or {})}
        self.log = Path(f"/tmp/support-triage-worker-{uuid.uuid4().hex[:6]}.log")
        self.proc = subprocess.Popen(
            [
                "uv",
                "run",
                "celery",
                "-A",
                "app.worker.celery_app",
                "worker",
                "-l",
                "INFO",
                "-c",
                "1",
                "-Q",
                QUEUE,
                "--without-gossip",
                "--without-mingle",
                "-n",
                f"test-{uuid.uuid4().hex[:6]}@%h",
            ],
            cwd=BACKEND,
            env=env,
            stdout=self.log.open("w"),
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        deadline = time.time() + 30
        while time.time() < deadline:
            if "ready" in self.log.read_text(errors="ignore"):
                return
            if self.proc.poll() is not None:
                raise RuntimeError(f"worker exited early: {self.log.read_text()[-2000:]}")
            time.sleep(0.3)
        raise RuntimeError("worker did not start")

    def alive(self) -> bool:
        return self.proc.poll() is None

    def stop(self) -> None:
        if self.alive():
            os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)


@pytest.fixture
def worker_factory(test_database: str) -> Iterator[Any]:
    workers: list[Worker] = []

    def make(extra_env: dict[str, str] | None = None) -> Worker:
        w = Worker(extra_env)
        workers.append(w)
        return w

    yield make
    for w in workers:
        w.stop()


@pytest.fixture
async def api(test_database: str) -> AsyncIterator[httpx.AsyncClient]:
    from app.api.main import create_app
    from app.core.db import dispose_engine

    await dispose_engine()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
    await dispose_engine()


@pytest.fixture
async def db(test_database: str) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(TEST_ENV["DATABASE_URL"].replace("+asyncpg", ""))
    yield conn
    await conn.close()


async def wait_for(fn: Any, timeout: float = 45.0, interval: float = 0.5) -> Any:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = await fn()
        if last:
            return last
        await asyncio.sleep(interval)
    raise AssertionError(f"condition not met within {timeout}s (last={last!r})")


async def mailpit_count(token: str) -> int:
    async with httpx.AsyncClient(base_url=TEST_ENV["MAILPIT_API_URL"]) as c:
        r = await c.get("/api/v1/search", params={"query": token})
        r.raise_for_status()
        return int(r.json()["messages_count"])


def email(
    token: str, *, subject: str, body: str, from_email: str = "jan.peeters@inbox.example", **extra: Any
) -> dict[str, Any]:
    return {
        "message_id": f"<{token}@inbox.example>",
        "from_email": from_email,
        "from_name": "Jan Peeters",
        "subject": f"{subject} {token}",
        "body": body,
        "received_at": "2026-12-08T09:00:00+01:00",
        **extra,
    }


@pytest.fixture(autouse=True)
async def clean_tickets(test_database: str) -> None:
    """Each test starts with no tickets (test database only), so gates like repeat-contact are deterministic."""
    conn = await asyncpg.connect(TEST_ENV["DATABASE_URL"].replace("+asyncpg", ""))
    try:
        await conn.execute(
            "TRUNCATE ticket_steps, ai_calls, human_actions, outbound_emails, tickets, inbound_events, crm_cases RESTART IDENTITY CASCADE"
        )
    finally:
        await conn.close()


async def prerecord(email_payload: dict[str, Any], script: dict[str, dict[str, Any]] | None = None) -> None:
    """Record the cassettes a worker will replay for this email: run the same triage workflow in-process with
    the scripted (offline) gateway in record mode. Keys are computed exactly as in production."""
    from uuid import uuid4

    from pydantic import SecretStr

    from app.core.settings import Settings
    from app.crm.jsonfile import JsonCrm
    from app.engine import MemoryStepStore, TaskContext, Workflow
    from app.llm.cassettes import CassetteStore
    from app.mail.smtp import MemoryMailer
    from app.triage.deps import MemorySink, TriageDeps
    from app.triage.schema import TRIAGE_SCHEMA
    from tests.fakes import MemoryKbSearch, ScriptedGateway

    settings = Settings(  # type: ignore[call-arg]
        llm_mode="record",
        cassette_dir=CASSETTES,
        demo_mode=True,
        typesafe_api_key=SecretStr("unused"),
        _env_file=None,
    )
    mid = email_payload["message_id"]
    gw = ScriptedGateway(settings, mode="record", store=CassetteStore(CASSETTES), script={mid: script or {}})
    deps = TriageDeps(
        settings=settings,
        crm=JsonCrm(),
        kb=MemoryKbSearch(),
        llm=gw,
        mailer=MemoryMailer(),
        sink=MemorySink(),
    )
    payload = {
        "ticket_id": str(uuid4()),
        "message_id": mid,
        "from_email": email_payload["from_email"].lower(),
        "from_name": email_payload.get("from_name"),
        "subject": email_payload.get("subject", ""),
        "body": email_payload.get("body", ""),
        "attachments": email_payload.get("attachments", []),
        "headers": email_payload.get("headers", {}),
        "received_at": email_payload["received_at"],
    }
    await Workflow(TRIAGE_SCHEMA, MemoryStepStore()).run(
        TaskContext(run_id=payload["ticket_id"], payload=payload), deps
    )
