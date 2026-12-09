# support-triage

**Inbound support emails become triaged, CRM-linked tickets with grounded draft replies in seconds.**
Deterministic Python rules — not the model — decide what may auto-send. Connects to Salesforce, Dataverse or
a local Postgres CRM.

![Demo: emails arrive and are triaged live; one auto-sends, a safety email escalates, a review item is approved](media/demo.gif)

```bash
docker compose up -d        # Postgres+pgvector, Redis, Mailpit, API, worker, beat, web
just seed                   # CRM seed + knowledge-base embeddings (local, no key)
open http://localhost:3100  # press "Play demo"; outbound mail lands in Mailpit at http://localhost:8125
```

No API key needed: `LLM_MODE=replay` plays recorded outputs from [`cassettes/`](cassettes/).

## The problem

_Calora Services_ (fictional) maintains heat pumps and boilers in Flanders and Brussels and gets ~300 support
emails a day in Dutch, French and English. Agents spend the first minutes of every email working out what it
is, who sent it and how to answer — while a CO alarm waits in the same queue as an invoice question.

## How it works

```mermaid
flowchart LR
    M[Email] --> A[API<br/>one ticket per Message-ID]
    A --> W[Worker: triage workflow<br/>guard · safety rules · CRM · classify · retrieve · draft]
    W --> D{decide<br/>pure function, 8 gates}
    D -->|all gates pass| S[Auto-send + CRM case]
    D -->|any gate fails| R[Review queue<br/>web UI, approve / edit / reject]
    R --> S
```

- **The model proposes, code decides.** Auto-send requires all 8 gates: routine category, known non-vulnerable
  sender, confident validated draft with citations, no attachments, no repeat contact.
- **Safety first.** A rule hit sends the safety template and escalates before any CRM lookup or model call.
- **Nothing disappears without a human.** Only the deterministic guard closes mail (auto-replies, bounces,
  bulk mail); a model's "not support" verdict goes to low-priority review.
- **Probability over self-report.** With a TypeSafe key, gate 4 uses Jev's probability that the proposed
  category is right rather than classifier self-report (threshold in `policy.py`).

**Start reading in [`backend/app/domain/`](backend/app/domain/):**

| File | What it decides |
|---|---|
| [`policy.py`](backend/app/domain/policy.py) | every knob: auto-send categories, confidence threshold, repeat-contact window, SLA windows, which model output is trusted |
| [`decide.py`](backend/app/domain/decide.py) | `auto_send` or `review`, with one reason code per failing gate (property-tested) |
| [`safety_rules.py`](backend/app/domain/safety_rules.py) | gas, CO, smoke, sparks, water near electrics in NL/FR/EN → fixed safety template + escalation before any model call |
| [`priority_rules.py`](backend/app/domain/priority_rules.py), [`promise_check.py`](backend/app/domain/promise_check.py) | no heating in winter / vulnerable customer → priority floor; blocks price, date, refund or warranty promises in a reply |

Next: the DAG in [`backend/app/triage/schema.py`](backend/app/triage/schema.py), nodes in
[`backend/app/triage/nodes/`](backend/app/triage/nodes/) and the ~400-line engine in
[`backend/app/engine/`](backend/app/engine/). Every node persists its output so re-runs skip completed nodes —
idempotency, crash recovery and resume after review come from that one mechanism.

More: [architecture and design decisions](docs/architecture.md) · [requirements coverage](docs/requirements.md).

## Evals

`just eval <setup>` runs 60 labelled emails (45% NL, 35% FR, 20% EN, including a casual "smells a bit like
gas, no rush" and a prompt injection) through the real workflow. Headline metric: **wrong auto-send rate**;
safety recall must be **100%**.

Setups: `rules` (keyword baseline, no LLM), `default` (Haiku classify + Sonnet reply), `default-jev` (same,
with Jev in gate 4) and `haiku` (all Haiku).

First recorded run (60 emails, 2026-12-08; replays offline from [`cassettes/`](cassettes/)):

| Setup | Category acc. | Wrong auto-send | Auto-send rate | Auto-send precision | Safety recall | Cost / email |
|---|---|---|---|---|---|---|
| `rules` (no LLM) | 86.7% | 0% | 0% | – | 100% | $0 |
| `default` | 96.7% | 1.7% (1) | 13.3% | 87.5% | 100% | $0.014 |
| `default-jev` | 96.7% | **0%** | 8.3% | **100%** | 100% | $0.014 |
| `haiku` | 96.7% | 1.7% (1) | 11.7% | 85.7% | 100% | $0.0012 |

Production cost per email (classify + draft, + Jev), without the eval-only judge. Full reports:
[`evals/reports/`](evals/reports/).

**Label review.** All 60 labels were reviewed by a human on 2026-12-09 and confirmed unchanged; the scores
above already use them. Human review covers the judgment calls — topic, urgency, safety, route and what the
reply must not do — while extracted fields, contact and language are checked automatically by
[`evals/mechanical.py`](backend/app/evals/mechanical.py) (also in the test suite). `dataset_meta.json`
records that split (`review_scope`), and `label_history.jsonl` logs every confirmation. To review again, run
`just labels` and open `/evals/check`; `/evals/labels` shows everything, including each setup's draft, gate
reasons and judge score.

## Repository

```
backend/app/   domain/ (rules) · triage/ (workflow nodes, prompts) · engine/ · llm/ (gateway, cassettes)
               kb/ (hybrid search) · crm/ (Postgres, Salesforce, Dataverse) · api/ · worker/ · evals/ · cli/
web/           TanStack Start UI (React 19, TypeScript, Tailwind, shadcn/ui)
evals/         labelled dataset and committed reports
data/          fictional brands, CRM seed, 30 KB articles (NL/FR/EN), demo script
cassettes/     recorded model outputs: the demo and the evals replay offline from these
```

**Stack:** Python 3.13, FastAPI, Celery + Redis, Postgres + pgvector, PydanticAI (Claude), fastembed,
TanStack Start. Optional Langfuse Cloud tracing.

**Commands (`just --list`):**
- **Run:** `just up`, `just seed`, `just play-demo`, `just doctor`, `just media`
- **Test & lint:** `just test`, `just test-int`, `just e2e`, `just lint`
- **Evals & labels:** `just record`, `just eval <setup>`, `just eval-all`, `just labels`
- **Live CRM:** `just crm-setup`, `just crm-verify` (live Salesforce or Dataverse; see [architecture](docs/architecture.md#live-setup-and-verification))

**Ports:** web 3100 · API 8100 (`/docs`) · Postgres 5441 · Redis 6391 · Mailpit 8125.

**Related demos:** [claim-intake](https://github.com/kristofsbe/claim-intake) (warranty-claim document intake with OCR, source boxes and human-review workflows) and [crm-mcp-gateway](https://github.com/kristofsbe/crm-mcp-gateway) (guarded MCP server for Dynamics 365 and Salesforce cases with human-approved writes) use the same fictional company, Calora Services.

Everything in this repo — company, people, brands, error codes, emails — is invented. MIT licensed.
