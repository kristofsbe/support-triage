"""Runs the triage workflow for one ticket against Postgres (used by the Celery tasks)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.core.settings import Settings, get_settings
from app.core.tables import InboundEventRow, TicketRow
from app.core.tracing import flush, span, trace_id_for
from app.crm.base import CrmClient
from app.crm.memory import MemoryCrm
from app.kb.search import PgKbSearch
from app.llm.gateway import LlmGateway
from app.mail.smtp import SmtpMailer
from app.services.settings_store import load_triage_settings, to_decision_config
from app.services.sql_store import SqlSink, SqlStepStore
from app.workflow.engine import StepRecord, TaskContext, Workflow, WorkflowResult
from app.workflows.triage.deps import TriageDeps
from app.workflows.triage.schema import TRIAGE_SCHEMA

log = get_logger(__name__)


class TicketLocked(Exception):
    """Another worker is running this ticket right now."""


class CrashingStepStore(SqlStepStore):
    """Fault injection for the crash-recovery integration test (CRASH_AFTER_NODE). After the named node is
    persisted, the whole worker (pool child and parent) is SIGKILLed — once, guarded by a marker file."""

    def __init__(self, sm: async_sessionmaker[AsyncSession], node: str) -> None:
        super().__init__(sm)
        self.node = node

    async def save(self, run_id: str, record: StepRecord) -> None:
        await super().save(run_id, record)
        import os
        import signal
        from pathlib import Path

        marker = Path(f"/tmp/support-triage-crash-{run_id}")  # noqa: S108 - test-only fault injection
        if record.node == self.node and record.status == "completed" and not marker.exists():  # noqa: ASYNC240
            marker.write_text("crashed")  # noqa: ASYNC240
            log.warning("fault_injection.crash", node=self.node, run_id=run_id)
            os.kill(os.getppid(), signal.SIGKILL)
            os._exit(137)


def make_crm(settings: Settings, sm: async_sessionmaker[AsyncSession]) -> CrmClient:
    if settings.crm_backend == "salesforce":
        from app.crm.salesforce import SalesforceCrm  # pyright: ignore[reportMissingImports]

        return SalesforceCrm(settings)  # type: ignore[no-any-return]
    if settings.crm_backend == "dataverse":
        from app.crm.dataverse import DataverseCrm  # pyright: ignore[reportMissingImports]

        return DataverseCrm(settings)  # type: ignore[no-any-return]
    return MemoryCrm(sm)


@dataclass
class RunOutcome:
    ticket_id: str
    result: WorkflowResult
    latency_ms: int


def payload_for(t: TicketRow) -> dict[str, Any]:
    return {
        "ticket_id": str(t.id),
        "message_id": t.message_id,
        "from_email": t.from_email,
        "from_name": t.from_name,
        "subject": t.subject,
        "body": t.body,
        "attachments": t.attachments or [],
        "headers": {},
        "received_at": t.received_at.isoformat(),
    }


def context_for(t: TicketRow, event_payload: dict[str, Any]) -> TaskContext:
    """The workflow context for one run of a ticket.

    Besides the email, it carries what humans changed since the last run: the pending review decision,
    the agent's category/priority reassignment (which must reach the CRM case), and whether the ticket
    is already parked (so a re-run doesn't reset its SLA deadline)."""
    payload = payload_for(t)
    payload["headers"] = event_payload.get("headers", {})
    payload["html"] = event_payload.get("html")
    meta: dict[str, Any] = {
        "overrides": {k: v for k, v in (("category", t.category), ("priority", t.priority)) if v},
        "already_parked": t.status in ("awaiting_review", "escalated"),
    }
    if t.pending_decision:
        meta["human_decision"] = t.pending_decision
    return TaskContext(run_id=str(t.id), payload=payload, meta=meta)


async def run_ticket(engine: AsyncEngine, ticket_id: str, *, gateway: LlmGateway | None = None) -> RunOutcome:
    settings = get_settings()
    sm = async_sessionmaker(engine, expire_on_commit=False)
    tid = UUID(ticket_id)
    async with engine.connect() as lock_conn:
        got = (
            await lock_conn.execute(text("SELECT pg_try_advisory_lock(hashtext(:k))"), {"k": ticket_id})
        ).scalar()
        if not got:
            raise TicketLocked(ticket_id)
        try:
            async with sm() as s:
                t = (await s.execute(select(TicketRow).where(TicketRow.id == tid))).scalar_one()
                ev = (
                    await s.execute(select(InboundEventRow).where(InboundEventRow.id == t.event_id))
                ).scalar_one()
                tsettings = await load_triage_settings(s)
                ctx = context_for(t, ev.payload)
                decision = t.pending_decision
                trace_id = t.trace_id or trace_id_for(ticket_id)
                if t.trace_id is None:
                    t.trace_id = trace_id
                    await s.commit()
            deps = TriageDeps(
                settings=settings,
                crm=make_crm(settings, sm),
                kb=PgKbSearch(sm),
                llm=gateway or LlmGateway(settings),
                mailer=SmtpMailer(settings, sm),
                sink=SqlSink(sm, trace_id),
                decision=to_decision_config(tsettings),
            )
            store = (
                CrashingStepStore(sm, settings.crash_after_node)
                if settings.crash_after_node
                else SqlStepStore(sm)
            )
            wf = Workflow(
                TRIAGE_SCHEMA,
                store,
                span_factory=lambda name: span(name, trace_id=trace_id),
            )
            t0 = time.perf_counter()
            with span("triage" if not decision else "resume", trace_id=trace_id, ticket_id=ticket_id):
                result = await wf.run(ctx, deps)
            latency = int((time.perf_counter() - t0) * 1000)
            if decision and result.status == "completed":
                async with sm() as s:
                    await s.execute(
                        update(TicketRow).where(TicketRow.id == tid).values(pending_decision=None)
                    )
                    await s.commit()
            if not decision:
                async with sm() as s:
                    await s.execute(
                        update(TicketRow)
                        .where(TicketRow.id == tid, TicketRow.triage_latency_ms.is_(None))
                        .values(triage_latency_ms=latency)
                    )
                    await s.commit()
            log.info(
                "triage.done",
                ticket_id=ticket_id,
                status=result.status,
                path=result.path,
                executed=result.executed,
            )
            return RunOutcome(ticket_id, result, latency)
        finally:
            await lock_conn.execute(text("SELECT pg_advisory_unlock(hashtext(:k))"), {"k": ticket_id})
            await lock_conn.commit()
            flush()
