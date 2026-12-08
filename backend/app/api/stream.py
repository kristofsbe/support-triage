"""Server-sent events: Redis pub/sub → browser, so the UI updates live."""

from __future__ import annotations

from collections.abc import AsyncIterator

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.api.auth import require_auth
from app.core.settings import get_settings
from app.services.events import CHANNEL

router = APIRouter(prefix="/v1", tags=["stream"], dependencies=[Depends(require_auth)])


@router.get("/stream", response_class=EventSourceResponse)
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
