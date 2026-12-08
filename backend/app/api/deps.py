from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_sessionmaker


async def session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as s:
        yield s


Session = Annotated[AsyncSession, Depends(session)]


def enqueue_triage(ticket_id: str) -> None:
    from app.worker.tasks import triage_ticket

    triage_ticket.delay(ticket_id)  # pyright: ignore[reportFunctionMemberAccess]
