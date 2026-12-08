"""Hybrid KB search: pgvector cosine + Postgres full-text (`simple` config), merged with reciprocal rank
fusion. Exact tokens such as error codes (E47) and model numbers (NW-AQ9) are found by the text side;
cross-language meaning by the vector side.

`PgKbSearch` is the only implementation the app uses (production and evals); unit tests use a small
in-memory stand-in with the same `KbSearcher` contract.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.text import fold, tokens

RRF_K = 60


class KbHit(BaseModel):
    article_id: str
    title: str
    lang: str
    snippet: str
    score: float
    vector_rank: int | None = None
    text_rank: int | None = None
    vector_score: float | None = None
    text_score: float | None = None


class KbArticleOut(BaseModel):
    id: str
    lang: str
    title: str
    tags: list[str]
    body: str


class KbSearcher(Protocol):
    async def search(self, query: str, limit: int = 5) -> list[KbHit]: ...

    async def get_article(self, article_id: str) -> KbArticleOut | None: ...

    async def article_ids(self) -> set[str]: ...


def rrf_merge(
    vector_hits: Sequence[tuple[str, float]], text_hits: Sequence[tuple[str, float]], k: int = RRF_K
) -> list[tuple[str, float, int | None, int | None]]:
    """Merge two ranked lists of (id, score). Returns (id, rrf_score, vector_rank, text_rank), best first."""
    scores: dict[str, float] = {}
    vr: dict[str, int] = {}
    tr: dict[str, int] = {}
    for rank, (doc, _) in enumerate(vector_hits, start=1):
        if doc not in vr:
            vr[doc] = rank
            scores[doc] = scores.get(doc, 0.0) + 1.0 / (k + rank)
    for rank, (doc, _) in enumerate(text_hits, start=1):
        if doc not in tr:
            tr[doc] = rank
            scores[doc] = scores.get(doc, 0.0) + 1.0 / (k + rank)
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(doc, s, vr.get(doc), tr.get(doc)) for doc, s in ordered]


_TSQ_SAFE = re.compile(r"[^a-z0-9]")


def to_or_tsquery(query: str) -> str:
    toks = [t for t in (_TSQ_SAFE.sub("", w) for w in tokens(fold(query))) if len(t) > 1]
    return " | ".join(dict.fromkeys(toks))


class PgKbSearch:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], candidates: int = 20) -> None:
        self.sm = sessionmaker
        self.candidates = candidates

    async def search(self, query: str, limit: int = 5) -> list[KbHit]:
        from app.kb.embed import embed_one

        vec = embed_one(query)
        tsq = to_or_tsquery(query)
        async with self.sm() as s:
            vrows = (
                await s.execute(
                    text(
                        "SELECT c.id, c.article_id, 1 - (c.embedding <=> CAST(:v AS vector)) AS score "
                        "FROM kb_chunks c ORDER BY c.embedding <=> CAST(:v AS vector) LIMIT :n"
                    ),
                    {"v": str(vec), "n": self.candidates},
                )
            ).all()
            trows = []
            if tsq:
                trows = (
                    await s.execute(
                        text(
                            "SELECT c.id, c.article_id, ts_rank_cd(c.tsv, to_tsquery('simple', :q)) AS score "
                            "FROM kb_chunks c WHERE c.tsv @@ to_tsquery('simple', :q) "
                            "ORDER BY score DESC LIMIT :n"
                        ),
                        {"q": tsq, "n": self.candidates},
                    )
                ).all()
            chunk_text = {}
            ids = {r.id for r in vrows} | {r.id for r in trows}
            if ids:
                for r in (
                    await s.execute(
                        text("SELECT id, text FROM kb_chunks WHERE id = ANY(:ids)"), {"ids": list(ids)}
                    )
                ).all():
                    chunk_text[r.id] = r.text
            arts = {
                r.id: (r.title, r.lang)
                for r in (await s.execute(text("SELECT id, title, lang FROM kb_articles"))).all()
            }
        return _assemble(
            [(r.article_id, float(r.score), r.id) for r in vrows],
            [(r.article_id, float(r.score), r.id) for r in trows],
            chunk_text,
            arts,
            limit,
        )

    async def get_article(self, article_id: str) -> KbArticleOut | None:
        async with self.sm() as s:
            r = (
                await s.execute(
                    text("SELECT id, lang, title, tags, body FROM kb_articles WHERE id = :id"),
                    {"id": article_id},
                )
            ).first()
        if r is None:
            return None
        return KbArticleOut(id=r.id, lang=r.lang, title=r.title, tags=list(r.tags or []), body=r.body)

    async def article_ids(self) -> set[str]:
        async with self.sm() as s:
            return {r[0] for r in (await s.execute(text("SELECT id FROM kb_articles"))).all()}


def _assemble(
    vhits: list[tuple[str, float, int]],
    thits: list[tuple[str, float, int]],
    chunk_text: dict[int, str],
    arts: dict[str, tuple[str, str]],
    limit: int,
) -> list[KbHit]:
    # collapse chunks to their article (best chunk per article keeps its position)
    def collapse(
        h: list[tuple[str, float, int]],
    ) -> tuple[list[tuple[str, float]], dict[str, tuple[float, int]]]:
        seen: dict[str, tuple[float, int]] = {}
        order: list[tuple[str, float]] = []
        for art, score, cid in h:
            if art not in seen:
                seen[art] = (score, cid)
                order.append((art, score))
        return order, seen

    vorder, vbest = collapse(vhits)
    torder, tbest = collapse(thits)
    merged = rrf_merge(vorder, torder)
    out: list[KbHit] = []
    for art, score, vrank, trank in merged[:limit]:
        cid = (tbest.get(art) or vbest[art])[1] if art in tbest else vbest[art][1]
        title, lang = arts.get(art, (art, "?"))
        snippet = chunk_text.get(cid, "")
        snippet = snippet.split("\n\n", 1)[-1][:400]
        out.append(
            KbHit(
                article_id=art,
                title=title,
                lang=lang,
                snippet=snippet,
                score=round(score, 5),
                vector_rank=vrank,
                text_rank=trank,
                vector_score=round(vbest[art][0], 4) if art in vbest else None,
                text_score=round(tbest[art][0], 4) if art in tbest else None,
            )
        )
    return out
