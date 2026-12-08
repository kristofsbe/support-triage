"""Retrieve, DraftReply (AgentNode, Sonnet by default) and Decide.

Retrieval happens in one place: RetrieveNode picks the articles, DraftReplyNode drafts from exactly those.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from pydantic import BaseModel

from app.core.logging import get_logger
from app.domain.decide import DecisionInput, decide
from app.domain.models import CategoryCheck, DraftReply, ReplyLanguage, Route
from app.domain.policy import AUTO_SEND_CATEGORIES, AUTO_SEND_THRESHOLD, UNTRUSTED_SOURCES, output_trusted
from app.domain.promise_check import check_promises, mentions_ai
from app.engine.agent_node import AgentNode
from app.engine.workflow import Node, RouterNode, TaskContext
from app.llm.gateway import LlmCall, LlmResult
from app.llm.prompts import load_prompt
from app.triage.deps import TriageDeps
from app.triage.fake_reply import fake_reply
from app.triage.nodes._common import email, fixture_id, reply_language, subject_for_llm, ticket_id
from app.triage.nodes.classify import ClassifyNode, llm_meta
from app.triage.nodes.intake import CrmLookupNode, NormaliseNode
from app.triage.outputs import (
    ClassifyOut,
    CrmLookupOut,
    DecideOut,
    DraftOut,
    NormaliseOut,
    RetrieveOut,
    VerifyOut,
)
from app.triage.paths import PROMPTS_DIR

log = get_logger(__name__)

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


class DraftReplyNode(AgentNode[TriageDeps]):
    name = "draft_reply"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        if deps.skip_draft:
            return DraftOut(
                draft=None, validators_passed=False, expected_language=reply_language(ctx), skipped=True
            )
        return await super().run(ctx, deps)

    async def build_call(self, ctx: TaskContext, deps: TriageDeps) -> LlmCall[Any]:
        c = ctx.require(ClassifyNode, ClassifyOut)
        crm = ctx.require(CrmLookupNode, CrmLookupOut).context
        n = ctx.require(NormaliseNode, NormaliseOut)
        r = ctx.require(RetrieveNode, RetrieveOut)
        lang = reply_language(ctx)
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
            validator=make_validator(lang, known),
        )

    async def audit(self, ctx: TaskContext, deps: TriageDeps, result: LlmResult[Any]) -> None:
        await deps.sink.record_ai_call(ticket_id(ctx), self.name, result)

    async def handle(self, ctx: TaskContext, deps: TriageDeps, result: LlmResult[Any]) -> BaseModel:
        d: DraftReply = result.output
        out = DraftOut(
            draft=d,
            validators_passed=not result.validation_errors,
            validation_errors=result.validation_errors,
            expected_language=reply_language(ctx),
            llm=llm_meta(result),
        )
        await deps.sink.update_ticket(
            ticket_id(ctx),
            draft_reply=d.reply,
            draft_language=d.language,
            cited_article_ids=d.cited_article_ids,
        )
        return out


class VerifyClassificationNode(AgentNode[TriageDeps]):
    """Jev (TypeSafe) answers one yes/no question — "is the proposed category correct?" — with a probability.

    Gate 4 used to rely on the classifier's self-reported confidence; when this check ran, its probability
    replaces that number and code applies `JEV_CATEGORY_THRESHOLD`. It only runs for categories that could be
    auto-sent at all. Without a TYPESAFE_API_KEY (live/record) or when disabled, it is skipped and gate 4
    falls back to the self-reported confidence."""

    name = "verify_classification"

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        c = ctx.require(ClassifyNode, ClassifyOut)
        if not deps.use_jev:
            return VerifyOut(skipped="disabled")
        if c.category.value not in AUTO_SEND_CATEGORIES:
            return VerifyOut(skipped="category never auto-sends")
        if deps.llm.mode in ("live", "record") and deps.settings.typesafe_api_key is None:
            log.warning(
                "jev.skipped", reason="TYPESAFE_API_KEY not set; gate 4 uses self-reported confidence"
            )
            return VerifyOut(skipped="no TYPESAFE_API_KEY")
        return await super().run(ctx, deps)

    async def build_call(self, ctx: TaskContext, deps: TriageDeps) -> LlmCall[Any]:
        c = ctx.require(ClassifyNode, ClassifyOut)
        n = ctx.require(NormaliseNode, NormaliseOut)
        prompt = load_prompt(PROMPTS_DIR / "verify_classification.j2")
        subject = subject_for_llm(ctx, deps)
        system, user = prompt.render(category=c.category.value, subject=subject, body=n.text_for_llm)
        return LlmCall(
            node=self.name,
            prompt=prompt,
            model=deps.settings.verify_model,
            output_type=CategoryCheck,
            system=system,
            user=user,
            cassette_input={"subject": subject, "body": n.text_for_llm, "category": c.category.value},
            # no heuristic stand-in for a calibrated probability: the fake echoes the self-report, and its
            # `fake` source makes handle() ignore it, so gate 4 falls back to the self-reported confidence
            fake=lambda: CategoryCheck(correct=c.raw.confidence),
            fixture_id=fixture_id(ctx),
        )

    async def audit(self, ctx: TaskContext, deps: TriageDeps, result: LlmResult[Any]) -> None:
        await deps.sink.record_ai_call(ticket_id(ctx), self.name, result)

    async def handle(self, ctx: TaskContext, deps: TriageDeps, result: LlmResult[Any]) -> BaseModel:
        check: CategoryCheck = result.output
        if result.source in UNTRUSTED_SOURCES:
            return VerifyOut(skipped=f"no Jev answer ({result.source})", llm=llm_meta(result))
        return VerifyOut(probability=check.correct, llm=llm_meta(result))


class DecideNode(RouterNode[TriageDeps]):
    name = "decide"
    routes: ClassVar = {"auto_send": "crm_write", "review": "review"}

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        e = email(ctx)
        c = ctx.require(ClassifyNode, ClassifyOut)
        crm = ctx.require(CrmLookupNode, CrmLookupOut)
        d = ctx.require(DraftReplyNode, DraftOut)
        v = ctx.get(VerifyClassificationNode, VerifyOut)
        jev = v.probability if v and v.probability is not None else None
        draft = d.draft
        contact = crm.context.contact
        x = DecisionInput(
            category=c.category,
            safety_rule="rules" in c.safety_sources,
            safety_model="model" in c.safety_sources,
            contact_matched=crm.context.matched,
            contact_vulnerable=bool(contact and contact.vulnerable),
            confidence=jev if jev is not None else c.raw.confidence,
            confidence_source="jev" if jev is not None else "self_reported",
            needs_human=c.raw.needs_human,
            enough_information=bool(draft and draft.enough_information),
            promises_action=bool(draft is None or draft.promises_action),
            validators_passed=bool(draft) and d.validators_passed,
            citations=len(draft.cited_article_ids) if draft else 0,
            has_attachments=bool(e.attachments),
            open_recent_tickets=len(crm.open_recent_ids),
            output_trusted=output_trusted(
                [
                    c.llm.source,
                    d.llm.source if d.llm else None,
                    v.llm.source if jev is not None and v and v.llm else None,
                ],
                demo_mode=deps.settings.demo_mode,
            ),
        )
        decision = decide(x)
        await deps.sink.update_ticket(
            ticket_id(ctx),
            route=decision.route.value,
            reasons=[r.value for r in decision.reasons],
            hints=[h.value for h in decision.hints],
        )
        route: Literal["auto_send", "review"] = "auto_send" if decision.route == Route.auto_send else "review"
        return DecideOut(route=route, decision=decision, threshold=AUTO_SEND_THRESHOLD, inputs=x)
