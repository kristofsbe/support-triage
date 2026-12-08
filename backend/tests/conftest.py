from __future__ import annotations

import os
from datetime import datetime
from uuid import uuid4

import pytest

os.environ.setdefault("LLM_MODE", "fake")
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from app.core.settings import Settings
from app.crm.jsonfile import JsonCrm
from app.domain.decide import DecisionConfig
from app.kb.search import MemoryKbSearch
from app.llm.gateway import FixtureBook, LlmGateway
from app.mail.smtp import MemoryMailer
from app.workflows.triage.deps import MemorySink, TriageDeps


@pytest.fixture(scope="session")
def kb() -> MemoryKbSearch:
    return MemoryKbSearch(use_vectors=False)


@pytest.fixture(scope="session")
def crm() -> JsonCrm:
    return JsonCrm()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        llm_mode="fake", cassette_dir=tmp_path / "cassettes", anthropic_api_key=None, _env_file=None
    )  # type: ignore[call-arg]


@pytest.fixture
def deps(settings, kb, crm) -> TriageDeps:
    return TriageDeps(
        settings=settings,
        crm=crm,
        kb=kb,
        llm=LlmGateway(settings, mode="fake", fixtures=FixtureBook()),
        mailer=MemoryMailer(),
        sink=MemorySink(),
        decision=DecisionConfig(),
    )


def make_payload(
    *,
    body: str,
    subject: str = "Vraag",
    from_email: str = "someone@inbox.example",
    from_name: str | None = "Someone",
    received_at: str = "2026-12-04T09:00:00+01:00",
    attachments: list[dict] | None = None,
    headers: dict | None = None,
    message_id: str | None = None,
) -> dict:
    return {
        "ticket_id": str(uuid4()),
        "message_id": message_id or f"<{uuid4()}@inbox.example>",
        "from_email": from_email,
        "from_name": from_name,
        "subject": subject,
        "body": body,
        "attachments": attachments or [],
        "headers": headers or {},
        "received_at": received_at,
    }


def dt(s: str) -> datetime:
    return datetime.fromisoformat(s)
