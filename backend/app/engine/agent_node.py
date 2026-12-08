"""AgentNode: a workflow node that calls a model through the LlmGateway and records the audit row."""

from __future__ import annotations

from abc import abstractmethod
from typing import Any, Protocol

from pydantic import BaseModel

from app.engine.workflow import Node, TaskContext
from app.llm.gateway import LlmCall, LlmGateway, LlmResult


class HasGateway(Protocol):
    llm: LlmGateway


class AgentNode[D: HasGateway](Node[D]):
    """Subclasses build the call (prompt, model, inputs, fake) and turn the result into the node output.
    The engine attributes the call's cost and tokens to this step."""

    @abstractmethod
    async def build_call(self, ctx: TaskContext, deps: D) -> LlmCall[Any]: ...

    @abstractmethod
    async def handle(self, ctx: TaskContext, deps: D, result: LlmResult[Any]) -> BaseModel: ...

    async def audit(self, ctx: TaskContext, deps: D, result: LlmResult[Any]) -> None:
        """Optional hook (persist an ai_calls row)."""

    async def run(self, ctx: TaskContext, deps: D) -> BaseModel:
        call = await self.build_call(ctx, deps)
        result = await deps.llm.run(call)
        ctx.record_usage(
            cost_usd=result.cost_usd,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            attempts=result.attempts,
        )
        await self.audit(ctx, deps, result)
        return await self.handle(ctx, deps, result)
