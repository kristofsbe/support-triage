"""GuardNode rules: mail that must never get a reply (own mail, auto-replies, bounces, bulk mail)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.domain.text import fold

GuardKind = Literal["none", "own_mail", "auto_reply", "bounce", "newsletter"]

_AUTO_SUBJECT = re.compile(
    r"^(?:automatic reply|auto(?:matic)?[\s-]?reply|out of (?:the )?office|afwezig|automatisch antwoord"
    r"|afwezigheidsmelding|reponse automatique|absence|absent|abwesenheit)\b"
)
_BOUNCE_SUBJECT = re.compile(
    r"\b(?:undeliverable|undelivered mail|delivery status notification|mail delivery (?:failed|subsystem)"
    r"|onbestelbaar|niet afgeleverd|non remis|echec de (?:la )?remise|returned mail)\b"
)
_BOUNCE_SENDER = re.compile(r"^(?:mailer-daemon|postmaster)@", re.IGNORECASE)
_NOREPLY_SENDER = re.compile(
    r"^(?:no-?reply|donotreply|do-not-reply|newsletter|news|marketing|info@mailing)", re.IGNORECASE
)


@dataclass(frozen=True)
class GuardResult:
    kind: GuardKind
    detail: str = ""

    @property
    def stop(self) -> bool:
        return self.kind != "none"


def check_guard(
    *, from_email: str, subject: str, headers: dict[str, str], own_addresses: set[str]
) -> GuardResult:
    h = {k.lower(): v for k, v in headers.items()}
    sender = from_email.strip().lower()
    subj = fold(subject)
    if sender in {a.lower() for a in own_addresses}:
        return GuardResult("own_mail", sender)
    if (
        _BOUNCE_SENDER.match(sender)
        or _BOUNCE_SUBJECT.search(subj)
        or "multipart/report" in h.get("content-type", "")
    ):
        return GuardResult("bounce", sender)
    auto = h.get("auto-submitted", "").lower()
    if (auto and auto != "no") or "x-autoreply" in h or "x-autorespond" in h or _AUTO_SUBJECT.match(subj):
        return GuardResult("auto_reply", auto or subj[:60])
    precedence = h.get("precedence", "").lower()
    if "list-unsubscribe" in h or "list-id" in h or precedence in {"bulk", "list", "junk"}:
        return GuardResult("newsletter", h.get("list-id", precedence or "list-unsubscribe"))
    if _NOREPLY_SENDER.match(sender):
        return GuardResult("newsletter", sender)
    return GuardResult("none")
