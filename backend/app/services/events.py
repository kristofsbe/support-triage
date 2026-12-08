"""Live updates: Redis pub/sub channel consumed by the SSE endpoint."""

from __future__ import annotations

import json
from typing import Any

import redis.asyncio as aioredis

from app.core.settings import get_settings

CHANNEL = "triage:events"


async def publish_event(event: str, data: dict[str, Any]) -> None:
    client = aioredis.from_url(get_settings().redis_url)
    try:
        await client.publish(CHANNEL, json.dumps({"event": event, **data}, default=str))
    finally:
        await client.aclose()
