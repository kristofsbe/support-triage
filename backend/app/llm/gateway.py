"""LlmGateway: the one place where model calls happen.

Modes (`LLM_MODE`):
- `live`   – call the model through PydanticAI.
- `record` – call the model and write a cassette (cassettes that already exist in the record set are
             replayed, so re-running a record pass only pays for new inputs; `force_record` re-records).
- `replay` – read the cassette for (model, prompt version, input hash); on a miss fall back to `fake`
             (logged, source=`fake_fallback`) unless `strict_replay` is set.
- `fake`   – deterministic output: a hand-written synthetic fixture for known demo emails, otherwise
             the node's heuristic fake. Never touches the network.

Retries are NOT done here (NF3): the Anthropic/OpenAI clients are built with `max_retries=0`, transient
errors are raised as `TransientLlmError`, and Celery's `autoretry_for` retries the whole task.
The only in-gateway retry is the output-validator retry (PydanticAI `ModelRetry`, max 1), which is a
quality retry, not a transport retry.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from app.core.logging import get_logger
from app.core.settings import LlmMode, Settings
from app.engine.workflow import stable_hash
from app.llm.cassettes import Cassette, CassetteStore, cassette_key
from app.llm.pricing import cost_usd
from app.llm.prompts import PromptSpec

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

log = get_logger(__name__)

Source = Literal["live", "record", "replay", "replay_synthetic", "fake", "fake_fallback", "fixture"]


class TransientLlmError(Exception):
    """Rate limit, overload, timeout or connection problem: safe to retry the task later."""


class PermanentLlmError(Exception):
    """Bad request, auth failure, missing cassette in strict replay: do not retry."""


Validator = Callable[[Any], list[str]]


@dataclass
class LlmCall[T: BaseModel]:
    node: str
    prompt: PromptSpec
    model: str
    output_type: type[T]
    system: str
    user: str
    cassette_input: dict[str, Any]
    fake: Callable[[], T]
    fixture_id: str | None = None
    tools: Sequence[Any] = ()
    deps: Any = None
    validator: Validator | None = None
    model_settings: dict[str, Any] = field(default_factory=dict)


@dataclass
class LlmResult[T: BaseModel]:
    output: T
    source: Source
    model: str
    prompt_name: str
    prompt_version: str
    input_hash: str
    cassette_key: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    attempts: int = 1
    validation_errors: list[str] = field(default_factory=list)


class FixtureBook:
    """Hand-written synthetic outputs, keyed by fixture id (the email's Message-ID) and prompt name."""

    def __init__(self, entries: dict[str, dict[str, dict[str, Any]]] | None = None) -> None:
        self.entries = entries or {}

    @classmethod
    def load_dir(cls, directory: Path) -> FixtureBook:
        entries: dict[str, dict[str, dict[str, Any]]] = {}
        if directory.exists():
            for p in sorted(directory.glob("*.json")):
                data = json.loads(p.read_text(encoding="utf-8"))
                for fid, prompts in data.get("fixtures", {}).items():
                    entries.setdefault(fid, {}).update(prompts)
        return cls(entries)

    def get(self, fixture_id: str | None, prompt_name: str) -> dict[str, Any] | None:
        if fixture_id is None:
            return None
        return self.entries.get(fixture_id, {}).get(prompt_name)


ModelFactory = Callable[[str], Any]
AgentRunner = Callable[[LlmCall[Any]], Awaitable[tuple[BaseModel, int, int, int, int, int]]]


class LlmGateway:
    def __init__(
        self,
        settings: Settings,
        *,
        mode: LlmMode | None = None,
        store: CassetteStore | None = None,
        fixtures: FixtureBook | None = None,
        model_factory: ModelFactory | None = None,
        record_set: str = "recorded",
        fake_record_set: str | None = None,
        strict_replay: bool = False,
        force_record: bool = False,
    ) -> None:
        self.settings = settings
        self.mode: LlmMode = mode or settings.llm_mode
        self.store = store or CassetteStore(settings.cassette_dir, settings.cassette_sets)
        self.fixtures = (
            fixtures
            if fixtures is not None
            else FixtureBook.load_dir(settings.cassette_dir / "synthetic" / "_fixtures")
        )
        self.model_factory = model_factory or self._default_model_factory
        self.record_set = record_set
        self.fake_record_set = fake_record_set
        self.strict_replay = strict_replay
        self.force_record = force_record
        self.calls: list[LlmResult[Any]] = []

    # ------------------------------------------------------------------ public
    async def run[T: BaseModel](self, call: LlmCall[T]) -> LlmResult[T]:
        ihash = stable_hash(call.cassette_input)
        key = cassette_key(call.model, call.prompt.name, call.prompt.version, ihash)
        base: dict[str, Any] = {
            "model": call.model,
            "prompt_name": call.prompt.name,
            "prompt_version": call.prompt.version,
            "input_hash": ihash,
            "cassette_key": key,
        }
        if self.mode == "fake":
            res = self._fake(call, base)
            if self.fake_record_set:
                self._write(self.fake_record_set, call, res, synthetic=True)
        elif self.mode == "replay":
            res = self._replay(call, base) or self._miss(call, base)
        elif (
            self.mode == "record"
            and not self.force_record
            and (cached := self._replay(call, base, sets=[self.record_set]))
        ):
            res = cached  # record mode only calls the model for cassettes that don't exist yet
        else:  # live / record
            res = await self._live(call, base)
            if self.mode == "record":
                self._write(self.record_set, call, res, synthetic=False)
        self.calls.append(res)
        log.info(
            "llm.call",
            node=call.node,
            source=res.source,
            model=res.model,
            prompt=call.prompt.ref,
            input_hash=ihash[:12],
            tokens_in=res.input_tokens,
            tokens_out=res.output_tokens,
            cost_usd=round(res.cost_usd, 6),
            latency_ms=res.latency_ms,
        )
        return res

    # ------------------------------------------------------------------ modes
    def _fake[T: BaseModel](self, call: LlmCall[T], base: dict[str, Any]) -> LlmResult[T]:
        t0 = time.perf_counter()
        fixture = self.fixtures.get(call.fixture_id, call.prompt.name)
        if fixture is not None:
            output = call.output_type.model_validate(fixture)
            source: Source = "fixture"
        else:
            output = call.fake()
            source = "fake"
        errors = call.validator(output) if call.validator else []
        return LlmResult(
            output=output,
            source=source,
            latency_ms=int((time.perf_counter() - t0) * 1000),
            validation_errors=errors,
            **base,
        )

    def _replay[T: BaseModel](
        self, call: LlmCall[T], base: dict[str, Any], sets: list[str] | None = None
    ) -> LlmResult[T] | None:
        store = CassetteStore(self.store.root, sets) if sets else self.store
        found = store.get(call.prompt.name, base["cassette_key"])
        if found is None:
            return None
        set_name, c = found
        output = call.output_type.model_validate(c.output)
        errors = call.validator(output) if call.validator else c.validation_errors
        return LlmResult(
            output=output,
            source="replay_synthetic" if (c.synthetic or set_name == "synthetic") else "replay",
            input_tokens=c.input_tokens,
            output_tokens=c.output_tokens,
            cost_usd=c.cost_usd,
            latency_ms=c.latency_ms,
            attempts=c.attempts,
            validation_errors=errors,
            **base,
        )

    def _miss[T: BaseModel](self, call: LlmCall[T], base: dict[str, Any]) -> LlmResult[T]:
        if self.strict_replay:
            raise PermanentLlmError(f"no cassette for {call.prompt.ref} key={base['cassette_key']}")
        log.warning("llm.replay_miss", node=call.node, prompt=call.prompt.ref, key=base["cassette_key"])
        res = self._fake(call, base)
        res.source = "fake_fallback" if res.source == "fake" else res.source
        return res

    async def _live[T: BaseModel](self, call: LlmCall[T], base: dict[str, Any]) -> LlmResult[T]:
        import pydantic_ai
        from pydantic_ai import Agent, ModelRetry, NativeOutput, PromptedOutput, RunContext, ToolOutput
        from pydantic_ai.exceptions import (
            ModelAPIError,
            ModelHTTPError,
            UnexpectedModelBehavior,
        )

        permanent_api_errors = tuple(
            getattr(pydantic_ai, n)
            for n in (
                "ModelAuthenticationError",
                "ModelFeatureUnsupportedError",
                "ModelNotFoundError",
                "ModelSchemaTooComplexError",
                "ModelContextWindowExceededError",
                "ModelRequestRejectedError",
            )
            if hasattr(pydantic_ai, n)
        )

        model = self.model_factory(call.model)
        output_mode = self.settings.llm_output_mode
        output_spec: Any = (
            call.output_type  # a decision model (Jev) answers the output fields as typed questions
            if call.model.startswith("typesafe:")
            else NativeOutput(call.output_type)
            if output_mode == "native"
            else ToolOutput(call.output_type)
            if output_mode == "tool"
            else PromptedOutput(call.output_type)
        )
        agent: Agent[Any, T] = Agent(
            model,
            output_type=output_spec,
            instructions=call.system,
            tools=list(call.tools),
            retries={"output": 1, "tools": 1},
            defer_model_check=True,
        )
        errors_seen: list[str] = []
        attempts = {"n": 0}

        @agent.output_validator
        async def _validate(ctx: RunContext[Any], out: T) -> T:  # pyright: ignore[reportUnusedFunction]
            attempts["n"] = ctx.retry + 1
            if call.validator is None:
                return out
            errs = call.validator(out)
            if errs and ctx.retry < 1:
                errors_seen.extend(errs)
                raise ModelRetry("Fix these problems and answer again: " + "; ".join(errs))
            return out

        t0 = time.perf_counter()
        try:
            result = await agent.run(
                call.user,
                deps=call.deps,
                model_settings=self._settings_for(call),  # pyright: ignore[reportArgumentType]
                timeout=self.settings.llm_timeout_s,
            )
        except permanent_api_errors as exc:
            raise PermanentLlmError(f"{type(exc).__name__}: {exc}") from exc
        except ModelHTTPError as exc:
            if exc.status_code in (408, 409, 425, 429, 500, 502, 503, 504, 529):
                raise TransientLlmError(f"{exc.status_code} from model API") from exc
            raise PermanentLlmError(f"{exc.status_code} from model API") from exc
        except (ModelAPIError, TimeoutError) as exc:
            raise TransientLlmError(type(exc).__name__) from exc
        except UnexpectedModelBehavior as exc:
            raise PermanentLlmError(f"unexpected model behaviour: {exc}") from exc
        latency = int((time.perf_counter() - t0) * 1000)
        u = result.usage
        cache_read = getattr(u, "cache_read_tokens", 0) or 0
        cache_write = getattr(u, "cache_write_tokens", 0) or 0
        final_errors = call.validator(result.output) if call.validator else []
        return LlmResult(
            output=result.output,
            source="record" if self.mode == "record" else "live",
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cost_usd=cost_usd(call.model, u.input_tokens, u.output_tokens, cache_read, cache_write),
            latency_ms=latency,
            attempts=max(attempts["n"], 1),
            validation_errors=final_errors,
            **base,
        )

    # ------------------------------------------------------------------ helpers
    def _settings_for(self, call: LlmCall[Any]) -> dict[str, Any]:
        if call.model.startswith("typesafe:"):
            return dict(call.model_settings)
        s: dict[str, Any] = {"max_tokens": 4096}
        if call.model.startswith("anthropic:"):
            s["anthropic_effort"] = "low" if "haiku" in call.model else "medium"
        s.update(call.model_settings)
        return s

    def _write(self, set_name: str, call: LlmCall[Any], res: LlmResult[Any], *, synthetic: bool) -> None:
        cassette = Cassette(
            key=res.cassette_key,
            model=res.model,
            prompt_name=res.prompt_name,
            prompt_version=res.prompt_version,
            input_hash=res.input_hash,
            input_preview={k: (str(v)[:200]) for k, v in call.cassette_input.items()},
            output=res.output.model_dump(mode="json"),
            input_tokens=res.input_tokens,
            output_tokens=res.output_tokens,
            cost_usd=res.cost_usd,
            latency_ms=res.latency_ms,
            attempts=res.attempts,
            validation_errors=res.validation_errors,
            synthetic=synthetic,
        )
        if synthetic:
            # synthetic cassettes are rebuilt from fixtures; fixed values keep rebuilds diff-free
            cassette.recorded_at = datetime(2026, 12, 8, tzinfo=UTC)
            cassette.latency_ms = 0
        self.store.put(set_name, cassette)

    def _default_model_factory(self, model: str) -> Any:
        provider, _, name = model.partition(":")
        if provider == "anthropic":
            from anthropic import AsyncAnthropic
            from pydantic_ai.models.anthropic import AnthropicModel
            from pydantic_ai.providers.anthropic import AnthropicProvider

            key = self.settings.anthropic_api_key
            if key is None:
                raise PermanentLlmError("ANTHROPIC_API_KEY is not set (use LLM_MODE=replay or fake)")
            client = AsyncAnthropic(
                api_key=key.get_secret_value(),
                base_url=self.settings.anthropic_api_url,
                max_retries=0,
                timeout=self.settings.llm_timeout_s,
            )
            return AnthropicModel(name, provider=AnthropicProvider(anthropic_client=client))
        if provider == "typesafe":
            from pydantic_ai.models.typesafe import TypeSafeModel
            from pydantic_ai.providers.typesafe import TypeSafeProvider
            from typesafe_sdk import AsyncTypeSafeClient, RetryPolicy

            key = self.settings.typesafe_api_key
            if key is None:
                raise PermanentLlmError("TYPESAFE_API_KEY is not set")
            client = AsyncTypeSafeClient(
                api_key=key.get_secret_value(),
                retry=RetryPolicy(max_retries=0),  # retries live in Celery (NF3)
                timeout=self.settings.llm_timeout_s,
            )
            return TypeSafeModel(name, provider=TypeSafeProvider(typesafe_client=client))
        if provider == "test":
            from pydantic_ai.models.test import TestModel

            return TestModel()
        raise PermanentLlmError(f"unknown model provider in {model!r}")
