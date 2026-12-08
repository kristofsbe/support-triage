"""The model proposes, code decides (§7).

`decide` is a pure function: given the facts about a triaged ticket, it returns `auto_send` only if
every gate passes, otherwise `review` with one reason code per failing gate.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel, Field

from app.domain.models import Category, Route
from app.domain.policy import AUTO_SEND_CATEGORIES, AUTO_SEND_THRESHOLD


class Reason(StrEnum):
    category_not_auto_sendable = "category_not_auto_sendable"  # gate 1
    safety = "safety"  # gate 2
    unknown_contact = "unknown_contact"  # gate 3
    vulnerable_contact = "vulnerable_contact"  # gate 3
    low_confidence = "low_confidence"  # gate 4
    needs_human = "needs_human"  # gate 5
    not_enough_information = "not_enough_information"  # gate 5
    promises_action = "promises_action"  # gate 5
    validation_failed = "validation_failed"  # gate 6
    no_citations = "no_citations"  # gate 6
    has_attachments = "has_attachments"  # gate 7
    repeat_contact = "repeat_contact"  # gate 8
    promise_check_failed = "promise_check_failed"  # gate 9
    untrusted_model_output = "untrusted_model_output"  # gate 10
    # not a gate: the router sends a model-only not_support verdict to low-priority review
    model_only_not_support = "model_only_not_support"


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
    needs_human: bool = True
    enough_information: bool = False
    promises_action: bool = True
    validators_passed: bool = False
    citations: int = 0
    has_attachments: bool = False
    open_recent_tickets: int = 0
    promise_check_passed: bool = False
    # False when the classification/draft came from the heuristic fake (e.g. a replay cache miss) or from
    # hand-written synthetic fixtures outside demo mode: such output may never be sent without a human.
    output_trusted: bool = True


class DecisionConfig(BaseModel):
    """Defaults come from domain/policy.py; evals vary the threshold to draw the threshold curve."""

    auto_send_categories: frozenset[str] = AUTO_SEND_CATEGORIES
    threshold: float = Field(default=AUTO_SEND_THRESHOLD, ge=0, le=1)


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
    if x.confidence < cfg.threshold:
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
    if not x.promise_check_passed:
        r.append(Reason.promise_check_failed)
    if not x.output_trusted:
        r.append(Reason.untrusted_model_output)
    return r


def decide(x: DecisionInput, cfg: DecisionConfig | None = None) -> Decision:
    cfg = cfg or DecisionConfig()
    reasons = failing_gates(x, cfg)
    hints: list[Hint] = []
    if x.category == Category.warranty_claim and x.has_attachments:
        hints.append(Hint.handoff_claim_intake)
    return Decision(route=Route.review if reasons else Route.auto_send, reasons=reasons, hints=hints)


def reason_labels(reasons: Sequence[str]) -> list[str]:
    return [r.replace("_", " ") for r in reasons]
