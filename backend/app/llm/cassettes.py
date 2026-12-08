"""Cassettes: recorded model outputs keyed by (model, prompt name + version, input hash).

Layout: `<cassette_dir>/<prompt_name>/<key>.json`, written in record mode and read in replay mode.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.engine.workflow import stable_hash


def cassette_key(model: str, prompt_name: str, prompt_version: str, input_hash: str) -> str:
    return stable_hash([model, prompt_name, prompt_version, input_hash])[:32]


class Cassette(BaseModel):
    key: str
    model: str
    prompt_name: str
    prompt_version: str
    input_hash: str
    input_preview: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any]
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    attempts: int = 1
    validation_errors: list[str] = Field(default_factory=list)
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CassetteStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, prompt_name: str, key: str) -> Path:
        return self.root / prompt_name / f"{key}.json"

    def get(self, prompt_name: str, key: str) -> Cassette | None:
        p = self.path(prompt_name, key)
        return Cassette.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None

    def put(self, cassette: Cassette) -> Path:
        p = self.path(cassette.prompt_name, cassette.key)
        p.parent.mkdir(parents=True, exist_ok=True)
        data = cassette.model_dump(mode="json")
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return p

    def count(self) -> int:
        return sum(1 for _ in self.root.glob("*/*.json")) if self.root.exists() else 0
