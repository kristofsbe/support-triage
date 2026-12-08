"""CrmClient protocol. Adapters: PostgresCrm (Postgres crm_* tables, default), JsonCrm (files, for evals),
SalesforceCrm and DataverseCrm (REST; fixture-tested, verified live with `just crm-verify`)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Protocol

from app.domain.models import CaseFields, CaseRef, CrmContext, CrmTicket


def external_ref_for(message_id: str) -> str:
    """Idempotency key used for CRM upserts: hash of the Message-ID (BR9, §8)."""
    return "cal-" + hashlib.sha256(message_id.strip().encode("utf-8")).hexdigest()[:32]


class CrmClient(Protocol):
    name: str

    async def lookup(self, email: str) -> CrmContext:
        """Contact by email → account, assets, active contract and last 5 tickets."""
        ...

    async def upsert_case(self, fields: CaseFields) -> CaseRef:
        """Create or update the case identified by fields.external_ref (never duplicates)."""
        ...


def open_recent(
    tickets: list[CrmTicket], *, before: datetime, days: int, exclude_ids: set[str] | None = None
) -> list[CrmTicket]:
    """Open tickets created within `days` before `before` (the repeat-contact gate)."""
    lo = before - timedelta(days=days)
    ex = exclude_ids or set()
    return [t for t in tickets if t.status == "open" and lo <= t.created_at <= before and t.id not in ex]
