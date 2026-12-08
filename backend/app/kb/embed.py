"""Local multilingual embeddings via fastembed (no API key). Lazy-loaded, process-wide singleton."""

from __future__ import annotations

import threading
from typing import Any

from app.core.settings import get_settings

_lock = threading.Lock()
_model: Any = None


def _get_model() -> Any:
    global _model
    with _lock:
        if _model is None:
            from fastembed import TextEmbedding

            s = get_settings()
            s.fastembed_cache_dir.mkdir(parents=True, exist_ok=True)
            _model = TextEmbedding(model_name=s.embedding_model, cache_dir=str(s.fastembed_cache_dir))
    return _model


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    return [vec.tolist() for vec in _get_model().embed(texts, batch_size=32)]


def embed_one(text: str) -> list[float]:
    return embed([text])[0]
