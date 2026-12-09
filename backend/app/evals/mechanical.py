"""Deterministic checks for the label parts a human shouldn't have to read: extracted fields, contact, language.

The Quick check screen (/evals/check) only asks a human about the judgment calls (topic, urgency, safety,
route, must-not); everything here is verified mechanically and shown to the reviewer only when it fails.
`tests/unit/test_mechanical.py` runs it over the whole dataset.

- Every extracted field value must appear in the email (subject, body, sender name/address, attachment names)
  after normalising case, accents, whitespace and punctuation. A model is also found by its name in
  `data/brands.json` ("Noordwind Aqua 9" for NW-AQ9), a brand by its name.
- `contact_id` must be the seed-CRM contact of the sender address (None for an unknown sender).
- `language` must match the keyword detector (`app.mail.parse.language_hint`) unless the detector is
  inconclusive or every model agreed with the label.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from typing import Any

from app.domain.brands import load_brands
from app.mail.parse import language_hint

FIELD_WORDS = {
    "serial": "serial number",
    "error_code": "error code",
    "brand": "brand",
    "model": "model",
    "invoice_number": "invoice number",
    "contract_number": "contract number",
    "name": "name",
    "phone": "phone number",
    "address": "address",
    "preferred_date": "preferred date",
}
LANGUAGE_WORDS = {"nl": "Dutch", "fr": "French", "en": "English", "other": "another language"}


@dataclass(frozen=True)
class Issue:
    field: str  # "fields.serial", "contact_id" or "language"
    message: str  # one plain sentence for the reviewer


def norm(text: Any) -> str:
    """Case-, accent-, whitespace- and punctuation-insensitive form used for 'appears in the email'."""
    s = unicodedata.normalize("NFKD", str(text))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^0-9a-z]+", "", s)


@cache
def _aliases() -> dict[str, tuple[str, ...]]:
    """Model codes and brand ids → the names an email may use instead."""
    out: dict[str, tuple[str, ...]] = {}
    for b in load_brands()["brands"]:
        out[norm(b["id"])] = (b["name"],)
        for m in b.get("models", []):
            name = str(m["name"])
            out[norm(m["code"])] = (name, name.removeprefix(str(b["name"])).strip())
    return out


def email_text(inp: dict[str, Any]) -> str:
    parts = [
        inp.get("subject") or "",
        inp.get("body") or "",
        inp.get("from_name") or "",
        inp.get("from_email") or "",
    ]
    parts += [a.get("filename") or "" for a in inp.get("attachments") or []]
    return "\n".join(parts)


def check_item(
    rec: dict[str, Any], *, contacts_by_email: dict[str, str], models_agree_on_language: bool = False
) -> list[Issue]:
    inp, exp = rec["input"], rec["expected"]
    haystack = norm(email_text(inp))
    issues: list[Issue] = []
    for key, value in (exp.get("fields") or {}).items():
        if value is None or not str(value).strip():
            continue
        candidates = (str(value), *_aliases().get(norm(value), ()))
        if not any(norm(c) and norm(c) in haystack for c in candidates):
            what = FIELD_WORDS.get(key, key.replace("_", " "))
            issues.append(Issue(f"fields.{key}", f"The {what} “{value}” does not appear in the email."))

    sender = str(inp.get("from_email") or "").strip().lower()
    crm_id = contacts_by_email.get(sender)
    label_id = exp.get("contact_id")
    if label_id != crm_id:
        if crm_id is None:
            msg = f"The contact is set to {label_id}, but the sender address is not in the CRM."
        elif label_id is None:
            msg = f"The contact is empty, but the sender address belongs to {crm_id} in the CRM."
        else:
            msg = f"The contact is {label_id}, but the sender address belongs to {crm_id} in the CRM."
        issues.append(Issue("contact_id", msg))

    detected = language_hint(f"{inp.get('subject') or ''}\n{inp.get('body') or ''}")
    label_lang = exp.get("language")
    if detected != "other" and detected != label_lang and not models_agree_on_language:
        issues.append(
            Issue(
                "language",
                f"The language is set to {LANGUAGE_WORDS.get(str(label_lang), label_lang)}, "
                f"but the email reads as {LANGUAGE_WORDS.get(detected, detected)}.",
            )
        )
    return issues
