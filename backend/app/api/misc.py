"""KB, metrics, settings, evals, demo, auth and SSE endpoints."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy import func, select

from app.api.auth import COOKIE, MAX_AGE, auth_enabled, check_password, make_token, require_auth, valid_token
from app.api.deps import Session
from app.api.schemas import (
    DemoResponse,
    EvalReportSummary,
    KbArticleSummary,
    LoginRequest,
    MeResponse,
    MetricsOut,
    SettingsOut,
    SettingsUpdate,
)
from app.core.db import get_sessionmaker
from app.core.settings import REPO_ROOT, get_settings
from app.core.tables import KbArticleRow, TicketRow
from app.domain.models import Category
from app.kb.search import KbArticleOut, KbHit, PgKbSearch
from app.services.events import CHANNEL
from app.services.settings_store import TriageSettings, load_triage_settings, save_triage_settings

router = APIRouter(prefix="/v1", dependencies=[Depends(require_auth)])
public = APIRouter(prefix="/v1")

REPORTS_DIR = REPO_ROOT / "evals" / "reports"


# ---------------------------------------------------------------- KB
@router.get("/kb/articles", response_model=list[KbArticleSummary], tags=["kb"])
async def kb_articles(session: Session) -> list[KbArticleSummary]:
    rows = (await session.execute(select(KbArticleRow).order_by(KbArticleRow.id))).scalars()
    return [KbArticleSummary(id=r.id, lang=r.lang, title=r.title, tags=list(r.tags or [])) for r in rows]


@router.get("/kb/articles/{article_id}", response_model=KbArticleOut, tags=["kb"])
async def kb_article(article_id: str) -> KbArticleOut:
    a = await PgKbSearch(get_sessionmaker()).get_article(article_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "article not found")
    return a


@router.get("/kb/search", response_model=list[KbHit], tags=["kb"])
async def kb_search(q: str, limit: Annotated[int, Query(ge=1, le=20)] = 8) -> list[KbHit]:
    return await PgKbSearch(get_sessionmaker()).search(q, limit=limit)


# ---------------------------------------------------------------- metrics
def _pct(values: list[int], p: float) -> int | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, round(p * (len(v) - 1)))]


@router.get("/metrics", response_model=MetricsOut, tags=["metrics"])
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


# ---------------------------------------------------------------- settings
async def _settings_out(t: TriageSettings) -> SettingsOut:
    s = get_settings()
    return SettingsOut(
        auto_send_threshold=t.auto_send_threshold,
        auto_send_categories=t.auto_send_categories,
        all_categories=list(Category),
        demo_mode=s.demo_mode,
        llm_mode=s.llm_mode,
        crm_backend=s.crm_backend,
        sla_review_seconds=s.sla_review_seconds,
        sla_urgent_seconds=s.sla_urgent_seconds,
        pii_masking=s.pii_masking,
        retention_days=s.retention_days,
        classify_model=s.classify_model,
        reply_model=s.reply_model,
        auth_enabled=auth_enabled(),
    )


@router.get("/settings", response_model=SettingsOut, tags=["settings"])
async def get_app_settings(session: Session) -> SettingsOut:
    return await _settings_out(await load_triage_settings(session))


@router.put("/settings", response_model=SettingsOut, tags=["settings"])
async def put_app_settings(body: SettingsUpdate, session: Session) -> SettingsOut:
    if Category.safety in body.auto_send_categories:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "safety can never be auto-sent")
    saved = await save_triage_settings(
        session,
        TriageSettings(
            auto_send_threshold=body.auto_send_threshold, auto_send_categories=body.auto_send_categories
        ),
    )
    return await _settings_out(saved)


# ---------------------------------------------------------------- evals
def _report_summary(path_name: str, data: dict[str, Any]) -> EvalReportSummary:
    m = data.get("metrics", {})
    return EvalReportSummary(
        name=path_name,
        setup=str(data.get("setup", "?")),
        created=data.get("created"),
        mode=data.get("llm_mode"),
        n=data.get("n"),
        category_accuracy=m.get("category_accuracy"),
        wrong_auto_send_rate=m.get("wrong_auto_send_rate"),
        cost_per_email_usd=m.get("cost_per_email_usd"),
        synthetic=bool(data.get("synthetic", False)),
    )


@router.get("/evals/reports", response_model=list[EvalReportSummary], tags=["evals"])
async def eval_reports() -> list[EvalReportSummary]:
    out: list[EvalReportSummary] = []
    if REPORTS_DIR.exists():
        for p in sorted(REPORTS_DIR.glob("*.json"), reverse=True):
            try:
                out.append(_report_summary(p.stem, json.loads(p.read_text(encoding="utf-8"))))
            except (ValueError, OSError):
                continue
    return out


@router.get("/evals/reports/{name}", tags=["evals"])
async def eval_report(name: str) -> dict[str, Any]:
    p = (REPORTS_DIR / f"{name}.json").resolve()
    if p.parent != REPORTS_DIR.resolve() or not p.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "report not found")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- demo
@router.post("/demo/play", response_model=DemoResponse, tags=["demo"])
async def play_demo(interval_s: float = 2.0) -> DemoResponse:
    if not get_settings().demo_mode:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "demo mode is off")
    from app.worker.tasks import schedule_demo

    n = await asyncio.to_thread(schedule_demo, interval_s)
    return DemoResponse(scheduled=n, interval_s=interval_s)


# ---------------------------------------------------------------- auth (public)
@public.post("/auth/login", response_model=MeResponse, tags=["auth"])
async def login(body: LoginRequest, response: Response) -> MeResponse:
    if not auth_enabled():
        return MeResponse(authenticated=True, auth_enabled=False)
    if not check_password(body.password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong password")
    response.set_cookie(
        COOKIE,
        make_token(),
        max_age=MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=get_settings().env == "prod",
    )
    return MeResponse(authenticated=True, auth_enabled=True)


@public.post("/auth/logout", response_model=MeResponse, tags=["auth"])
async def logout(response: Response) -> MeResponse:
    response.delete_cookie(COOKIE)
    return MeResponse(authenticated=False, auth_enabled=auth_enabled())


@public.get("/auth/me", response_model=MeResponse, tags=["auth"])
async def me(request: Request) -> MeResponse:
    ok = (not auth_enabled()) or valid_token(request.cookies.get(COOKIE))
    return MeResponse(authenticated=ok, auth_enabled=auth_enabled())


# ---------------------------------------------------------------- SSE
@router.get("/stream", response_class=EventSourceResponse, tags=["stream"])
async def stream() -> AsyncIterator[ServerSentEvent]:
    """Live ticket events (Redis pub/sub → SSE). The web app invalidates its queries on each event."""
    client = aioredis.from_url(get_settings().redis_url)
    pubsub = client.pubsub()
    await pubsub.subscribe(CHANNEL)
    try:
        yield ServerSentEvent(event="ready", data={"ok": True})
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=15.0)
            if msg is None:
                yield ServerSentEvent(comment="keepalive")
                continue
            raw = msg["data"].decode() if isinstance(msg["data"], bytes) else str(msg["data"])
            yield ServerSentEvent(event="ticket", raw_data=raw)
    finally:
        await pubsub.unsubscribe(CHANNEL)
        await pubsub.aclose()
        await client.aclose()
