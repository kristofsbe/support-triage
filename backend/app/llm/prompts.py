"""Prompt templates: Jinja with YAML frontmatter (name, version, model, description).

File layout:

    ---
    name: classify
    version: "1.2"
    model: anthropic:claude-haiku-5-5
    description: ...
    ---
    <system prompt template>
    === USER ===
    <user prompt template>
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, StrictUndefined

_ENV = Environment(undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True, autoescape=False)  # noqa: S701
USER_MARKER = "=== USER ==="


@dataclass(frozen=True)
class PromptSpec:
    name: str
    version: str
    model: str
    description: str
    system_template: str
    user_template: str
    path: str

    def render(self, **variables: Any) -> tuple[str, str]:
        system = _ENV.from_string(self.system_template).render(**variables).strip()
        user = _ENV.from_string(self.user_template).render(**variables).strip()
        return system, user

    @property
    def ref(self) -> str:
        return f"{self.name}@{self.version}"


@cache
def load_prompt(path: str | Path) -> PromptSpec:
    text = Path(path).read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise ValueError(f"{path}: missing YAML frontmatter")
    _, fm, body = text.split("---", 2)
    meta = yaml.safe_load(fm)
    if USER_MARKER not in body:
        raise ValueError(f"{path}: missing {USER_MARKER!r} section")
    system, user = body.split(USER_MARKER, 1)
    for key in ("name", "version", "model"):
        if key not in meta:
            raise ValueError(f"{path}: frontmatter needs {key!r}")
    return PromptSpec(
        name=str(meta["name"]),
        version=str(meta["version"]),
        model=str(meta["model"]),
        description=str(meta.get("description", "")),
        system_template=system.strip("\n"),
        user_template=user.strip("\n"),
        path=str(path),
    )
