"""Retrieve, DraftReply (AgentNode, Sonnet by default, with KB tools) and Decide."""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from pydantic import BaseModel
from pydantic_ai import RunContext, Tool

from app.domain.decide import DecisionInput, decide
from app.domain.models import DraftReply, ReplyLanguage, Route
from app.domain.promise_check import check_promises, mentions_ai
from app.kb.search import KbSearcher
from app.llm.gateway import LlmCall, LlmResult
from app.llm.prompts import load_prompt
from app.workflow.agent_node import AgentNode
from app.workflow.engine import Node, RouterNode, TaskContext
from app.workflows.triage.deps import TriageDeps
from app.workflows.triage.fake_reply import fake_reply
from app.workflows.triage.nodes._common import email, fixture_id, subject_for_llm, ticket_id
from app.workflows.triage.nodes.classify import ClassifyNode, llm_meta
from app.workflows.triage.nodes.intake import CrmLookupNode, NormaliseNode
from app.workflows.triage.outputs import (
    ClassifyOut,
    CrmLookupOut,
    DecideOut,
    DraftOut,
    NormaliseOut,
    RetrieveOut,
)
from app.workflows.triage.paths import PROMPTS_DIR

LANG_NAMES = {"nl": "Dutch (Flemish)", "fr": "French", "en": "English"}


class RetrieveNode(Node[TriageDeps]):
    name = "retrieve"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        c = ctx.require(ClassifyNode, ClassifyOut)
        e = email(ctx)
        x = c.raw.extracted
        terms = [e.subject, c.raw.summary_en, x.error_code or "", x.model or "", x.brand or ""]
        query = " ".join(t for t in terms if t).strip()
        hits = await deps.kb.search(query, limit=3)
        return RetrieveOut(query=query, hits=hits)


def expected_language(ctx: TaskContext) -> ReplyLanguage:
    c = ctx.require(ClassifyNode, ClassifyOut)
    if c.raw.language in ("nl", "fr", "en"):
        return c.raw.language  # type: ignore[return-value]
    crm = ctx.require(CrmLookupNode, CrmLookupOut)
    return crm.context.contact.language if crm.context.contact else "en"


def make_validator(lang: ReplyLanguage, known_ids: set[str]):
    def validate(d: DraftReply) -> list[str]:
        errs: list[str] = []
        if not d.reply.strip() or len(d.reply.strip()) < 20:
            errs.append("reply is empty")
        if d.language != lang:
            errs.append(f"reply language must be {lang}, got {d.language}")
        unknown = [a for a in d.cited_article_ids if a not in known_ids]
        if unknown:
            errs.append(f"cited article ids do not exist: {', '.join(unknown)}")
        if mentions_ai(d.reply):
            errs.append("reply must not mention being an AI or assistant")
        pc = check_promises(d.reply)
        if not pc.passed:
            errs.append(
                "reply contains a forbidden promise: " + ", ".join(f"{k} ({t})" for k, t in pc.violations)
            )
        return errs

    return validate


async def _search_kb(ctx: RunContext[KbSearcher], query: str) -> list[dict[str, Any]]:
    """Search the Calora knowledge base (hybrid keyword + semantic, all languages). Returns id, title, language and a snippet."""
    hits = await ctx.deps.search(query, limit=5)
    return [{"id": h.article_id, "title": h.title, "lang": h.lang, "snippet": h.snippet} for h in hits]


async def _get_article(ctx: RunContext[KbSearcher], article_id: str) -> dict[str, Any]:
    """Get the full text of a knowledge-base article by id (e.g. KB-NL-003)."""
    a = await ctx.deps.get_article(article_id)
    return a.model_dump() if a else {"error": f"no article {article_id}"}


KB_TOOLS = [Tool(_search_kb, name="search_kb"), Tool(_get_article, name="get_article")]


class DraftReplyNode(AgentNode[TriageDeps]):
    name = "draft_reply"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        if deps.skip_draft:
            return DraftOut(
                draft=None, validators_passed=False, expected_language=expected_language(ctx), skipped=True
            )
        return await super().run(ctx, deps)

    async def build_call(self, ctx: TaskContext, deps: TriageDeps) -> LlmCall[Any]:
        c = ctx.require(ClassifyNode, ClassifyOut)
        crm = ctx.require(CrmLookupNode, CrmLookupOut).context
        n = ctx.require(NormaliseNode, NormaliseOut)
        r = ctx.require(RetrieveNode, RetrieveOut)
        lang = expected_language(ctx)
        bodies = []
        for h in r.hits:
            art = await deps.kb.get_article(h.article_id)
            bodies.append(
                {
                    "article_id": h.article_id,
                    "lang": h.lang,
                    "title": h.title,
                    "body": art.body if art else h.snippet,
                }
            )
        prompt = load_prompt(PROMPTS_DIR / "draft_reply.j2")
        model = deps.reply_model or deps.settings.reply_model
        system, user = prompt.render(
            language=lang,
            language_name=LANG_NAMES[lang],
            contact=crm.contact.model_dump() if crm.contact else None,
            contract=crm.contract.model_dump() if crm.contract else None,
            assets=[a.model_dump() for a in crm.assets],
            category=c.category.value,
            priority=c.priority.value,
            summary_en=c.raw.summary_en,
            hits=bodies,
            subject=subject_for_llm(ctx, deps),
            body=n.text_for_llm,
        )
        known = await deps.kb.article_ids()
        top = (r.hits[0].article_id, r.hits[0].title) if r.hits else None
        first_name = crm.contact.first_name if crm.contact else None

        def fake() -> DraftReply:
            return fake_reply(language=lang, category=c.category, name=first_name, top_article=top)

        return LlmCall(
            node=self.name,
            prompt=prompt,
            model=model,
            output_type=DraftReply,
            system=system,
            user=user,
            cassette_input={
                "subject": subject_for_llm(ctx, deps),
                "body": n.text_for_llm,
                "category": c.category.value,
                "language": lang,
                "contact": crm.contact.id if crm.contact else None,
            },
            fake=fake,
            fixture_id=fixture_id(ctx),
            tools=KB_TOOLS,
            deps=deps.kb,
            validator=make_validator(lang, known),
        )

    async def audit(self, ctx: TaskContext, deps: TriageDeps, result: LlmResult[Any]) -> None:
        await deps.sink.record_ai_call(ticket_id(ctx), self.name, result)

    async def handle(self, ctx: TaskContext, deps: TriageDeps, result: LlmResult[Any]) -> BaseModel:
        d: DraftReply = result.output
        pc = check_promises(d.reply)
        out = DraftOut(
            draft=d,
            validators_passed=not result.validation_errors,
            validation_errors=result.validation_errors,
            promise_violations=[list(v) for v in pc.violations],
            expected_language=expected_language(ctx),
            llm=llm_meta(result),
        )
        await deps.sink.update_ticket(
            ticket_id(ctx),
            draft_reply=d.reply,
            draft_language=d.language,
            cited_article_ids=d.cited_article_ids,
        )
        return out


UNTRUSTED_SOURCES = frozenset({"fake", "fake_fallback"})
SYNTHETIC_SOURCES = frozenset({"fixture", "replay_synthetic"})


def output_trusted(sources: list[str | None], demo_mode: bool) -> bool:
    """Real model output (live/record/replay of a recording) is trusted. The heuristic fake never is;
    hand-written synthetic fixtures only in demo mode."""
    present = {s for s in sources if s}
    if present & UNTRUSTED_SOURCES:
        return False
    return demo_mode or not (present & SYNTHETIC_SOURCES)


class DecideNode(RouterNode[TriageDeps]):
    name = "decide"
    routes: ClassVar = {"auto_send": "crm_write", "review": "review"}

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        c = ctx.require(ClassifyNode, ClassifyOut)
        crm = ctx.require(CrmLookupNode, CrmLookupOut)
        d = ctx.require(DraftReplyNode, DraftOut)
        draft = d.draft
        contact = crm.context.contact
        x = DecisionInput(
            category=c.category,
            safety_rule="rules" in c.safety_sources,
            safety_model="model" in c.safety_sources,
            contact_matched=crm.context.matched,
            contact_vulnerable=bool(contact and contact.vulnerable),
            confidence=c.raw.confidence,
            needs_human=c.raw.needs_human,
            enough_information=bool(draft and draft.enough_information),
            promises_action=bool(draft is None or draft.promises_action),
            validators_passed=bool(draft) and d.validators_passed,
            citations=len(draft.cited_article_ids) if draft else 0,
            has_attachments=bool(e.attachments),
            open_recent_tickets=len(crm.open_recent_ids),
            promise_check_passed=bool(draft) and not d.promise_violations,
            output_trusted=output_trusted(
                [c.llm.source, d.llm.source if d.llm else None], deps.settings.demo_mode
            ),
        )
        decision = decide(x, deps.decision)
        await deps.sink.update_ticket(
            ticket_id(ctx),
            route=decision.route.value,
            reasons=[r.value for r in decision.reasons],
            hints=[h.value for h in decision.hints],
        )
        route: Literal["auto_send", "review"] = "auto_send" if decision.route == Route.auto_send else "review"
        return DecideOut(route=route, decision=decision, threshold=deps.decision.threshold, inputs=x)
