"""Load KB articles (markdown + YAML frontmatter), chunk them, embed them and upsert into Postgres."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import REPO_ROOT
from app.core.tables import KbArticleRow, KbChunkRow

KB_DIR = REPO_ROOT / "data" / "kb" / "articles"
TARGET_WORDS = 110


@dataclass(frozen=True)
class Article:
    id: str
    lang: str
    title: str
    tags: list[str]
    body: str
    updated: str | None = None

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(f"{self.title}\n{self.body}\n{self.tags}".encode()).hexdigest()


@dataclass(frozen=True)
class Chunk:
    article_id: str
    index: int
    text: str
    meta: dict[str, str] = field(default_factory=dict)


def parse_article(text: str) -> Article:
    if not text.startswith("---"):
        raise ValueError("article without frontmatter")
    _, fm, body = text.split("---", 2)
    meta = yaml.safe_load(fm)
    return Article(
        id=str(meta["id"]),
        lang=str(meta["lang"]),
        title=str(meta["title"]),
        tags=[str(t) for t in meta.get("tags", [])],
        body=body.strip(),
        updated=str(meta.get("updated")) if meta.get("updated") else None,
    )


def load_articles(directory: Path = KB_DIR) -> list[Article]:
    return [parse_article(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.md"))]


def chunk_article(article: Article, target_words: int = TARGET_WORDS) -> list[Chunk]:
    """Paragraph-based chunks of ~target_words words. Each chunk is prefixed with the title so it stands alone."""
    paragraphs = [p.strip() for p in article.body.split("\n\n") if p.strip()]
    chunks: list[str] = []
    buf: list[str] = []
    words = 0
    for p in paragraphs:
        n = len(p.split())
        if buf and words + n > target_words:
            chunks.append("\n\n".join(buf))
            buf, words = [], 0
        buf.append(p)
        words += n
    if buf:
        chunks.append("\n\n".join(buf))
    tag_line = " ".join(article.tags)
    return [
        Chunk(article.id, i, f"{article.title}\n{tag_line}\n\n{c}")
        for i, c in enumerate(chunks or [article.title])
    ]


async def ingest_kb(session: AsyncSession, directory: Path = KB_DIR) -> dict[str, int]:
    """Idempotent: only re-embeds articles whose content changed."""
    from app.kb.embed import embed

    articles = load_articles(directory)
    existing = {r.id: r.content_hash for r in (await session.execute(select(KbArticleRow))).scalars()}
    changed = [a for a in articles if existing.get(a.id) != a.content_hash]
    removed = set(existing) - {a.id for a in articles}
    if removed:
        await session.execute(delete(KbArticleRow).where(KbArticleRow.id.in_(removed)))
    for a in changed:
        await session.execute(delete(KbChunkRow).where(KbChunkRow.article_id == a.id))
        await session.merge(
            KbArticleRow(
                id=a.id, lang=a.lang, title=a.title, tags=a.tags, body=a.body, content_hash=a.content_hash
            )
        )
        await session.flush()
        chunks = chunk_article(a)
        vectors = embed([c.text for c in chunks])
        for c, v in zip(chunks, vectors, strict=True):
            session.add(KbChunkRow(article_id=a.id, chunk_index=c.index, text=c.text, embedding=v))
    await session.commit()
    return {"articles": len(articles), "embedded": len(changed), "removed": len(removed)}
