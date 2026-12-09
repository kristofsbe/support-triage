"""Eval-label review API. Reading is always allowed; editing only with LABEL_EDITING=true (dev only)."""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import datetime
from functools import cache
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.auth import require_auth
from app.core.settings import get_settings
from app.crm.base import open_recent
from app.crm.jsonfile import JsonCrm
from app.domain.decide import REASON_TEXT, Reason
from app.domain.models import Category, Priority
from app.domain.policy import (
    AUTO_SEND_CATEGORIES,
    AUTO_SEND_THRESHOLD,
    JEV_CATEGORY_THRESHOLD,
    REPEAT_CONTACT_DAYS,
)
from app.evals.labels import FIELD_NAMES, MUST_NOT_VOCABULARY, ExpectedLabels, LabelStore

router = APIRouter(prefix="/v1/evals/labels", tags=["labels"], dependencies=[Depends(require_auth)])


class CitedArticle(BaseModel):
    id: str
    title: str | None = Field(default=None, description="None when the id is not a known KB article")


class DraftView(BaseModel):
    """What the drafter wrote (never shown to the customer as-is: decide() routes it)."""

    reply: str
    language: str | None = None
    reasoning: str | None = None
    enough_information: bool | None = None
    promises_action: bool | None = None
    cited: list[CitedArticle] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)


class GateView(BaseModel):
    code: str
    explanation: str = Field(description="what made this gate fail (app/domain/decide.py)")
    detail: str | None = Field(default=None, description="the values behind it, when the report has them")


class JudgeView(BaseModel):
    answers_question: int | None = None
    factual_accuracy: int | None = None
    tone: int | None = None
    overall: int | None = None
    rationale: str = ""
    violations: list[str] = Field(default_factory=list, description="must-not checks the judge saw broken")


class Prediction(BaseModel):
    setup: str
    report: str
    llm_mode: str | None = None
    category: str | None = None
    priority: str | None = None
    language: str | None = None
    route: str | None = None
    safety: bool | None = None
    confidence: float | None = None
    contact_id: str | None = None
    error: str | None = None
    jev: float | None = Field(default=None, description="Jev's probability that the category is right")
    gates: list[GateView] = Field(default_factory=list, description="why the route came out as it did")
    draft: DraftView | None = None
    judge: JudgeView | None = None


class LabelSummary(BaseModel):
    id: str
    scenario: str | None
    subject: str
    from_email: str
    language: str
    category: str
    priority: str
    expected_route: str
    safety: bool
    reviewed: bool
    disagreements: list[str] = Field(
        default_factory=list, description="setups whose category or route differs"
    )


class LabelList(BaseModel):
    items: list[LabelSummary]
    total: int
    reviewed: int
    editing_enabled: bool
    setups: list[str]


class HistoryEntry(BaseModel):
    id: str
    at: str
    by: str
    action: str
    diff: dict[str, Any]


class ContactOption(BaseModel):
    id: str
    name: str
    email: str
    vulnerable: bool


class CrmTicketView(BaseModel):
    id: str
    created_at: datetime
    status: str
    subject: str
    category: str | None = None
    days_before_email: float = Field(description="negative: created after the email arrived")
    repeat_contact: bool = Field(
        description="open and created within the repeat-contact window before the email"
    )


class CrmContractView(BaseModel):
    type: str
    status: str
    start_date: str
    end_date: str
    annual_service: bool
    response_time_hours: int | None = None


class CrmAssetView(BaseModel):
    brand_id: str
    model_code: str
    serial: str
    install_date: str
    status: str


class CrmView(BaseModel):
    """The CRM context the workflow saw for the sender (evals use the same JSON CRM)."""

    contract: CrmContractView | None = None
    assets: list[CrmAssetView] = Field(default_factory=list)
    tickets: list[CrmTicketView] = Field(default_factory=list, description="the 5 most recent, newest first")
    repeat_contact_days: int = REPEAT_CONTACT_DAYS


class LabelDetail(BaseModel):
    id: str
    scenario: str | None
    input: dict[str, Any]
    expected: ExpectedLabels
    reviewed: bool
    history: list[HistoryEntry]
    predictions: list[Prediction]
    sender_contact: ContactOption | None = Field(
        default=None, description="CRM contact matching the sender address"
    )
    crm: CrmView | None = Field(default=None, description="CRM context for the sender, as the AI saw it")


class LabelMeta(BaseModel):
    editing_enabled: bool
    reviewer: str
    categories: list[Category]
    priorities: list[Priority]
    languages: list[str]
    routes: list[str]
    must_not_vocabulary: list[str]
    field_names: list[str]
    contacts: list[ContactOption]


class SaveLabelsRequest(BaseModel):
    expected: ExpectedLabels


def store() -> LabelStore:
    return LabelStore(get_settings())


def _contacts() -> list[ContactOption]:
    return [
        ContactOption(id=c.id, name=c.full_name, email=c.email, vulnerable=c.vulnerable)
        for c in JsonCrm().contacts
    ]


def _disagrees(expected: dict[str, Any], p: dict[str, Any]) -> bool:
    return (
        bool(p.get("error"))
        or p.get("category") != expected.get("category")
        or p.get("route") != expected.get("expected_route")
    )


@cache
def _kb_titles() -> dict[str, str]:
    from app.kb.ingest import load_articles

    return {a.id: a.title for a in load_articles()}


def _gate(code: str, inputs: dict[str, Any] | None, draft: dict[str, Any] | None) -> GateView:
    """One failing gate with the values behind it (thresholds from domain/policy.py)."""
    try:
        explanation = REASON_TEXT[Reason(code)]
    except ValueError:
        explanation = code.replace("_", " ")
    x = inputs or {}
    detail: str | None = None
    if code == "low_confidence" and x.get("confidence") is not None:
        jev = x.get("confidence_source") == "jev"
        threshold = JEV_CATEGORY_THRESHOLD if jev else AUTO_SEND_THRESHOLD
        detail = f"{x['confidence']:.2f} ({'Jev' if jev else 'self-reported'}) < {threshold:.2f}"
    elif code == "category_not_auto_sendable" and x.get("category"):
        detail = f"{x['category']} is not one of {', '.join(sorted(AUTO_SEND_CATEGORIES))}"
    elif code == "repeat_contact" and x.get("open_recent_tickets"):
        detail = f"{x['open_recent_tickets']} open ticket(s) created within {REPEAT_CONTACT_DAYS} days before the email"
    elif code == "validation_failed" and draft and draft.get("validation_errors"):
        detail = "; ".join(draft["validation_errors"])
    return GateView(code=code, explanation=explanation, detail=detail)


def _prediction(p: dict[str, Any]) -> Prediction:
    draft = p.get("draft")
    titles = _kb_titles()
    return Prediction.model_validate(
        {k: v for k, v in p.items() if k not in ("draft", "judge", "reasons", "decision_inputs")}
        | {
            "gates": [_gate(c, p.get("decision_inputs"), draft) for c in p.get("reasons") or []],
            "draft": DraftView.model_validate(
                {
                    k: draft.get(k)
                    for k in ("reply", "language", "reasoning", "enough_information", "promises_action")
                }
                | {
                    "cited": [
                        {"id": a, "title": titles.get(a)} for a in draft.get("cited_article_ids") or []
                    ],
                    "validation_errors": draft.get("validation_errors") or [],
                }
            )
            if draft
            else None,
            "judge": JudgeView.model_validate(p["judge"]) if p.get("judge") else None,
        }
    )


async def _crm(sender: str, received_at: str) -> CrmView | None:
    ctx = await JsonCrm().lookup(sender)  # the same lookup the eval workflow ran
    if not ctx.matched:
        return None
    contract, tickets = ctx.contract, ctx.recent_tickets
    when = datetime.fromisoformat(received_at)
    repeat = {t.id for t in open_recent(tickets, before=when, days=REPEAT_CONTACT_DAYS)}
    return CrmView(
        contract=CrmContractView.model_validate(contract.model_dump()) if contract else None,
        assets=[CrmAssetView.model_validate(a.model_dump()) for a in ctx.assets],
        tickets=[
            CrmTicketView(
                id=t.id,
                created_at=t.created_at,
                status=t.status,
                subject=t.subject,
                category=t.category,
                days_before_email=round((when - t.created_at).total_seconds() / 86400, 1),
                repeat_contact=t.id in repeat,
            )
            for t in tickets
        ],
    )


async def _detail(s: LabelStore, rec: dict[str, Any]) -> LabelDetail:
    sender = rec["input"]["from_email"].strip().lower()
    match = next((c for c in _contacts() if c.email.lower() == sender), None)
    return LabelDetail(
        id=rec["id"],
        scenario=rec.get("scenario"),
        input=rec["input"],
        expected=ExpectedLabels.model_validate(rec["expected"]),
        reviewed=bool(rec.get("reviewed_by_human")),
        history=[HistoryEntry.model_validate(h) for h in s.history(rec["id"])],
        predictions=[_prediction(p) for p in s.predictions().get(rec["id"], [])],
        sender_contact=match,
        crm=await _crm(sender, rec["input"]["received_at"]),
    )


def _require_editing() -> None:
    if not get_settings().label_editing:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "label editing is off (set LABEL_EDITING=true, dev only)"
        )


@router.get("", response_model=LabelList)
async def list_labels() -> LabelList:
    s = store()
    records, preds = await asyncio.to_thread(lambda: (s.records(), s.predictions()))
    items: list[LabelSummary] = []
    setups: set[str] = set()
    for r in records:
        e = r["expected"]
        p = preds.get(r["id"], [])
        setups.update(x["setup"] for x in p)
        items.append(
            LabelSummary(
                id=r["id"],
                scenario=r.get("scenario"),
                subject=r["input"].get("subject", ""),
                from_email=r["input"]["from_email"],
                language=e["language"],
                category=e["category"],
                priority=e["priority"],
                expected_route=e["expected_route"],
                safety=bool(e.get("safety")),
                reviewed=bool(r.get("reviewed_by_human")),
                disagreements=[x["setup"] for x in p if _disagrees(e, x)],
            )
        )
    return LabelList(
        items=items,
        total=len(items),
        reviewed=sum(1 for i in items if i.reviewed),
        editing_enabled=get_settings().label_editing,
        setups=sorted(setups),
    )


@router.get("/meta", response_model=LabelMeta)
async def label_meta() -> LabelMeta:
    return LabelMeta(
        editing_enabled=get_settings().label_editing,
        reviewer=store().reviewer,
        categories=list(Category),
        priorities=list(Priority),
        languages=["nl", "fr", "en", "other"],
        routes=["auto_send", "review", "close"],
        must_not_vocabulary=list(MUST_NOT_VOCABULARY),
        field_names=list(FIELD_NAMES),
        contacts=_contacts(),
    )


DisputeField = Literal["category", "priority", "safety", "route"]


class Dispute(BaseModel):
    field: DisputeField
    models: str | bool | None = Field(description="what most model setups said")
    key: str | bool | None = Field(description="what the answer key says")


class FieldIssue(BaseModel):
    field: str
    message: str


class CheckItem(BaseModel):
    id: str
    reviewed: bool
    disputes: list[Dispute] = Field(default_factory=list)
    issues: list[FieldIssue] = Field(default_factory=list, description="failed automatic checks")


class CheckQueue(BaseModel):
    """Quick check order: items the models dispute first, then the rest (each by id)."""

    items: list[CheckItem]
    total: int
    reviewed: int
    disputed: int
    start: int = Field(description="index of the first unreviewed item (where to resume)")
    editing_enabled: bool
    model_setups: list[str] = Field(description="the setups whose majority defines a dispute")


DISPUTE_FIELDS: tuple[tuple[DisputeField, str], ...] = (
    ("category", "category"),
    ("priority", "priority"),
    ("safety", "safety"),
    ("route", "expected_route"),
)


def _disputes(expected: dict[str, Any], preds: list[dict[str, Any]]) -> list[Dispute]:
    """A field is disputed when most model setups (the rules baseline excluded) disagree with the key."""
    models = [p for p in preds if p["setup"] != "rules" and not p.get("error")]
    out: list[Dispute] = []
    for field, key in DISPUTE_FIELDS:
        wrong = [p.get(field) for p in models if p.get(field) != expected.get(key)]
        if models and len(wrong) * 2 > len(models):
            out.append(
                Dispute(field=field, models=Counter(wrong).most_common(1)[0][0], key=expected.get(key))
            )
    return out


@router.get("/check", response_model=CheckQueue)
async def check_queue() -> CheckQueue:
    from app.evals.mechanical import check_item

    s = store()
    records, preds = await asyncio.to_thread(lambda: (s.records(), s.predictions()))
    contacts = {c.email.lower(): c.id for c in _contacts()}
    items: list[CheckItem] = []
    for r in records:
        p = preds.get(r["id"], [])
        models = [x for x in p if x["setup"] != "rules" and not x.get("error")]
        lang_ok = bool(models) and all(x.get("language") == r["expected"].get("language") for x in models)
        issues = check_item(r, contacts_by_email=contacts, models_agree_on_language=lang_ok)
        items.append(
            CheckItem(
                id=r["id"],
                reviewed=bool(r.get("reviewed_by_human")),
                disputes=_disputes(r["expected"], p),
                issues=[FieldIssue(field=i.field, message=i.message) for i in issues],
            )
        )
    items.sort(key=lambda i: (not i.disputes, i.id))
    start = next((n for n, i in enumerate(items) if not i.reviewed), 0)
    setups = sorted({x["setup"] for v in preds.values() for x in v if x["setup"] != "rules"})
    return CheckQueue(
        items=items,
        total=len(items),
        reviewed=sum(i.reviewed for i in items),
        disputed=sum(1 for i in items if i.disputes),
        start=start,
        editing_enabled=get_settings().label_editing,
        model_setups=setups,
    )


@router.get("/{item_id}", response_model=LabelDetail)
async def get_label(item_id: str) -> LabelDetail:
    s = store()
    try:
        rec = await asyncio.to_thread(s.get, item_id)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such eval item") from None
    return await _detail(s, rec)


@router.post("/{item_id}/confirm", response_model=LabelDetail)
async def confirm_label(item_id: str) -> LabelDetail:
    """Mark the labels as reviewed without changes."""
    _require_editing()
    s = store()
    try:
        rec = await asyncio.to_thread(s.confirm, item_id)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such eval item") from None
    return await _detail(s, rec)


@router.put("/{item_id}", response_model=LabelDetail)
async def save_label(item_id: str, body: SaveLabelsRequest) -> LabelDetail:
    """Save edited labels and mark the item reviewed (the diff goes to label_history.jsonl)."""
    _require_editing()
    s = store()
    try:
        rec = await asyncio.to_thread(s.save, item_id, body.expected)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such eval item") from None
    return await _detail(s, rec)
