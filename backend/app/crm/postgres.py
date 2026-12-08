"""PostgresCrm: the default adapter, backed by the Postgres crm_* tables seeded from data/crm."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.tables import CrmAssetRow, CrmCaseRow, CrmContactRow, CrmContractRow, CrmTicketRow, utcnow
from app.domain.models import Asset, CaseFields, CaseRef, Contact, Contract, CrmContext, CrmTicket

_OPEN_STATUSES = {"Suggested", "Escalated"}  # Sent/Edited replies went out; Rejected is closed


class PostgresCrm:
    name = "postgres"

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self.sm = sessionmaker

    async def lookup(self, email: str) -> CrmContext:
        async with self.sm() as s:
            row = (
                (await s.execute(select(CrmContactRow).where(CrmContactRow.email == email.strip().lower())))
                .scalars()
                .first()
            )
            if row is None:
                return CrmContext(matched=False)
            contact = Contact.model_validate(row.data)
            acc = contact.account_id
            assets = (
                (await s.execute(select(CrmAssetRow).where(CrmAssetRow.account_id == acc))).scalars().all()
            )
            contracts = (
                (await s.execute(select(CrmContractRow).where(CrmContractRow.account_id == acc)))
                .scalars()
                .all()
            )
            hist = (
                (
                    await s.execute(
                        select(CrmTicketRow)
                        .where(or_(CrmTicketRow.account_id == acc, CrmTicketRow.contact_id == contact.id))
                        .order_by(CrmTicketRow.created_at.desc())
                        .limit(5)
                    )
                )
                .scalars()
                .all()
            )
            cases = (
                (
                    await s.execute(
                        select(CrmCaseRow)
                        .where(CrmCaseRow.contact_id == contact.id)
                        .order_by(CrmCaseRow.created_at.desc())
                        .limit(5)
                    )
                )
                .scalars()
                .all()
            )
        tickets = [CrmTicket.model_validate(t.data) for t in hist]
        tickets += [
            CrmTicket(
                id=f"CASE-{c.id}",
                contact_id=c.contact_id,
                account_id=c.fields.get("account_id"),
                created_at=c.created_at,
                subject=c.fields.get("subject", ""),
                category=c.fields.get("category"),
                status="open" if c.fields.get("ai_status") in _OPEN_STATUSES else "closed",
                summary=c.fields.get("summary"),
            )
            for c in cases
        ]
        tickets.sort(key=lambda t: t.created_at, reverse=True)
        contract_models = [Contract.model_validate(c.data) for c in contracts]
        active = next((c for c in contract_models if c.status == "active"), None)
        return CrmContext(
            matched=True,
            contact=contact,
            assets=[Asset.model_validate(a.data) for a in assets],
            contract=active or (contract_models[0] if contract_models else None),
            recent_tickets=tickets[:5],
        )

    async def upsert_case(self, fields: CaseFields) -> CaseRef:
        now: datetime = utcnow()
        async with self.sm() as s:
            stmt = (
                insert(CrmCaseRow)
                .values(
                    external_ref=fields.external_ref,
                    contact_id=fields.contact_id,
                    fields=fields.model_dump(mode="json"),
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_update(
                    index_elements=[CrmCaseRow.external_ref],
                    set_={"fields": fields.model_dump(mode="json"), "updated_at": now},
                )
                .returning(CrmCaseRow.id, CrmCaseRow.created_at)
            )
            row = (await s.execute(stmt)).one()
            await s.commit()
        return CaseRef(
            backend=self.name,
            case_id=f"CASE-{row.id}",
            external_ref=fields.external_ref,
            created=row.created_at == now,
        )
