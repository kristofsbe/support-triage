from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, String, case, cast, func, or_, select, update

from app.api.auth import require_auth
from app.api.deps import Session, enqueue_triage
from app.api.schemas import (
    AiCallOut,
    DecisionRequest,
    DecisionResponse,
    HumanActionOut,
    OutboundOut,
    ReassignRequest,
    StepOut,
    TicketDetail,
    TicketList,
    TicketSummary,
)
from app.core.db import get_sessionmaker
from app.core.tables import AiCallRow, HumanActionRow, OutboundEmailRow, TicketRow, TicketStepRow
from app.core.tracing import trace_url
from app.engine import Workflow
from app.services.sql_store import SqlStepStore
from app.triage.schema import TRIAGE_SCHEMA

router = APIRouter(prefix="/v1", tags=["tickets"], dependencies=[Depends(require_auth)])

REVIEW_STATUSES = ("awaiting_review", "escalated")
QUEUE_STATUSES = (*REVIEW_STATUSES, "failed")
PRIORITY_RANK = case({"urgent": 0, "high": 1, "normal": 2, "low": 3}, value=TicketRow.priority, else_=4)


def summary(t: TicketRow) -> TicketSummary:
    contact = (t.crm_context or {}).get("contact") or {}
    return TicketSummary(
        id=t.id,
        number=t.number,
        received_at=t.received_at,
        from_email=t.from_email,
        from_name=t.from_name,
        subject=t.subject,
        language=t.language,
        category=t.category,
        priority=t.priority,
        status=t.status,
        route=t.route,
        confidence=t.confidence,
        safety=t.safety,
        escalated=t.escalated,
        sla_due_at=t.sla_due_at,
        contact_id=t.contact_id,
        vulnerable=bool(contact.get("vulnerable")),
        has_attachments=bool(t.attachments),
        cost_usd=t.cost_usd or 0.0,
        reasons=list(t.reasons or []),
    )


@router.get("/tickets", response_model=TicketList)
async def list_tickets(
    session: Session,
    status_: Annotated[list[str] | None, Query(alias="status")] = None,
    category: Annotated[list[str] | None, Query()] = None,
    priority: Annotated[list[str] | None, Query()] = None,
    language: Annotated[list[str] | None, Query()] = None,
    q: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TicketList:
    stmt: Select[Any] = select(TicketRow)
    if status_:
        stmt = stmt.where(TicketRow.status.in_(status_))
    if category:
        stmt = stmt.where(TicketRow.category.in_(category))
    if priority:
        stmt = stmt.where(TicketRow.priority.in_(priority))
    if language:
        stmt = stmt.where(TicketRow.language.in_(language))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                TicketRow.subject.ilike(like),
                TicketRow.from_email.ilike(like),
                TicketRow.from_name.ilike(like),
                TicketRow.summary_en.ilike(like),
                cast(TicketRow.number, String).ilike(like),
            )
        )
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await session.execute(stmt.order_by(TicketRow.received_at.desc()).limit(limit).offset(offset))
    ).scalars()
    return TicketList(items=[summary(t) for t in rows], total=total)


@router.get("/review", response_model=TicketList)
async def review_queue(session: Session) -> TicketList:
    """Tickets waiting for a human (incl. failed ones), most at-risk first: soonest SLA deadline, then priority."""
    rows = (
        (
            await session.execute(
                select(TicketRow)
                .where(TicketRow.status.in_(QUEUE_STATUSES))
                .order_by(TicketRow.sla_due_at.asc().nulls_last(), PRIORITY_RANK, TicketRow.received_at)
            )
        )
        .scalars()
        .all()
    )
    return TicketList(items=[summary(t) for t in rows], total=len(rows))


async def _get(session: Session, ticket_id: UUID) -> TicketRow:
    t = (await session.execute(select(TicketRow).where(TicketRow.id == ticket_id))).scalar_one_or_none()
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ticket not found")
    return t


@router.get("/tickets/{ticket_id}", response_model=TicketDetail)
async def get_ticket(ticket_id: UUID, session: Session) -> TicketDetail:
    t = await _get(session, ticket_id)
    steps = (
        await session.execute(
            select(TicketStepRow).where(TicketStepRow.ticket_id == t.id).order_by(TicketStepRow.started_at)
        )
    ).scalars()
    calls = (
        await session.execute(
            select(AiCallRow).where(AiCallRow.ticket_id == t.id).order_by(AiCallRow.created_at)
        )
    ).scalars()
    actions = (
        await session.execute(
            select(HumanActionRow).where(HumanActionRow.ticket_id == t.id).order_by(HumanActionRow.created_at)
        )
    ).scalars()
    outbound = (
        await session.execute(
            select(OutboundEmailRow)
            .where(OutboundEmailRow.ticket_id == t.id)
            .order_by(OutboundEmailRow.created_at)
        )
    ).scalars()
    base = summary(t).model_dump()
    return TicketDetail(
        **base,
        body=t.body,
        body_normalised=t.body_normalised,
        attachments=list(t.attachments or []),
        sentiment=t.sentiment,
        summary_en=t.summary_en,
        extracted=dict(t.extracted or {}),
        missing_info=list(t.missing_info or []),
        safety_sources=list(t.safety_sources or []),
        hints=list(t.hints or []),
        crm_context=dict(t.crm_context or {}),
        draft_reply=t.draft_reply,
        draft_language=t.draft_language,
        cited_article_ids=list(t.cited_article_ids or []),
        final_reply=t.final_reply,
        reply_sent_at=t.reply_sent_at,
        crm_case_ref=t.crm_case_ref,
        escalation_level=t.escalation_level,
        trace_id=t.trace_id,
        trace_url=trace_url(t.trace_id),
        triage_latency_ms=t.triage_latency_ms,
        error=t.error,
        message_id=t.message_id,
        steps=[StepOut.model_validate(s, from_attributes=True) for s in steps],
        ai_calls=[AiCallOut.model_validate(c, from_attributes=True) for c in calls],
        actions=[HumanActionOut.model_validate(a, from_attributes=True) for a in actions],
        outbound=[OutboundOut.model_validate(o, from_attributes=True) for o in outbound],
    )


def _diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    return {k: {"from": before.get(k), "to": v} for k, v in after.items() if before.get(k) != v}


@router.post(
    "/tickets/{ticket_id}/decision", response_model=DecisionResponse, status_code=status.HTTP_202_ACCEPTED
)
async def decide_ticket(ticket_id: UUID, body: DecisionRequest, session: Session) -> DecisionResponse:
    """Approve (send the AI draft), edit (send an edited reply) or reject (no reply). Enqueues a resume."""
    t = await _get(session, ticket_id)
    if t.status not in REVIEW_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"ticket is {t.status}, not awaiting review")
    reply = body.reply
    if body.action == "edit" and not (reply and reply.strip()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "edit needs a reply text")
    if body.action == "approve":
        reply = reply or t.draft_reply
        if not reply:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "no draft to approve; use edit with a reply"
            )
    action = body.action
    if action == "approve" and body.reply and body.reply != t.draft_reply:
        action = "edit"
    decision = {"action": action, "reply": reply if action != "reject" else None, "actor": body.actor}
    # claim the ticket atomically: two concurrent decisions cannot both pass
    claimed = (
        await session.execute(
            update(TicketRow)
            .where(
                TicketRow.id == t.id,
                TicketRow.pending_decision.is_(None),
                TicketRow.status.in_(REVIEW_STATUSES),
            )
            .values(pending_decision=decision)
            .returning(TicketRow.id)
        )
    ).scalar_one_or_none()
    if claimed is None:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "a decision is already being processed")
    before = {"draft_reply": t.draft_reply, "status": t.status}
    after = {"final_reply": decision["reply"], "action": action}
    session.add(
        HumanActionRow(
            ticket_id=t.id,
            action=action,
            actor=body.actor,
            before=before,
            after=after,
            diff=_diff({"final_reply": t.draft_reply}, {"final_reply": decision["reply"]}),
        )
    )
    await session.commit()
    # A new decision replaces any earlier one that failed downstream before anything was sent: the engine
    # forgets the review step and everything after it, so the resume runs with *this* decision.
    await Workflow(TRIAGE_SCHEMA, SqlStepStore(get_sessionmaker())).reset_from(str(t.id), "review")
    enqueue_triage(str(t.id))
    return DecisionResponse(ticket_id=t.id, queued=True, status=t.status)


@router.post(
    "/tickets/{ticket_id}/retry", response_model=DecisionResponse, status_code=status.HTTP_202_ACCEPTED
)
async def retry_ticket(ticket_id: UUID, session: Session) -> DecisionResponse:
    """Re-run a failed ticket (e.g. after an outage). Completed nodes are skipped."""
    t = await _get(session, ticket_id)
    claimed = (
        await session.execute(
            update(TicketRow)
            .where(TicketRow.id == t.id, TicketRow.status == "failed")
            .values(status="processing", error=None)
            .returning(TicketRow.id)
        )
    ).scalar_one_or_none()
    if claimed is None:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"ticket is {t.status}, not failed")
    session.add(
        HumanActionRow(
            ticket_id=t.id,
            action="retry",
            actor="agent",
            before={"status": "failed", "error": t.error},
            after={"status": "processing"},
            diff={},
        )
    )
    await session.commit()
    enqueue_triage(str(t.id))
    return DecisionResponse(ticket_id=t.id, queued=True, status=t.status)


@router.patch("/tickets/{ticket_id}", response_model=TicketSummary)
async def reassign(ticket_id: UUID, body: ReassignRequest, session: Session) -> TicketSummary:
    """Change category and/or priority. Stored as a human action (feedback for evals)."""
    t = await _get(session, ticket_id)
    before = {"category": t.category, "priority": t.priority}
    after: dict[str, Any] = {}
    if body.category is not None:
        after["category"] = body.category.value
        t.category = body.category.value
    if body.priority is not None:
        after["priority"] = body.priority.value
        t.priority = body.priority.value
    if after:
        session.add(
            HumanActionRow(
                ticket_id=t.id,
                action="reassign",
                actor=body.actor,
                before=before,
                after=after,
                diff=_diff(before, after),
            )
        )
        await session.commit()
    return summary(t)
