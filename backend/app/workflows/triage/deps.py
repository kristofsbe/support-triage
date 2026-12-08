"""Dependencies passed to every triage node, plus the in-memory implementations used by evals/tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from app.core.settings import Settings
from app.crm.base import CrmClient
from app.domain.decide import DecisionConfig
from app.kb.search import KbSearcher
from app.llm.gateway import LlmGateway, LlmResult
from app.mail.smtp import Mailer


class TicketSink(Protocol):
    """Where nodes write ticket state, audit rows and live events."""

    async def update_ticket(self, ticket_id: UUID, **fields: Any) -> None: ...

    async def record_ai_call(self, ticket_id: UUID, node: str, result: LlmResult[Any]) -> None: ...

    async def open_local_tickets(
        self, contact_id: str, before: datetime, days: int, exclude: UUID
    ) -> list[str]: ...

    async def publish(self, event: str, ticket_id: UUID, data: dict[str, Any] | None = None) -> None: ...


@dataclass
class MemorySink:
    tickets: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    ai_calls: list[tuple[UUID, str, LlmResult[Any]]] = field(default_factory=list)
    events: list[tuple[str, UUID, dict[str, Any]]] = field(default_factory=list)

    async def update_ticket(self, ticket_id: UUID, **fields: Any) -> None:
        self.tickets.setdefault(ticket_id, {}).update(fields)

    async def record_ai_call(self, ticket_id: UUID, node: str, result: LlmResult[Any]) -> None:
        self.ai_calls.append((ticket_id, node, result))

    async def open_local_tickets(
        self, contact_id: str, before: datetime, days: int, exclude: UUID
    ) -> list[str]:
        return []

    async def publish(self, event: str, ticket_id: UUID, data: dict[str, Any] | None = None) -> None:
        self.events.append((event, ticket_id, data or {}))


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class TriageDeps:
    settings: Settings
    crm: CrmClient
    kb: KbSearcher
    llm: LlmGateway
    mailer: Mailer
    sink: TicketSink
    decision: DecisionConfig
    clock: Callable[[], datetime] = _utcnow
    classify_model: str | None = None
    reply_model: str | None = None
    skip_draft: bool = False  # rules-only eval setup
