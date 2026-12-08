"""Test doubles: a lexical, in-memory KB searcher over the real articles (no database, no model download)."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from app.domain.text import fold, tokens
from app.kb.ingest import Article, chunk_article, load_articles
from app.kb.search import KbArticleOut, KbHit, _assemble


@dataclass
class _MemChunk:
    id: int
    article_id: str
    text: str
    toks: Counter[str]


class MemoryKbSearch:
    """`KbSearcher` for unit tests: BM25-ish lexical scoring only (the vector side needs a model)."""

    def __init__(self, articles: list[Article] | None = None) -> None:
        self.articles = {a.id: a for a in (articles if articles is not None else load_articles())}
        self.chunks: list[_MemChunk] = []
        cid = 0
        for a in self.articles.values():
            for c in chunk_article(a):
                cid += 1
                self.chunks.append(_MemChunk(cid, a.id, c.text, Counter(tokens(fold(c.text)))))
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
        chunk_text = {c.id: c.text for c in self.chunks}
        arts = {a.id: (a.title, a.lang) for a in self.articles.values()}
        return _assemble(vhits[:20], thits[:20], chunk_text, arts, limit)

    async def get_article(self, article_id: str) -> KbArticleOut | None:
        a = self.articles.get(article_id)
        return KbArticleOut(id=a.id, lang=a.lang, title=a.title, tags=a.tags, body=a.body) if a else None

    async def article_ids(self) -> set[str]:
        return set(self.articles)
