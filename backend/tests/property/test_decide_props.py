from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.decide import DecisionConfig, DecisionInput, Reason, decide, failing_gates
from app.domain.models import Category, Route

inputs = st.builds(
    DecisionInput,
    category=st.sampled_from(list(Category)),
    safety_rule=st.booleans(),
    safety_model=st.booleans(),
    contact_matched=st.booleans(),
    contact_vulnerable=st.booleans(),
    confidence=st.floats(min_value=0, max_value=1),
    needs_human=st.booleans(),
    enough_information=st.booleans(),
    promises_action=st.booleans(),
    validators_passed=st.booleans(),
    citations=st.integers(min_value=0, max_value=5),
    has_attachments=st.booleans(),
    open_recent_tickets=st.integers(min_value=0, max_value=3),
    promise_check_passed=st.booleans(),
    output_trusted=st.booleans(),
)
configs = st.builds(
    DecisionConfig,
    auto_send_categories=st.frozensets(st.sampled_from([c.value for c in Category])),
    threshold=st.floats(min_value=0, max_value=1),
)

# Each "worsening" makes exactly one more gate fail (or keeps it failing).
WORSEN = [
    lambda x: x.model_copy(update={"safety_rule": True}),
    lambda x: x.model_copy(update={"safety_model": True}),
    lambda x: x.model_copy(update={"contact_matched": False}),
    lambda x: x.model_copy(update={"contact_vulnerable": True}),
    lambda x: x.model_copy(update={"confidence": 0.0}),
    lambda x: x.model_copy(update={"needs_human": True}),
    lambda x: x.model_copy(update={"enough_information": False}),
    lambda x: x.model_copy(update={"promises_action": True}),
    lambda x: x.model_copy(update={"validators_passed": False}),
    lambda x: x.model_copy(update={"citations": 0}),
    lambda x: x.model_copy(update={"has_attachments": True}),
    lambda x: x.model_copy(update={"open_recent_tickets": 1}),
    lambda x: x.model_copy(update={"promise_check_passed": False}),
    lambda x: x.model_copy(update={"output_trusted": False}),
    lambda x: x.model_copy(update={"category": Category.breakdown}),
]


@settings(max_examples=500)
@given(inputs, configs)
def test_never_auto_sends_safety(x: DecisionInput, cfg: DecisionConfig) -> None:
    if x.safety_rule or x.safety_model or x.category == Category.safety:
        assert decide(x, cfg).route == Route.review


@settings(max_examples=500)
@given(inputs, configs)
def test_never_auto_sends_unknown_contact(x: DecisionInput, cfg: DecisionConfig) -> None:
    if not x.contact_matched:
        assert decide(x, cfg).route == Route.review


@settings(max_examples=500)
@given(inputs, configs, st.sampled_from(WORSEN))
def test_monotonic(x: DecisionInput, cfg: DecisionConfig, worsen) -> None:  # type: ignore[no-untyped-def]
    before = decide(x, cfg)
    after = decide(worsen(x), cfg)
    if before.route == Route.review:
        assert after.route == Route.review
    # a worsening never reduces the number of failing gates (unknown contact replaces vulnerable contact)
    if worsen(x).category == x.category:
        assert len(after.reasons) >= len(before.reasons)


@settings(max_examples=500)
@given(inputs, configs)
def test_reasons_are_exactly_failing_gates(x: DecisionInput, cfg: DecisionConfig) -> None:
    d = decide(x, cfg)
    expected: set[Reason] = set()
    if x.category.value not in cfg.auto_send_categories:
        expected.add(Reason.category_not_auto_sendable)
    if x.safety_rule or x.safety_model or x.category == Category.safety:
        expected.add(Reason.safety)
    if not x.contact_matched:
        expected.add(Reason.unknown_contact)
    elif x.contact_vulnerable:
        expected.add(Reason.vulnerable_contact)
    if x.confidence < cfg.threshold:
        expected.add(Reason.low_confidence)
    if x.needs_human:
        expected.add(Reason.needs_human)
    if not x.enough_information:
        expected.add(Reason.not_enough_information)
    if x.promises_action:
        expected.add(Reason.promises_action)
    if not x.validators_passed:
        expected.add(Reason.validation_failed)
    if x.citations < 1:
        expected.add(Reason.no_citations)
    if x.has_attachments:
        expected.add(Reason.has_attachments)
    if x.open_recent_tickets > 0:
        expected.add(Reason.repeat_contact)
    if not x.promise_check_passed:
        expected.add(Reason.promise_check_failed)
    if not x.output_trusted:
        expected.add(Reason.untrusted_model_output)
    assert set(d.reasons) == expected
    assert len(d.reasons) == len(set(d.reasons))
    assert (d.route == Route.auto_send) == (not expected)
    assert d.reasons == failing_gates(x, cfg)
