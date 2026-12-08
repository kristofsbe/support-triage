"""Eval-label review API. Reading is always allowed; editing only with LABEL_EDITING=true (dev only)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.auth import require_auth
from app.core.settings import get_settings
from app.crm.jsonfile import JsonCrm
from app.domain.models import Category, Priority
from app.evals.labels import FIELD_NAMES, MUST_NOT_VOCABULARY, ExpectedLabels, LabelStore

router = APIRouter(prefix="/v1/evals/labels", tags=["labels"], dependencies=[Depends(require_auth)])


class Prediction(BaseModel):
    setup: str
    report: str
    llm_mode: str | None = None
    synthetic: bool = False
    category: str | None = None
    priority: str | None = None
    language: str | None = None
    route: str | None = None
    safety: bool | None = None
    confidence: float | None = None
    contact_id: str | None = None
    error: str | None = None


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


def _detail(s: LabelStore, rec: dict[str, Any]) -> LabelDetail:
    sender = rec["input"]["from_email"].strip().lower()
    match = next((c for c in _contacts() if c.email.lower() == sender), None)
    return LabelDetail(
        id=rec["id"],
        scenario=rec.get("scenario"),
        input=rec["input"],
        expected=ExpectedLabels.model_validate(rec["expected"]),
        reviewed=bool(rec.get("reviewed_by_human")),
        history=[HistoryEntry.model_validate(h) for h in s.history(rec["id"])],
        predictions=[Prediction.model_validate(p) for p in s.predictions().get(rec["id"], [])],
        sender_contact=match,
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


@router.get("/{item_id}", response_model=LabelDetail)
async def get_label(item_id: str) -> LabelDetail:
    s = store()
    try:
        rec = await asyncio.to_thread(s.get, item_id)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such eval item") from None
    return _detail(s, rec)


@router.post("/{item_id}/confirm", response_model=LabelDetail)
async def confirm_label(item_id: str) -> LabelDetail:
    """Mark the labels as reviewed without changes."""
    _require_editing()
    s = store()
    try:
        rec = await asyncio.to_thread(s.confirm, item_id)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such eval item") from None
    return _detail(s, rec)


@router.put("/{item_id}", response_model=LabelDetail)
async def save_label(item_id: str, body: SaveLabelsRequest) -> LabelDetail:
    """Save edited labels and mark the item reviewed (the diff goes to label_history.jsonl)."""
    _require_editing()
    s = store()
    try:
        rec = await asyncio.to_thread(s.save, item_id, body.expected)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such eval item") from None
    return _detail(s, rec)
