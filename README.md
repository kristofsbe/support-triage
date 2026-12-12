# Support triage for a multilingual service desk

Calora Services repairs heat pumps and boilers in Belgium. Its support team reads email in Dutch, French
and English. An invoice question can wait. A report of a gas smell needs immediate attention, even if the
customer writes “no rush”.

**The brief for this fictional client** was to put urgent mail first, show the equipment on file and give
agents a draft they can check against the service manual. The team wanted routine questions answered
automatically while keeping control of breakdowns and any promises about visits.

[Watch the walkthrough (MP4, 40 seconds)](media/demo.mp4?raw=true) · [Full review screen](media/review.png) · [Run locally](#run-locally)

![Emma reports a recurring E05 fault. An agent checks her installed unit and the cited guide, edits a redundant question out of the draft and sends the reply to Mailpit.](media/demo.gif)

The walkthrough uses cropped screens from the running app. The emails and CRM records are fictional.
[Recorded model outputs](cassettes/) drive classification and drafting. The worker runs the policy,
saves a local CRM case and delivers the edited email to Mailpit, a local test inbox.

## One ticket from the morning queue

Emma Clarke's heat pump has shown **E05 three times this week**. It still heats between faults.
She wants to know whether someone should take a look.

1. The [inbox](media/inbox.png) flags a breakdown. The [ticket](media/ticket.png) explains why it needs
   review, even with 85% classifier confidence. An agent must review every breakdown reply.
2. The agent sees a Noordwind NW-AQ6 on Emma's account. The [cited article](data/kb/articles/KB-EN-002.md)
   says a recurring E05 needs a technician. The draft asks whether the pump still heats. Emma already
   answered that.
3. The agent removes the repeat question and asks Emma to confirm the model and serial number. **Edit & send**
   records the change, updates the CRM and sends the revised text. The ticket shows the case reference and
   outbound message. The service team still needs Emma's confirmation before arranging a visit.

## Run locally

From a clean checkout with Docker Compose v2.24 or newer, use the built-in replay settings. No model key or
CRM account is needed. The first run downloads images, dependencies and a local multilingual embedding model.

```bash
docker compose up -d --build --wait
docker compose exec -T api python -m app.cli seed
```

Open the [inbox](http://localhost:3100) and click **Play demo**. It queues [20 emails](data/demo_emails.jsonl)
about two seconds apart. Search for `E05`, open Emma's ticket and click **KB-EN-002** under the draft.
Edit the reply and choose **Edit & send**. Check [Mailpit](http://localhost:8125) for the same subject.
The [API explorer](http://localhost:8100/docs) exposes the ticket, steps and recorded decisions.

Replay uses the supplied emails. An unseen model input fails visibly if there is no recording.
Run `docker compose down` to stop the stack. The database volume persists.

## Architecture

![FastAPI deduplicates incoming mail. A Celery worker checks safety, looks up the customer and applies reply policy. Eligible replies and human decisions flow through the CRM and SMTP outbox.](media/architecture.svg)

FastAPI accepts email events at `POST /v1/events/email`. The demo scheduler uses the same
[ingest service](backend/app/services/ingest.py). The React inbox receives updates through Redis pub/sub
and server-sent events. Agents can see what changed while the worker was running.

| Decision | How it works | Tradeoff |
|---|---|---|
| Which emails need attention first? | [Safety rules](backend/app/domain/safety_rules.py) scan the raw and cleaned message. A match sends fixed instructions before CRM lookup, then escalates the case for follow-up. The classifier can also flag safety. | A keyword match can over-escalate. The saved workflow steps show which rule fired. |
| Can the answer be checked? | [Search](backend/app/kb/search.py) combines Postgres text search for codes with pgvector for meaning across languages. The [draft validator](backend/app/triage/nodes/reply.py) accepts citations only from the retrieved results (up to three). | A valid citation identifies a source. The text may still misinterpret it. |
| Who can send? | [Eight checks](backend/app/domain/decide.py) cover category, safety, sender, confidence, model flags, validation, attachments and repeat contact. Only general questions, maintenance bookings and billing are eligible. | More cases reach agents. Each failed check gives them a reason. |
| What if a worker stops? | The [workflow](backend/app/triage/schema.py) saves completed steps in Postgres. Review releases the worker. A decision resumes the ticket, reusing earlier results. | The CRM uses an external reference and mail uses an outbox. A crash just after SMTP accepts a message can still cause duplicate delivery. |

The guard closes bounces, auto-replies, bulk and self-sent mail. A classifier-only “not support” result goes
to low-priority review. Rejecting a draft records the decision in the CRM and closes the ticket without
sending that draft.

[Workflow and CRM mappings](docs/architecture.md) · [Requirements and evidence](docs/requirements.md) · [Search screen](media/kb.png)

## How much should the team automate?

The [evaluation set](evals/dataset/emails.jsonl) contains 60 fictional emails, separate from the demo.
The [review record](evals/dataset/dataset_meta.json) distinguishes human judgments from automatic checks.
A **wrong auto-send** means the label called for a different route or the category was wrong. It measures
routing risk. The reports score draft quality separately.

| Recorded setup | Correct category | Auto-sent | Wrong among those sent | Safety detected |
|---|---:|---:|---:|---:|
| [Keyword rules](evals/reports/2026-12-08-rules.md) | 52/60 | 0 | — | 6/6 |
| [Haiku classification, Sonnet draft](evals/reports/2026-12-08-default.md) | 58/60 | 8 | 1/8 | 6/6 |
| [Same models with Jev category check](evals/reports/2026-12-08-default-jev.md) | 58/60 | 5 | 0/5 | 6/6 |
| [Haiku for both](evals/reports/2026-12-08-haiku.md) | 58/60 | 7 | 1/7 | 6/6 |

For [email 49](evals/dataset/emails.jsonl#L49), the model treated a boiler maintenance reminder as a general
question. Its confidence just met the 0.85 threshold. The separate Jev check scored the category at 0.38,
so an agent saw it instead. Across this set that extra check moved three replies to review.
Five automatic replies and six safety examples are too few to estimate production risk.

[Compare the runs](media/evals.png) · [Per-email results](evals/reports/2026-12-08-default-jev.json) · [Scoring code](backend/app/evals/metrics.py)

## Engineering checks

With the seeded stack running, use `just` and `uv` for the backend. The browser test uses Node 24+,
the pnpm version pinned in [web/package.json](web/package.json) and Chromium.

```bash
just test-int             # separate test database, real workers, Redis and Mailpit
just eval-smoke           # 12 recorded emails with Postgres retrieval
just eval default-jev replay  # full set, including recorded judge outputs

cd web
pnpm install --frozen-lockfile
pnpm exec playwright install chromium
pnpm exec playwright test --project=e2e e2e/review.spec.ts
```

The [pipeline tests](backend/tests/integration/test_pipeline.py) include a worker killed after the CRM write.
The restarted worker must leave one case and one email. The [media test](web/scripts/media.ts) also checks
the ticket identifier, subject and edited body against Mailpit. See [capture instructions](web/README.md#demo-media).
Use explicit `replay` for full evaluations. Record mode can call paid providers.

## Before connecting a real mailbox

The local demo accepts events and has authentication disabled by default. A rollout would need authenticated
mail ingestion, named agent accounts and access controls. Validate safety language with the service team,
add a review-only mode for the initial rollout and measure errors by category on representative mail
before enabling automatic replies. Attachments trigger review. The warranty handoff is a hint for an agent.

The default CRM is seeded Postgres. The [Salesforce and Dataverse adapters](docs/architecture.md#crm-integration)
need separate configuration and permissions. Review data retention across the CRM, mail server, model provider
and optional tracing service before sending customer data to any of them.

Related Calora demos include [warranty claim intake](https://github.com/kristofsbe/claim-intake) and
[guarded CRM updates](https://github.com/kristofsbe/crm-mcp-gateway). [MIT license](LICENSE).
