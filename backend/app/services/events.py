"""Live updates: Redis pub/sub channel consumed by the SSE endpoint."""

from __future__ import annotations

import json
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.logging import get_logger
from app.core.settings import get_settings

CHANNEL = "triage:events"
log = get_logger(__name__)


async def publish_event(event: str, data: dict[str, Any]) -> None:
    """Best effort: live updates are a convenience, so a Redis blip must never fail a workflow step."""
    client = aioredis.from_url(get_settings().redis_url)
    try:
        await client.publish(CHANNEL, json.dumps({"event": event, **data}, default=str))
    except RedisError as exc:
        log.warning("events.publish_failed", event=event, error=repr(exc)[:200])
    finally:
        await client.aclose()
