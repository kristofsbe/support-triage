# syntax=docker/dockerfile:1
# Web front end (TanStack Start). Build context: repo root.
#   docker build -f docker/web.Dockerfile -t support-triage-web --build-arg VITE_API_URL=http://localhost:8100 .
#   docker run --rm -p 3100:3100 support-triage-web

FROM node:26-slim AS base
# Node 25+ no longer bundles corepack; install it, then corepack provides the pnpm pinned in package.json.
RUN npm install -g corepack@latest && corepack enable
WORKDIR /app/web

FROM base AS deps
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml web/.pnpmfile.cjs ./
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile

FROM deps AS build
ARG VITE_API_URL=http://localhost:8100
ENV VITE_API_URL=${VITE_API_URL}
# Copy only what the build needs (keeps host node_modules/.output out of the image without a .dockerignore).
COPY web/tsconfig.json web/vite.config.ts web/components.json ./
COPY web/src ./src
RUN pnpm build

FROM node:26-slim AS runtime
ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PORT=3100
WORKDIR /app
COPY --from=build --chown=node:node /app/web/.output ./.output
USER node
EXPOSE 3100
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD node -e "fetch('http://127.0.0.1:3100/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", ".output/server/index.mjs"]
