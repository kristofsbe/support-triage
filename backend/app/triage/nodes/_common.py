from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from app.domain.models import ReplyLanguage
from app.engine.workflow import TaskContext
from app.triage.outputs import ClassifyOut, CrmLookupOut, EmailPayload, NormaliseOut, SafetyRuleOut


def email(ctx: TaskContext) -> EmailPayload:
    return EmailPayload.model_validate(ctx.payload)


def ticket_id(ctx: TaskContext) -> UUID:
    return UUID(email(ctx).ticket_id)


def received_at(ctx: TaskContext) -> datetime:
    return datetime.fromisoformat(email(ctx).received_at)


def fixture_id(ctx: TaskContext) -> str:
    """Synthetic fixtures are keyed by the original demo Message-ID (the demo player re-tags message ids)."""
    e = email(ctx)
    return e.headers.get("X-Demo-Fixture") or e.message_id


def subject_for_llm(ctx: TaskContext, deps: Any) -> str:
    """The subject as sent to the model (PII-masked when PII_MASKING=true)."""
    from app.mail.parse import mask_pii

    subject = email(ctx).subject
    return mask_pii(subject) if deps.settings.pii_masking else subject


def reply_language(ctx: TaskContext) -> ReplyLanguage:
    """The language we answer in: what the model detected, else the CRM contact's preference, else the
    cheap language hint, else the language of the matched safety rule (very short emails), else English."""
    langs = ("nl", "fr", "en")
    c = ctx.get("classify", ClassifyOut)
    if c and c.raw.language in langs:
        return c.raw.language  # type: ignore[return-value]
    crm = ctx.get("crm_lookup", CrmLookupOut)
    if crm and crm.context.contact:
        return crm.context.contact.language
    n = ctx.get("normalise", NormaliseOut)
    if n and n.language_hint in langs:
        return n.language_hint  # type: ignore[return-value]
    rule = ctx.get("safety_rules", SafetyRuleOut)
    for m in rule.matches if rule else []:
        if not m.get("negated") and m.get("lang") in langs:
            return m["lang"]  # type: ignore[return-value]
    return "en"
