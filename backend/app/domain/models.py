"""Domain enums and Pydantic contracts shared by the API, the workflow and the evals."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Category(StrEnum):
    breakdown = "breakdown"
    safety = "safety"
    maintenance_booking = "maintenance_booking"
    invoice_billing = "invoice_billing"
    warranty_claim = "warranty_claim"
    quote_request = "quote_request"
    complaint = "complaint"
    general_question = "general_question"
    not_support = "not_support"


class Priority(StrEnum):
    low = "low"
    normal = "normal"
    high = "high"
    urgent = "urgent"


PRIORITY_ORDER: list[Priority] = [Priority.low, Priority.normal, Priority.high, Priority.urgent]


def bump_priority(p: Priority, steps: int = 1) -> Priority:
    i = min(PRIORITY_ORDER.index(p) + steps, len(PRIORITY_ORDER) - 1)
    return PRIORITY_ORDER[i]


def max_priority(*ps: Priority) -> Priority:
    return max(ps, key=PRIORITY_ORDER.index)


Language = Literal["nl", "fr", "en", "other"]
ReplyLanguage = Literal["nl", "fr", "en"]
Sentiment = Literal["negative", "neutral", "positive"]


class TicketStatus(StrEnum):
    """Ticket lifecycle:

    processing ─┬─> auto_sent                  (every decide gate passed)
                ├─> awaiting_review ─┬─> sent    (agent approved / edited)
                │                    └─> closed  (agent rejected)
                ├─> escalated ───────┬─> sent / closed   (safety: template sent, human follows up)
                ├─> closed                     (guard: own mail, auto-reply, bounce, bulk mail)
                └─> failed ──> processing      (permanent error → agent presses Retry)
    """

    processing = "processing"
    auto_sent = "auto_sent"
    awaiting_review = "awaiting_review"
    escalated = "escalated"
    sent = "sent"  # sent after human approval
    closed = "closed"
    failed = "failed"


class Route(StrEnum):
    auto_send = "auto_send"
    review = "review"
    close = "close"
    safety = "safety"


class Attachment(BaseModel):
    filename: str
    content_type: str = "application/octet-stream"
    size_bytes: int = 0


class InboundEmail(BaseModel):
    """An inbound email as it enters the system (seed CLI, POST /v1/events/email, IMAP poller)."""

    message_id: str = Field(min_length=3, max_length=998)
    from_email: str
    from_name: str | None = None
    to: str = "support@calora.example"
    subject: str = ""
    body: str = ""
    html: str | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    headers: dict[str, str] = Field(default_factory=dict)
    received_at: datetime
    in_reply_to: str | None = None

    @field_validator("message_id", "from_email", "subject", "to", "in_reply_to", "from_name", mode="before")
    @classmethod
    def _unfold(cls, v: object) -> object:
        """Unfold RFC 5322 folded header values: no CR/LF inside single-line fields."""
        return " ".join(v.split()) if isinstance(v, str) else v


class Extracted(BaseModel):
    name: str | None = None
    company: str | None = None
    phone: str | None = None
    address: str | None = Field(default=None, description="Address or site of the installation")
    brand: str | None = Field(default=None, description="Brand id: noordwind, ardenne_thermique, polderlucht")
    model: str | None = Field(default=None, description="Model code, e.g. NW-AQ9")
    serial: str | None = None
    error_code: str | None = None
    invoice_number: str | None = None
    contract_number: str | None = None
    preferred_date: str | None = None


class Classification(BaseModel):
    category: Category
    priority: Priority
    language: Language
    sentiment: Sentiment
    safety_concern: bool
    needs_human: bool
    confidence: float = Field(ge=0, le=1, description="Self-reported confidence in the category, 0-1")
    summary_en: str = Field(description="English summary, 2-3 sentences")
    extracted: Extracted = Field(default_factory=Extracted)
    missing_info: list[str] = Field(default_factory=list)


class CategoryCheck(BaseModel):
    """Check one triage decision for a customer support email."""

    correct: float = Field(
        ge=0, le=1, description="Is the proposed category the correct category for this email?"
    )


class DraftReply(BaseModel):
    reply: str = Field(description="The reply to the customer, in the customer's language")
    language: ReplyLanguage
    cited_article_ids: list[str] = Field(default_factory=list)
    promises_action: bool = Field(description="True if the reply promises a date, price, refund or decision")
    enough_information: bool
    reasoning: str = Field(description="Short internal reasoning, never sent")


# ---- CRM context -------------------------------------------------------------------------


class Address(BaseModel):
    street: str
    postal_code: str
    city: str
    region: str | None = None


class Contact(BaseModel):
    id: str
    account_id: str
    account_name: str
    account_type: Literal["residential", "business"] = "residential"
    first_name: str
    last_name: str
    email: str
    phone: str | None = None
    language: ReplyLanguage = "nl"
    vulnerable: bool = False
    vulnerable_note: str | None = None
    address: Address | None = None
    customer_since: str | None = None

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class Asset(BaseModel):
    id: str
    account_id: str
    brand_id: str
    model_code: str
    serial: str
    install_date: str
    site: Address | None = None
    status: str = "active"


class Contract(BaseModel):
    id: str
    account_id: str
    type: Literal["basic", "premium"]
    start_date: str
    end_date: str
    annual_service: bool = True
    response_time_hours: int | None = None
    status: Literal["active", "expired"] = "active"


class CrmTicket(BaseModel):
    id: str
    contact_id: str | None = None
    account_id: str | None = None
    created_at: datetime
    subject: str
    category: str | None = None
    status: Literal["open", "closed"] = "closed"
    summary: str | None = None


class CrmContext(BaseModel):
    matched: bool
    contact: Contact | None = None
    assets: list[Asset] = Field(default_factory=list)
    contract: Contract | None = None
    recent_tickets: list[CrmTicket] = Field(default_factory=list)

    model_config = ConfigDict(frozen=False)


class CaseFields(BaseModel):
    """What we write to the CRM case (see README §CRM field mapping)."""

    external_ref: str
    subject: str
    category: str | None
    priority: str | None
    summary: str | None
    suggested_reply: str | None
    confidence: float | None
    ai_status: Literal["Suggested", "Sent", "Edited", "Rejected", "Escalated"]
    contact_id: str | None
    account_id: str | None


class CaseRef(BaseModel):
    backend: str
    case_id: str
    external_ref: str
    created: bool
