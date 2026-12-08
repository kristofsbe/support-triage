"""Operational metrics for the inbox header."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.auth import require_auth
from app.api.deps import Session
from app.api.schemas import MetricsOut
from app.core.tables import TicketRow

router = APIRouter(prefix="/v1", tags=["metrics"], dependencies=[Depends(require_auth)])


def _pct(values: list[int], p: float) -> int | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, round(p * (len(v) - 1)))]


@router.get("/metrics", response_model=MetricsOut)
async def metrics(session: Session) -> MetricsOut:
    async def group(col: Any) -> dict[str, int]:
        rows = (await session.execute(select(col, func.count()).group_by(col))).all()
        return {str(k): int(n) for k, n in rows if k is not None}

    by_status = await group(TicketRow.status)
    by_category = await group(TicketRow.category)
    by_language = await group(TicketRow.language)
    total = sum(by_status.values())
    routes = await group(TicketRow.route)
    decided = routes.get("auto_send", 0) + routes.get("review", 0) + routes.get("safety", 0)
    lat_rows = await session.execute(
        select(TicketRow.triage_latency_ms).where(TicketRow.triage_latency_ms.is_not(None))
    )
    lat = [x for x in lat_rows.scalars() if x is not None]
    avg_cost = (
        await session.execute(select(func.avg(TicketRow.cost_usd)).where(TicketRow.category.is_not(None)))
    ).scalar()
    return MetricsOut(
        total=total,
        by_status=by_status,
        by_category=by_category,
        by_language=by_language,
        auto_send_rate=(routes.get("auto_send", 0) / decided) if decided else None,
        review_share=((routes.get("review", 0) + routes.get("safety", 0)) / decided) if decided else None,
        avg_cost_usd=float(avg_cost) if avg_cost is not None else None,
        p50_latency_ms=_pct(lat, 0.5),
        p95_latency_ms=_pct(lat, 0.95),
        open_review=by_status.get("awaiting_review", 0) + by_status.get("escalated", 0),
        escalated=int(
            (await session.execute(select(func.count()).where(TicketRow.escalated.is_(True)))).scalar_one()
        ),
    )
