"""Hybrid KB search: pgvector cosine + Postgres full-text (`simple` config), merged with reciprocal rank
fusion. Exact tokens such as error codes (E47) and model numbers (NW-AQ9) are found by the text side;
cross-language meaning by the vector side.

`PgKbSearch` is the production implementation; `MemoryKbSearch` mirrors it in memory for evals/tests.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.text import fold, tokens
from app.kb.ingest import Article, chunk_article, load_articles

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


@dataclass
class _MemChunk:
    id: int
    article_id: str
    text: str
    toks: Counter[str]
    vec: list[float] | None


class MemoryKbSearch:
    """Same contract as PgKbSearch without a database. `use_vectors=False` gives a lexical-only index
    (no model download), which CI uses for the smoke eval."""

    def __init__(self, articles: list[Article] | None = None, *, use_vectors: bool = True) -> None:
        self.articles = {a.id: a for a in (articles if articles is not None else load_articles())}
        self.use_vectors = use_vectors
        self.chunks: list[_MemChunk] = []
        cid = 0
        for a in self.articles.values():
            for c in chunk_article(a):
                cid += 1
                self.chunks.append(_MemChunk(cid, a.id, c.text, Counter(tokens(fold(c.text))), None))
        if use_vectors and self.chunks:
            from app.kb.embed import embed

            for ch, v in zip(self.chunks, embed([c.text for c in self.chunks]), strict=True):
                ch.vec = v
        n = max(len(self.chunks), 1)
        df: Counter[str] = Counter()
        for ch in self.chunks:
            df.update(set(ch.toks))
        self.idf = {t: math.log(1 + n / c) for t, c in df.items()}

    async def search(self, query: str, limit: int = 5) -> list[KbHit]:
        q = [t for t in tokens(fold(query)) if len(t) > 1]
        thits: list[tuple[str, float, int]] = []
        for ch in self.chunks:
            s = sum(self.idf.get(t, 0) * (1 + math.log(ch.toks[t])) for t in set(q) if ch.toks.get(t))
            if s > 0:
                thits.append((ch.article_id, s, ch.id))
        thits.sort(key=lambda x: -x[1])
        vhits: list[tuple[str, float, int]] = []
        if self.use_vectors:
            from app.kb.embed import embed_one

            qv = embed_one(query)
            qn = math.sqrt(sum(x * x for x in qv)) or 1.0
            for ch in self.chunks:
                assert ch.vec is not None
                cn = math.sqrt(sum(x * x for x in ch.vec)) or 1.0
                vhits.append(
                    (ch.article_id, sum(a * b for a, b in zip(qv, ch.vec, strict=True)) / (qn * cn), ch.id)
                )
            vhits.sort(key=lambda x: -x[1])
        chunk_text = {c.id: c.text for c in self.chunks}
        arts = {a.id: (a.title, a.lang) for a in self.articles.values()}
        return _assemble(vhits[:20], thits[:20], chunk_text, arts, limit)

    async def get_article(self, article_id: str) -> KbArticleOut | None:
        a = self.articles.get(article_id)
        return KbArticleOut(id=a.id, lang=a.lang, title=a.title, tags=a.tags, body=a.body) if a else None

    async def article_ids(self) -> set[str]:
        return set(self.articles)
