"""End-to-end against Postgres, Redis, Mailpit and real Celery workers (fake LLM, no API key)."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.integration.conftest import email, mailpit_count, prerecord, wait_for

pytestmark = pytest.mark.integration

INVOICE_Q = "Beste, hoe kan ik mijn factuur betalen met domiciliëring? Groeten, Jan"
BREAKDOWN = "Onze warmtepomp geeft foutcode E47 en we hebben geen verwarming meer."


def token() -> str:
    return f"it{uuid.uuid4().hex[:10]}"


async def ticket_status(api, tid: str) -> str:  # type: ignore[no-untyped-def]
    r = await api.get(f"/v1/tickets/{tid}")
    return r.json()["status"]


async def test_ingest_to_ticket_and_idempotent_repost(api, db, worker_factory) -> None:  # type: ignore[no-untyped-def]
    worker_factory()
    t = token()
    payload = email(t, subject="Vraag", body=BREAKDOWN)
    await prerecord(payload)
    r1 = await api.post("/v1/events/email", json=payload)
    assert r1.status_code == 202 and r1.json()["created"]
    tid = r1.json()["ticket_id"]
    r2 = await api.post("/v1/events/email", json=payload)
    assert r2.status_code == 200 and r2.json()["ticket_id"] == tid and not r2.json()["created"]
    status = await wait_for(lambda: _status_in(api, tid, {"awaiting_review", "auto_sent", "escalated"}))
    assert status == "awaiting_review"
    n = await db.fetchval("SELECT count(*) FROM tickets WHERE message_id = $1", payload["message_id"])
    assert n == 1
    steps = await db.fetch(
        "SELECT node, count(*) c FROM ticket_steps WHERE ticket_id = $1 GROUP BY node", uuid.UUID(tid)
    )
    assert all(s["c"] == 1 for s in steps) and {s["node"] for s in steps} >= {
        "guard",
        "classify",
        "decide",
        "review",
    }
    audit = await db.fetchval("SELECT count(*) FROM ai_calls WHERE ticket_id = $1", uuid.UUID(tid))
    assert audit == 2  # classify + draft_reply


async def _status_in(api, tid: str, statuses: set[str]) -> str | None:  # type: ignore[no-untyped-def]
    s = await ticket_status(api, tid)
    return s if s in statuses else None


async def test_review_approve_send(api, db, worker_factory) -> None:  # type: ignore[no-untyped-def]
    worker_factory()
    t = token()
    payload = email(t, subject="E47", body=BREAKDOWN)
    await prerecord(payload)
    r = await api.post("/v1/events/email", json=payload)
    tid = r.json()["ticket_id"]
    await wait_for(lambda: _status_in(api, tid, {"awaiting_review"}))
    review = (await api.get("/v1/review")).json()
    assert any(i["id"] == tid for i in review["items"])
    for blank in ("", "   "):
        invalid = await api.post(f"/v1/tickets/{tid}/decision", json={"action": "approve", "reply": blank})
        assert invalid.status_code == 422
    d = await api.post(f"/v1/tickets/{tid}/decision", json={"action": "approve", "actor": "it"})
    assert d.status_code == 202
    again = await api.post(f"/v1/tickets/{tid}/decision", json={"action": "approve"})
    assert again.status_code == 409
    await wait_for(lambda: _status_in(api, tid, {"sent"}))
    assert await wait_for(lambda: mailpit_count(t)) == 1
    detail = (await api.get(f"/v1/tickets/{tid}")).json()
    assert detail["actions"][0]["action"] == "approve" and detail["final_reply"] == detail["draft_reply"]
    cases = await db.fetchval(
        "SELECT count(*) FROM crm_cases WHERE ticket_id IS NULL AND fields->>'subject' LIKE $1", f"%{t}%"
    )
    assert cases == 1


async def test_crash_between_nodes_resumes_without_duplicates(api, db, worker_factory) -> None:  # type: ignore[no-untyped-def]
    """Kill the whole worker (SIGKILL) right after `crm_write` is persisted and before `send_reply` runs,
    start a fresh worker, and check: one ticket, one CRM case, one email in Mailpit."""
    t = token()
    payload = email(t, subject="Factuur", body=INVOICE_Q)
    # a confident classification and a clean draft make the ticket take the auto-send path (crm_write → send_reply)
    crashing = worker_factory({"CRASH_AFTER_NODE": "crm_write"})
    await prerecord(payload, _auto_send_script())
    r = await api.post("/v1/events/email", json=payload)
    tid = r.json()["ticket_id"]
    marker = Path(f"/tmp/support-triage-crash-{tid}")
    await wait_for(lambda: _true(marker.exists()), timeout=60)
    await wait_for(lambda: _true(not crashing.alive()), timeout=15)
    assert await ticket_status(api, tid) == "processing"  # stopped mid-workflow
    assert await mailpit_count(t) == 0
    worker_factory()  # restart; the unacked task is redelivered
    await wait_for(lambda: _status_in(api, tid, {"auto_sent"}), timeout=90)
    assert await db.fetchval("SELECT count(*) FROM tickets WHERE message_id = $1", payload["message_id"]) == 1
    assert await db.fetchval("SELECT count(*) FROM crm_cases WHERE fields->>'subject' LIKE $1", f"%{t}%") == 1
    assert await wait_for(lambda: mailpit_count(t)) == 1
    steps = await db.fetch("SELECT node FROM ticket_steps WHERE ticket_id = $1", uuid.UUID(tid))
    assert len(steps) == len({s["node"] for s in steps})


async def _true(v: bool) -> bool:
    return v


def _auto_send_script() -> dict[str, dict[str, object]]:
    from app.domain.models import Category, Classification, Extracted, Priority

    c = Classification(
        category=Category.invoice_billing,
        priority=Priority.normal,
        language="nl",
        sentiment="neutral",
        safety_concern=False,
        needs_human=False,
        confidence=0.96,
        summary_en="Asks how to pay by direct debit.",
        extracted=Extracted(),
        missing_info=[],
    )
    draft = {
        "reply": "Beste Jan,\n\nOnze facturen zijn betaalbaar binnen 30 dagen, ook via domiciliëring.\n\nMet vriendelijke groeten,\nHet Calora-team",
        "language": "nl",
        "cited_article_ids": ["KB-NL-006"],
        "promises_action": False,
        "enough_information": True,
        "reasoning": "Payment terms from KB-NL-006.",
    }
    return {"classify": c.model_dump(mode="json"), "draft_reply": draft}


async def test_sla_escalation_with_fast_clock(api, db, worker_factory) -> None:  # type: ignore[no-untyped-def]
    worker_factory()
    t = token()
    payload = email(t, subject="E47", body=BREAKDOWN)
    await prerecord(payload)
    r = await api.post("/v1/events/email", json=payload)
    tid = r.json()["ticket_id"]
    await wait_for(lambda: _status_in(api, tid, {"awaiting_review"}))
    before = (await api.get(f"/v1/tickets/{tid}")).json()
    assert before["sla_due_at"] and not before["escalated"]

    from app.core.db import get_sessionmaker
    from app.core.settings import get_settings
    from app.services.sla import sla_sweep

    future = datetime.now(UTC) + timedelta(minutes=10)  # demo SLA for review items is 2 minutes
    async with get_sessionmaker()() as s:
        escalated = await sla_sweep(s, get_settings(), future)
    assert tid in escalated
    after = (await api.get(f"/v1/tickets/{tid}")).json()
    order = ["low", "normal", "high", "urgent"]
    assert after["escalated"] and after["escalation_level"] == 1
    assert order.index(after["priority"]) == min(order.index(before["priority"]) + 1, 3)
    # not escalated again before the new window ends
    async with get_sessionmaker()() as s:
        assert tid not in await sla_sweep(s, get_settings(), future + timedelta(seconds=5))


async def test_safety_email_template_and_escalation(api, db, worker_factory) -> None:  # type: ignore[no-untyped-def]
    worker_factory()
    t = token()
    r = await api.post(
        "/v1/events/email",
        json=email(t, subject="Ketel", body="Het ruikt een beetje naar gas bij de ketel, geen haast."),
    )
    tid = r.json()["ticket_id"]
    await wait_for(lambda: _status_in(api, tid, {"escalated"}))
    d = (await api.get(f"/v1/tickets/{tid}")).json()
    assert d["category"] == "safety" and d["priority"] == "urgent" and "safety_template_sent" in d["hints"]
    assert await wait_for(lambda: mailpit_count(t)) == 1
    assert d["draft_reply"] is None


async def test_reassignment_reaches_crm_and_rerun_keeps_sla(api, db, worker_factory) -> None:  # type: ignore[no-untyped-def]
    worker_factory()
    t = token()
    payload = email(t, subject="E47", body=BREAKDOWN)
    await prerecord(payload)
    r = await api.post("/v1/events/email", json=payload)
    tid = r.json()["ticket_id"]
    await wait_for(lambda: _status_in(api, tid, {"awaiting_review"}))
    due = (await api.get(f"/v1/tickets/{tid}")).json()["sla_due_at"]
    # a re-run of the parked ticket (e.g. a redelivered task) must not reset its SLA deadline
    from app.worker.tasks import triage_ticket

    triage_ticket.delay(tid)  # pyright: ignore[reportFunctionMemberAccess]
    await asyncio.sleep(4)
    assert (await api.get(f"/v1/tickets/{tid}")).json()["sla_due_at"] == due
    # the agent's reassignment must reach the CRM case
    p = await api.patch(f"/v1/tickets/{tid}", json={"category": "complaint", "priority": "urgent"})
    assert p.status_code == 200
    await api.post(f"/v1/tickets/{tid}/decision", json={"action": "reject"})
    await wait_for(lambda: _status_in(api, tid, {"closed"}))
    fields = await db.fetchval("SELECT fields FROM crm_cases WHERE fields->>'subject' LIKE $1", f"%{t}%")
    import json as _json

    f = _json.loads(fields) if isinstance(fields, str) else fields
    assert f["category"] == "complaint" and f["priority"] == "urgent" and f["ai_status"] == "Rejected"
