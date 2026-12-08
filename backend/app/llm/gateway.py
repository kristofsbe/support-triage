"""LlmGateway: the one place where model calls happen.

Modes (`LLM_MODE`):
- `live`   – call the model through PydanticAI.
- `record` – like live, and write a cassette. Cassettes that already exist are replayed, so re-running a
             record pass only pays for new inputs (`force_record` re-records).
- `replay` – read the cassette for (model, prompt version, input hash). A miss is an error: replay means
             "exactly what was recorded", so the demo and the evals run offline and deterministically.

Retries are NOT done here (NF3): the model clients are built with `max_retries=0`, transient errors are raised
as `TransientLlmError`, and the Celery task retries. The only in-gateway retry is the output-validator retry
(PydanticAI `ModelRetry`, max 1), which is a quality retry, not a transport retry.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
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

Source = Literal["live", "record", "replay"]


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
    ref: str | None = None  # the email's Message-ID, for logs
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


ModelFactory = Callable[[str], Any]


class LlmGateway:
    def __init__(
        self,
        settings: Settings,
        *,
        mode: LlmMode | None = None,
        store: CassetteStore | None = None,
        model_factory: ModelFactory | None = None,
        force_record: bool = False,
    ) -> None:
        self.settings = settings
        self.mode: LlmMode = mode or settings.llm_mode
        self.store = store or CassetteStore(settings.cassette_dir)
        self.model_factory = model_factory or self._default_model_factory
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
        cached = (
            None
            if self.mode == "live" or (self.mode == "record" and self.force_record)
            else self._replay(call, base)
        )
        if cached is not None:
            res = cached
        elif self.mode == "replay":
            raise PermanentLlmError(
                f"no cassette for {call.prompt.ref} (key {key}, email {call.ref}): record it with LLM_MODE=record"
            )
        else:  # live, or record with a missing cassette
            res = await self._live(call, base)
            if self.mode == "record":
                self._write(call, res)
        self.calls.append(res)
        log.info(
            "llm.call",
            node=call.node,
            ref=call.ref,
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
    def _replay[T: BaseModel](self, call: LlmCall[T], base: dict[str, Any]) -> LlmResult[T] | None:
        c = self.store.get(call.prompt.name, base["cassette_key"])
        if c is None:
            return None
        output = call.output_type.model_validate(c.output)
        errors = call.validator(output) if call.validator else c.validation_errors
        return LlmResult(
            output=output,
            source="replay",
            input_tokens=c.input_tokens,
            output_tokens=c.output_tokens,
            cost_usd=c.cost_usd,
            latency_ms=c.latency_ms,
            attempts=c.attempts,
            validation_errors=errors,
            **base,
        )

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
            retries={"output": 1},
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

    def _write(self, call: LlmCall[Any], res: LlmResult[Any]) -> None:
        self.store.put(
            Cassette(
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
            )
        )

    def _default_model_factory(self, model: str) -> Any:
        provider, _, name = model.partition(":")
        if provider == "anthropic":
            from anthropic import AsyncAnthropic
            from pydantic_ai.models.anthropic import AnthropicModel
            from pydantic_ai.providers.anthropic import AnthropicProvider

            key = self.settings.anthropic_api_key
            if key is None:
                raise PermanentLlmError(
                    "ANTHROPIC_API_KEY is not set (use LLM_MODE=replay to run from cassettes)"
                )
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
        raise PermanentLlmError(f"unknown model provider in {model!r}")
