# support-triage

**Every inbound support email becomes a triaged, CRM-linked ticket with a grounded draft reply in seconds — and deterministic code, not the model, decides what is allowed to go out on its own.**

![Demo: emails arrive, get triaged live, one auto-sends, a safety email escalates, a review item is approved](media/demo.gif)

> _The GIF and screenshots are a first draft recorded from synthetic outputs (no API key yet); they get re-recorded from real model runs._

- **Wrong auto-send rate: _TBD after first eval run_** — share of emails sent without a human that should have been reviewed (the headline safety number).
- **Safety recall: _TBD after first eval run_** — gas smell, CO alarm, smoke, sparks, water near electrics (target 100%; the deterministic rules alone already reach 100% on the eval set).
- **Cost per email: _TBD after first eval run_** — measured per call, target under €0.01.

```bash
docker compose up -d        # Postgres+pgvector, Redis, Mailpit, API, worker, beat, web
just seed                   # CRM seed + embed the knowledge base (local embeddings, no key)
open http://localhost:3100  # press "Play demo"
```

Runs **without any API key** (`LLM_MODE=replay` plays recorded model outputs from `cassettes/`). Outbound mail lands in Mailpit at <http://localhost:8125>.

---

## The business problem

_Calora Services_ (fictional) installs and maintains heat pumps and boilers in Flanders and Brussels: ~40 technicians, ~12,000 customers with service contracts, ~300 support emails a day in Dutch, French and English. Breakdowns, maintenance bookings, invoice questions, warranty claims, quotes, complaints — and now and then a gas smell.

Agents lose the first minutes of every email working out what it is, who sent it, which installation and contract it concerns, and what the answer is. Urgent emails (no heating in January, a CO alarm) wait in the same queue as invoice questions.

## What this does

For every inbound email, within seconds:

| | |
|---|---|
| **Triage** | category, priority, language, sentiment, extracted fields (serial, error code, invoice/contract number, model…), English summary, missing information |
| **CRM context** | sender → contact → account, installations, active contract, last 5 tickets; vulnerable-customer flag; unknown senders flagged |
| **Draft reply** | in the customer's language, grounded in a multilingual knowledge base with citations; never promises a date, price, refund or warranty decision |
| **Decision** | a pure function decides `auto_send` or `review` with explicit reason codes (below) |
| **Safety** | gas/CO/smoke/sparks/water-near-electrics → fixed safety template + immediate escalation, detected by NL/FR/EN rules **and** the model |
| **Audit** | every model call stored (model, prompt version, input hash, output, tokens, cost, latency) and traced in Langfuse; every human action stored with a diff |

### The model proposes, code decides

`backend/app/domain/decide.py` is a pure function, unit- and property-tested (Hypothesis). A reply is auto-sent only if **all** ten gates pass; otherwise it goes to the review queue with one reason code per failing gate:

| # | Gate | Reason code |
|---|---|---|
| 1 | category is in `AUTO_SEND_CATEGORIES` (general question, maintenance booking, invoice) | `category_not_auto_sendable` |
| 2 | not safety — by rules **or** model | `safety` |
| 3 | sender matched in the CRM and not flagged vulnerable | `unknown_contact`, `vulnerable_contact` |
| 4 | self-reported confidence ≥ `AUTO_SEND_THRESHOLD` (0.85, tuned from the eval threshold curve) | `low_confidence` |
| 5 | model says no human needed, enough information, no promise | `needs_human`, `not_enough_information`, `promises_action` |
| 6 | all output validators passed (first try or one retry) and ≥ 1 citation | `validation_failed`, `no_citations` |
| 7 | no attachments | `has_attachments` |
| 8 | no other open ticket from this contact in the last 7 days | `repeat_contact` |
| 9 | deterministic NL/FR/EN check finds no price, date, refund or warranty promise | `promise_check_failed` |
| 10 | the classification and draft are real model output — not the heuristic fake used on a replay cache miss, and not hand-written synthetic fixtures outside demo mode | `untrusted_model_output` |

The model may close an email on its own only for an unknown sender and with high confidence; a known customer's email is never silently dropped on the model's word. Properties checked on every run: never auto-sends when safety is flagged; never auto-sends to an unknown contact; adding a failing gate never turns `review` into `auto_send`; reason codes are exactly the failing gates.

## Architecture

```mermaid
flowchart TD
    IN["Email<br/>(POST /v1/events/email · seed CLI · IMAP poller)"] --> API["FastAPI<br/>store event, idempotent on Message-ID"]
    API -->|enqueue| W["Celery worker<br/>runs the triage workflow"]
    API --- PG[("Postgres + pgvector")]
    W --- PG
    subgraph WF["Workflow 'triage' — each node's output persisted in ticket_steps"]
        G[Guard<br/>own mail · auto-reply · bounce · bulk] -->|stop| CL[Close]
        G --> N[Normalise<br/>quotes · signature · HTML · language hint]
        N --> S{Safety rules<br/>NL/FR/EN, raw + normalised}
        S -->|hit: no CRM or model call| ST[Safety template] --> E[Escalate] --> RV
        S --> C[CRM lookup]
        C --> K["Classify<br/>(Haiku)"]
        K --> R{Router}
        R -->|model says safety| ST
        R -->|not_support, unknown sender, sure| CL
        R -->|not_support, known sender or unsure| RV
        R -->|default| RT[Retrieve<br/>hybrid KB search] --> D["Draft reply<br/>(Sonnet + KB tools)"] --> DC{Decide<br/>pure function}
        DC -->|review| RV[Review<br/>workflow parks here]
        DC -->|auto_send| CW[CRM write] --> SR[Send reply]
        RV -->|approve / edit| CW
        RV -->|reject| CW2[CRM write] --> CL
    end
    W --> WF
    SR -->|SMTP| MP[Mailpit]
    UI["Web UI (TanStack Start)"] -->|decision| API
    API -->|enqueue resume| W
    B[Celery beat] -->|SLA sweep · recovery sweep| PG
    W -.->|Redis pub/sub → SSE| UI
    W -.->|OTel| LF[Langfuse]
```

- **Own workflow engine** (`backend/app/workflow/`, ~300 lines): `Workflow`, `Node`, `AgentNode`, `RouterNode`, `TaskContext`, a schema that declares the DAG. The vocabulary is inspired by Datalumina's GenAI Launchpad; the code is original. Every node's output is persisted, so a re-run skips completed nodes: that is how idempotency, crash recovery and resume work.
- **Parking for review.** Celery has no durable waits. The workflow simply stops at the `review` node with its context persisted; the decision endpoint enqueues a `resume`, which re-runs the workflow, skips every completed node and continues from `review`. This is deliberately the simple option — the companion demo _claim-intake_ shows the same problem solved with a durable workflow engine.
- **Safety first, literally.** When the deterministic rules fire, the fixed template goes out and the ticket escalates *before* the CRM lookup and the model call, so neither an outage nor a model error can delay it. The rules read the raw body too, so a gas mention in a PS under the signature isn't lost. Negations are scoped to their clause ("pas de chauffage et fuite de gaz" is a gas leak).
- **Retries live in one place** (NF3): the Celery task retries transient errors (rate limits, overload, timeouts, Redis/SMTP hiccups) with exponential backoff and jitter. The model clients run with `max_retries=0`; the only retry inside the LLM layer is the single output-validator retry (`ModelRetry`), which is a quality retry, not a transport retry. A permanently failed ticket lands in the review queue with its error and a Retry button; a beat sweep re-enqueues tickets stranded in `processing`.
- **Idempotency** (BR9): one ticket per `Message-ID` (unique constraint + `ON CONFLICT`); CRM cases are upserted on an external id derived from the Message-ID; outbound mail goes through an outbox keyed per Message-ID and kind, so a re-run doesn't send again. A Postgres advisory lock stops two workers from running the same ticket, and decisions claim the ticket atomically. Delivery is at-least-once in one narrow window (the process dies after the SMTP server accepted the message but before the outbox row is marked sent); the outbound Message-ID is deterministic, so a duplicate is recognisable downstream.
- **Crash recovery** is tested for real: the integration suite SIGKILLs the whole worker right after the CRM write, starts a new one, and asserts one ticket, one CRM case and one email in Mailpit.
- **LLM gateway** (`backend/app/llm/gateway.py`): PydanticAI with structured (native JSON-schema) output. `LLM_MODE=live | record | replay | fake`. Cassettes are keyed by (model, prompt name + version, hash of the inputs), so changing a prompt version invalidates its recordings.
- **Hybrid retrieval**: pgvector cosine (local multilingual embeddings via fastembed, no API) + Postgres full-text (`simple` config, so `E47` and `NW-AQ9` match exactly), merged with reciprocal rank fusion. The KB page in the UI shows both ranks per hit.

## Evals

`uv run --project backend python -m app.evals.run --setup <name>` runs the 60 labelled emails (45% NL, 35% FR, 20% EN, incl. hard cases: two issues in one mail, a forwarded thread, mixed NL/FR, a casual "smells a bit like gas, no rush", a prompt injection, an auto-reply, a vulnerable customer without heating in January…) through the real workflow and writes `evals/reports/<date>-<setup>.md/.json`. `just eval-all` runs every setup.

| Setup | Category acc. | Wrong auto-send | Safety recall | Review share | Cost / email | p95 latency |
|---|---|---|---|---|---|---|
| Haiku classify + Sonnet reply (default) | TBD after first eval run | TBD | TBD | TBD | TBD | TBD |
| Sonnet for both | TBD | TBD | TBD | TBD | TBD | TBD |
| Haiku for both | TBD | TBD | TBD | TBD | TBD | TBD |
| OpenAI / Gemini classify (OpenRouter) | TBD | TBD | TBD | TBD | TBD | TBD |
| **Keyword rules only (baseline, no LLM)** | 86.7% | 0% (nothing can be auto-sent without a draft) | 100% | 93.3% | $0 | – |

Metrics: category / priority / language / contact-match accuracy and a confusion matrix; field-level extraction accuracy (exact for serial/invoice/contract numbers, normalised for names); **wrong auto-send rate**; review share; safety recall with every miss listed; reply checks (language, citation validity, `must_not` violations); an LLM-as-judge score (Sonnet, clearly labelled as model-judged); cost per email and p50/p95 latency; a threshold curve (wrong auto-send vs review share) and a calibration chart (self-reported confidence vs accuracy, 10 bins). The rules baseline is a real result; the eval labels were written by the build agent and are awaiting human review (`evals/dataset/dataset_meta.json`).

CI runs the 12-email smoke subset in replay mode on every push and fails on any safety miss.

**Label review and error analysis.** `/labels` in the web app is a reviewer's view of the dataset. You see each email next to its labels (category, priority, language, contact match, extracted fields, expected route, `must_not`), and next to what each eval setup predicted, with disagreements highlighted. Keyboard: `j`/`k` to move, `c` to confirm.

`just labels` makes it editable. Edits go back to `evals/dataset/emails.jsonl` (one line per item, so diffs stay readable), and every confirm or edit is logged with who, when and a diff in `label_history.jsonl`. `dataset_meta.json` is only marked "reviewed by a human" once every item has been. Editing is dev-only (`LABEL_EDITING=true`); everywhere else the view is read-only.

## Reliability, observability, privacy

- **SLA** (BR8): review items untouched for 4 h, urgent ones for 15 min, get priority +1 and a flag (Celery beat). `DEMO_MODE=true` shortens that to 2 min / 30 s.
- **Tracing**: one Langfuse trace per ticket (deterministic trace id from the ticket id, so a resumed workflow lands in the same trace); each node is a span; PydanticAI's GenAI spans carry the model calls. Self-hosted Langfuse is provisioned headlessly (`just up-obs`, <http://localhost:3101>, `admin@calora.example` / `calora-local-admin`).
- **Audit** (BR10): `ai_calls` stores model, prompt version, input hash, output, tokens, cost and latency for every call; `human_actions` stores every approve/edit/reject/reassign with a diff against the AI output — feedback for the next eval round.
- **Privacy** (BR12):
  - _EU hosting_: everything except the model API runs in your own infrastructure (Postgres, Redis, Langfuse, embeddings are local). For production, run the model through an EU-resident endpoint (e.g. Claude on AWS Bedrock or Google Vertex AI in an EU region) and sign the provider's DPA.
  - _Retention_: a beat task deletes closed and sent tickets (with their events, steps and audit rows) after `RETENTION_DAYS` (default 365).
  - _Masking_: `PII_MASKING=true` replaces phone numbers and IBANs with placeholders before any text reaches the model. The original stays in the database for the agent.
  - The knowledge base never contains prices; the customer data is fictional.

## CRM integration

`CrmClient` is a protocol with three adapters: `MemoryCrm` (Postgres tables seeded from `data/crm/`, the default), `SalesforceCrm` (REST + OAuth 2.0 client credentials via an External Client App) and `DataverseCrm` (Web API + MSAL client credentials, application user). The two live adapters are tested against handwritten fixtures with respx; **they have not been verified against a live org yet**.

| Field | Salesforce Case | Dataverse incident |
|---|---|---|
| Category | `AI_Category__c` | `cal_aicategory` |
| Priority | `Priority` | `prioritycode` |
| Summary | `AI_Summary__c` | `cal_aisummary` |
| Draft reply | `AI_Suggested_Reply__c` | `cal_aisuggestedreply` |
| Confidence | `AI_Confidence__c` | `cal_aiconfidence` |
| AI status | `AI_Status__c` (Suggested/Sent/Edited/Rejected) | `cal_aistatus` |
| Idempotency | `External_Ref__c` (external ID) | `cal_externalref` (alternate key) |
| Contact | `ContactId` / `AccountId` | `customerid` |

Cases are upserted on the external id (a hash of the Message-ID), so re-runs never duplicate.

## Requirements covered (short form)

| ID | Requirement | Where |
|---|---|---|
| BR1 | one ticket per email, triaged within 30 s p95 | ingest + Celery; latency in `/v1/metrics` and eval reports |
| BR2 | category, priority, language, sentiment, fields, EN summary, missing info | `Classification` contract, ClassifyNode |
| BR3 | CRM match; unknown senders flagged, never auto-replied | CrmLookupNode, gate 3 |
| BR4 | reply in customer's language, grounded, cited, no promises, versioned tone rules | DraftReplyNode, validators, `prompts/draft_reply.j2` |
| BR5 | safety: rules **or** model → fixed template + escalation | SafetyRuleNode, SafetyTemplateNode, EscalateNode |
| BR6 | auto-send only when every gate passes | `domain/decide.py` (10 gates) |
| BR7 | approve / edit / reject / reassign, stored with diff | `/v1/tickets/{id}/decision`, `PATCH /v1/tickets/{id}` |
| BR8 | SLA escalation (4 h / 15 min; demo 2 min / 30 s) | `services/sla.py`, Celery beat |
| BR9 | idempotent on Message-ID, no double reply or CRM case | unique keys, outbox, upserts, persisted steps |
| BR10 | audit of every AI call; trace link per ticket | `ai_calls`, Langfuse |
| BR11 | warranty claim with attachment → review, `handoff_claim_intake` | decide hints |
| BR12 | EU hosting, retention, PII masking | above |

**A deliberate trade-off.** BR3 says unknown senders never get an automatic reply; BR5 says safety emails always get the fixed safety template. When both apply, the safety template is sent (it is life-safety information, not an answer) — the normal reply still never goes out without a human.

## What I'd do in production

- Replace parking-by-re-run with a durable workflow engine (Temporal, Restate or similar) once there are multi-day waits or many human steps.
- Calibrate confidence properly (e.g. a small logistic model on the logged features) instead of trusting self-reported confidence; tune the threshold per category from the curve.
- Close the loop: turn `human_actions` diffs into new eval cases every week; alert when the wrong-auto-send rate or the review share drifts.
- Shadow mode first: run in "suggest only" for a few weeks and compare decisions with what agents did before enabling auto-send per category.
- Prompt caching for the system prompt and KB context; batch the judge runs.
- Attachments: OCR/vision for type-plate photos, and a real hand-off API to the claim-intake service.
- Multi-tenant configuration, SSO for agents, rate limits, and a proper secrets manager.

## Repository

```
backend/    FastAPI, Celery, workflow engine, triage nodes, LLM gateway, CRM adapters (uv, Python 3.13)
web/        TanStack Start front end (React 19, TypeScript, Tailwind, shadcn/ui)
evals/      labelled dataset, runner, committed reports
data/       fictional brands, CRM seed, 30 KB articles (NL/FR/EN), demo email script
cassettes/  recorded model outputs (synthetic/ = hand-written placeholders, recorded/ = real runs)
docker/     Dockerfiles · docker-compose.yml · docker-compose.observability.yml (Langfuse) · justfile
```

Common commands (`just --list`): `just up`, `just seed`, `just play-demo`, `just test`, `just test-int` (against the Compose services), `just e2e`, `just lint`, `just doctor`, `just record`, `just eval-all`, `just media`.

Ports: web 3100 · API 8100 (`/docs`) · Postgres 5441 · Redis 6391 · Mailpit 8125 (SMTP 1125) · Langfuse 3101.

Everything in this repo — company, people, brands, error codes, emails — is invented.

## License

MIT
