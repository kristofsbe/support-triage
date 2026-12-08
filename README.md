# support-triage

**Every inbound support email becomes a triaged, CRM-linked ticket with a grounded draft reply in seconds —
and deterministic code, not the model, decides what may go out without a human.**

![Demo: emails arrive and are triaged live; one auto-sends, a safety email escalates, a review item is approved](media/demo.gif)

> The GIF is a first draft recorded from synthetic model outputs; it gets re-recorded after the first real run.

```bash
docker compose up -d        # Postgres+pgvector, Redis, Mailpit, API, worker, beat, web
just seed                   # CRM seed + knowledge-base embeddings (local, no key)
open http://localhost:3100  # press "Play demo"; outbound mail lands in Mailpit at http://localhost:8125
```

No API key needed: `LLM_MODE=replay` plays recorded model outputs from `cassettes/`.

## The problem

_Calora Services_ (fictional) maintains heat pumps and boilers in Flanders and Brussels and gets ~300 support
emails a day in Dutch, French and English. Agents lose the first minutes of every email working out what it
is, who sent it and what the answer is — while a CO alarm waits in the same queue as an invoice question.

## How it works

```mermaid
flowchart LR
    M[Email] --> A[API<br/>one ticket per Message-ID]
    A --> W[Worker: triage workflow<br/>guard · safety rules · CRM · classify · retrieve · draft]
    W --> D{decide<br/>pure function, 9 gates}
    D -->|all gates pass| S[Auto-send + CRM case]
    D -->|any gate fails| R[Review queue<br/>web UI, approve / edit / reject]
    R --> S
```

**Start here: business rules live in [`backend/app/domain/`](backend/app/domain/).**

| File | What it decides |
|---|---|
| [`policy.py`](backend/app/domain/policy.py) | every knob: auto-send categories, confidence threshold, repeat-contact window, SLA windows, which model output is trusted |
| [`decide.py`](backend/app/domain/decide.py) | `auto_send` or `review`, with one reason code per failing gate (property-tested) |
| [`safety_rules.py`](backend/app/domain/safety_rules.py) | gas, CO, smoke, sparks, water near electrics in NL/FR/EN → fixed safety template + escalation, before any model call |
| [`priority_rules.py`](backend/app/domain/priority_rules.py), [`promise_check.py`](backend/app/domain/promise_check.py) | no heating in winter / vulnerable customer → priority floor; no price, date, refund or warranty promise in a reply |

Then: the DAG in [`backend/app/triage/schema.py`](backend/app/triage/schema.py), its nodes in
`backend/app/triage/nodes/`, and the ~400-line workflow engine in `backend/app/engine/` (every node's output is
persisted, so re-runs skip completed nodes: idempotency, crash recovery and resume after review come from
that one mechanism).

A few rules worth knowing:
- **The model proposes, code decides.** Auto-send only for routine categories, known non-vulnerable senders,
  confident and validated drafts with citations, no attachments, no repeat contact, and real model output.
- **Nothing disappears without a human.** Only the deterministic guard closes mail (auto-replies, bounces,
  bulk mail); a model's "not support" verdict goes to low-priority review.
- **Safety first.** A rule hit sends the safety template and escalates without waiting for the CRM or the
  model.
- **A probability instead of a self-report.** With a TypeSafe key, gate 4 uses Jev's probability that the
  proposed category is correct rather than the classifier's own confidence (threshold in `policy.py`).

More: [architecture and design decisions](docs/architecture.md) · [requirements coverage](docs/requirements.md).

## Evals

`just eval <setup>` runs the 60 labelled emails (45% NL, 35% FR, 20% EN, with hard cases such as a casual
"smells a bit like gas, no rush" or a prompt injection) through the real workflow and writes
`evals/reports/`. Setups: `default` (Haiku classify + Sonnet reply), `default-jev` (the same, with the Jev
check in gate 4), `haiku` (all Haiku) and `rules` (keyword rules, no LLM — the baseline to beat). Headline metric: the **wrong auto-send rate**; safety recall must be
100%.

Eval results are pending the first recorded run. The rules baseline is in
[`evals/reports/`](evals/reports/); the labels await human review at **/evals/labels** in the web app, which
also shows each setup's predictions next to the labels (`just labels` enables editing, dev only).

## Repository

```
backend/app/   domain/ (rules) · triage/ (workflow nodes, prompts) · engine/ · llm/ (gateway, cassettes)
               kb/ (hybrid search) · crm/ (Postgres, Salesforce, Dataverse) · api/ · worker/ · evals/ · cli/
web/           TanStack Start UI (React 19, TypeScript, Tailwind, shadcn/ui)
evals/         labelled dataset and committed reports
data/          fictional brands, CRM seed, 30 KB articles (NL/FR/EN), demo script
cassettes/     recorded model outputs (synthetic/ = hand-written placeholders until the first real run)
```

Stack: Python 3.13, FastAPI, Celery + Redis, Postgres + pgvector, PydanticAI (Claude), fastembed;
TanStack Start. Optional tracing with Langfuse Cloud keys.

Commands (`just --list`): `just up`, `just seed`, `just play-demo`, `just test`, `just test-int`, `just e2e`,
`just lint`, `just doctor`, `just record`, `just eval-all`, `just labels`, `just media`.
Ports: web 3100 · API 8100 (`/docs`) · Postgres 5441 · Redis 6391 · Mailpit 8125.

Everything in this repo — company, people, brands, error codes, emails — is invented. MIT licensed.
