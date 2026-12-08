# Requirements covered

## Business requirements

| ID | Requirement | Where |
|---|---|---|
| BR1 | one ticket per email, triaged within 30 s p95 | ingest + Celery; latency in `/v1/metrics` and eval reports |
| BR2 | category, priority, language, sentiment, fields, English summary, missing info | `Classification` contract, ClassifyNode |
| BR3 | CRM match; unknown senders flagged, never auto-replied | CrmLookupNode, gate 3 |
| BR4 | reply in the customer's language, grounded, cited, no promises, versioned tone rules | DraftReplyNode, validators, `triage/prompts/draft_reply.j2` |
| BR5 | safety: rules **or** model → fixed template + escalation | SafetyRuleNode, SafetyTemplateNode, EscalateNode |
| BR6 | auto-send only when every gate passes | `domain/decide.py` (9 gates) |
| BR7 | approve / edit / reject / reassign, stored with a diff | `/v1/tickets/{id}/decision`, `PATCH /v1/tickets/{id}` |
| BR8 | SLA escalation (4 h / 15 min; demo 2 min / 30 s) | `domain/policy.py`, `services/sla.py`, Celery beat |
| BR9 | idempotent on Message-ID, no double reply or CRM case | unique keys, outbox, upserts, persisted steps |
| BR10 | audit of every AI call; trace link per ticket | `ai_calls`, optional Langfuse |
| BR11 | warranty claim with attachment → review, `handoff_claim_intake` | decide hints |
| BR12 | EU hosting, retention, PII masking | [architecture](architecture.md#operations) |

**A deliberate trade-off.** BR3 says unknown senders never get an automatic reply; BR5 says safety emails
always get the fixed safety template. When both apply, the safety template is sent (life-safety information,
not an answer) — the normal reply still never goes out without a human.

## Non-functional requirements

| ID | Requirement | Where |
|---|---|---|
| NF1 | `docker compose up` + one seed command; runs without an API key | `LLM_MODE=replay` + `cassettes/` |
| NF2 | cost per email under €0.01, measured | per-call cost in `ai_calls` and eval reports |
| NF3 | retries in one place | Celery task backoff; model clients with `max_retries=0` |
| NF4 | typed end to end | Pydantic models; TypeScript client generated from `/openapi.json` |
| NF5 | CI: lint, type checks, unit tests, eval smoke | `.github/workflows/ci.yml` |
