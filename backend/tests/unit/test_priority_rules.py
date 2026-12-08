from datetime import datetime

from app.domain.models import Category, Priority
from app.domain.priority_rules import apply_priority_rules, mentions_no_heating

WINTER = datetime(2027, 1, 15, 8, 0)
SUMMER = datetime(2026, 7, 15, 8, 0)


def test_no_heating_phrases() -> None:
    for t in [
        "We hebben geen verwarming meer",
        "De warmtepomp werkt niet sinds vannacht",
        "Nous n'avons plus de chauffage",
        "La chaudière est en panne et il fait froid",
        "No heating since this morning",
        "The heat pump stopped working",
    ]:
        assert mentions_no_heating(t), t
    assert not mentions_no_heating("Ik wil mijn onderhoud boeken")


def test_safety_is_urgent() -> None:
    r = apply_priority_rules(
        model_priority=Priority.low,
        category=Category.breakdown,
        safety=True,
        text="",
        received_at=SUMMER,
        vulnerable=False,
    )
    assert r.priority == Priority.urgent


def test_winter_no_heating_at_least_high() -> None:
    r = apply_priority_rules(
        model_priority=Priority.normal,
        category=Category.breakdown,
        safety=False,
        text="geen verwarming",
        received_at=WINTER,
        vulnerable=False,
    )
    assert r.priority == Priority.high
    assert "winter_no_heating_high" in r.reasons


def test_summer_no_heating_unchanged() -> None:
    r = apply_priority_rules(
        model_priority=Priority.normal,
        category=Category.breakdown,
        safety=False,
        text="geen verwarming",
        received_at=SUMMER,
        vulnerable=False,
    )
    assert r.priority == Priority.normal


def test_never_lowers_model_priority() -> None:
    r = apply_priority_rules(
        model_priority=Priority.urgent,
        category=Category.breakdown,
        safety=False,
        text="geen verwarming",
        received_at=WINTER,
        vulnerable=False,
    )
    assert r.priority == Priority.urgent


def test_vulnerable_breakdown_urgent() -> None:
    r = apply_priority_rules(
        model_priority=Priority.normal,
        category=Category.breakdown,
        safety=False,
        text="E47",
        received_at=SUMMER,
        vulnerable=True,
    )
    assert r.priority == Priority.urgent


def test_vulnerable_invoice_not_bumped() -> None:
    r = apply_priority_rules(
        model_priority=Priority.normal,
        category=Category.invoice_billing,
        safety=False,
        text="factuur",
        received_at=WINTER,
        vulnerable=True,
    )
    assert r.priority == Priority.normal
