"""Deterministic intake nodes: guard, normalise, safety rules, CRM lookup."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from app.crm.base import open_recent
from app.domain.guard import check_guard
from app.domain.safety_rules import check_safety
from app.mail.parse import language_hint, mask_pii, normalise_email
from app.workflow.engine import Node, RouterNode, TaskContext, stable_hash
from app.workflows.triage.deps import TriageDeps
from app.workflows.triage.nodes._common import email, received_at, ticket_id
from app.workflows.triage.outputs import CrmLookupOut, GuardOut, NormaliseOut, SafetyRuleOut


class GuardNode(RouterNode[TriageDeps]):
    """Own mail, auto-replies, bounces and bulk mail never get a reply."""

    name = "guard"
    routes: ClassVar = {"continue": "normalise", "close": "close"}

    def input_hash(self, ctx: TaskContext) -> str:
        e = email(ctx)
        return stable_hash([e.from_email, e.subject, e.headers])

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        g = check_guard(
            from_email=e.from_email,
            subject=e.subject,
            headers=e.headers,
            own_addresses={deps.settings.support_address},
        )
        return GuardOut(route="close" if g.stop else "continue", kind=g.kind, detail=g.detail)


class NormaliseNode(Node[TriageDeps]):
    name = "normalise"

    def input_hash(self, ctx: TaskContext) -> str:
        e = email(ctx)
        return stable_hash([e.body, e.html])

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        n = normalise_email(e.body, e.html)
        llm_text = mask_pii(n.text) if deps.settings.pii_masking else n.text
        out = NormaliseOut(
            text=n.text,
            text_for_llm=llm_text,
            removed_quote=n.removed_quote,
            removed_signature=n.removed_signature,
            forwarded=n.forwarded,
            language_hint=language_hint(f"{e.subject}\n{n.text}"),
            pii_masked=deps.settings.pii_masking,
        )
        await deps.sink.update_ticket(ticket_id(ctx), body_normalised=n.text)
        return out


class SafetyRuleNode(Node[TriageDeps]):
    name = "safety_rules"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        n = ctx.require(NormaliseNode, NormaliseOut)
        r = check_safety(f"{email(ctx).subject}\n{n.text}")
        return SafetyRuleOut(
            triggered=r.triggered,
            kinds=r.kinds,
            matches=[
                {"kind": m.kind, "term": m.term, "lang": m.lang, "negated": m.negated} for m in r.matches
            ],
        )


class CrmLookupNode(Node[TriageDeps]):
    name = "crm_lookup"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        crm = await deps.crm.lookup(e.from_email)
        open_ids: list[str] = []
        if crm.matched and crm.contact is not None:
            when = received_at(ctx)
            days = deps.settings.repeat_contact_days
            open_ids = [t.id for t in open_recent(crm.recent_tickets, before=when, days=days)]
            open_ids += await deps.sink.open_local_tickets(crm.contact.id, when, days, ticket_id(ctx))
        await deps.sink.update_ticket(
            ticket_id(ctx),
            contact_id=crm.contact.id if crm.contact else None,
            account_id=crm.contact.account_id if crm.contact else None,
            crm_context=crm.model_dump(mode="json"),
        )
        return CrmLookupOut(context=crm, open_recent_ids=sorted(set(open_ids)))
