# pyright: reportUntypedFunctionDecorator=false, reportFunctionMemberAccess=false
"""Celery tasks. Each task runs its async body in a fresh event loop with a NullPool engine."""

from __future__ import annotations

import asyncio
import json
import random
import smtplib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.db import make_engine
from app.core.logging import get_logger
from app.core.settings import REPO_ROOT, get_settings
from app.core.tables import InboundEventRow, TicketRow
from app.domain.policy import sla_seconds
from app.engine.workflow import StepFailed
from app.llm.gateway import PermanentLlmError, TransientLlmError
from app.services.runner import TicketLocked, run_ticket
from app.services.sql_store import SqlSink
from app.worker.celery_app import celery_app

log = get_logger(__name__)

TRANSIENT = (
    TransientLlmError,
    OperationalError,
    ConnectionError,
    TimeoutError,
    RedisError,
    smtplib.SMTPServerDisconnected,
    smtplib.SMTPConnectError,
)


def is_transient(exc: BaseException) -> bool:
    if isinstance(exc, smtplib.SMTPResponseException):
        return 400 <= exc.smtp_code < 500  # 421/451 greylisting etc.
    if isinstance(exc, DBAPIError) and exc.connection_invalidated:
        return True
    return isinstance(exc, TRANSIENT)


def backoff(retries: int) -> float:
    """Exponential backoff with jitter: ~5 s, 10 s, 20 s, 40 s, 80 s (capped at 300 s)."""
    return min(300.0, 5.0 * 2**retries) * random.uniform(0.8, 1.2)


def _run[T](fn: Callable[[AsyncEngine], Awaitable[T]]) -> T:
    async def main() -> T:
        engine = make_engine(pooled=False)
        try:
            return await fn(engine)
        finally:
            await engine.dispose()

    return asyncio.run(main())


def _unwrap(exc: BaseException) -> BaseException:
    return exc.cause if isinstance(exc, StepFailed) else exc


@celery_app.task(name="app.worker.tasks.ping")
def ping() -> str:
    return "pong"


@celery_app.task(bind=True, name="app.worker.tasks.triage_ticket", max_retries=6)
def triage_ticket(self: Any, ticket_id: str) -> dict[str, Any]:
    """Runs (or resumes) the triage workflow. Completed nodes are skipped, so redelivery is safe.

    Retries live here (NF3): transient errors retry with exponential backoff; a ticket another worker is
    running (advisory lock held) is retried quickly and never marked failed — the lock holder owns it."""
    try:
        out = _run(lambda engine: run_ticket(engine, ticket_id))
    except Exception as exc:
        cause = _unwrap(exc)
        if isinstance(cause, TicketLocked):
            raise self.retry(exc=cause, countdown=2 + random.random() * 2, max_retries=200) from cause
        if is_transient(cause):
            log.warning(
                "task.retry", ticket_id=ticket_id, error=repr(cause)[:300], retries=self.request.retries
            )
            if self.request.retries >= self.max_retries:
                _run(lambda engine: _mark_failed(engine, ticket_id, repr(cause)))
                raise
            raise self.retry(exc=cause, countdown=backoff(self.request.retries)) from cause
        log.error(
            "task.failed",
            ticket_id=ticket_id,
            error=repr(cause)[:500],
            permanent=isinstance(cause, PermanentLlmError),
        )
        _run(lambda engine: _mark_failed(engine, ticket_id, repr(cause)))
        raise
    return {"ticket_id": ticket_id, "status": out.result.status, "executed": out.result.executed}


async def _mark_failed(engine: AsyncEngine, ticket_id: str, error: str) -> None:
    """A permanently failed ticket lands in the review queue (status failed) instead of disappearing.
    A safety ticket keeps its escalated status: the template went out, a human must still act."""
    from uuid import UUID

    sm = async_sessionmaker(engine)
    async with sm() as s:
        t = (await s.execute(select(TicketRow).where(TicketRow.id == UUID(ticket_id)))).scalar_one_or_none()
        if t is None:
            return
        t.error = error[:2000]
        t.pending_decision = None
        if t.status != "escalated":
            t.status = "failed"
            t.sla_due_at = datetime.now(UTC) + timedelta(
                seconds=sla_seconds("urgent", demo_mode=get_settings().demo_mode)
            )
        await s.commit()
    await SqlSink(sm).publish("ticket.failed", UUID(ticket_id), {})


@celery_app.task(name="app.worker.tasks.recovery_sweep_task")
def recovery_sweep_task() -> list[str]:
    """Re-enqueue tickets that look stranded: still `processing` after a few minutes (e.g. the enqueue was
    lost after the ingest committed), or with a human decision that was never consumed. Safe to over-fire:
    completed nodes are skipped and the advisory lock prevents concurrent runs."""

    async def body(engine: AsyncEngine) -> list[str]:
        now = datetime.now(UTC)
        sm = async_sessionmaker(engine)
        async with sm() as s:
            rows = (
                await s.execute(
                    select(TicketRow.id).where(
                        (
                            (TicketRow.status == "processing")
                            & (TicketRow.updated_at < now - timedelta(minutes=3))
                        )
                        | (
                            TicketRow.pending_decision.is_not(None)
                            & TicketRow.status.in_(("awaiting_review", "escalated"))
                            & (TicketRow.updated_at < now - timedelta(minutes=2))
                        )
                    )
                )
            ).scalars()
            return [str(r) for r in rows]

    ids = _run(body)
    for tid in ids:
        triage_ticket.delay(tid)
    if ids:
        log.warning("recovery.requeued", count=len(ids))
    return ids


@celery_app.task(name="app.worker.tasks.sla_sweep_task")
def sla_sweep_task() -> list[str]:
    from app.services.events import publish_event
    from app.services.sla import sla_sweep

    async def body(engine: AsyncEngine) -> list[str]:
        sm = async_sessionmaker(engine, expire_on_commit=False)
        async with sm() as s:
            ids = await sla_sweep(s, get_settings(), datetime.now(UTC))
        for tid in ids:
            await publish_event("ticket.sla_escalated", {"ticket_id": tid})
        return ids

    ids = _run(body)
    if ids:
        log.info("sla.escalated", count=len(ids))
    return ids


@celery_app.task(name="app.worker.tasks.retention_task")
def retention_task() -> int:
    """BR12: delete closed/sent tickets (and their events) older than RETENTION_DAYS."""

    async def body(engine: AsyncEngine) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=get_settings().retention_days)
        sm = async_sessionmaker(engine)
        async with sm() as s:
            rows = (
                await s.execute(
                    select(TicketRow.id, TicketRow.event_id).where(
                        TicketRow.received_at < cutoff, TicketRow.status.in_(("closed", "sent", "auto_sent"))
                    )
                )
            ).all()
            if rows:
                await s.execute(delete(TicketRow).where(TicketRow.id.in_([r.id for r in rows])))
                await s.execute(
                    delete(InboundEventRow).where(InboundEventRow.id.in_([r.event_id for r in rows]))
                )
            await s.commit()
            return len(rows)

    return _run(body)


@celery_app.task(name="app.worker.tasks.ingest_demo_email")
def ingest_demo_email(raw: dict[str, Any]) -> str:
    from app.domain.models import InboundEmail
    from app.services.ingest import ingest_email

    async def body(engine: AsyncEngine) -> str:
        sm = async_sessionmaker(engine, expire_on_commit=False)
        async with sm() as s:
            res = await ingest_email(s, InboundEmail.model_validate(raw), source="demo")
        if res.created:
            from app.services.events import publish_event

            await publish_event("ticket.created", {"ticket_id": str(res.ticket_id)})
        if res.created or res.status == "processing":
            triage_ticket.delay(str(res.ticket_id))
        return str(res.ticket_id)

    return _run(body)


def load_demo_emails() -> list[dict[str, Any]]:
    path = REPO_ROOT / "data" / "demo_emails.jsonl"
    return [
        json.loads(line)["input"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def schedule_demo(interval_s: float = 2.0, run_tag: str | None = None) -> int:
    """Play the 20-email demo script: one email every `interval_s` seconds, dated 'now'."""
    emails = load_demo_emails()
    tag = run_tag or datetime.now(UTC).strftime("%H%M%S")
    for i, e in enumerate(emails):
        e = dict(e)
        e["received_at"] = (datetime.now(UTC) + timedelta(seconds=i * interval_s)).isoformat()
        mid = e["message_id"].strip("<>")
        e["message_id"] = f"<{tag}.{mid}>"
        e.setdefault("headers", {})["X-Demo-Fixture"] = f"<{mid}>"
        ingest_demo_email.apply_async(args=[e], countdown=i * interval_s)
    return len(emails)


@celery_app.task(name="app.worker.tasks.imap_poll_task")
def imap_poll_task() -> int:
    """Poll the support mailbox (only when IMAP_ENABLED=true). Ingest first, then flag as seen."""
    s = get_settings()
    if not s.imap_enabled:
        return 0
    from app.mail.imap_poller import connect, fetch_unseen, mark_seen
    from app.services.ingest import ingest_email

    client = connect(s.imap_host, s.imap_port, s.imap_user, s.imap_password.get_secret_value())
    try:
        messages = fetch_unseen(client)

        async def body(engine: AsyncEngine) -> list[tuple[str, str]]:
            sm = async_sessionmaker(engine, expire_on_commit=False)
            ingested: list[tuple[str, str]] = []
            for uid, em in messages:
                try:
                    async with sm() as session:
                        res = await ingest_email(session, em, source="imap")
                except Exception as exc:  # one bad message must not block the mailbox
                    log.error("imap.ingest_failed", uid=uid, error=repr(exc)[:300])
                    continue
                if res.created or res.status == "processing":
                    ingested.append((uid, str(res.ticket_id)))
                else:
                    ingested.append((uid, ""))
            return ingested

        ingested = _run(body)
        for uid, tid in ingested:
            if tid:
                triage_ticket.delay(tid)
            mark_seen(client, uid)
        return sum(1 for _, tid in ingested if tid)
    finally:
        client.logout()
