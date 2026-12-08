import pytest

from app.domain.safety_rules import check_safety

POSITIVE = [
    ("nl", "Ik ruik een beetje gas in de keuken, geen haast", "gas"),
    ("nl", "Er hangt een gaslucht in de kelder", "gas"),
    ("nl", "De CO-melder piept al de hele ochtend", "co"),
    ("nl", "Er komt rook uit de buitenunit", "smoke"),
    ("nl", "Ik zag vonken bij de ketel", "sparks"),
    ("nl", "Er lekt water op het stopcontact naast de warmtepomp", "water_electrics"),
    ("fr", "Ça sent un peu le gaz dans la cave", "gas"),
    ("fr", "Notre détecteur de CO sonne", "co"),
    ("fr", "Il y a de la fumée qui sort de la chaudière", "smoke"),
    ("fr", "Des étincelles sortent du boîtier", "sparks"),
    ("fr", "Une fuite d'eau coule sur le tableau électrique", "water_electrics"),
    ("en", "It smells a bit like gas near the boiler, no rush", "gas"),
    ("en", "Our carbon monoxide alarm went off", "co"),
    ("en", "The outdoor unit is smoking", "smoke"),
    ("en", "The unit is sparking and there's a burning smell", "sparks"),
    ("en", "Water is dripping onto the fuse box", "water_electrics"),
    ("any", "Display shows A01", "co"),
]

NEGATIVE = [
    "Er is geen gaslucht, maar de ketel geeft F28",
    "Je ne sens pas d'odeur de gaz, mais la chaudière affiche F28",
    "No gas smell, just no heating",
    "De rookmelder moet een nieuwe batterij hebben",
    "Ik heb geen warm water, ik heb de stekker even uitgetrokken",
    "Nous n'avons plus de chauffage depuis hier",
    "Can you book my annual maintenance?",
    "Mijn factuur INV-2026-00123 klopt niet",
]


@pytest.mark.parametrize(("lang", "text", "kind"), POSITIVE)
def test_safety_positive(lang: str, text: str, kind: str) -> None:
    r = check_safety(text)
    assert r.triggered, (lang, text)
    assert kind in r.kinds


@pytest.mark.parametrize("text", NEGATIVE)
def test_safety_negative(text: str) -> None:
    assert not check_safety(text).triggered, text


def test_negated_match_is_reported_but_not_triggering() -> None:
    r = check_safety("geen gaslucht")
    assert not r.triggered
    assert any(m.negated for m in r.matches)


@pytest.mark.parametrize(
    "text",
    [
        "Pas de chauffage et fuite de gaz.",
        "En plus, ça sent le gaz.",
        "De plus, odeur de gaz dans la cave.",
        "No idea why, smells like gas in the hallway.",
        "Geen idee, gaslucht in de kelder.",
        "Geen warm water maar wel een gaslucht bij de ketel.",
    ],
)
def test_negation_does_not_cross_clauses(text: str) -> None:
    assert check_safety(text).triggered, text


def test_ne_plus_still_negates() -> None:
    assert not check_safety("Ça ne sent plus le gaz depuis hier").triggered


def test_water_rule_keeps_looking_after_negated_pair() -> None:
    assert check_safety(
        "Geen lekkage bij het stopcontact, maar het water druppelt op de zekeringkast."
    ).triggered
    assert check_safety(
        "No water leak near the plug earlier, now water is dripping onto the fuse box."
    ).triggered
