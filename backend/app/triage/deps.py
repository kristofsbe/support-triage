"""Dependencies passed to every triage node, plus the in-memory implementations used by evals/tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from app.core.settings import Settings
from app.crm.base import CrmClient
from app.domain.models import TicketStatus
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

    async def set_status(
        self, ticket_id: UUID, status: TicketStatus, reason: str | None = None, **fields: Any
    ) -> None:
        """Every status change goes through here: one update plus the matching `ticket.<status>` event."""
        ...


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

    async def set_status(
        self, ticket_id: UUID, status: TicketStatus, reason: str | None = None, **fields: Any
    ) -> None:
        await self.update_ticket(ticket_id, status=status.value, **fields)
        await self.publish(f"ticket.{status.value}", ticket_id, {"reason": reason} if reason else {})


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
    clock: Callable[[], datetime] = _utcnow
    classify_model: str | None = None
    reply_model: str | None = None
    skip_draft: bool = False  # rules-only eval setup
    use_jev: bool = True  # the Jev category check (skipped anyway without a TYPESAFE_API_KEY)
