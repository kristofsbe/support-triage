"""Safety template, escalation, review parking, CRM write, reply sending, close."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import ClassVar

from pydantic import BaseModel

from app.crm.base import external_ref_for
from app.domain.decide import Hint, Reason
from app.domain.models import CaseFields, Category, Priority, TicketStatus
from app.domain.policy import sla_seconds
from app.engine.workflow import Node, Park, RouterNode, TaskContext
from app.mail.smtp import OutboundMessage, outbox_key
from app.triage.deps import TriageDeps
from app.triage.nodes._common import email, ticket_id
from app.triage.nodes.classify import ClassifyNode
from app.triage.nodes.intake import CrmLookupNode, GuardNode, NormaliseNode, SafetyRuleNode
from app.triage.nodes.reply import DecideNode, DraftReplyNode
from app.triage.outputs import (
    ClassifyOut,
    CloseOut,
    CrmLookupOut,
    CrmWriteOut,
    DecideOut,
    DraftOut,
    EscalateOut,
    GuardOut,
    NormaliseOut,
    ReviewOut,
    SafetyRuleOut,
    SafetyTemplateOut,
    SendReplyOut,
)
from app.triage.templates import safety_message


@dataclass(frozen=True)
class Facts:
    """What we know about the ticket, from whichever path produced it (classify, or the safety fast path),
    with the agent's reassignment (ticket row) taking precedence for category/priority."""

    category: str
    priority: str
    summary: str | None
    confidence: float | None
    contact_id: str | None
    account_id: str | None


def facts(ctx: TaskContext) -> Facts:
    c = ctx.get(ClassifyNode, ClassifyOut)
    esc = ctx.get(EscalateNode, EscalateOut)
    crm = ctx.get(CrmLookupNode, CrmLookupOut)
    overrides: dict[str, str] = ctx.meta.get("overrides") or {}
    contact = crm.context.contact if crm else None
    category = c.category.value if c else (esc.category.value if esc else "safety")
    priority = c.priority.value if c else Priority.urgent.value
    return Facts(
        category=overrides.get("category") or category,
        priority=overrides.get("priority") or priority,
        summary=c.raw.summary_en if c else (esc.summary_en if esc else None),
        confidence=c.raw.confidence if c else None,
        contact_id=contact.id if contact else (esc.contact_id if esc else None),
        account_id=contact.account_id if contact else (esc.account_id if esc else None),
    )


def _reply_language(ctx: TaskContext) -> str:
    c = ctx.get(ClassifyNode, ClassifyOut)
    if c and c.raw.language in ("nl", "fr", "en"):
        return c.raw.language
    crm = ctx.get(CrmLookupNode, CrmLookupOut)
    if crm and crm.context.contact:
        return crm.context.contact.language
    n = ctx.get(NormaliseNode, NormaliseOut)
    if n and n.language_hint in ("nl", "fr", "en"):
        return n.language_hint
    rule = ctx.get(SafetyRuleNode, SafetyRuleOut)
    if rule:  # very short emails ("gaslek!"): the language of the matched safety rule
        langs = [
            str(m["lang"])
            for m in rule.matches
            if not m.get("negated") and m.get("lang") in ("nl", "fr", "en")
        ]
        if langs:
            return langs[0]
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
                idempotency_key=outbox_key("safety", e.message_id),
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
    """Marks the ticket escalated/urgent and writes the CRM case. Works on both safety paths: after the
    model flagged safety (classify output available) or straight from the rules (no model call made)."""

    name = "escalate"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        tid = ticket_id(ctx)
        c = ctx.get(ClassifyNode, ClassifyOut)
        crm_out = ctx.get(CrmLookupNode, CrmLookupOut)
        crm = crm_out.context if crm_out else await deps.crm.lookup(e.from_email)
        rule = ctx.get(SafetyRuleNode, SafetyRuleOut)
        sources: list[str] = c.safety_sources if c else ["rules"]
        if c:
            summary = c.raw.summary_en
        else:
            kinds = ", ".join(rule.kinds) if rule else "safety"
            summary = f"Safety keywords detected ({kinds}). Fixed safety template sent; escalated without a model call."
        language = _reply_language(ctx)
        contact = crm.contact
        ref = await deps.crm.upsert_case(
            CaseFields(
                external_ref=external_ref_for(e.message_id),
                subject=e.subject,
                category=Category.safety.value,
                priority=Priority.urgent.value,
                summary=summary,
                suggested_reply=None,
                confidence=c.raw.confidence if c else None,
                ai_status="Escalated",
                contact_id=contact.id if contact else None,
                account_id=contact.account_id if contact else None,
            )
        )
        now = deps.clock()
        fields: dict[str, object] = {
            "status": TicketStatus.escalated.value,
            "category": Category.safety.value,
            "priority": Priority.urgent.value,
            "safety": True,
            "safety_sources": sources,
            "route": "safety",
            "reasons": ["safety"],
            "hints": [Hint.safety_template_sent.value],
            "escalated": True,
            "escalated_at": now,
            "crm_case_ref": ref.case_id,
            "sla_due_at": now
            + timedelta(seconds=sla_seconds(Priority.urgent, demo_mode=deps.settings.demo_mode)),
        }
        if c is None:
            fields |= {
                "language": language,
                "summary_en": summary,
                "contact_id": contact.id if contact else None,
                "account_id": contact.account_id if contact else None,
                "crm_context": crm.model_dump(mode="json"),
            }
        await deps.sink.update_ticket(tid, **fields)
        await deps.sink.publish("ticket.escalated", tid, {"reason": "safety"})
        return EscalateOut(
            case_ref=ref.case_id,
            language=language,
            contact_id=contact.id if contact else None,
            account_id=contact.account_id if contact else None,
            summary_en=summary,
            sources=sources,
        )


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
            if ctx.meta.get("already_parked"):
                # a re-run of a parked ticket must not reset its SLA deadline or escalation state
                raise Park("awaiting human review")
            f = facts(ctx)
            window = sla_seconds(f.priority, demo_mode=deps.settings.demo_mode)
            fields: dict[str, object] = {"sla_due_at": deps.clock() + timedelta(seconds=window)}
            if not ctx.has(EscalateNode):
                fields["status"] = TicketStatus.awaiting_review.value
            if not ctx.has("decide") and not ctx.has(EscalateNode):  # the model said not_support
                fields |= {
                    "route": "review",
                    "reasons": [Reason.model_only_not_support.value],
                    "priority": Priority.low.value,
                }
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
        f = facts(ctx)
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
            category=f.category,
            priority=f.priority,
            summary=f.summary,
            suggested_reply=reply,
            confidence=f.confidence,
            ai_status=status,  # type: ignore[arg-type]
            contact_id=f.contact_id,
            account_id=f.account_id,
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
                idempotency_key=outbox_key("reply", e.message_id),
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
