"""Heuristic fake reply used in LLM_MODE=fake (and as the replay fallback). Deterministic, grounded in the
top retrieved article, and written so that it passes the validators for routine categories."""

from __future__ import annotations

from app.domain.models import Category, DraftReply, ReplyLanguage

_GREETING = {"nl": "Beste {name},", "fr": "Bonjour {name},", "en": "Dear {name},"}
_ANON = {"nl": "klant", "fr": "Madame, Monsieur", "en": "customer"}
_THANKS = {
    "nl": "Bedankt voor uw bericht.",
    "fr": "Merci pour votre message.",
    "en": "Thank you for your message.",
}
_BODY: dict[str, dict[str, str]] = {
    "nl": {
        Category.maintenance_booking: "Uw jaarlijks onderhoud kunt u aanvragen via het klantenportaal of door op deze e-mail te antwoorden. Onze planning neemt daarna contact met u op om een moment af te spreken en bevestigt dat per sms.",
        Category.invoice_billing: "Onze facturen zijn betaalbaar binnen 30 dagen, via overschrijving met de gestructureerde mededeling of via domiciliëring. Heeft u een vraag over een specifieke factuur, dan bekijkt onze boekhouding die graag met u.",
        Category.general_question: "Hieronder vindt u de belangrijkste informatie over uw vraag.",
        "default": "Een collega bekijkt uw vraag en neemt zo snel mogelijk contact met u op.",
    },
    "fr": {
        Category.maintenance_booking: "Vous pouvez demander votre entretien annuel via le portail client ou en répondant à cet e-mail. Notre service planning vous contactera ensuite pour convenir d'un moment et vous le confirmera par SMS.",
        Category.invoice_billing: "Nos factures sont payables à 30 jours, par virement avec la communication structurée ou par domiciliation. Pour une question sur une facture précise, notre comptabilité l'examinera volontiers avec vous.",
        Category.general_question: "Vous trouverez ci-dessous les informations principales concernant votre question.",
        "default": "Un collègue examine votre demande et vous recontactera dès que possible.",
    },
    "en": {
        Category.maintenance_booking: "You can request your annual maintenance through the customer portal or by replying to this email. Our planning team will then contact you to agree on a moment and confirm it by text message.",
        Category.invoice_billing: "Our invoices are payable within 30 days, by bank transfer with the structured reference or by direct debit. If you have a question about a specific invoice, our accounts team will gladly look into it with you.",
        Category.general_question: "Below you will find the key information about your question.",
        "default": "A colleague is looking into your request and will get back to you as soon as possible.",
    },
}
_MORE = {
    "nl": 'Meer uitleg vindt u in ons artikel "{title}".',
    "fr": "Vous trouverez plus d'explications dans notre article « {title} ».",
    "en": 'You can find more details in our article "{title}".',
}
_SIGN = {
    "nl": "Met vriendelijke groeten,\nHet Calora-team",
    "fr": "Cordialement,\nL'équipe Calora",
    "en": "Kind regards,\nThe Calora team",
}


def fake_reply(
    *, language: ReplyLanguage, category: Category, name: str | None, top_article: tuple[str, str] | None
) -> DraftReply:
    body = _BODY[language].get(category, _BODY[language]["default"])
    parts = [_GREETING[language].format(name=name or _ANON[language]), "", f"{_THANKS[language]} {body}"]
    cited: list[str] = []
    if top_article:
        parts += ["", _MORE[language].format(title=top_article[1])]
        cited.append(top_article[0])
    parts += ["", _SIGN[language]]
    routine = category in (Category.maintenance_booking, Category.invoice_billing, Category.general_question)
    return DraftReply(
        reply="\n".join(parts),
        language=language,
        cited_article_ids=cited,
        promises_action=False,
        enough_information=routine and bool(top_article),
        reasoning="Heuristic fake reply (LLM_MODE=fake): template for the category plus the top retrieved article.",
    )
