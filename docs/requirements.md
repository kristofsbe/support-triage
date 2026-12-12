# Client targets and implementation evidence

These are goals for the fictional service desk. The local demo measures selected parts of the workflow.

## Business requirements

| ID | Requirement | Where |
|---|---|---|
| BR1 | one ticket per Message-ID, 30 s p95 triage target | `/v1/metrics` measures workflow time. Queue delay and end-to-end production latency remain unmeasured. |
| BR2 | category, priority, language, sentiment, fields, English summary, missing info | `Classification` contract, ClassifyNode |
| BR3 | CRM match and human review of drafts for unknown senders | CrmLookupNode, gate 3 |
| BR4 | reply in the customer's language, grounded, cited, no promises, versioned tone rules | DraftReplyNode, validators, `triage/prompts/draft_reply.j2` |
| BR5 | safety: rules **or** model → fixed template + escalation | SafetyRuleNode, SafetyTemplateNode, EscalateNode |
| BR6 | auto-send only when every gate passes | `domain/decide.py` (8 gates) |
| BR7 | approve / edit / reject / reassign, stored with a diff | `/v1/tickets/{id}/decision`, `PATCH /v1/tickets/{id}` |
| BR8 | SLA escalation (4 h / 15 min; demo 2 min / 30 s) | `domain/policy.py`, `services/sla.py`, Celery beat |
| BR9 | prevent duplicate cases and replies | unique keys, outbox and CRM upserts. [SMTP acknowledgement gap](architecture.md#design-decisions) remains. |
| BR10 | audit of every AI call; trace link per ticket | `ai_calls`, optional Langfuse |
| BR11 | warranty claim with attachment → review, `handoff_claim_intake` | decide hints |
| BR12 | EU hosting, retention, PII masking | [Local retention and partial masking](architecture.md#operations). Hosting region depends on deployment. |

**Safety takes precedence.** Unknown senders also get the fixed safety instructions when a safety
signal fires. A human must still handle follow-up.

## Non-functional requirements

| ID | Requirement | Where |
|---|---|---|
| NF1 | `docker compose up` + one seed command; runs without an API key | `LLM_MODE=replay` + `cassettes/` |
| NF2 | model budget below €0.01 per email | [Default report](../evals/reports/2026-12-08-default.md) estimates $0.0143 per email before judging. Euro target unverified. |
| NF3 | retries in one place | Celery task backoff; model clients with `max_retries=0` |
| NF4 | typed end to end | Pydantic models; TypeScript client generated from `/openapi.json` |
| NF5 | CI: lint, type checks, unit tests, eval smoke | `.github/workflows/ci.yml` |
