from __future__ import annotations

from datetime import datetime
from uuid import UUID

from app.workflow.engine import TaskContext
from app.workflows.triage.outputs import EmailPayload


def email(ctx: TaskContext) -> EmailPayload:
    return EmailPayload.model_validate(ctx.payload)


def ticket_id(ctx: TaskContext) -> UUID:
    return UUID(email(ctx).ticket_id)


def received_at(ctx: TaskContext) -> datetime:
    return datetime.fromisoformat(email(ctx).received_at)


def fixture_id(ctx: TaskContext) -> str:
    """Synthetic fixtures are keyed by the original demo Message-ID (the demo player re-tags message ids)."""
    e = email(ctx)
    return e.headers.get("X-Demo-Fixture") or e.message_id
