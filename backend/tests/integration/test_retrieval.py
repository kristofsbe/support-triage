"""PgKbSearch against the seeded knowledge base: the one retrieval path used by production and evals."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.db import make_engine
from app.kb.search import PgKbSearch

pytestmark = pytest.mark.integration


@pytest.fixture
async def kb(test_database: str):  # type: ignore[no-untyped-def]
    engine = make_engine(pooled=False, url=test_database)
    yield PgKbSearch(async_sessionmaker(engine, expire_on_commit=False))
    await engine.dispose()


async def test_exact_codes_rank_first(kb: PgKbSearch) -> None:
    hits = await kb.search("Warmtepomp geeft foutcode E47", limit=3)
    assert hits[0].article_id in {"KB-NL-003", "KB-EN-001"} and hits[0].text_rank == 1
    hits = await kb.search("chaudière code F28", limit=3)
    assert hits[0].article_id == "KB-FR-001"


async def test_cross_language_via_vectors(kb: PgKbSearch) -> None:
    # F28 is documented only in French; an English question still finds it through the vector side
    hits = await kb.search("my boiler shows F28 ignition failure", limit=5)
    assert "KB-FR-001" in [h.article_id for h in hits]
    assert any(h.vector_rank is not None for h in hits)
