"""Optional IMAP poller (IMAP_ENABLED=true): fetch unseen messages and ingest them like the API does.

Kept deliberately small: stdlib imaplib + email parsing; the Message-ID makes ingestion idempotent, so a
message that is fetched twice (e.g. after a crash before it was flagged \\Seen) still makes one ticket.
"""

from __future__ import annotations

import email
import hashlib
import imaplib
from datetime import UTC, datetime
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses, parsedate_to_datetime
from typing import Any, Protocol

from app.core.logging import get_logger
from app.domain.models import Attachment, InboundEmail

log = get_logger(__name__)

_KEEP_HEADERS = (
    "auto-submitted",
    "precedence",
    "list-unsubscribe",
    "list-id",
    "x-autoreply",
    "x-autorespond",
    "content-type",
)


def _decode(value: str | None) -> str:
    return str(make_header(decode_header(value))) if value else ""


def parse_message(raw: bytes) -> InboundEmail:
    msg: Message = email.message_from_bytes(raw)
    name, addr = getaddresses([msg.get("From", "")])[0]
    body, html = "", None
    attachments: list[Attachment] = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.is_multipart():
            continue
        disp = (part.get("Content-Disposition") or "").lower()
        ctype = part.get_content_type()
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            payload = b""
        if "attachment" in disp or (part.get_filename() and not ctype.startswith("text/")):
            attachments.append(
                Attachment(
                    filename=_decode(part.get_filename()) or "attachment",
                    content_type=ctype,
                    size_bytes=len(payload),
                )
            )
            continue
        try:
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except LookupError:  # unknown charset name
            text = payload.decode("utf-8", errors="replace")
        if ctype == "text/plain" and not body:
            body = text
        elif ctype == "text/html" and html is None:
            html = text
    try:
        received = parsedate_to_datetime(msg["Date"]) if msg.get("Date") else datetime.now(UTC)
    except (TypeError, ValueError):
        received = datetime.now(UTC)
    if received.tzinfo is None:
        received = received.replace(tzinfo=UTC)
    headers = {k: str(v) for k, v in msg.items() if k.lower() in _KEEP_HEADERS}
    return InboundEmail(
        message_id=msg.get("Message-ID") or f"<imap-{hashlib.sha256(raw).hexdigest()[:32]}@local>",
        from_email=addr.lower(),
        from_name=_decode(name) or None,
        to=msg.get("To", ""),
        subject=_decode(msg.get("Subject")),
        body=body,
        html=html,
        attachments=attachments,
        headers=headers,
        received_at=received,
        in_reply_to=msg.get("In-Reply-To"),
    )


class ImapLike(Protocol):
    """The subset of imaplib.IMAP4 we use: UID commands only (sequence numbers shift on expunge)."""

    def select(self, mailbox: str = ..., readonly: bool = ...) -> tuple[str, Any]: ...
    def uid(self, command: str, *args: Any) -> tuple[str, Any]: ...


def fetch_unseen(client: ImapLike, mailbox: str = "INBOX") -> list[tuple[str, InboundEmail]]:
    client.select(mailbox)
    _, data = client.uid("SEARCH", None, "UNSEEN")
    out: list[tuple[str, InboundEmail]] = []
    for num in (data[0] or b"").split():
        uid = num.decode()
        try:
            _, parts = client.uid("FETCH", uid, "(BODY.PEEK[])")
            raw = next(
                (p[1] for p in parts if isinstance(p, tuple) and len(p) > 1 and isinstance(p[1], bytes)),  # type: ignore[misc]
                None,
            )
            if raw:
                out.append((uid, parse_message(raw)))
        except Exception as exc:  # one unparseable message must not block the mailbox
            log.error("imap.parse_failed", uid=uid, error=repr(exc)[:300])
    return out


def mark_seen(client: ImapLike, uid: str) -> None:
    client.uid("STORE", uid, "+FLAGS", "(\\Seen)")


def connect(host: str, port: int, user: str, password: str) -> imaplib.IMAP4_SSL:
    c = imaplib.IMAP4_SSL(host, port)
    c.login(user, password)
    return c
