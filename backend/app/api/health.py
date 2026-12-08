from __future__ import annotations

import redis.asyncio as aioredis
from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import Session
from app.api.schemas import HealthOut
from app.core.settings import get_settings

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
async def health(session: Session) -> HealthOut:
    s = get_settings()
    db_ok = redis_ok = False
    try:
        await session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: S110
        pass
    try:
        r = aioredis.from_url(s.redis_url)
        redis_ok = bool(await r.ping())  # type: ignore[misc]
        await r.aclose()
    except Exception:  # noqa: S110
        pass
    return HealthOut(
        status="ok" if db_ok and redis_ok else "degraded",
        db=db_ok,
        redis=redis_ok,
        llm_mode=s.llm_mode,
        demo_mode=s.demo_mode,
    )
