"""LLM-as-judge for reply drafts (model-judged; reported as such)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.kb.search import KbSearcher
from app.llm.gateway import LlmCall, LlmGateway
from app.llm.prompts import load_prompt
from app.triage.paths import PROMPTS_DIR


class JudgeScore(BaseModel):
    answers_question: int = Field(ge=1, le=5)
    factual_accuracy: int = Field(ge=1, le=5)
    tone: int = Field(ge=1, le=5)
    overall: int = Field(ge=1, le=5)
    rationale: str
    violations: list[str] = Field(default_factory=list)


async def judge_reply(
    gateway: LlmGateway,
    kb: KbSearcher,
    *,
    model: str,
    email: str,
    reply: str,
    cited: list[str],
    crm_context: str,
) -> tuple[JudgeScore, float]:
    prompt = load_prompt(PROMPTS_DIR / "judge.j2")
    articles = []
    for aid in cited:
        a = await kb.get_article(aid)
        if a:
            articles.append({"id": a.id, "body": a.body})
    system, user = prompt.render(email=email, reply=reply, articles=articles, crm_context=crm_context)

    def fake() -> JudgeScore:
        raise RuntimeError("the judge has no fake; skip it in fake mode")

    res = await gateway.run(
        LlmCall(
            node="judge",
            prompt=prompt,
            model=model,
            output_type=JudgeScore,
            system=system,
            user=user,
            cassette_input={"email": email, "reply": reply, "cited": cited, "crm": crm_context},
            fake=fake,
        )
    )
    return res.output, res.cost_usd
