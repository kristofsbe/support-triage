"""Outbound mail. `SmtpMailer` sends via SMTP (Mailpit in the demo) through an idempotent outbox:
a row keyed by `idempotency_key` is written first; a key that was already sent is never sent again.
"""

from __future__ import annotations

import asyncio
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, formatdate
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.settings import Settings
from app.core.tables import OutboundEmailRow, utcnow


@dataclass(frozen=True)
class OutboundMessage:
    ticket_id: UUID
    idempotency_key: str
    kind: str  # reply | safety
    to_email: str
    subject: str
    body: str
    in_reply_to: str | None = None


@dataclass(frozen=True)
class SendResult:
    smtp_message_id: str
    sent: bool  # False when it had already been sent before (idempotent no-op)


class Mailer(Protocol):
    async def send(self, msg: OutboundMessage) -> SendResult: ...


def outbox_key(kind: str, message_id: str) -> str:
    """Fixed-length idempotency key (a Message-ID may be up to 998 characters)."""
    import hashlib

    return f"{kind}:{hashlib.sha256(message_id.strip().encode()).hexdigest()}"


def smtp_message_id(key: str, domain: str) -> str:
    import hashlib

    return f"<{hashlib.sha256(key.encode()).hexdigest()[:24]}@{domain}>"


def _header(value: str) -> str:
    """Header values may not contain CR/LF (folded inbound subjects would make EmailMessage raise)."""
    return " ".join(value.split())


def build_email(msg: OutboundMessage, settings: Settings, message_id: str) -> EmailMessage:
    em = EmailMessage()
    em["From"] = formataddr((settings.support_name, settings.support_address))
    em["To"] = _header(msg.to_email)
    em["Subject"] = _header(msg.subject)
    em["Date"] = formatdate(localtime=False)
    em["Message-ID"] = message_id
    em["Auto-Submitted"] = "auto-generated" if msg.kind == "safety" else "auto-replied"
    em["X-Calora-Ticket"] = str(msg.ticket_id)
    if msg.in_reply_to:
        em["In-Reply-To"] = _header(msg.in_reply_to)
        em["References"] = _header(msg.in_reply_to)
    em.set_content(msg.body)
    return em


class SmtpMailer:
    def __init__(self, settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self.settings = settings
        self.sm = sessionmaker

    async def send(self, msg: OutboundMessage) -> SendResult:
        domain = self.settings.support_address.split("@")[-1]
        mid = smtp_message_id(msg.idempotency_key, domain)
        async with self.sm() as s:
            await s.execute(
                insert(OutboundEmailRow)
                .values(
                    ticket_id=msg.ticket_id,
                    idempotency_key=msg.idempotency_key,
                    kind=msg.kind,
                    to_email=msg.to_email,
                    subject=msg.subject,
                    body=msg.body,
                    smtp_message_id=mid,
                    status="pending",
                )
                .on_conflict_do_nothing(index_elements=[OutboundEmailRow.idempotency_key])
            )
            await s.commit()
            row = (
                await s.execute(
                    select(OutboundEmailRow)
                    .where(OutboundEmailRow.idempotency_key == msg.idempotency_key)
                    .with_for_update()
                )
            ).scalar_one()
            if row.status == "sent":
                return SendResult(row.smtp_message_id, sent=False)
            await asyncio.to_thread(self._send_sync, build_email(msg, self.settings, mid))
            row.status = "sent"
            row.sent_at = utcnow()
            await s.commit()
        return SendResult(mid, sent=True)

    def _send_sync(self, em: EmailMessage) -> None:
        with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=15) as smtp:
            smtp.send_message(em)


@dataclass
class MemoryMailer:
    sent: dict[str, OutboundMessage] = field(default_factory=dict)

    async def send(self, msg: OutboundMessage) -> SendResult:
        mid = smtp_message_id(msg.idempotency_key, "calora.example")
        if msg.idempotency_key in self.sent:
            return SendResult(mid, sent=False)
        self.sent[msg.idempotency_key] = msg
        return SendResult(mid, sent=True)
