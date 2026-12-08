from app.domain.decide import DecisionConfig, DecisionInput, Hint, Reason, decide
from app.domain.models import Category, Route


def good(**kw: object) -> DecisionInput:
    base: dict[str, object] = {
        "category": Category.invoice_billing,
        "contact_matched": True,
        "confidence": 0.95,
        "needs_human": False,
        "enough_information": True,
        "promises_action": False,
        "validators_passed": True,
        "citations": 1,
    }
    base.update(kw)
    return DecisionInput.model_validate(base)


def test_all_gates_pass_auto_send() -> None:
    d = decide(good())
    assert d.route == Route.auto_send
    assert d.reasons == []


def test_each_gate_blocks() -> None:
    cases = {
        Reason.category_not_auto_sendable: good(category=Category.breakdown),
        Reason.safety: good(safety_rule=True),
        Reason.unknown_contact: good(contact_matched=False),
        Reason.vulnerable_contact: good(contact_vulnerable=True),
        Reason.low_confidence: good(confidence=0.5),
        Reason.needs_human: good(needs_human=True),
        Reason.not_enough_information: good(enough_information=False),
        Reason.promises_action: good(promises_action=True),
        Reason.validation_failed: good(validators_passed=False),
        Reason.no_citations: good(citations=0),
        Reason.has_attachments: good(has_attachments=True),
        Reason.repeat_contact: good(open_recent_tickets=1),
    }
    for reason, x in cases.items():
        d = decide(x)
        assert d.route == Route.review, reason
        assert d.reasons == [reason], (reason, d.reasons)


def test_threshold_is_configurable() -> None:
    assert decide(good(confidence=0.7), DecisionConfig(threshold=0.6)).route == Route.auto_send
    assert decide(good(confidence=0.7), DecisionConfig(threshold=0.8)).route == Route.review


def test_categories_configurable() -> None:
    cfg = DecisionConfig(auto_send_categories=frozenset({"quote_request"}))
    assert decide(good(category=Category.quote_request), cfg).route == Route.auto_send
    assert decide(good(), cfg).route == Route.review


def test_safety_category_never_auto_sends_even_if_configured() -> None:
    cfg = DecisionConfig(auto_send_categories=frozenset({"safety"}))
    d = decide(good(category=Category.safety), cfg)
    assert d.route == Route.review and Reason.safety in d.reasons


def test_warranty_with_attachment_hint() -> None:
    d = decide(good(category=Category.warranty_claim, has_attachments=True))
    assert Hint.handoff_claim_intake in d.hints
    assert d.route == Route.review


def test_jev_probability_uses_its_own_threshold() -> None:
    cfg = DecisionConfig(threshold=0.85, jev_threshold=0.7)
    assert decide(good(confidence=0.75, confidence_source="jev"), cfg).route == Route.auto_send
    assert decide(good(confidence=0.75), cfg).route == Route.review  # self-reported needs 0.85
    assert decide(good(confidence=0.6, confidence_source="jev"), cfg).reasons == [Reason.low_confidence]


def test_every_reason_code_has_a_one_line_explanation() -> None:
    from app.domain.decide import REASON_TEXT, Reason

    assert set(REASON_TEXT) == set(Reason)
    assert all(t and "\n" not in t for t in REASON_TEXT.values())
