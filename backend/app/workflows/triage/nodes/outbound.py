"""Safety template, escalation, review parking, CRM write, reply sending, close."""

from __future__ import annotations

from datetime import timedelta
from typing import ClassVar

from pydantic import BaseModel

from app.crm.base import external_ref_for
from app.domain.decide import Hint
from app.domain.models import CaseFields, Priority, TicketStatus
from app.mail.smtp import OutboundMessage
from app.workflow.engine import Node, Park, RouterNode, TaskContext
from app.workflows.triage.deps import TriageDeps
from app.workflows.triage.nodes._common import email, ticket_id
from app.workflows.triage.nodes.classify import ClassifyNode
from app.workflows.triage.nodes.intake import CrmLookupNode, GuardNode
from app.workflows.triage.nodes.reply import DecideNode, DraftReplyNode
from app.workflows.triage.outputs import (
    ClassifyOut,
    CloseOut,
    CrmLookupOut,
    CrmWriteOut,
    DecideOut,
    DraftOut,
    EscalateOut,
    GuardOut,
    ReviewOut,
    SafetyTemplateOut,
    SendReplyOut,
)
from app.workflows.triage.templates import safety_message


def _reply_language(ctx: TaskContext) -> str:
    c = ctx.get(ClassifyNode, ClassifyOut)
    if c and c.raw.language in ("nl", "fr", "en"):
        return c.raw.language
    crm = ctx.get(CrmLookupNode, CrmLookupOut)
    if crm and crm.context.contact:
        return crm.context.contact.language
    return "en"


def _subject(ctx: TaskContext) -> str:
    s = email(ctx).subject.strip() or "(no subject)"
    return s if s.lower().startswith(("re:", "antw:", "réf:", "ref:")) else f"Re: {s}"


class SafetyTemplateNode(Node[TriageDeps]):
    """BR5: a fixed safety template goes out immediately; never a generated answer."""

    name = "safety_template"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        lang = _reply_language(ctx)
        subject, body = safety_message(lang)
        res = await deps.mailer.send(
            OutboundMessage(
                ticket_id=ticket_id(ctx),
                idempotency_key=f"safety:{e.message_id}",
                kind="safety",
                to_email=e.from_email,
                subject=f"{subject} – {_subject(ctx)}",
                body=body,
                in_reply_to=e.message_id,
            )
        )
        return SafetyTemplateOut(
            language=lang, subject=subject, sent=res.sent, smtp_message_id=res.smtp_message_id
        )


class EscalateNode(Node[TriageDeps]):
    name = "escalate"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        c = ctx.require(ClassifyNode, ClassifyOut)
        crm = ctx.require(CrmLookupNode, CrmLookupOut).context
        ref = await deps.crm.upsert_case(
            CaseFields(
                external_ref=external_ref_for(e.message_id),
                subject=e.subject,
                category=c.category.value,
                priority=Priority.urgent.value,
                summary=c.raw.summary_en,
                suggested_reply=None,
                confidence=c.raw.confidence,
                ai_status="Escalated",
                contact_id=crm.contact.id if crm.contact else None,
                account_id=crm.contact.account_id if crm.contact else None,
            )
        )
        now = deps.clock()
        await deps.sink.update_ticket(
            ticket_id(ctx),
            status=TicketStatus.escalated.value,
            priority=Priority.urgent.value,
            route="safety",
            reasons=["safety"],
            hints=[Hint.safety_template_sent.value],
            escalated=True,
            escalated_at=now,
            crm_case_ref=ref.case_id,
            sla_due_at=now + timedelta(seconds=deps.settings.sla_urgent_seconds),
        )
        await deps.sink.publish("ticket.escalated", ticket_id(ctx), {"reason": "safety"})
        return EscalateOut(case_ref=ref.case_id)


class ReviewNode(RouterNode[TriageDeps]):
    """Parks the workflow until a human decides. Celery has no durable waits, so the workflow simply stops
    here with its context persisted; the decision endpoint enqueues a resume task that re-runs the workflow,
    which skips every completed node and continues from this one."""

    name = "review"
    routes: ClassVar = {"send": "crm_write", "reject": "crm_write"}

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        decision = ctx.meta.get("human_decision")
        tid = ticket_id(ctx)
        if not decision:
            c = ctx.require(ClassifyNode, ClassifyOut)
            urgent = c.priority == Priority.urgent
            window = deps.settings.sla_urgent_seconds if urgent else deps.settings.sla_review_seconds
            fields: dict[str, object] = {"sla_due_at": deps.clock() + timedelta(seconds=window)}
            if not c.safety:
                fields["status"] = TicketStatus.awaiting_review.value
            await deps.sink.update_ticket(tid, **fields)
            await deps.sink.publish("ticket.awaiting_review", tid, {})
            raise Park("awaiting human review")
        action = str(decision["action"])
        route = "reject" if action == "reject" else "send"
        return ReviewOut(
            route=route,
            action=action,
            actor=str(decision.get("actor", "agent")),
            final_reply=decision.get("reply"),
        )


class CrmWriteNode(RouterNode[TriageDeps]):
    name = "crm_write"
    routes: ClassVar = {"send": "send_reply", "close": "close"}

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        c = ctx.require(ClassifyNode, ClassifyOut)
        crm = ctx.require(CrmLookupNode, CrmLookupOut).context
        draft = ctx.get(DraftReplyNode, DraftOut)
        review = ctx.get(ReviewNode, ReviewOut)
        reply = draft.draft.reply if draft and draft.draft else None
        if review is None:
            status, route = "Sent", "send"
        elif review.route == "reject":
            status, route = "Rejected", "close"
        else:
            status = "Edited" if review.action == "edit" else "Sent"
            reply = review.final_reply or reply
            route = "send"
        if route == "send" and not reply:
            raise ValueError("cannot send: no reply text")
        fields = CaseFields(
            external_ref=external_ref_for(e.message_id),
            subject=e.subject,
            category=c.category.value,
            priority=c.priority.value,
            summary=c.raw.summary_en,
            suggested_reply=reply,
            confidence=c.raw.confidence,
            ai_status=status,  # type: ignore[arg-type]
            contact_id=crm.contact.id if crm.contact else None,
            account_id=crm.contact.account_id if crm.contact else None,
        )
        ref = await deps.crm.upsert_case(fields)
        await deps.sink.update_ticket(ticket_id(ctx), crm_case_ref=ref.case_id)
        return CrmWriteOut(
            route=route,
            case_ref=ref.case_id,
            external_ref=ref.external_ref,
            created=ref.created,
            ai_status=status,
        )  # type: ignore[arg-type]


class SendReplyNode(Node[TriageDeps]):
    name = "send_reply"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        review = ctx.get(ReviewNode, ReviewOut)
        draft = ctx.get(DraftReplyNode, DraftOut)
        body = (review.final_reply if review and review.final_reply else None) or (
            draft.draft.reply if draft and draft.draft else None
        )
        if not body:
            raise ValueError("no reply body to send")
        res = await deps.mailer.send(
            OutboundMessage(
                ticket_id=ticket_id(ctx),
                idempotency_key=f"reply:{e.message_id}",
                kind="reply",
                to_email=e.from_email,
                subject=_subject(ctx),
                body=body,
                in_reply_to=e.message_id,
            )
        )
        status = TicketStatus.sent if review else TicketStatus.auto_sent
        await deps.sink.update_ticket(
            ticket_id(ctx), status=status.value, final_reply=body, reply_sent_at=deps.clock(), sla_due_at=None
        )
        await deps.sink.publish(f"ticket.{status.value}", ticket_id(ctx), {})
        return SendReplyOut(smtp_message_id=res.smtp_message_id, sent=res.sent, status=status.value)


class CloseNode(Node[TriageDeps]):
    name = "close"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        guard = ctx.get(GuardNode, GuardOut)
        review = ctx.get(ReviewNode, ReviewOut)
        decide_out = ctx.get(DecideNode, DecideOut)
        if guard and guard.route == "close":
            reason = f"guard:{guard.kind}"
            await deps.sink.update_ticket(
                ticket_id(ctx), category="not_support", priority="low", route="close"
            )
        elif review and review.route == "reject":
            reason = "rejected_by_agent"
        elif decide_out is None:
            reason = "not_support"
            await deps.sink.update_ticket(ticket_id(ctx), route="close")
        else:
            reason = "closed"
        await deps.sink.update_ticket(ticket_id(ctx), status=TicketStatus.closed.value, sla_due_at=None)
        await deps.sink.publish("ticket.closed", ticket_id(ctx), {"reason": reason})
        return CloseOut(reason=reason)
