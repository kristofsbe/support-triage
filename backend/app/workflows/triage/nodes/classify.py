"""ClassifyNode (AgentNode, Haiku by default) and the deterministic triage router."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel

from app.domain.brands import load_brands
from app.domain.models import Category, Classification
from app.domain.priority_rules import apply_priority_rules
from app.domain.rules_classifier import classify_by_rules
from app.llm.gateway import LlmCall, LlmResult
from app.llm.prompts import load_prompt
from app.workflow.agent_node import AgentNode
from app.workflow.engine import RouterNode, TaskContext
from app.workflows.triage.deps import TriageDeps
from app.workflows.triage.nodes._common import email, fixture_id, received_at, subject_for_llm, ticket_id
from app.workflows.triage.nodes.intake import CrmLookupNode, NormaliseNode, SafetyRuleNode
from app.workflows.triage.outputs import (
    ClassifyOut,
    CrmLookupOut,
    LlmMeta,
    NormaliseOut,
    RouterOut,
    SafetyRuleOut,
)
from app.workflows.triage.paths import PROMPTS_DIR


def llm_meta(result: LlmResult[Any]) -> LlmMeta:
    return LlmMeta(
        source=result.source,
        model=result.model,
        prompt=f"{result.prompt_name}@{result.prompt_version}",
        input_hash=result.input_hash,
        cost_usd=result.cost_usd,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        latency_ms=result.latency_ms,
        attempts=result.attempts,
    )


class ClassifyNode(AgentNode[TriageDeps]):
    name = "classify"

    def input_hash(self, ctx: TaskContext) -> str | None:
        return None  # the gateway computes and stores the cassette input hash

    async def build_call(self, ctx: TaskContext, deps: TriageDeps) -> LlmCall[Any]:
        e = email(ctx)
        n = ctx.require(NormaliseNode, NormaliseOut)
        prompt = load_prompt(PROMPTS_DIR / "classify.j2")
        model = deps.classify_model or deps.settings.classify_model
        attachments = [
            {"filename": a.get("filename"), "content_type": a.get("content_type")} for a in e.attachments
        ]
        variables = {
            "brands": load_brands()["brands"],
            "received_at": e.received_at,
            "from_name": e.from_name,
            "from_email": e.from_email,
            "subject": subject_for_llm(ctx, deps),
            "attachments": attachments,
            "body": n.text_for_llm,
        }
        system, user = prompt.render(**variables)
        cassette_input = {
            "from": e.from_email.lower(),
            "from_name": e.from_name,
            "attachment_types": [a["content_type"] for a in attachments],
            "subject": subject_for_llm(ctx, deps),
            "body": n.text_for_llm,
            "attachments": [a["filename"] for a in attachments],
        }

        def fake() -> Classification:
            return classify_by_rules(
                subject=e.subject,
                body=n.text,
                from_name=e.from_name,
                received_at=received_at(ctx),
                has_attachments=bool(e.attachments),
            )

        return LlmCall(
            node=self.name,
            prompt=prompt,
            model=model,
            output_type=Classification,
            system=system,
            user=user,
            cassette_input=cassette_input,
            fake=fake,
            fixture_id=fixture_id(ctx),
        )

    async def audit(self, ctx: TaskContext, deps: TriageDeps, result: LlmResult[Any]) -> None:
        await deps.sink.record_ai_call(ticket_id(ctx), self.name, result)

    async def handle(self, ctx: TaskContext, deps: TriageDeps, result: LlmResult[Any]) -> BaseModel:
        c: Classification = result.output
        rule = ctx.require(SafetyRuleNode, SafetyRuleOut)
        crm = ctx.require(CrmLookupNode, CrmLookupOut)
        n = ctx.require(NormaliseNode, NormaliseOut)
        sources: list[str] = []
        if rule.triggered:
            sources.append("rules")
        if c.safety_concern or c.category == Category.safety:
            sources.append("model")
        safety = bool(sources)
        category = Category.safety if safety else c.category
        vulnerable = bool(crm.context.contact and crm.context.contact.vulnerable)
        pr = apply_priority_rules(
            model_priority=c.priority,
            category=category,
            safety=safety,
            text=f"{email(ctx).subject}\n{n.text}",
            received_at=received_at(ctx),
            vulnerable=vulnerable,
        )
        out = ClassifyOut(
            raw=c,
            category=category,
            priority=pr.priority,
            safety=safety,
            safety_sources=sources,
            priority_reasons=pr.reasons,
            llm=llm_meta(result),
        )
        await deps.sink.update_ticket(
            ticket_id(ctx),
            category=category.value,
            priority=pr.priority.value,
            language=c.language,
            sentiment=c.sentiment,
            confidence=c.confidence,
            summary_en=c.summary_en,
            extracted=c.extracted.model_dump(mode="json"),
            missing_info=c.missing_info,
            safety=safety,
            safety_sources=sources,
        )
        await deps.sink.publish("ticket.classified", ticket_id(ctx), {"category": category.value})
        return out


class TriageRouter(RouterNode[TriageDeps]):
    name = "triage_router"
    routes: ClassVar = {
        "close": "close",
        "safety": "safety_template",
        "default": "retrieve",
        "review": "review",
    }

    # The model alone may close mail only from unknown senders and only when it is sure; a known customer's
    # email is never silently dropped on the model's word (a prompt injection could claim to be spam).
    CLOSE_CONFIDENCE = 0.9

    async def run(self, ctx: TaskContext, deps: TriageDeps) -> BaseModel:
        c = ctx.require(ClassifyNode, ClassifyOut)
        crm = ctx.require(CrmLookupNode, CrmLookupOut)
        if c.safety:
            return RouterOut(route="safety")
        if c.category == Category.not_support:
            if crm.context.matched or c.raw.confidence < self.CLOSE_CONFIDENCE:
                return RouterOut(route="review")
            return RouterOut(route="close")
        return RouterOut(route="default")
