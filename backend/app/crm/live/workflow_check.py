"""One safety email through the real triage workflow against a live CRM adapter.

The safety rules fire before any model call, so this costs nothing and needs no cassette: guard → normalise →
safety_rules → safety_template → escalate (CRM lookup + case upsert) → review (parks). Mail and ticket state stay
in memory; only the CRM is real.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from app.core.settings import Settings
from app.crm.base import CrmClient
from app.crm.live.schema import TAG
from app.engine import MemoryStepStore, TaskContext, Workflow
from app.kb.search import KbArticleOut, KbHit
from app.llm.gateway import LlmGateway
from app.mail.smtp import MemoryMailer
from app.triage.deps import MemorySink, TriageDeps
from app.triage.outputs import EscalateOut
from app.triage.schema import TRIAGE_SCHEMA


class _NoKb:
    async def search(self, query: str, limit: int = 5) -> list[KbHit]:
        return []

    async def get_article(self, article_id: str) -> KbArticleOut | None:
        return None

    async def article_ids(self) -> set[str]:
        return set()


async def run_safety_email(settings: Settings, crm: CrmClient, message_id: str) -> EscalateOut:
    ticket_id = str(uuid4())
    payload: dict[str, object] = {
        "ticket_id": ticket_id,
        "message_id": message_id,
        "from_email": f"jan.verify@{TAG}.example",
        "from_name": "Jan Verify",
        "subject": f"Gaslucht in de kelder ({TAG})",
        "body": "Goedemiddag, er hangt sinds vanochtend een sterke gaslucht in de kelder bij de ketel.",
        "html": None,
        "attachments": [],
        "headers": {},
        "received_at": datetime.now(UTC).isoformat(),
    }
    deps = TriageDeps(
        settings=settings,
        crm=crm,
        kb=_NoKb(),
        llm=LlmGateway(settings, mode="replay"),  # never called on this path; a call would fail loudly
        mailer=MemoryMailer(),
        sink=MemorySink(),
    )
    ctx = TaskContext(run_id=ticket_id, payload=payload)
    await Workflow(TRIAGE_SCHEMA, MemoryStepStore()).run(ctx, deps)
    out = ctx.get("escalate", EscalateOut)
    if out is None:
        raise AssertionError("the safety email did not reach the escalate node")
    return out
