# support-triage · web

The agent-facing UI for the Calora triage service: live inbox, review queue with keyboard shortcuts,
ticket detail (AI analysis, CRM context, draft editor, workflow timeline), KB hybrid-search explorer,
eval reports with label review, and the read-only routing policy.

**Stack:** TanStack Start (React 19, file routes, SSR shell only), TanStack Query / Table v9 / Form,
Tailwind CSS v4 + shadcn/ui (Recharts charts), `openapi-typescript` + `openapi-fetch`, Biome,
Vitest, Playwright. TypeScript 7.

## Run

```bash
pnpm install
pnpm dev            # http://localhost:3100 (needs the API on :8100, see the repo README)
```

The API base URL is baked in at build time: `VITE_API_URL` (default `http://localhost:8100`).
All data is fetched client-side with `credentials: "include"` (the login cookie is httpOnly); live updates
come from the SSE stream at `/v1/stream` and invalidate the relevant queries.

## API client

```bash
pnpm gen:api        # regenerates src/api/schema.d.ts
```

It fetches `$VITE_API_URL/openapi.json` (and refreshes the `openapi.json` snapshot); when the API is down
it falls back to the snapshot. `openapi-typescript` still needs the TypeScript 5/6 compiler API, which the
native TypeScript 7 package doesn't ship, so `.pnpmfile.cjs` gives it its own TypeScript 6.

## Checks

```bash
pnpm typecheck      # tsc --noEmit (TypeScript 7)
pnpm lint           # biome check  (pnpm format to fix)
pnpm test           # vitest: helpers + eval chart components (uses a clearly labelled SAMPLE report fixture)
pnpm build          # production build → .output (node .output/server/index.mjs, PORT=3100)
```

## End-to-end tests

Needs the backend + worker running in fake/demo mode (`LLM_MODE=fake`, `DEMO_MODE=true`):

```bash
pnpm exec playwright install chromium   # once
pnpm e2e
```

Playwright starts `pnpm dev` on :3100 unless it is already running. The tests post emails with unique
Message-IDs straight to `POST /v1/events/email`: the inbox picks them up live, a breakdown email is approved
from the review queue and ends up `sent`, and the evals page renders (empty state or reports).

## Demo media

```bash
(cd ../backend && uv run python -m app.cli reset)   # optional: start from an empty inbox
pnpm media
```

`scripts/media.ts` (Playwright project `media`) opens the inbox, presses **Play demo**, watches the 20 emails
arrive and get triaged, opens the escalated safety ticket, approves a review item with the keyboard, then
visits a ticket, the KB search and the evals page. It writes `../media/{inbox,ticket,review,kb,evals}.png`
and `../media/demo.gif` (built with ffmpeg from lossless DevTools screencast frames, ~12 fps, 1200 px wide,
kept under 8 MB). The raw WebM recording stays in `media-tmp/` (git-ignored). Requires `ffmpeg` on `PATH`.

## Docker

```bash
docker build -f docker/web.Dockerfile --build-arg VITE_API_URL=http://localhost:8100 -t support-triage-web .
docker run --rm -p 3100:3100 support-triage-web
```

(Run from the repo root.)

## Layout

```
src/
  api/          schema.d.ts (generated), client, query options, types
  components/   app shell, badges, ticket/*, evals/*, shadcn ui/*
  hooks/        live updates (SSE), theme, decisions, clock
  lib/          formatting + label helpers (unit-tested)
  routes/       / · /review · /tickets/$id · /kb · /evals · /evals/labels · /policy
e2e/            Playwright tests
scripts/        gen-api.mjs, media.ts
```
