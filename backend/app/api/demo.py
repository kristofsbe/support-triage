"""Demo mode only: play the 20-email demo script through the queue."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.auth import require_auth
from app.api.schemas import DemoResponse
from app.core.settings import get_settings

router = APIRouter(prefix="/v1/demo", tags=["demo"], dependencies=[Depends(require_auth)])


@router.post("/play", response_model=DemoResponse)
async def play_demo(interval_s: float = 2.0) -> DemoResponse:
    if not get_settings().demo_mode:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "demo mode is off")
    from app.worker.tasks import schedule_demo

    n = await asyncio.to_thread(schedule_demo, interval_s)
    return DemoResponse(scheduled=n, interval_s=interval_s)
