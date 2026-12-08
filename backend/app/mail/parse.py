"""Email normalisation: strip HTML, quoted reply history, signatures and mobile footers.

`normalise(normalise(x)) == normalise(x)` (property-tested). Forwarded content is kept, because in
a forwarded thread the forwarded part *is* the request.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<\s*(?:br|/p|/div|/li|/tr|/h\d)\s*/?\s*>", re.IGNORECASE)
_STYLE = re.compile(r"<(style|script)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)

# A line that starts the quoted history of a reply
_QUOTE_HEADERS = [
    re.compile(
        r"^\s*(?:Op|On|Le|Am)\s.{4,120}?(?:schreef|wrote|a écrit|a ecrit|schrieb)\s*.{0,80}:\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*-{2,}\s*(?:Original Message|Oorspronkelijk bericht|Message d'origine|Origineel bericht)\s*-{2,}\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:Van|From|De)\s*:\s.+$", re.IGNORECASE
    ),  # Outlook-style header block (only after content)
]
_FORWARD = re.compile(
    r"^\s*-{2,}\s*(?:Forwarded message|Doorgestuurd bericht|Message transféré|Message transfere|Begin forwarded message)\s*-{2,}\s*$"
    r"|^\s*(?:Begin forwarded message|Début du message réexpédié|Begin doorgestuurd bericht)\s*:\s*$",
    re.IGNORECASE,
)
_MOBILE_FOOTER = re.compile(
    r"^\s*(?:Verzonden (?:vanaf|met|van) mijn \w+|Envoyé (?:de|depuis) mon \w+|Sent from my \w+|Get Outlook for \w+"
    r"|Outlook voor \w+ downloaden|Télécharger Outlook pour \w+)\b.*$",
    re.IGNORECASE,
)
_SIG_DELIM = re.compile(r"^-- ?$")
_MULTI_BLANK = re.compile(r"\n{3,}")
_TRAILING_WS = re.compile(r"[ \t]+$", re.MULTILINE)


def html_to_text(raw_html: str) -> str:
    t = _STYLE.sub("", raw_html)
    t = _BR.sub("\n", t)
    t = _TAG.sub("", t)
    return html.unescape(t)


@dataclass(frozen=True)
class Normalised:
    text: str
    removed_quote: bool
    removed_signature: bool
    forwarded: bool


def normalise_email(body: str, html_body: str | None = None) -> Normalised:
    """Normalise until a fixpoint, so the result is idempotent by construction (each pass only removes)."""
    text = body if body.strip() else (html_to_text(html_body) if html_body else "")
    first = _normalise_once(text)
    current = first
    for _ in range(5):
        nxt = _normalise_once(current.text)
        if nxt.text == current.text:
            break
        current = nxt
    return Normalised(
        current.text,
        first.removed_quote or current.removed_quote,
        first.removed_signature or current.removed_signature,
        first.forwarded,
    )


def _normalise_once(text: str) -> Normalised:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    lines = text.split("\n")
    out: list[str] = []
    removed_quote = removed_sig = False
    forwarded = any(_FORWARD.match(line) for line in lines)
    seen_content = False
    for line in lines:
        if _FORWARD.match(line):
            out.append(line.strip())
            seen_content = True
            continue
        if line.lstrip().startswith(">"):
            removed_quote = True
            continue
        if not forwarded and seen_content and any(p.match(line) for p in _QUOTE_HEADERS):
            removed_quote = True
            break
        if _SIG_DELIM.match(line):
            removed_sig = True
            break
        if _MOBILE_FOOTER.match(line):
            removed_sig = True
            continue
        if line.strip():
            seen_content = True
        out.append(line)
    result = "\n".join(out)
    result = _TRAILING_WS.sub("", result)
    result = _MULTI_BLANK.sub("\n\n", result).strip()
    return Normalised(result, removed_quote, removed_sig, forwarded)


def normalise(body: str) -> str:
    return normalise_email(body).text


# ---- language hint (cheap, deterministic; the model makes the final call) ----------------------

_LANG_WORDS: dict[str, frozenset[str]] = {
    "nl": frozenset(
        [
            "de",
            "het",
            "een",
            "en",
            "is",
            "niet",
            "geen",
            "ik",
            "wij",
            "we",
            "u",
            "uw",
            "mijn",
            "onze",
            "met",
            "van",
            "voor",
            "op",
            "dat",
            "dit",
            "er",
            "ook",
            "maar",
            "bij",
            "naar",
            "hebben",
            "heb",
            "heeft",
            "wordt",
            "graag",
            "bedankt",
            "groeten",
            "goedendag",
            "beste",
            "dag",
            "warmtepomp",
            "verwarming",
            "ketel",
            "factuur",
            "onderhoud",
            "afspraak",
            "nog",
            "al",
            "wel",
            "kan",
            "kunt",
        ]
    ),
    "fr": frozenset(
        [
            "le",
            "la",
            "les",
            "un",
            "une",
            "et",
            "est",
            "pas",
            "ne",
            "je",
            "nous",
            "vous",
            "votre",
            "mon",
            "notre",
            "avec",
            "de",
            "du",
            "des",
            "pour",
            "sur",
            "que",
            "qui",
            "ce",
            "cette",
            "il",
            "elle",
            "avoir",
            "ai",
            "avons",
            "bonjour",
            "merci",
            "cordialement",
            "madame",
            "monsieur",
            "chaudiere",
            "chauffage",
            "facture",
            "entretien",
            "rendez-vous",
            "pompe",
            "chaleur",
            "depuis",
            "mais",
        ]
    ),
    "en": frozenset(
        [
            "the",
            "a",
            "an",
            "and",
            "is",
            "not",
            "no",
            "i",
            "we",
            "you",
            "your",
            "my",
            "our",
            "with",
            "of",
            "for",
            "on",
            "that",
            "this",
            "there",
            "also",
            "but",
            "at",
            "to",
            "have",
            "has",
            "been",
            "please",
            "thanks",
            "thank",
            "regards",
            "hello",
            "dear",
            "heat",
            "pump",
            "heating",
            "boiler",
            "invoice",
            "maintenance",
            "appointment",
            "since",
            "can",
            "could",
            "would",
        ]
    ),
}


def language_hint(text: str) -> str:
    from app.domain.text import fold, tokens

    toks = tokens(fold(text))
    if not toks:
        return "other"
    scores = {lang: sum(1 for t in toks if t in words) for lang, words in _LANG_WORDS.items()}
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] >= 2 else "other"


# ---- PII masking (BR12) -----------------------------------------------------------------------

_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?\b", re.IGNORECASE)
# Belgian numbers (0… / +32 / 0032) and international E.164-style numbers (+33, +31, +49, …)
_PHONE = re.compile(
    r"(?<![\w-])(?:(?:\+32|0032|0)[\s./-]?(?:\d[\s./-]?){8,9}|(?:\+|00)[1-9]\d{0,2}[\s./-]?(?:\d[\s./-]?){6,12}\d)(?![\w-])"
)


def mask_pii(text: str) -> str:
    text = _IBAN.sub("[IBAN]", text)
    return _PHONE.sub("[PHONE]", text)
