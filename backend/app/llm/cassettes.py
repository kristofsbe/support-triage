"""Cassettes: recorded model outputs keyed by (model, prompt name+version, input hash).

Layout: `<cassette_dir>/<set>/<prompt_name>/<key>.json`. Sets are searched in order
(default: `recorded` first, then `synthetic`). `synthetic` holds hand-written outputs that make the
demo work without an API key; `recorded` holds real model outputs written in record mode.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.workflow.engine import stable_hash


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
    synthetic: bool = False
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CassetteStore:
    def __init__(self, root: Path, sets: list[str]) -> None:
        self.root = root
        self.sets = sets

    def path(self, set_name: str, prompt_name: str, key: str) -> Path:
        return self.root / set_name / prompt_name / f"{key}.json"

    def get(self, prompt_name: str, key: str) -> tuple[str, Cassette] | None:
        for s in self.sets:
            p = self.path(s, prompt_name, key)
            if p.exists():
                return s, Cassette.model_validate_json(p.read_text(encoding="utf-8"))
        return None

    def put(self, set_name: str, cassette: Cassette) -> Path:
        p = self.path(set_name, cassette.prompt_name, cassette.key)
        p.parent.mkdir(parents=True, exist_ok=True)
        data = cassette.model_dump(mode="json")
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return p

    def count(self, set_name: str) -> int:
        d = self.root / set_name
        return sum(1 for _ in d.rglob("*.json")) if d.exists() else 0
