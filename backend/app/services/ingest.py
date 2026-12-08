"""Ingest an inbound email: one event and one ticket per Message-ID (BR1, BR9)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tables import InboundEventRow, TicketRow
from app.domain.models import InboundEmail


@dataclass(frozen=True)
class IngestResult:
    ticket_id: UUID
    created: bool
    status: str


def normalise_message_id(mid: str) -> str:
    m = mid.strip()
    return m if m.startswith("<") else f"<{m}>"


async def ingest_email(session: AsyncSession, email: InboundEmail, source: str = "api") -> IngestResult:
    mid = normalise_message_id(email.message_id)
    payload = email.model_dump(mode="json") | {"message_id": mid}
    ev_id = (
        await session.execute(
            insert(InboundEventRow)
            .values(message_id=mid, source=source, payload=payload, received_at=email.received_at)
            .on_conflict_do_nothing(index_elements=[InboundEventRow.message_id])
            .returning(InboundEventRow.id)
        )
    ).scalar_one_or_none()
    if ev_id is None:
        existing = (await session.execute(select(TicketRow).where(TicketRow.message_id == mid))).scalar_one()
        return IngestResult(existing.id, created=False, status=existing.status)
    t = TicketRow(
        event_id=ev_id,
        message_id=mid,
        from_email=email.from_email.strip().lower(),
        from_name=email.from_name,
        subject=email.subject,
        body=email.body,
        attachments=[a.model_dump() for a in email.attachments],
        received_at=email.received_at,
        status="processing",
    )
    session.add(t)
    await session.commit()
    return IngestResult(t.id, created=True, status=t.status)
