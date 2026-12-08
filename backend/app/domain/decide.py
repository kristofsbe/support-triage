"""The model proposes, code decides (§7).

`decide` is a pure function: given the facts about a triaged ticket, it returns `auto_send` only if
every gate passes, otherwise `review` with one reason code per failing gate.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.models import Category, Route
from app.domain.policy import AUTO_SEND_CATEGORIES, AUTO_SEND_THRESHOLD, JEV_CATEGORY_THRESHOLD


class Reason(StrEnum):
    category_not_auto_sendable = "category_not_auto_sendable"  # gate 1
    safety = "safety"  # gate 2
    unknown_contact = "unknown_contact"  # gate 3
    vulnerable_contact = "vulnerable_contact"  # gate 3
    low_confidence = "low_confidence"  # gate 4
    needs_human = "needs_human"  # gate 5
    not_enough_information = "not_enough_information"  # gate 5
    promises_action = "promises_action"  # gate 5
    validation_failed = "validation_failed"  # gate 6 (validators include the deterministic promise check)
    no_citations = "no_citations"  # gate 6
    has_attachments = "has_attachments"  # gate 7
    repeat_contact = "repeat_contact"  # gate 8
    # not a gate: the router sends a model-only not_support verdict to low-priority review
    model_only_not_support = "model_only_not_support"


#: one line per reason code: what made the gate fail (mirrors failing_gates below)
REASON_TEXT: dict[Reason, str] = {
    Reason.category_not_auto_sendable: "the category is not on the auto-send list (policy.AUTO_SEND_CATEGORIES)",
    Reason.safety: "a safety signal from the keyword rules or the model, or the category is safety",
    Reason.unknown_contact: "the sender's address matches no CRM contact",
    Reason.vulnerable_contact: "the CRM flags this contact as vulnerable",
    Reason.low_confidence: "the confidence (Jev's probability when available, else self-reported) is below the threshold",
    Reason.needs_human: "the classifier set needs_human",
    Reason.not_enough_information: "the drafter said the email lacks the information to answer fully",
    Reason.promises_action: "the drafter said the reply promises a date, price, refund or decision",
    Reason.validation_failed: "the draft failed a validator (language, citations, AI mention or the promise check)",
    Reason.no_citations: "the draft cites no knowledge-base article",
    Reason.has_attachments: "the email has attachments",
    Reason.repeat_contact: "the contact has an open ticket created within the repeat-contact window",
    Reason.model_only_not_support: "only the model judged this not a support email; a human confirms before closing",
}


class Hint(StrEnum):
    """Extra routing information that is not a gate (shown next to the reason codes)."""

    handoff_claim_intake = "handoff_claim_intake"  # BR11
    safety_template_sent = "safety_template_sent"  # BR5


class DecisionInput(BaseModel):
    category: Category
    safety_rule: bool = False
    safety_model: bool = False
    contact_matched: bool = False
    contact_vulnerable: bool = False
    confidence: float = Field(default=0.0, ge=0, le=1)
    #: where `confidence` comes from: the classifier's self-report, or Jev's probability that the category is right
    confidence_source: Literal["self_reported", "jev"] = "self_reported"
    needs_human: bool = True
    enough_information: bool = False
    promises_action: bool = True
    validators_passed: bool = False
    citations: int = 0
    has_attachments: bool = False
    open_recent_tickets: int = 0


class DecisionConfig(BaseModel):
    """Defaults come from domain/policy.py; evals vary the threshold to draw the threshold curve."""

    auto_send_categories: frozenset[str] = AUTO_SEND_CATEGORIES
    threshold: float = Field(default=AUTO_SEND_THRESHOLD, ge=0, le=1)
    jev_threshold: float = Field(default=JEV_CATEGORY_THRESHOLD, ge=0, le=1)


class Decision(BaseModel):
    route: Route
    reasons: list[Reason] = Field(default_factory=list)
    hints: list[Hint] = Field(default_factory=list)


def failing_gates(x: DecisionInput, cfg: DecisionConfig) -> list[Reason]:
    r: list[Reason] = []
    if x.category.value not in cfg.auto_send_categories:
        r.append(Reason.category_not_auto_sendable)
    if x.safety_rule or x.safety_model or x.category == Category.safety:
        r.append(Reason.safety)
    if not x.contact_matched:
        r.append(Reason.unknown_contact)
    elif x.contact_vulnerable:
        r.append(Reason.vulnerable_contact)
    if x.confidence < (cfg.jev_threshold if x.confidence_source == "jev" else cfg.threshold):
        r.append(Reason.low_confidence)
    if x.needs_human:
        r.append(Reason.needs_human)
    if not x.enough_information:
        r.append(Reason.not_enough_information)
    if x.promises_action:
        r.append(Reason.promises_action)
    if not x.validators_passed:
        r.append(Reason.validation_failed)
    if x.citations < 1:
        r.append(Reason.no_citations)
    if x.has_attachments:
        r.append(Reason.has_attachments)
    if x.open_recent_tickets > 0:
        r.append(Reason.repeat_contact)
    return r


def decide(x: DecisionInput, cfg: DecisionConfig | None = None) -> Decision:
    cfg = cfg or DecisionConfig()
    reasons = failing_gates(x, cfg)
    hints: list[Hint] = []
    if x.category == Category.warranty_claim and x.has_attachments:
        hints.append(Hint.handoff_claim_intake)
    return Decision(route=Route.review if reasons else Route.auto_send, reasons=reasons, hints=hints)
