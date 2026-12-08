"""Optional Langfuse tracing (OTel based): enabled by Langfuse Cloud project keys (LANGFUSE_PUBLIC_KEY /
LANGFUSE_SECRET_KEY); a no-op without them.

Every ticket gets a deterministic trace id derived from the ticket id, so the UI can link to the trace
before it is flushed, and a resumed workflow lands in the same trace.
"""

from __future__ import annotations

import contextlib
from collections.abc import Generator
from functools import cache
from typing import Any

from app.core.logging import get_logger
from app.core.settings import get_settings

log = get_logger(__name__)


@cache
def langfuse_client() -> Any | None:
    s = get_settings()
    if not (s.langfuse_public_key and s.langfuse_secret_key):
        return None
    try:
        from langfuse import Langfuse
        from pydantic_ai import Agent

        client = Langfuse(
            public_key=s.langfuse_public_key,
            secret_key=s.langfuse_secret_key.get_secret_value(),
            host=s.langfuse_host,
            environment=s.env,
        )
        Agent.instrument_all()  # PydanticAI emits OTel GenAI spans; Langfuse exports them
        return client
    except Exception as exc:  # pragma: no cover - tracing must never break triage
        log.warning("tracing.disabled", error=repr(exc))
        return None


def trace_id_for(ticket_id: str) -> str:
    from langfuse import Langfuse

    return Langfuse.create_trace_id(seed=ticket_id)


def trace_url(trace_id: str | None) -> str | None:
    if not trace_id:
        return None
    client = langfuse_client()
    if client is None:
        return None
    try:
        return str(client.get_trace_url(trace_id=trace_id))
    except Exception:  # tracing must never break the API
        return None


@contextlib.contextmanager
def span(name: str, *, trace_id: str | None = None, as_type: str = "span", **attrs: Any) -> Generator[Any]:
    client = langfuse_client()
    if client is None:
        yield None
        return
    kwargs: dict[str, Any] = {"name": name, "as_type": as_type}
    if trace_id:
        kwargs["trace_context"] = {"trace_id": trace_id}
    if attrs:
        kwargs["metadata"] = attrs
    try:
        cm = client.start_as_current_observation(**kwargs)
    except Exception as exc:  # pragma: no cover
        log.warning("tracing.span_failed", error=repr(exc))
        yield None
        return
    with cm as obs:
        yield obs


def flush() -> None:
    client = langfuse_client()
    if client is not None:
        with contextlib.suppress(Exception):
            client.flush()
