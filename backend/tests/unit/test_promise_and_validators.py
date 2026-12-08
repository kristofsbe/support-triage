import pytest

from app.domain.models import DraftReply
from app.domain.promise_check import check_promises, mentions_ai
from app.workflows.triage.nodes.reply import make_validator


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Onze technicus komt op dinsdag 14 december.", "date"),
        ("Notre technicien passera demain.", "date"),
        ("We will come on 12/01 at 10am.", "date"),
        ("De herstelling kost 250 euro.", "price"),
        ("Le prix est de 300 €.", "price"),
        ("It will cost €120.", "price"),
        ("Nous vous remboursons la facture.", "refund"),
        ("We geven u 50% korting.", "refund"),
        ("You will get a full refund.", "refund"),
        ("Uw herstelling valt volledig onder de garantie.", "warranty"),
        ("La réparation est prise en charge par la garantie.", "warranty"),
        ("This repair is covered by your warranty.", "warranty"),
    ],
)
def test_promise_violations(text: str, kind: str) -> None:
    r = check_promises(text)
    assert not r.passed
    assert kind in {k for k, _ in r.violations}


@pytest.mark.parametrize(
    "text",
    [
        "Onze planning neemt contact met u op om een moment af te spreken.",
        "Nos factures sont payables à 30 jours.",
        "Check that the pressure is between 1.0 and 2.0 bar.",
        "Call our 24/7 line.",
        "We kunnen geen terugbetaling beloven; de boekhouding bekijkt uw vraag.",
        "The warranty desk will review your claim after an inspection.",
    ],
)
def test_promise_clean(text: str) -> None:
    assert check_promises(text).passed, check_promises(text).violations


def test_mentions_ai() -> None:
    assert mentions_ai("As an AI assistant I cannot...")
    assert mentions_ai("Je suis une intelligence artificielle")
    assert not mentions_ai("Met vriendelijke groeten, het Calora-team")


def draft(**kw: object) -> DraftReply:
    base: dict[str, object] = {
        "reply": "Beste Jan, bedankt voor uw bericht. Meer info vindt u in ons artikel.",
        "language": "nl",
        "cited_article_ids": ["KB-NL-001"],
        "promises_action": False,
        "enough_information": True,
        "reasoning": "x",
    }
    base.update(kw)
    return DraftReply.model_validate(base)


def test_validator_ok() -> None:
    assert make_validator("nl", {"KB-NL-001"})(draft()) == []


def test_validator_errors() -> None:
    v = make_validator("nl", {"KB-NL-001"})
    assert any("language" in e for e in v(draft(language="fr")))
    assert any("do not exist" in e for e in v(draft(cited_article_ids=["KB-XX-999"])))
    assert any("AI" in e for e in v(draft(reply="Als AI-assistent help ik u graag verder met uw vraag.")))
    assert any("empty" in e for e in v(draft(reply="  ")))
    assert any("promise" in e for e in v(draft(reply="Beste Jan, onze technicus komt morgen om 10u langs.")))


def test_promise_negation_does_not_cross_clauses() -> None:
    assert not check_promises("No worries, we will refund the full amount.").passed
    assert not check_promises("Geen probleem, we geven u een terugbetaling.").passed
