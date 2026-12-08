"""A small DAG workflow engine.

Concepts (inspired by the GenAI Launchpad's vocabulary; the code is original):

- `Node`: one step. `run(ctx)` returns a Pydantic model; the engine persists it as the step output.
- `RouterNode`: a node whose output carries a `route` key that picks the next node.
- `AgentNode`: a node that calls an LLM through the gateway (see `app.triage.nodes`).
- `TaskContext`: the state that flows through the workflow; every completed node's output lives in it.
- `WorkflowSchema`: the DAG (start node, plain edges and router routes).

Each node's output is persisted through a `StepStore`. Running a workflow again skips completed nodes
and re-uses their persisted outputs, which gives idempotent re-runs, crash recovery and resume-after-park.
A node raises `Park` to stop the workflow without completing (e.g. waiting for a human decision).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, ClassVar, Literal, Protocol

from pydantic import BaseModel

from app.core.logging import get_logger

log = get_logger(__name__)

StepStatus = Literal["completed", "failed", "parked"]


def stable_hash(value: Any) -> str:
    """sha256 over canonical JSON (sorted keys). Used for input hashes and cassette keys."""
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


class Park(Exception):
    """Raised by a node to stop the workflow in a waiting state (not completed)."""

    def __init__(self, reason: str, output: BaseModel | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.output = output


@dataclass
class StepUsage:
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    attempts: int = 1

    def add(
        self, cost_usd: float = 0.0, input_tokens: int = 0, output_tokens: int = 0, attempts: int = 1
    ) -> None:
        self.cost_usd += cost_usd
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.attempts = max(self.attempts, attempts)


@dataclass
class StepRecord:
    node: str
    status: StepStatus
    output: dict[str, Any]
    seq: int = 0
    input_hash: str | None = None
    latency_ms: int = 0
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    attempts: int = 1
    error: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None


class StepStore(Protocol):
    async def load(self, run_id: str) -> dict[str, StepRecord]: ...

    async def save(self, run_id: str, record: StepRecord) -> None: ...

    async def delete(self, run_id: str, nodes: set[str]) -> None: ...


class MemoryStepStore:
    """In-memory store for tests and evals."""

    def __init__(self) -> None:
        self.runs: dict[str, dict[str, StepRecord]] = {}

    async def load(self, run_id: str) -> dict[str, StepRecord]:
        return dict(self.runs.get(run_id, {}))

    async def save(self, run_id: str, record: StepRecord) -> None:
        self.runs.setdefault(run_id, {})[record.node] = record

    async def delete(self, run_id: str, nodes: set[str]) -> None:
        for n in nodes:
            self.runs.get(run_id, {}).pop(n, None)


@dataclass
class TaskContext:
    run_id: str
    payload: dict[str, Any]
    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)
    usage: StepUsage = field(default_factory=StepUsage)

    def get[M: BaseModel](self, node: type[Node] | str, model: type[M]) -> M | None:
        name = node if isinstance(node, str) else node.name
        out = self.outputs.get(name)
        return model.model_validate(out) if out is not None else None

    def require[M: BaseModel](self, node: type[Node] | str, model: type[M]) -> M:
        got = self.get(node, model)
        if got is None:
            name = node if isinstance(node, str) else node.name
            raise LookupError(f"node {name!r} has no output in this context")
        return got

    def has(self, node: type[Node] | str) -> bool:
        name = node if isinstance(node, str) else node.name
        return name in self.outputs

    def record_usage(
        self, *, cost_usd: float = 0.0, input_tokens: int = 0, output_tokens: int = 0, attempts: int = 1
    ) -> None:
        self.usage.add(cost_usd, input_tokens, output_tokens, attempts)


class Node[D](ABC):
    """A workflow step. `D` is the dependency container type passed to `run`."""

    name: ClassVar[str]

    @abstractmethod
    async def run(self, ctx: TaskContext, deps: D) -> BaseModel: ...

    def input_hash(self, ctx: TaskContext) -> str | None:
        return None


class RouterNode[D](Node[D]):
    """A node whose output has a `route` field naming the next edge."""

    routes: ClassVar[Mapping[str, str | None]]


@dataclass(frozen=True)
class WorkflowSchema:
    name: str
    start: str
    nodes: Mapping[str, Node[Any]]
    edges: Mapping[str, str | None]  # plain node -> next node (None = end)

    def validate(self) -> None:
        for name, node in self.nodes.items():
            if name != node.name:
                raise ValueError(f"node key {name!r} != node.name {node.name!r}")
            if isinstance(node, RouterNode):
                targets = list(node.routes.values())
            else:
                if name not in self.edges:
                    raise ValueError(f"plain node {name!r} has no edge")
                targets = [self.edges[name]]
            for t in targets:
                if t is not None and t not in self.nodes:
                    raise ValueError(f"{name!r} points to unknown node {t!r}")
        if self.start not in self.nodes:
            raise ValueError("unknown start node")

    def successors(self, name: str) -> set[str]:
        node = self.nodes[name]
        targets = node.routes.values() if isinstance(node, RouterNode) else [self.edges[name]]
        return {t for t in targets if t is not None}

    def downstream(self, name: str) -> set[str]:
        """`name` and every node reachable from it."""
        seen: set[str] = set()
        todo = [name]
        while todo:
            n = todo.pop()
            if n not in seen:
                seen.add(n)
                todo.extend(self.successors(n))
        return seen

    def next_of(self, name: str, output: Mapping[str, Any]) -> str | None:
        node = self.nodes[name]
        if isinstance(node, RouterNode):
            route = str(output.get("route"))
            if route not in node.routes:
                raise ValueError(f"router {name!r} returned unknown route {route!r}")
            return node.routes[route]
        return self.edges[name]


@dataclass
class WorkflowResult:
    status: Literal["completed", "parked"]
    path: list[str]
    executed: list[str]
    parked_at: str | None = None
    park_reason: str | None = None


class StepFailed(Exception):
    def __init__(self, node: str, cause: BaseException) -> None:
        super().__init__(f"node {node!r} failed: {cause!r}")
        self.node = node
        self.cause = cause


class Workflow[D]:
    def __init__(
        self,
        schema: WorkflowSchema,
        store: StepStore,
        max_steps: int = 50,
        span_factory: Callable[[str], AbstractContextManager[Any]] | None = None,
    ) -> None:
        schema.validate()
        self.schema = schema
        self.store = store
        self.max_steps = max_steps
        self.span_factory = span_factory or (lambda _name: contextlib.nullcontext())

    async def reset_from(self, run_id: str, node: str) -> set[str]:
        """Forget the persisted steps of `node` and everything downstream of it, so the next run re-executes
        them (e.g. a new human decision must replace an earlier one that failed before anything was sent)."""
        nodes = self.schema.downstream(node)
        await self.store.delete(run_id, nodes)
        return nodes

    async def run(self, ctx: TaskContext, deps: D) -> WorkflowResult:
        existing = await self.store.load(ctx.run_id)
        for name, rec in existing.items():
            if rec.status == "completed":
                ctx.outputs[name] = rec.output
        path: list[str] = []
        executed: list[str] = []
        current: str | None = self.schema.start
        seq = 0
        while current is not None:
            seq += 1
            if seq > self.max_steps:
                raise RuntimeError("workflow exceeded max_steps (cycle?)")
            path.append(current)
            node = self.schema.nodes[current]
            done = existing.get(current)
            if done is not None and done.status == "completed":
                output = done.output
            else:
                output_or_park = await self._execute(ctx, node, deps, seq)
                if isinstance(output_or_park, Park):
                    return WorkflowResult("parked", path, executed, current, output_or_park.reason)
                output = output_or_park
                executed.append(current)
            current = self.schema.next_of(node.name, output)
        return WorkflowResult("completed", path, executed)

    async def _execute(self, ctx: TaskContext, node: Node[D], deps: D, seq: int) -> dict[str, Any] | Park:
        ctx.usage = StepUsage()
        started = datetime.now(UTC)
        t0 = time.perf_counter()
        ihash = node.input_hash(ctx)
        result: BaseModel | None = None
        try:
            parked: Park | None = None
            with self.span_factory(node.name):
                try:
                    result = await node.run(ctx, deps)
                except Park as p:  # parking is not an error: keep it out of the span's error status
                    parked = p
            if parked is not None:
                raise parked
        except Park as park:
            out = park.output.model_dump(mode="json") if park.output is not None else {"reason": park.reason}
            await self.store.save(
                ctx.run_id, self._record(node.name, "parked", out, seq, ihash, t0, started, ctx)
            )
            log.info("workflow.parked", run_id=ctx.run_id, node=node.name, reason=park.reason)
            return park
        except Exception as exc:
            await self.store.save(
                ctx.run_id,
                self._record(node.name, "failed", {}, seq, ihash, t0, started, ctx, error=repr(exc)[:2000]),
            )
            log.warning("workflow.node_failed", run_id=ctx.run_id, node=node.name, error=repr(exc)[:500])
            raise StepFailed(node.name, exc) from exc
        assert result is not None
        output = result.model_dump(mode="json")
        ctx.outputs[node.name] = output
        await self.store.save(
            ctx.run_id, self._record(node.name, "completed", output, seq, ihash, t0, started, ctx)
        )
        return output

    @staticmethod
    def _record(
        name: str,
        status: StepStatus,
        output: dict[str, Any],
        seq: int,
        ihash: str | None,
        t0: float,
        started: datetime,
        ctx: TaskContext,
        error: str | None = None,
    ) -> StepRecord:
        u = ctx.usage
        return StepRecord(
            node=name,
            status=status,
            output=output,
            seq=seq,
            input_hash=ihash,
            latency_ms=int((time.perf_counter() - t0) * 1000),
            cost_usd=u.cost_usd,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            attempts=u.attempts,
            error=error,
            started_at=started,
            finished_at=datetime.now(UTC),
        )
