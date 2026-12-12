# Architecture

## The triage workflow

```mermaid
flowchart TD
    IN["Email<br/>(POST /v1/events/email)"] --> API["FastAPI<br/>store event, idempotent on Message-ID"]
    API -->|enqueue via Redis| W["Celery worker<br/>runs the triage workflow"]
    API --- PG[("Postgres + pgvector")]
    W --- PG
    subgraph WF["Workflow 'triage' — each node's output persisted in ticket_steps"]
        G[Guard<br/>own mail · auto-reply · bounce · bulk] -->|stop| CL[Close]
        G --> N[Normalise<br/>quotes · signature · HTML · language hint]
        N --> S{Safety rules<br/>NL/FR/EN, raw + normalised}
        S -->|rule match| ST[Send fixed template] --> E[CRM escalation] --> RV
        S --> C[CRM lookup]
        C --> K["Classify<br/>(Haiku)"]
        K --> R{Router}
        R -->|model says safety| ST
        R -->|model says not_support| RV
        R -->|default| RT[Retrieve<br/>hybrid KB search] --> D["Draft reply<br/>(Sonnet)"] --> V["Verify category<br/>(Jev, optional)"] --> DC{Decide<br/>pure function}
        DC -->|review| RV[Review<br/>workflow parks here]
        DC -->|auto_send| CW[CRM write] --> SR[Send reply]
        RV -->|approve / edit| CW
        RV -->|reject| CW2[CRM write] --> CL
    end
    W --> WF
    SR -->|SMTP| MP[Mailpit]
    ST -->|SMTP| MP
    UI["Web UI (TanStack Start)"] -->|decision| API
    API -->|enqueue resume| W
    B[Celery beat] -->|schedule sweeps and retention| W
    W -.->|Redis pub/sub → SSE| UI
    W -.->|OTel, optional| LF[Langfuse Cloud]
```

Code map: the DAG is declared in `backend/app/triage/schema.py`; nodes live in `backend/app/triage/nodes/`;
the engine in `backend/app/engine/`; every business rule in `backend/app/domain/`.

## When a draft can be sent automatically

`backend/app/domain/decide.py` is a pure function, unit- and property-tested (Hypothesis). A reply is
auto-sent only if **all** eight gates pass; otherwise it goes to the review queue with one reason code per
failing gate. Thresholds and windows come from `backend/app/domain/policy.py`.

| # | Gate | Reason code |
|---|---|---|
| 1 | category is one of the auto-send categories (general question, maintenance booking, invoice) | `category_not_auto_sendable` |
| 2 | not safety — by rules **or** model | `safety` |
| 3 | sender matched in the CRM and not flagged vulnerable | `unknown_contact`, `vulnerable_contact` |
| 4 | category score ≥ 0.85 from Jev when enabled, otherwise the classifier’s self-reported confidence | `low_confidence` |
| 5 | model says no human needed, enough information, no promise | `needs_human`, `not_enough_information`, `promises_action` |
| 6 | output validators passed (language field, all cited IDs in the retrieved set, no AI mention, no price/date/refund/warranty promise — a deterministic NL/FR/EN check) and ≥ 1 citation | `validation_failed`, `no_citations` |
| 7 | no attachments | `has_attachments` |
| 8 | no other open ticket from this contact in the last 7 days | `repeat_contact` |

Checked properties: never auto-sends when safety is flagged; never to an unknown contact; adding a failing
gate never turns `review` into `auto_send`; reason codes are exactly the failing gates.

The guard closes self-sent mail, auto-replies, bounces and bulk mail. A model-only `not_support` verdict
goes to low-priority review. In replay mode, the application uses recorded Jev checks for eligible
categories even without a key. Live and record modes skip that check without a TypeSafe key. The
evaluation setups explicitly select whether to run Jev.

## Design decisions

- **Own workflow engine** (`backend/app/engine/`, ~400 lines): `Workflow`, `Node`, `AgentNode`, `RouterNode`,
  `TaskContext`, a schema that declares the DAG. The vocabulary is inspired by Datalumina's GenAI Launchpad;
  the code is original. Every node's output is persisted, so a re-run skips completed nodes — that is how
  idempotency, crash recovery and resume work. `Workflow.reset_from(node)` forgets a node and everything
  downstream (used when a new human decision replaces one that failed before anything was sent).
- **Parking for review.** Celery has no durable waits. The workflow stops at the `review` node with its
  context persisted; the decision endpoint enqueues a resume, which re-runs the workflow, skips every completed
  node and continues from `review`. Deliberately the simple option — the companion demo _claim-intake_ solves
  the same problem with a durable workflow engine.
- **Safety response.** When a rule matches, the worker sends the fixed template before looking up the
  customer. It then writes the CRM case and marks the ticket urgent. A CRM outage can delay escalation,
  but the template has already gone out. This path skips the model.
  The rules read the raw body too (a gas mention in a PS under the signature isn't lost), and negations are
  scoped to their clause ("pas de chauffage et fuite de gaz" is a gas leak).
- **One retrieval path.** `RetrieveNode` runs hybrid search — pgvector cosine (local multilingual
  embeddings via fastembed, no API) + Postgres full-text (`simple` config, so `E47` and `NW-AQ9` match
  exactly), merged with reciprocal rank fusion — and the draft is written from exactly those articles. Evals
  use the same Postgres retrieval.
- **Policy is code.** `domain/policy.py` holds every knob that decides what the system may do on its own. It
  is deliberately not runtime-editable: a threshold that drives automatic replies to customers should change
  through a reviewed pull request, measured by the evals.
- **Retries live in one place.** The Celery task retries transient errors (rate limits, overload, timeouts,
  Redis/SMTP hiccups) with exponential backoff and jitter. The model clients run with `max_retries=0`; the only
  retry inside the LLM layer is the single output-validator retry (`ModelRetry`), a quality retry. A
  permanently failed ticket lands in the review queue with its error and a Retry button; a beat sweep
  re-enqueues tickets stranded in `processing`.
- **Idempotency.** One ticket per `Message-ID` (unique constraint + `ON CONFLICT`); CRM cases are upserted on
  an external id derived from the Message-ID; outbound mail goes through an outbox keyed per Message-ID and
  kind. A Postgres advisory lock stops two workers from running the same ticket; decisions claim the ticket
  atomically. Delivery is at-least-once in one narrow window (the process dies after the SMTP server accepted
  the message but before the outbox row is marked sent); the outbound Message-ID is deterministic, so a
  duplicate is recognisable downstream.
- **Crash recovery is tested for real:** the integration suite SIGKILLs the whole worker right after the CRM
  write, starts a new one, and asserts one ticket, one CRM case and one email.
- **LLM gateway** (`backend/app/llm/gateway.py`): PydanticAI with structured output.
  `LLM_MODE=live | record | replay`. Cassettes are keyed by (model, prompt name + version, hash of the
  inputs), so changing a prompt version invalidates its recordings; record mode only pays for missing ones,
  and in replay a missing cassette is an error (no silent stand-in output).

## Operations

- **SLA**: review items untouched for 4 h, urgent ones for 15 min, get priority +1 and a flag (Celery beat).
  `DEMO_MODE=true` shortens that to 2 min / 30 s.
- **Tracing (optional)**: set Langfuse Cloud project keys (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`) and
  every ticket gets one trace (deterministic id from the ticket id, so a resumed workflow lands in the same
  trace) with a span per node and PydanticAI's GenAI spans for the model calls. Without keys, nothing is traced.
- **Audit**: `ai_calls` stores model, prompt version, input hash, output, tokens, cost and latency for every
  call; `human_actions` stores every approve/edit/reject/reassign with a diff against the AI output.
- **Privacy.** The default replay stack uses local storage and embeddings. Live models, external CRM
  adapters and tracing can send data outside that stack. Check processing regions and agreements before use.
  A scheduled task deletes closed and sent tickets and their inbound events after `RETENTION_DAYS` (365 by
  default), based on receipt time. CRM cases and delivered mail have their own retention policies.
  `PII_MASKING=true` masks phone numbers and IBANs in the email subject and cleaned body for prompts.
  Sender and CRM fields can still identify a person.

## CRM integration

`CrmClient` is a protocol with three adapters: `PostgresCrm` (the `crm_*` tables seeded from `data/crm/`, the
default), `SalesforceCrm` (REST + OAuth 2.0 client credentials via an External Client App) and `DataverseCrm`
(Web API + MSAL client credentials, application user). The live adapters are tested against handwritten
fixtures with respx, and both passed `just crm-verify` against the live demo orgs on 2026-12-08 (scripts below).

| Field | Salesforce Case | Dataverse incident |
|---|---|---|
| Category | `AI_Category__c` | `cal_aicategory` |
| Priority | `Priority` | `prioritycode` |
| Summary | `AI_Summary__c` | `cal_aisummary` |
| Draft reply | `AI_Suggested_Reply__c` | `cal_aisuggestedreply` |
| Confidence | `AI_Confidence__c` | `cal_aiconfidence` |
| AI status | `AI_Status__c` (Suggested/Sent/Edited/Rejected/Escalated) | `cal_aistatus` |
| Idempotency | `External_Ref__c` (external ID) | `cal_externalref` (alternate key) |
| Contact | `ContactId` / `AccountId` | `customerid` |
| Priority mapping | low/normal/high → Low/Medium/High; urgent → High (the standard picklist has no Critical; `AI_Status__c` = Escalated marks it) | `prioritycode` 3/2/1/1 |

### Live setup and verification

The demo orgs are shared with the other Calora demos, so the scripts follow the shared conventions:
Salesforce runs as one integration user behind the External Client App `ai-demos` (metadata goes through the
admin alias `demo`); Dataverse runs as the application user of the Entra app `ai-demos-crm`, with the shared
publisher *Calora (demo)* (`calora`, prefix `cal`, option values from 10000). Shared components (the publisher,
`Vulnerable__c` / `cal_vulnerable` on Contact) are reused when present, never redeployed.

```bash
crm=salesforce  # or dataverse
just crm-setup "$crm" --offline   # print the plan, contact nothing
just crm-setup "$crm" --dry-run   # read the org, print what exists and what would be created
just crm-setup "$crm"             # create what is missing (idempotent)
just crm-verify "$crm"            # seed tagged records, check the adapter + one workflow run
just crm-verify "$crm" --cleanup  # delete the tagged records
```

- **Salesforce:** missing fields and two permission sets are deployed with `sf` (alias `demo`):
  *Calora Triage Integration* (the integration user: read Account/Contact/Asset/Product2/ServiceContract, create
  and edit Cases, no delete) and *Calora Triage Admin* (the admin user: edit access to the new fields, needed to
  seed verify records because metadata-deployed fields are invisible to every profile). Field-level access is set
  on the compound `MailingAddress`, and Product2 gets read without "View All" (the Salesforce Integration license
  rejects it). Admin calls go through `sf` itself (`sf org display` no longer returns a usable token). The scripts
  refuse to run when `SALESFORCE_INSTANCE_URL` and the `demo` alias point at different orgs.
- **Dataverse:** solution `CaloraTriage` with the columns above, the tables `cal_asset` / `cal_servicecontract`
  (lookup `cal_account`), the alternate key on `cal_externalref` and the role *Calora Triage Integration*
  (organisation-wide read on contacts, accounts and the two tables; read/create/write incidents). Every run first
  checks that the environment's display name equals `DATAVERSE_ENV_NAME` and stops otherwise. Labels use the
  organisation's base language. Tables, columns, seeding and cleanup need System Customizer on the application
  user; creating and assigning the security role needs System Administrator (System Customizer gets a 403), so
  that step runs once with System Administrator added temporarily. The checks after both are removed run with
  exactly the production role; `just crm-verify dataverse --cases-only` deletes the verify cases but keeps the
  tagged seed records that this least-privilege run needs and cannot create.
- **Verify** runs as the integration identity through the real adapters: lookup by email (incl. an apostrophe
  in the address), an unknown sender, an idempotent case upsert (same id, one record), and one safety email
  through the real workflow (rules fast path, no model call) that must leave one escalated case. All records are
  tagged `calora-verify`.

## What I'd do in production

- Replace parking-by-re-run with a durable workflow engine once there are multi-day waits or many human steps.
- Tune the Jev threshold per category on a pinned Jev version, from the calibration table in the eval reports.
- Close the loop: turn `human_actions` diffs into new eval cases every week; alert when the wrong-auto-send
  rate or the review share drifts.
- Shadow mode first: "suggest only" for a few weeks, compared with what agents did, before enabling auto-send
  per category.
- Prompt caching for the system prompt and KB context; batch the judge runs.
- Attachments: OCR/vision for type-plate photos and a real hand-off API to the claim-intake service.
