"""JsonCrm: reads the seed files in data/crm directly. Used by evals and unit tests (no database)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.settings import REPO_ROOT
from app.domain.models import Asset, CaseFields, CaseRef, Contact, Contract, CrmContext, CrmTicket

DATA_DIR = REPO_ROOT / "data" / "crm"


def _load(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


class JsonCrm:
    name = "json"

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.contacts = [Contact.model_validate(c) for c in _load(data_dir / "customers.json")]
        self.assets = [Asset.model_validate(a) for a in _load(data_dir / "assets.json")]
        self.contracts = [Contract.model_validate(c) for c in _load(data_dir / "contracts.json")]
        self.tickets = [CrmTicket.model_validate(t) for t in _load(data_dir / "tickets.json")]
        self.by_email = {c.email.lower(): c for c in self.contacts}
        self.cases: dict[str, CaseFields] = {}

    async def lookup(self, email: str) -> CrmContext:
        contact = self.by_email.get(email.strip().lower())
        if contact is None:
            return CrmContext(matched=False)
        acc = contact.account_id
        contracts = [c for c in self.contracts if c.account_id == acc]
        active = next((c for c in contracts if c.status == "active"), None)
        tickets = sorted(
            (t for t in self.tickets if t.account_id == acc or t.contact_id == contact.id),
            key=lambda t: t.created_at,
            reverse=True,
        )
        return CrmContext(
            matched=True,
            contact=contact,
            assets=[a for a in self.assets if a.account_id == acc],
            contract=active or (contracts[0] if contracts else None),
            recent_tickets=tickets[:5],
        )

    async def upsert_case(self, fields: CaseFields) -> CaseRef:
        created = fields.external_ref not in self.cases
        self.cases[fields.external_ref] = fields
        return CaseRef(
            backend=self.name, case_id=fields.external_ref, external_ref=fields.external_ref, created=created
        )
