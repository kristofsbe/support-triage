"""A plan of setup/verify steps: dry-run prints it, a real run executes it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal

Action = Literal["create", "reuse", "skip", "assign", "check", "delete", "update"]


@dataclass
class Step:
    action: Action
    target: str
    detail: str = ""
    run: Callable[[], Awaitable[object]] | None = None


@dataclass
class Plan:
    title: str
    steps: list[Step] = field(default_factory=list)

    def add(
        self,
        action: Action,
        target: str,
        detail: str = "",
        run: Callable[[], Awaitable[object]] | None = None,
    ) -> None:
        self.steps.append(Step(action, target, detail, run))

    def render(self) -> str:
        lines = [self.title]
        for s in self.steps:
            lines.append(f"  {s.action:<7} {s.target}" + (f"  — {s.detail}" if s.detail else ""))
        return "\n".join(lines)

    async def execute(self, echo: Callable[[str], None] = print) -> None:
        for s in self.steps:
            echo(f"  {s.action:<7} {s.target}")
            if s.run is not None:
                await s.run()


class SafetyError(RuntimeError):
    """The connected environment is not the one the operator named: refuse to write anything."""
