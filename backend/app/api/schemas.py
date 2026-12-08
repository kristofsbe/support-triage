"""API response/request models (these drive the generated TypeScript client)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.models import Category, Priority


class IngestResponse(BaseModel):
    ticket_id: UUID
    created: bool
    status: str


class TicketSummary(BaseModel):
    id: UUID
    number: int
    received_at: datetime
    from_email: str
    from_name: str | None
    subject: str
    language: str | None
    category: str | None
    priority: str | None
    status: str
    route: str | None
    confidence: float | None
    safety: bool
    escalated: bool
    sla_due_at: datetime | None
    contact_id: str | None
    vulnerable: bool = False
    has_attachments: bool = False
    cost_usd: float = 0.0
    reasons: list[str] = Field(default_factory=list)


class TicketList(BaseModel):
    items: list[TicketSummary]
    total: int


class StepOut(BaseModel):
    node: str
    seq: int
    status: str
    latency_ms: int
    cost_usd: float
    input_tokens: int
    output_tokens: int
    attempts: int
    error: str | None
    output: dict[str, Any]
    started_at: datetime
    finished_at: datetime | None


class AiCallOut(BaseModel):
    node: str
    mode: str
    model: str
    prompt_name: str
    prompt_version: str
    input_hash: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int
    attempts: int
    created_at: datetime


class HumanActionOut(BaseModel):
    action: str
    actor: str
    diff: dict[str, Any]
    created_at: datetime


class OutboundOut(BaseModel):
    kind: str
    to_email: str
    subject: str
    body: str
    status: str
    sent_at: datetime | None


class TicketDetail(TicketSummary):
    body: str
    body_normalised: str | None
    attachments: list[dict[str, Any]]
    sentiment: str | None
    summary_en: str | None
    extracted: dict[str, Any]
    missing_info: list[str]
    safety_sources: list[str]
    hints: list[str]
    crm_context: dict[str, Any]
    draft_reply: str | None
    draft_language: str | None
    cited_article_ids: list[str]
    final_reply: str | None
    reply_sent_at: datetime | None
    crm_case_ref: str | None
    escalation_level: int
    trace_id: str | None
    trace_url: str | None
    triage_latency_ms: int | None
    error: str | None
    message_id: str
    steps: list[StepOut]
    ai_calls: list[AiCallOut]
    actions: list[HumanActionOut]
    outbound: list[OutboundOut]


class DecisionRequest(BaseModel):
    action: Literal["approve", "edit", "reject"]
    reply: str | None = Field(default=None, description="Required for edit; optional for approve")
    actor: str = "agent"


class DecisionResponse(BaseModel):
    ticket_id: UUID
    queued: bool
    status: str


class ReassignRequest(BaseModel):
    category: Category | None = None
    priority: Priority | None = None
    actor: str = "agent"


class KbArticleSummary(BaseModel):
    id: str
    lang: str
    title: str
    tags: list[str]


class MetricsOut(BaseModel):
    total: int
    by_status: dict[str, int]
    by_category: dict[str, int]
    by_language: dict[str, int]
    auto_send_rate: float | None
    review_share: float | None
    avg_cost_usd: float | None
    p50_latency_ms: int | None
    p95_latency_ms: int | None
    open_review: int
    escalated: int


class SettingsOut(BaseModel):
    auto_send_threshold: float
    auto_send_categories: list[Category]
    all_categories: list[Category]
    demo_mode: bool
    llm_mode: str
    crm_backend: str
    sla_review_seconds: int
    sla_urgent_seconds: int
    pii_masking: bool
    retention_days: int
    classify_model: str
    reply_model: str
    auth_enabled: bool


class SettingsUpdate(BaseModel):
    auto_send_threshold: float = Field(ge=0, le=1)
    auto_send_categories: list[Category]


class EvalReportSummary(BaseModel):
    name: str
    setup: str
    created: str | None
    mode: str | None
    n: int | None
    category_accuracy: float | None
    wrong_auto_send_rate: float | None
    cost_per_email_usd: float | None
    synthetic: bool = False


class DemoResponse(BaseModel):
    scheduled: int
    interval_s: float


class LoginRequest(BaseModel):
    password: str


class MeResponse(BaseModel):
    authenticated: bool
    auth_enabled: bool


class HealthOut(BaseModel):
    status: str
    db: bool
    redis: bool
    llm_mode: str
    demo_mode: bool
