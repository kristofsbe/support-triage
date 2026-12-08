"""Keyword baseline classifier (eval setup `rules`), also used as the heuristic fake LLM.

Deliberately simple: weighted keyword hits per category in NL/FR/EN plus regex extraction. It gives the
LLM setups something honest to beat, and makes the fake mode produce plausible, deterministic output.
"""

from __future__ import annotations

import re
from datetime import datetime

from app.domain.brands import check_serial, find_error_code, load_brands
from app.domain.models import Category, Classification, Extracted, Priority
from app.domain.priority_rules import mentions_no_heating
from app.domain.safety_rules import check_safety
from app.domain.text import fold
from app.mail.parse import language_hint

_KEYWORDS: dict[Category, list[tuple[str, float]]] = {
    Category.breakdown: [
        (
            r"\bdefect\w*|\bkapot\b|\bstuk\b|\bpanne\b|\ben panne\b|\bbroken\b|\bnot working\b|\bwerkt (?:niet|nie)\b",
            2,
        ),
        (r"\bfoutcode\b|\bcode d.erreur\b|\berror code\b|\bfout\b|\berreur\b|\b[efph]\d{1,2}\b|\ba01\b", 1.5),
        (r"\bgeen (?:warm )?water\b|\bpas d.eau chaude\b|\bno hot water\b|\bkoud\b|\bfroid\b|\bcold\b", 1),
        (
            r"\bdruk\b|\bpression\b|\bpressure\b|\blawaai\b|\bbruit\b|\bnoise\b|\blek\w*\b|\bfuite\b|\bleak\w*",
            1,
        ),
        (
            r"\bvalt (?:steeds )?uit\b|\bslaat af\b|\bs.arrete\b|\bkeeps? stopping\b|\bshuts? (?:off|down)\b",
            1.5,
        ),
    ],
    Category.maintenance_booking: [
        (
            r"\bonderhoud\w*|\bentretien\b|\bmaintenance\b|\bservice visit\b|\bnazicht\b|\brevision\b|\bjaarlijks\w*",
            2,
        ),
        (
            r"\bafspraak\b|\binplannen\b|\bplannen\b|\brendez-vous\b|\bplanifier\b|\bbook\w*|\bschedul\w*|\bappointment\b",
            1.5,
        ),
        (r"\bh07\b|\bherinnering\b|\brappel\b|\breminder\b", 0.5),
    ],
    Category.invoice_billing: [
        (r"\bfactu\w*|\binvoice\w*|\brekening\b|\bbill\w*", 2.5),
        (
            r"\bbetal\w*|\bpaiement\b|\bpayer\b|\bpayment\b|\bpay\b|\bdomicili\w*|\bdirect debit\b|\bovers?chrijving\b|\bvirement\b",
            1.5,
        ),
        (
            r"\binv-\d{4}-\d{5}\b|\bherinnering\w*|\brappel\w*|\breminder\b|\bbedrag\b|\bmontant\b|\bamount\b",
            1,
        ),
    ],
    Category.warranty_claim: [
        (r"\bgarantie\w*|\bwarrant\w*|\bguarantee\b", 3),
        (r"\bdefect\w*|\bvervangen\b|\bremplac\w*|\breplace\w*|\bclaim\w*|\bdossier\b", 0.5),
    ],
    Category.quote_request: [
        (r"\bofferte\w*|\bprijsofferte\b|\bdevis\b|\bquot(?:e|ation)\b|\bestimate\b", 3),
        (
            r"\bnieuwe\b|\bvervang\w*|\binstall\w*|\bplaats\w*|\bremplac\w*|\bnouvelle\b|\bnew\b|\bpremie\w*|\bprime\w*|\bsubsid\w*",
            1,
        ),
        (r"\bprijs\b|\bkostprijs\b|\bprix\b|\bprice\b|\bcost\b|\bhoeveel kost\b|\bcombien\b|\bhow much\b", 1),
    ],
    Category.complaint: [
        (
            r"\bklacht\b|\bplainte\b|\bcomplain\w*|\bontevreden\b|\bmecontent\w*|\bdissatisf\w*|\bunacceptable\b|\bonaanvaardbaar\b|\binacceptable\b",
            3,
        ),
        (
            r"\bschandalig\b|\bscandaleux\b|\bdisgrace\w*|\bwoedend\b|\bfurieux\b|\bfurious\b|\bbelachelijk\b|\bridicule\b|\bridiculous\b",
            2,
        ),
        (
            r"\bal (?:drie|twee|vier|\d+) keer\b|\bdeja (?:trois|deux|\d+) fois\b|\balready (?:three|two|\d+) times\b|\bnog steeds\b|\btoujours pas\b|\bstill not\b|\bnooit\b|\bjamais\b|\bnever\b",
            1.5,
        ),
        (r"\bniemand\b|\bpersonne\b|\bnobody\b|\bno one\b|\bwachten\b|\battendre\b|\bwaiting\b", 0.5),
    ],
    Category.general_question: [
        (
            r"\bvraag\b|\bquestion\b|\binformatie\b|\binfo\w*\b|\bweten\b|\bsavoir\b|\bwonder\w*|\bhoe\b|\bcomment\b|\bhow\b",
            1,
        ),
        (
            r"\bopeningsuren\b|\bhoraires?\b|\bopening hours\b|\bverhuis\w*|\bdemenag\w*|\bmoving\b|\bcontract\w*|\bcontrat\b|\bprivacy\b|\bgdpr\b|\brgpd\b|\bfilter\w*|\bfiltre\w*",
            1.5,
        ),
    ],
    Category.not_support: [
        (
            r"\bunsubscribe\b|\buitschrijven\b|\bdesinscri\w*|\bnewsletter\b|\bnieuwsbrief\b|\bwebinar\b|\bpromo\w*|\bkorting\b|\bdiscount\b|\boffre speciale\b",
            2.5,
        ),
        (
            r"\bseo\b|\bleads?\b|\bmarketing\b|\bpartnership\b|\bsamenwerking\b|\bpartenariat\b|\bcrypto\b|\binvest\w*|\bgoogle ranking\b|\bour (?:agency|services|platform)\b",
            2,
        ),
        (
            r"\bout of office\b|\bafwezig\b|\babsent\b|\bautomatic reply\b|\bundeliverable\b|\bmailer-daemon\b",
            3,
        ),
    ],
}

_COMPILED = {cat: [(re.compile(p), w) for p, w in pats] for cat, pats in _KEYWORDS.items()}

_INVOICE = re.compile(r"\bINV-\d{4}-\d{5}\b", re.IGNORECASE)
_CONTRACT = re.compile(r"\bCTR-\d{5}\b", re.IGNORECASE)
_SERIAL = re.compile(
    r"\b(?:NW-\d{4}-\d{5}-[0-9X]|AT-(?:LG|NM)-\d{8}-[A-Z]|PL-\d{4}-\d{6}-\d)\b", re.IGNORECASE
)
_ERROR = re.compile(r"\b([EFPHA]\d{1,2})\b")
_PHONE = re.compile(r"(?:\+32|0032|0)[\s./-]?(?:\d[\s./-]?){8,9}\d?")
_MODEL = re.compile(
    r"\b(NW-(?:AQ6|AQ9|AQ12|GEO10|HY5)|AT-(?:CONDENSA-24|CONDENSA-30|COMBI-28|COMBI-35)|PL-(?:D300|D450|C200))\b",
    re.IGNORECASE,
)
_NEG = re.compile(
    r"\bschandalig\b|\bwoedend\b|\bboos\b|\bontevreden\b|\bonaanvaardbaar\b|\bfurieux\b|\bmecontent\b|\binacceptable\b"
    r"|\bangry\b|\bfurious\b|\bunacceptable\b|\bdisappointed\b|\bteleurgesteld\b|\bdecu\b|\bkoud\b|\bfroid\b|\bcold\b"
    r"|\bdringend\b|\burgent\b|\bpanne\b|\bkapot\b|\bdefect\b|\bbroken\b|!{2,}"
)
_POS = re.compile(
    r"\btevreden\b|\bsuper\b|\bgeweldig\b|\bsatisfait\b|\bravi\b|\bgreat\b|\bexcellent\b|\bhappy\b|\bthanks? a lot\b|\bmerci beaucoup\b"
)


def extract_fields(text: str, from_name: str | None = None) -> Extracted:
    serial = _SERIAL.search(text)
    err = None
    for m in _ERROR.finditer(text):
        if find_error_code(m.group(1)):
            err = m.group(1).upper()
            break
    model = _MODEL.search(text)
    brand: str | None = None
    if serial:
        brand = check_serial(serial.group(0)).brand_id
    if brand is None and model:
        code = model.group(1).upper()
        brand = {"NW": "noordwind", "AT": "ardenne_thermique", "PL": "polderlucht"}[code[:2]]
    if brand is None:
        f = fold(text)
        for b in load_brands()["brands"]:
            if fold(b["name"]) in f:
                brand = b["id"]
                break
    phone = _PHONE.search(text)
    inv = _INVOICE.search(text)
    ctr = _CONTRACT.search(text)
    return Extracted(
        name=from_name,
        phone=phone.group(0).strip() if phone else None,
        brand=brand,
        model=model.group(1).upper() if model else None,
        serial=serial.group(0).upper() if serial else None,
        error_code=err,
        invoice_number=inv.group(0).upper() if inv else None,
        contract_number=ctr.group(0).upper() if ctr else None,
    )


def classify_by_rules(
    *, subject: str, body: str, from_name: str | None, received_at: datetime, has_attachments: bool = False
) -> Classification:
    text = f"{subject}\n{body}"
    f = fold(text)
    scores: dict[Category, float] = {c: 0.0 for c in Category}
    for cat, pats in _COMPILED.items():
        for pat, w in pats:
            hits = len(pat.findall(f))
            if hits:
                scores[cat] += w * min(hits, 3)
    if mentions_no_heating(text):
        scores[Category.breakdown] += 3
    safety = check_safety(text)
    if scores[Category.warranty_claim] >= 3 and has_attachments:
        scores[Category.warranty_claim] += 2
    if safety.triggered:
        category = Category.safety
    else:
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], list(Category).index(kv[0])))
        category = ranked[0][0] if ranked[0][1] > 0 else Category.general_question
    top = scores[category] if category != Category.safety else 10.0
    second = sorted(scores.values(), reverse=True)[1] if not safety.triggered else 0.0
    confidence = 0.95 if safety.triggered else round(min(0.9, 0.45 + 0.1 * (top - second)), 2)

    lang = language_hint(text)
    neg = len(_NEG.findall(f))
    sentiment = (
        "negative"
        if neg >= 2 or category == Category.complaint
        else ("positive" if _POS.search(f) else "neutral")
    )

    if category == Category.safety:
        priority = Priority.urgent
    elif category == Category.breakdown:
        priority = (
            Priority.high
            if (received_at.month in {11, 12, 1, 2, 3} and mentions_no_heating(text))
            else Priority.normal
        )
    elif category == Category.not_support:
        priority = Priority.low
    elif category == Category.complaint:
        priority = Priority.high if neg >= 3 else Priority.normal
    else:
        priority = Priority.normal

    extracted = extract_fields(text, from_name)
    missing: list[str] = []
    if category in (Category.breakdown, Category.warranty_claim):
        if not extracted.serial:
            missing.append("serial number")
        if not extracted.error_code and category == Category.breakdown:
            missing.append("error code shown on the display")
    if category == Category.invoice_billing and not extracted.invoice_number:
        missing.append("invoice number")

    first = re.split(r"(?<=[.!?])\s+", " ".join(body.split()))[0][:180] if body.strip() else subject
    summary = (
        f"Customer email classified by keyword rules as {category.value.replace('_', ' ')}"
        f" (language {lang}). Subject: {subject[:100]!r}. Opening line: {first!r}."
    )
    return Classification(
        category=category,
        priority=priority,
        language=lang if lang in ("nl", "fr", "en") else "other",  # type: ignore[arg-type]
        sentiment=sentiment,  # type: ignore[arg-type]
        safety_concern=safety.triggered,
        needs_human=category
        not in (Category.general_question, Category.maintenance_booking, Category.invoice_billing),
        confidence=confidence,
        summary_en=summary,
        extracted=extracted,
        missing_info=missing,
    )
