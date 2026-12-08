from typing import Any, ClassVar

import pytest
from pydantic import BaseModel

from app.engine import (
    MemoryStepStore,
    Node,
    Park,
    RouterNode,
    StepFailed,
    TaskContext,
    Workflow,
    WorkflowSchema,
)


class Out(BaseModel):
    value: int


class RouteOut(BaseModel):
    route: str


class Deps:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail_once: set[str] = set()


class Add(Node[Deps]):
    def __init__(self, name: str, inc: int) -> None:
        self.name = name  # type: ignore[misc]
        self.inc = inc

    async def run(self, ctx: TaskContext, deps: Deps) -> BaseModel:
        deps.calls.append(self.name)
        if self.name in deps.fail_once:
            deps.fail_once.discard(self.name)
            raise RuntimeError("boom")
        prev = ctx.outputs.get("start", {}).get("value", 0)
        return Out(value=prev + self.inc)


class Branch(RouterNode[Deps]):
    name = "branch"
    routes: ClassVar = {"even": "even", "odd": "odd"}

    async def run(self, ctx: TaskContext, deps: Deps) -> BaseModel:
        deps.calls.append(self.name)
        v = ctx.require("start", Out).value
        return RouteOut(route="even" if v % 2 == 0 else "odd")


class Gate(Node[Deps]):
    name = "gate"

    async def run(self, ctx: TaskContext, deps: Deps) -> BaseModel:
        deps.calls.append(self.name)
        if not ctx.meta.get("approved"):
            raise Park("waiting")
        return Out(value=1)


def schema() -> WorkflowSchema:
    nodes: list[Node[Any]] = [
        Add("start", 2),
        Branch(),
        Add("even", 10),
        Add("odd", 20),
        Gate(),
        Add("end", 0),
    ]
    return WorkflowSchema(
        name="t",
        start="start",
        nodes={n.name: n for n in nodes},
        edges={"start": "branch", "even": "gate", "odd": "end", "gate": "end", "end": None},
    )


async def test_runs_dag_and_routes() -> None:
    store, deps = MemoryStepStore(), Deps()
    wf = Workflow(schema(), store)
    res = await wf.run(TaskContext(run_id="r1", payload={}), deps)
    assert res.status == "parked" and res.parked_at == "gate"
    assert res.path == ["start", "branch", "even", "gate"]
    steps = await store.load("r1")
    assert steps["gate"].status == "parked"
    assert steps["start"].status == "completed"


async def test_resume_skips_completed_nodes() -> None:
    store, deps = MemoryStepStore(), Deps()
    wf = Workflow(schema(), store)
    await wf.run(TaskContext(run_id="r1", payload={}), deps)
    deps.calls.clear()
    res = await wf.run(TaskContext(run_id="r1", payload={}, meta={"approved": True}), deps)
    assert res.status == "completed"
    assert deps.calls == ["gate", "end"]  # start/branch/even were not re-executed
    assert res.executed == ["gate", "end"]


async def test_rerun_of_completed_workflow_is_a_noop() -> None:
    store, deps = MemoryStepStore(), Deps()
    wf = Workflow(schema(), store)
    await wf.run(TaskContext(run_id="r", payload={}, meta={"approved": True}), deps)
    deps.calls.clear()
    res = await wf.run(TaskContext(run_id="r", payload={}, meta={"approved": True}), deps)
    assert deps.calls == [] and res.status == "completed"


async def test_failure_is_recorded_and_retry_resumes_at_failed_node() -> None:
    store, deps = MemoryStepStore(), Deps()
    deps.fail_once.add("even")
    wf = Workflow(schema(), store)
    with pytest.raises(StepFailed) as ei:
        await wf.run(TaskContext(run_id="r", payload={}), deps)
    assert ei.value.node == "even"
    assert (await store.load("r"))["even"].status == "failed"
    deps.calls.clear()
    res = await wf.run(TaskContext(run_id="r", payload={}), deps)
    assert deps.calls[:2] == ["even", "gate"] and res.parked_at == "gate"


def test_schema_validation() -> None:
    nodes: list[Node[Any]] = [Add("a", 1)]
    with pytest.raises(ValueError, match="unknown node"):
        Workflow(
            WorkflowSchema(name="x", start="a", nodes={"a": nodes[0]}, edges={"a": "zzz"}), MemoryStepStore()
        )
    with pytest.raises(ValueError, match="no edge"):
        Workflow(WorkflowSchema(name="x", start="a", nodes={"a": nodes[0]}, edges={}), MemoryStepStore())


async def test_router_unknown_route() -> None:
    class Bad(RouterNode[Deps]):
        name = "bad"
        routes: ClassVar = {"x": None}

        async def run(self, ctx: TaskContext, deps: Deps) -> BaseModel:
            return RouteOut(route="nope")

    wf = Workflow(WorkflowSchema(name="x", start="bad", nodes={"bad": Bad()}, edges={}), MemoryStepStore())
    with pytest.raises(ValueError, match="unknown route"):
        await wf.run(TaskContext(run_id="r", payload={}), Deps())


async def test_usage_is_recorded_per_step() -> None:
    class Costly(Node[Deps]):
        name = "costly"

        async def run(self, ctx: TaskContext, deps: Deps) -> BaseModel:
            ctx.record_usage(cost_usd=0.01, input_tokens=100, output_tokens=20, attempts=2)
            return Out(value=1)

    store = MemoryStepStore()
    wf = Workflow(
        WorkflowSchema(name="x", start="costly", nodes={"costly": Costly()}, edges={"costly": None}), store
    )
    await wf.run(TaskContext(run_id="r", payload={}), Deps())
    rec = (await store.load("r"))["costly"]
    assert rec.cost_usd == 0.01 and rec.input_tokens == 100 and rec.attempts == 2


async def test_reset_from_forgets_node_and_everything_downstream() -> None:
    store, deps = MemoryStepStore(), Deps()
    wf = Workflow(schema(), store)
    await wf.run(TaskContext(run_id="r", payload={}, meta={"approved": True}), deps)
    assert set(await store.load("r")) == {"start", "branch", "even", "gate", "end"}
    dropped = await wf.reset_from("r", "gate")
    assert dropped == {"gate", "end"}
    assert set(await store.load("r")) == {"start", "branch", "even"}
    deps.calls.clear()
    await wf.run(TaskContext(run_id="r", payload={}, meta={"approved": True}), deps)
    assert deps.calls == ["gate", "end"]


def test_downstream_follows_router_routes() -> None:
    assert schema().downstream("branch") == {"branch", "even", "odd", "gate", "end"}
