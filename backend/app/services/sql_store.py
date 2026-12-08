"""Postgres-backed StepStore and TicketSink used by the worker."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.core.tables import AiCallRow, TicketRow, TicketStepRow
from app.domain.models import TicketStatus
from app.engine.workflow import StepRecord
from app.llm.gateway import LlmResult
from app.services.events import publish_event

log = get_logger(__name__)

OPEN_STATUSES = ("processing", "awaiting_review", "escalated")


class SqlStepStore:
    def __init__(self, sm: async_sessionmaker[AsyncSession]) -> None:
        self.sm = sm

    async def load(self, run_id: str) -> dict[str, StepRecord]:
        async with self.sm() as s:
            rows = (
                await s.execute(select(TicketStepRow).where(TicketStepRow.ticket_id == UUID(run_id)))
            ).scalars()
            return {
                r.node: StepRecord(
                    node=r.node,
                    status=r.status,  # type: ignore[arg-type]
                    output=r.output,
                    seq=r.seq,
                    input_hash=r.input_hash,
                    latency_ms=r.latency_ms,
                    cost_usd=r.cost_usd,
                    input_tokens=r.input_tokens,
                    output_tokens=r.output_tokens,
                    attempts=r.attempts,
                    error=r.error,
                    started_at=r.started_at,
                    finished_at=r.finished_at,
                )
                for r in rows
            }

    async def save(self, run_id: str, record: StepRecord) -> None:
        values: dict[str, Any] = {
            "ticket_id": UUID(run_id),
            "node": record.node,
            "seq": record.seq,
            "status": record.status,
            "input_hash": record.input_hash,
            "output": record.output,
            "latency_ms": record.latency_ms,
            "cost_usd": record.cost_usd,
            "input_tokens": record.input_tokens,
            "output_tokens": record.output_tokens,
            "attempts": record.attempts,
            "error": record.error,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
        }
        update_cols = {k: v for k, v in values.items() if k not in ("ticket_id", "node")}
        async with self.sm() as s:
            await s.execute(
                insert(TicketStepRow)
                .values(**values)
                .on_conflict_do_update(constraint="uq_ticket_steps_ticket_node", set_=update_cols)
            )
            if record.status == "completed" and record.cost_usd:
                await s.execute(
                    update(TicketRow)
                    .where(TicketRow.id == UUID(run_id))
                    .values(cost_usd=TicketRow.cost_usd + record.cost_usd)
                )
            await s.commit()
        await publish_event(
            "ticket.step", {"ticket_id": run_id, "node": record.node, "status": record.status}
        )

    async def delete(self, run_id: str, nodes: set[str]) -> None:
        async with self.sm() as s:
            await s.execute(
                delete(TicketStepRow).where(
                    TicketStepRow.ticket_id == UUID(run_id), TicketStepRow.node.in_(nodes)
                )
            )
            await s.commit()


class SqlSink:
    def __init__(self, sm: async_sessionmaker[AsyncSession], trace_id: str | None = None) -> None:
        self.sm = sm
        self.trace_id = trace_id

    async def update_ticket(self, ticket_id: UUID, **fields: Any) -> None:
        async with self.sm() as s:
            await s.execute(update(TicketRow).where(TicketRow.id == ticket_id).values(**fields))
            await s.commit()

    async def record_ai_call(self, ticket_id: UUID, node: str, result: LlmResult[Any]) -> None:
        async with self.sm() as s:
            s.add(
                AiCallRow(
                    ticket_id=ticket_id,
                    node=node,
                    mode=result.source,
                    model=result.model,
                    prompt_name=result.prompt_name,
                    prompt_version=result.prompt_version,
                    input_hash=result.input_hash,
                    output=result.output.model_dump(mode="json"),
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    cost_usd=result.cost_usd,
                    latency_ms=result.latency_ms,
                    attempts=result.attempts,
                    trace_id=self.trace_id,
                )
            )
            await s.commit()

    async def open_local_tickets(
        self, contact_id: str, before: datetime, days: int, exclude: UUID
    ) -> list[str]:
        async with self.sm() as s:
            rows = (
                await s.execute(
                    select(TicketRow.number).where(
                        TicketRow.contact_id == contact_id,
                        TicketRow.id != exclude,
                        TicketRow.status.in_(("processing", "awaiting_review", "escalated", "failed")),
                        TicketRow.received_at >= before - timedelta(days=days),
                        TicketRow.received_at <= before,
                    )
                )
            ).scalars()
            return [f"T-{n}" for n in rows]

    async def publish(self, event: str, ticket_id: UUID, data: dict[str, Any] | None = None) -> None:
        await publish_event(event, {"ticket_id": str(ticket_id), **(data or {})})

    async def set_status(
        self, ticket_id: UUID, status: TicketStatus, reason: str | None = None, **fields: Any
    ) -> None:
        await self.update_ticket(ticket_id, status=status.value, **fields)
        await self.publish(f"ticket.{status.value}", ticket_id, {"reason": reason} if reason else {})


async def count_tickets(sm: async_sessionmaker[AsyncSession]) -> int:
    async with sm() as s:
        return int((await s.execute(select(func.count()).select_from(TicketRow))).scalar_one())
