"""Read-only view of the business policy (domain/policy.py) and the runtime configuration."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.auth import auth_enabled, require_auth
from app.api.schemas import PolicyOut
from app.core.settings import get_settings
from app.domain import policy
from app.domain.models import Category, Priority

router = APIRouter(prefix="/v1", tags=["policy"], dependencies=[Depends(require_auth)])


@router.get("/policy", response_model=PolicyOut)
async def get_policy() -> PolicyOut:
    s = get_settings()
    return PolicyOut(
        auto_send_threshold=policy.AUTO_SEND_THRESHOLD,
        auto_send_categories=sorted(Category(c) for c in policy.AUTO_SEND_CATEGORIES),
        repeat_contact_days=policy.REPEAT_CONTACT_DAYS,
        sla_review_seconds=policy.sla_seconds(Priority.normal, demo_mode=s.demo_mode),
        sla_urgent_seconds=policy.sla_seconds(Priority.urgent, demo_mode=s.demo_mode),
        demo_mode=s.demo_mode,
        llm_mode=s.llm_mode,
        crm_backend=s.crm_backend,
        pii_masking=s.pii_masking,
        retention_days=s.retention_days,
        classify_model=s.classify_model,
        reply_model=s.reply_model,
        auth_enabled=auth_enabled(),
        label_editing=s.label_editing,
    )
