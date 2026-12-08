"""Pydantic outputs of each triage node (persisted in ticket_steps.output)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.decide import Decision, DecisionInput
from app.domain.models import Category, Classification, CrmContext, DraftReply, Priority
from app.kb.search import KbHit


class EmailPayload(BaseModel):
    ticket_id: str
    message_id: str
    from_email: str
    from_name: str | None = None
    subject: str = ""
    body: str = ""
    html: str | None = None
    attachments: list[dict[str, object]] = Field(default_factory=list)
    headers: dict[str, str] = Field(default_factory=dict)
    received_at: str


class GuardOut(BaseModel):
    route: Literal["continue", "close"]
    kind: str
    detail: str = ""


class NormaliseOut(BaseModel):
    text: str
    text_for_llm: str
    removed_quote: bool
    removed_signature: bool
    forwarded: bool
    language_hint: str
    pii_masked: bool = False


class SafetyRuleOut(BaseModel):
    route: Literal["safety", "continue"] = "continue"
    triggered: bool
    source: str = "normalised"
    kinds: list[str] = Field(default_factory=list)
    matches: list[dict[str, object]] = Field(default_factory=list)


class CrmLookupOut(BaseModel):
    context: CrmContext
    open_recent_ids: list[str] = Field(default_factory=list)


class LlmMeta(BaseModel):
    source: str
    model: str
    prompt: str
    input_hash: str
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    attempts: int = 1


class ClassifyOut(BaseModel):
    raw: Classification
    category: Category
    priority: Priority
    safety: bool
    safety_sources: list[str] = Field(default_factory=list)
    priority_reasons: list[str] = Field(default_factory=list)
    llm: LlmMeta


class RouterOut(BaseModel):
    route: Literal["safety", "not_support", "default"]


class CloseOut(BaseModel):
    reason: str


class SafetyTemplateOut(BaseModel):
    language: str
    subject: str
    sent: bool
    smtp_message_id: str


class EscalateOut(BaseModel):
    case_ref: str | None
    priority: Priority = Priority.urgent
    category: Category = Category.safety
    language: str = "en"
    contact_id: str | None = None
    account_id: str | None = None
    summary_en: str = ""
    sources: list[str] = Field(default_factory=list)


class RetrieveOut(BaseModel):
    query: str
    hits: list[KbHit]


class DraftOut(BaseModel):
    draft: DraftReply | None
    validators_passed: bool
    validation_errors: list[str] = Field(default_factory=list)
    expected_language: str
    llm: LlmMeta | None = None
    skipped: bool = False


class VerifyOut(BaseModel):
    """Jev's probability that the proposed category is right (None when the check did not run)."""

    probability: float | None = None
    skipped: str | None = None
    llm: LlmMeta | None = None


class DecideOut(BaseModel):
    route: Literal["auto_send", "review"]
    decision: Decision
    threshold: float
    inputs: DecisionInput


class ReviewOut(BaseModel):
    route: Literal["send", "reject"]
    action: str
    actor: str = "agent"
    final_reply: str | None = None


class CrmWriteOut(BaseModel):
    route: Literal["send", "close"]
    case_ref: str
    external_ref: str
    created: bool
    ai_status: str


class SendReplyOut(BaseModel):
    smtp_message_id: str
    sent: bool
    status: str
