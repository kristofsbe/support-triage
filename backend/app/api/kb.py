"""Knowledge-base endpoints: article list, article, hybrid search (with ranks, for explaining retrieval)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.api.auth import require_auth
from app.api.deps import Session
from app.api.schemas import KbArticleSummary
from app.core.db import get_sessionmaker
from app.core.tables import KbArticleRow
from app.kb.search import KbArticleOut, KbHit, PgKbSearch

router = APIRouter(prefix="/v1/kb", tags=["kb"], dependencies=[Depends(require_auth)])


@router.get("/articles", response_model=list[KbArticleSummary])
async def kb_articles(session: Session) -> list[KbArticleSummary]:
    rows = (await session.execute(select(KbArticleRow).order_by(KbArticleRow.id))).scalars()
    return [KbArticleSummary(id=r.id, lang=r.lang, title=r.title, tags=list(r.tags or [])) for r in rows]


@router.get("/articles/{article_id}", response_model=KbArticleOut)
async def kb_article(article_id: str) -> KbArticleOut:
    a = await PgKbSearch(get_sessionmaker()).get_article(article_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "article not found")
    return a


@router.get("/search", response_model=list[KbHit])
async def kb_search(q: str, limit: Annotated[int, Query(ge=1, le=20)] = 8) -> list[KbHit]:
    return await PgKbSearch(get_sessionmaker()).search(q, limit=limit)
