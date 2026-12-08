from datetime import UTC, datetime
from uuid import uuid4

from app.core.tables import TicketRow
from app.services.runner import context_for


def ticket(**kw: object) -> TicketRow:
    base: dict[str, object] = dict(
        id=uuid4(),
        message_id="<m@x>",
        from_email="a@b.example",
        from_name=None,
        subject="S",
        body="B",
        attachments=[],
        received_at=datetime(2026, 12, 8, tzinfo=UTC),
        status="processing",
        category=None,
        priority=None,
        pending_decision=None,
    )
    base.update(kw)
    return TicketRow(**base)


def test_first_run_has_no_overrides() -> None:
    ctx = context_for(ticket(), {"headers": {"X": "1"}})
    assert ctx.meta == {"overrides": {}, "already_parked": False}
    assert ctx.payload["headers"] == {"X": "1"}


def test_resume_carries_decision_reassignment_and_parked_state() -> None:
    t = ticket(
        status="awaiting_review", category="breakdown", priority="high", pending_decision={"action": "reject"}
    )
    ctx = context_for(t, {})
    assert ctx.meta["overrides"] == {"category": "breakdown", "priority": "high"}
    assert ctx.meta["already_parked"] is True
    assert ctx.meta["human_decision"] == {"action": "reject"}
