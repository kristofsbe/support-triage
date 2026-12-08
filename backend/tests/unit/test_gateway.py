import json
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from app.core.settings import Settings
from app.domain.models import Category, Classification, DraftReply, Extracted, Priority
from app.engine import stable_hash
from app.llm.cassettes import cassette_key
from app.llm.gateway import LlmCall, LlmGateway, PermanentLlmError
from app.llm.pricing import cost_usd
from app.llm.prompts import load_prompt
from app.triage.paths import PROMPTS_DIR


def classification(**kw: object) -> Classification:
    base = Classification(
        category=Category.invoice_billing,
        priority=Priority.normal,
        language="nl",
        sentiment="neutral",
        safety_concern=False,
        needs_human=False,
        confidence=0.9,
        summary_en="Asks how to pay.",
        extracted=Extracted(),
        missing_info=[],
    )
    return base.model_copy(update=kw)


def call(model: str = "anthropic:claude-haiku-5-5") -> LlmCall[Classification]:
    prompt = load_prompt(PROMPTS_DIR / "classify.j2")
    return LlmCall(
        node="classify",
        prompt=prompt,
        model=model,
        output_type=Classification,
        system="sys",
        user="user",
        cassette_input={"subject": "Factuur", "body": "hoe betalen?"},
    )


def settings(tmp_path: Path) -> Settings:
    return Settings(cassette_dir=tmp_path, _env_file=None)  # type: ignore[call-arg]


def test_cassette_key_is_stable_and_sensitive() -> None:
    h = stable_hash({"b": 1, "a": [1, 2]})
    assert h == stable_hash({"a": [1, 2], "b": 1})
    k = cassette_key("m", "classify", "1.0", h)
    assert k == cassette_key("m", "classify", "1.0", h)
    assert k != cassette_key("m", "classify", "1.1", h)
    assert k != cassette_key("m2", "classify", "1.0", h)
    assert k != cassette_key("m", "classify", "1.0", stable_hash({"b": 2}))


def test_prompt_frontmatter() -> None:
    p = load_prompt(PROMPTS_DIR / "classify.j2")
    assert p.name == "classify" and p.version and p.model.startswith("anthropic:")
    system, user = p.render(
        brands=[],
        received_at="2026-12-01",
        from_name="Jan",
        from_email="j@x.example",
        subject="S",
        attachments=[],
        body="B",
    )
    assert "Calora" in system and "<subject>S</subject>" in user


async def test_record_then_replay(tmp_path: Path) -> None:
    s = settings(tmp_path)
    out = classification(category=Category.general_question, confidence=0.77)

    def fn(messages, info):  # type: ignore[no-untyped-def]
        return ModelResponse(parts=[TextPart(out.model_dump_json())])

    rec = LlmGateway(s, mode="record", model_factory=lambda _m: FunctionModel(fn))
    r = await rec.run(call())
    assert r.source == "record" and r.output.category == Category.general_question
    files = list((tmp_path / "classify").glob("*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text())
    assert data["prompt_version"] and data["input_hash"] == stable_hash(
        {"subject": "Factuur", "body": "hoe betalen?"}
    )
    rep = LlmGateway(s, mode="replay")
    r2 = await rep.run(call())
    assert r2.source == "replay" and r2.output == r.output


async def test_live_with_function_model_and_validator_retry(tmp_path: Path) -> None:
    """DraftReply path: a reply that fails validation once and is fixed on the single retry."""
    attempts: list[int] = []

    def fn(messages, info: AgentInfo) -> ModelResponse:  # type: ignore[no-untyped-def]
        n = len(attempts)
        attempts.append(n)
        lang = "fr" if n == 0 else "nl"  # first answer in the wrong language
        return ModelResponse(
            parts=[
                TextPart(
                    json.dumps(
                        {
                            "reply": "Beste Jan, onze facturen zijn betaalbaar binnen 30 dagen.",
                            "language": lang,
                            "cited_article_ids": ["KB-NL-006"],
                            "promises_action": False,
                            "enough_information": True,
                            "reasoning": "r",
                        }
                    )
                )
            ]
        )

    prompt = load_prompt(PROMPTS_DIR / "draft_reply.j2")
    gw = LlmGateway(settings(tmp_path), mode="live", model_factory=lambda _m: FunctionModel(fn))
    c: LlmCall[DraftReply] = LlmCall(
        node="draft_reply",
        prompt=prompt,
        model="anthropic:claude-sonnet-5-5",
        output_type=DraftReply,
        system="s",
        user="u",
        cassette_input={"x": 1},
        validator=lambda d: [] if d.language == "nl" else ["wrong language"],
    )
    r = await gw.run(c)
    assert r.source == "live" and r.output.language == "nl" and r.validation_errors == [] and r.attempts == 2
    assert r.input_tokens > 0 and r.cost_usd > 0


def test_pricing() -> None:
    assert cost_usd("anthropic:claude-haiku-5-5", 1_000_000, 0) == pytest.approx(0.10)
    assert cost_usd("anthropic:claude-sonnet-5-5", 0, 1_000_000) == pytest.approx(10.0)
    assert cost_usd("anthropic:claude-sonnet-5-5", 1_000_000, 0, cache_read=1_000_000) == pytest.approx(0.10)
    assert cost_usd("unknown:model", 10, 10) == 0.0


async def test_unsupported_feature_is_permanent(tmp_path: Path) -> None:
    gw = LlmGateway(settings(tmp_path), mode="live", model_factory=lambda _m: TestModel())
    with pytest.raises(PermanentLlmError):
        await gw.run(call())


async def test_missing_key_is_permanent(tmp_path: Path) -> None:
    gw = LlmGateway(settings(tmp_path), mode="live")
    with pytest.raises(PermanentLlmError):
        await gw.run(call())


async def test_record_mode_only_calls_model_for_missing_cassettes(tmp_path: Path) -> None:
    calls: list[int] = []
    out = classification()

    def fn(messages, info):  # type: ignore[no-untyped-def]
        calls.append(1)
        return ModelResponse(parts=[TextPart(out.model_dump_json())])

    s = settings(tmp_path)
    gw = LlmGateway(s, mode="record", model_factory=lambda _m: FunctionModel(fn))
    first = await gw.run(call())
    second = await gw.run(call())
    assert first.source == "record" and second.source == "replay" and len(calls) == 1
    forced = LlmGateway(
        s,
        mode="record",
        model_factory=lambda _m: FunctionModel(fn),
        force_record=True,
    )
    await forced.run(call())
    assert len(calls) == 2


async def test_output_modes_build(tmp_path: Path) -> None:
    out = classification()

    def fn(messages, info):  # type: ignore[no-untyped-def]
        if info.output_tools:
            return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, out.model_dump(mode="json"))])
        return ModelResponse(parts=[TextPart(out.model_dump_json())])

    for mode in ("native", "tool", "prompted"):
        s = Settings(cassette_dir=tmp_path, llm_output_mode=mode, _env_file=None)  # type: ignore[call-arg]
        r = await LlmGateway(s, mode="live", model_factory=lambda _m: FunctionModel(fn)).run(call())
        assert r.output.category == out.category, mode


async def test_typesafe_jev_returns_a_probability(tmp_path: Path) -> None:
    """The real TypeSafeModel mapping, with only the SDK's HTTP call stubbed: a bounded float field comes back
    as Jev's raw probability, retries are off in the SDK client, and cost is computed from input tokens."""
    from types import SimpleNamespace

    from pydantic_ai.models.typesafe import TypeSafeModel
    from pydantic_ai.providers.typesafe import TypeSafeProvider
    from typesafe_sdk import NoulAnswer

    from app.domain.models import CategoryCheck

    seen: dict[str, object] = {}

    class StubClient:
        _config = SimpleNamespace(base_url="https://stub.invalid")

        async def system_one(self, state, questions, **kw):  # type: ignore[no-untyped-def]
            seen["questions"] = questions
            return SimpleNamespace(
                answers={k: NoulAnswer(noul=0.37) for k in questions},
                model="jev-1.13.0",
                usage=SimpleNamespace(input_tokens=1000, output_tokens=0),
                request_id="r1",
            )

    prompt = load_prompt(PROMPTS_DIR / "verify_classification.j2")
    system, user = prompt.render(category="invoice_billing", subject="Factuur", body="Hoe betaal ik?")
    gw = LlmGateway(
        settings(tmp_path),
        mode="live",
        model_factory=lambda _m: TypeSafeModel(
            "jev-latest", provider=TypeSafeProvider(typesafe_client=StubClient())
        ),  # type: ignore[arg-type]
    )
    c: LlmCall[CategoryCheck] = LlmCall(
        node="verify_classification",
        prompt=prompt,
        model="typesafe:jev-latest",
        output_type=CategoryCheck,
        system=system,
        user=user,
        cassette_input={"x": 1},
    )
    r = await gw.run(c)
    assert r.output.correct == pytest.approx(0.37)
    assert list(seen["questions"]) == ["correct"]  # type: ignore[call-overload]
    assert r.cost_usd == pytest.approx(1000 * 0.042 / 1_000_000)


def test_anthropic_client_ignores_ambient_base_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import SecretStr

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://proxy.invalid")
    s = settings(tmp_path)
    s.anthropic_api_key = SecretStr("sk-ant-test")
    model = LlmGateway(s, mode="live")._default_model_factory("anthropic:claude-haiku-5-5")
    assert str(model.client.base_url).startswith("https://api.anthropic.com")


async def test_replay_miss_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(PermanentLlmError, match="no cassette"):
        await LlmGateway(settings(tmp_path), mode="replay").run(call())
