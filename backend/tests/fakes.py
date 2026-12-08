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


# --------------------------------------------------------------------------- scripted model calls
from datetime import UTC, datetime  # noqa: E402
from typing import Any  # noqa: E402

from pydantic import BaseModel  # noqa: E402

from app.core.settings import Settings  # noqa: E402
from app.domain.models import Category, CategoryCheck, DraftReply  # noqa: E402
from app.domain.rules_classifier import classify_by_rules  # noqa: E402
from app.llm.cassettes import CassetteStore  # noqa: E402
from app.llm.gateway import LlmCall, LlmGateway, LlmResult  # noqa: E402

ROUTINE = {Category.general_question, Category.maintenance_booking, Category.invoice_billing}
SIGN = {
    "nl": "Met vriendelijke groeten,\nHet Calora-team",
    "fr": "Cordialement,\nL'équipe Calora",
    "en": "Kind regards,\nThe Calora team",
}


def default_output(call: LlmCall[Any]) -> BaseModel:
    """Deterministic stand-in answers so workflow tests run without a model."""
    ci = call.cassette_input
    if call.prompt.name == "classify":
        return classify_by_rules(
            subject=ci["subject"],
            body=ci["body"],
            from_name=ci.get("from_name"),
            received_at=datetime(2026, 12, 8, tzinfo=UTC),
            has_attachments=bool(ci.get("attachments")),
        )
    if call.prompt.name == "draft_reply":
        lang = ci["language"]
        routine = Category(ci["category"]) in ROUTINE
        return DraftReply(
            reply=f"Bedankt voor uw bericht. Een collega bekijkt uw vraag.\n\n{SIGN[lang]}",
            language=lang,
            cited_article_ids=["KB-NL-001"],
            promises_action=False,
            enough_information=routine,
            reasoning="scripted test reply",
        )
    if call.prompt.name == "verify_classification":
        return CategoryCheck(correct=0.99)
    raise LookupError(f"no default output for {call.prompt.name}")


class ScriptedGateway(LlmGateway):
    """An LlmGateway whose 'model' is a script: per email (Message-ID) and prompt name, else `default_output`.
    In record mode it writes real cassettes, so integration tests can pre-record what a worker replays."""

    def __init__(
        self,
        settings: Settings,
        *,
        mode: str = "live",
        store: CassetteStore | None = None,
        script: dict[str, dict[str, dict[str, Any]]] | None = None,
    ) -> None:
        super().__init__(settings, mode=mode, store=store, model_factory=lambda _m: None)  # type: ignore[arg-type]
        self.script = script or {}

    async def _live(self, call: LlmCall[Any], base: dict[str, Any]) -> LlmResult[Any]:
        raw = self.script.get(call.ref or "", {}).get(call.prompt.name)
        output = call.output_type.model_validate(raw) if raw is not None else default_output(call)
        errors = call.validator(output) if call.validator else []
        return LlmResult(
            output=output,
            source="record" if self.mode == "record" else "live",
            validation_errors=errors,
            **base,
        )
