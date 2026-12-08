"""SLA escalation (BR8): review items untouched past their window get priority +1 and a flag."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import Settings
from app.core.tables import TicketRow
from app.domain.models import Priority, bump_priority
from app.domain.policy import sla_seconds

REVIEW_STATUSES = ("awaiting_review", "escalated")


async def sla_sweep(session: AsyncSession, settings: Settings, now: datetime) -> list[str]:
    rows = (
        (
            await session.execute(
                select(TicketRow)
                .where(
                    TicketRow.status.in_(REVIEW_STATUSES),
                    TicketRow.sla_due_at.is_not(None),
                    TicketRow.sla_due_at <= now,
                )
                .with_for_update(skip_locked=True)
            )
        )
        .scalars()
        .all()
    )
    escalated: list[str] = []
    for t in rows:
        new_priority = bump_priority(Priority(t.priority or "normal"))
        t.priority = new_priority.value
        t.escalated = True
        t.escalation_level = (t.escalation_level or 0) + 1
        t.escalated_at = now
        window = sla_seconds(new_priority, demo_mode=settings.demo_mode)
        t.sla_due_at = now + timedelta(seconds=window)
        escalated.append(str(t.id))
    await session.commit()
    return escalated
