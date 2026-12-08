"""`just doctor`: check keys, services, KB, cassettes and eval setup before the morning runs.

Never prints a key: only whether it is set, its prefix shape and whether the provider accepts it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import httpx

from app.core.settings import REPO_ROOT, Settings, get_settings

OK, WARN, FAIL = "ok", "warn", "FAIL"


@dataclass
class Check:
    name: str
    status: str
    detail: str


def _mask(v: str) -> str:
    return f"{v[:7]}…({len(v)} chars)" if len(v) > 10 else "(short)"


async def check_anthropic(s: Settings) -> Check:
    if s.anthropic_api_key is None or not s.anthropic_api_key.get_secret_value():
        return Check("anthropic key", WARN, "ANTHROPIC_API_KEY not set — only LLM_MODE=fake/replay will work")
    key = s.anthropic_api_key.get_secret_value()
    models = sorted(
        {
            m.split(":", 1)[1]
            for m in (s.classify_model, s.reply_model, s.judge_model)
            if m.startswith("anthropic:")
        }
    )
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            codes = {
                m: (
                    await c.get(
                        f"https://api.anthropic.com/v1/models/{m}",
                        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                    )
                ).status_code
                for m in models
            }
        bad = {m: code for m, code in codes.items() if code != 200}
        if not bad:
            return Check("anthropic key", OK, f"valid ({_mask(key)}); reachable: {', '.join(models)}")
        return Check("anthropic key", FAIL, f"{bad} from the Models API ({_mask(key)})")
    except httpx.HTTPError as exc:
        return Check("anthropic key", FAIL, f"network error: {type(exc).__name__}")


async def check_typesafe(s: Settings) -> Check:
    """Optional: Jev checks the proposed category in gate 4. Lists models (no decision is billed)."""
    if s.typesafe_api_key is None or not s.typesafe_api_key.get_secret_value():
        return Check(
            "typesafe key",
            WARN,
            "TYPESAFE_API_KEY not set — Jev check off, gate 4 uses self-reported confidence",
        )
    from typesafe_sdk import AsyncTypeSafeClient, RetryPolicy

    key = s.typesafe_api_key.get_secret_value()
    client = AsyncTypeSafeClient(api_key=key, retry=RetryPolicy(max_retries=0), timeout=15)
    try:
        listed = await client.models.list()
        ids = [getattr(m, "id", str(m)) for m in getattr(listed, "data", [])]
        want = s.verify_model.split(":", 1)[1]
        ok = not ids or want in ids or want.startswith("jev-")
        return Check(
            "typesafe key", OK if ok else FAIL, f"valid ({_mask(key)}); models: {', '.join(ids[:5]) or '–'}"
        )
    except Exception as exc:
        return Check("typesafe key", FAIL, f"{type(exc).__name__} ({_mask(key)})")
    finally:
        await client.aclose()


async def check_db(s: Settings) -> list[Check]:
    from sqlalchemy import text

    from app.core.db import make_engine

    engine = make_engine(pooled=False)
    try:
        async with engine.connect() as conn:
            kb = (await conn.execute(text("SELECT count(*) FROM kb_chunks"))).scalar_one()
            crm = (await conn.execute(text("SELECT count(*) FROM crm_contacts"))).scalar_one()
        out = [Check("postgres", OK, s.database_url.split("@")[-1])]
        out.append(
            Check(
                "seed",
                OK if kb and crm else FAIL,
                f"{crm} CRM contacts, {kb} KB chunks" + ("" if kb and crm else " — run `just seed`"),
            )
        )
        return out
    except Exception as exc:
        return [
            Check(
                "postgres",
                FAIL,
                f"{type(exc).__name__}: is `just up` running? ({s.database_url.split('@')[-1]})",
            )
        ]
    finally:
        await engine.dispose()


async def check_redis(s: Settings) -> Check:
    import redis.asyncio as aioredis

    try:
        r = aioredis.from_url(s.redis_url)
        await r.ping()  # type: ignore[misc]
        await r.aclose()
        return Check("redis", OK, s.redis_url)
    except Exception as exc:
        return Check("redis", FAIL, type(exc).__name__)


async def check_http(name: str, url: str, required: bool = True) -> Check:
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(url)
        return Check(name, OK if r.status_code < 400 else FAIL, f"{url} → {r.status_code}")
    except httpx.HTTPError:
        return Check(name, FAIL if required else WARN, f"{url} unreachable")


def check_langfuse(s: Settings) -> Check:
    if not (s.langfuse_public_key and s.langfuse_secret_key):
        return Check(
            "langfuse", OK, "no LANGFUSE_* keys: tracing off (optional; Langfuse Cloud keys enable it)"
        )
    try:
        from langfuse import Langfuse

        ok = Langfuse(
            public_key=s.langfuse_public_key,
            secret_key=s.langfuse_secret_key.get_secret_value(),
            host=s.langfuse_host,
        ).auth_check()
        return Check("langfuse", OK if ok else FAIL, f"{s.langfuse_host} auth_check={ok}")
    except Exception as exc:
        return Check("langfuse", WARN, f"{s.langfuse_host}: {type(exc).__name__}")


def check_cassettes(s: Settings) -> list[Check]:
    from app.llm.cassettes import CassetteStore

    store = CassetteStore(s.cassette_dir, s.cassette_sets)
    rec = store.count("recorded")
    syn = sum(1 for p in (s.cassette_dir / "synthetic").rglob("*.json") if "_fixtures" not in p.parts)
    fixtures = s.cassette_dir / "synthetic" / "_fixtures"
    out = [
        Check(
            "cassettes: synthetic",
            OK if syn else WARN,
            f"{syn} files (+ {len(list(fixtures.glob('*.json'))) if fixtures.exists() else 0} fixture files) — hand-written, demo only",
        ),
        Check(
            "cassettes: recorded",
            OK if rec else WARN,
            f"{rec} files" + ("" if rec else " — run `just record` (needs the key)"),
        ),
    ]
    return out


def check_evals() -> list[Check]:
    ds = REPO_ROOT / "evals" / "dataset"
    meta = json.loads((ds / "dataset_meta.json").read_text(encoding="utf-8"))
    n = sum(1 for line in (ds / "emails.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
    reviewed = bool(meta.get("labels_reviewed_by_human"))
    reports = sorted((REPO_ROOT / "evals" / "reports").glob("*.json"))
    return [
        Check(
            "eval dataset",
            OK if n == meta.get("size") else WARN,
            f"{n} emails, smoke subset {len(meta.get('smoke_subset', []))}",
        ),
        Check(
            "eval labels",
            OK if reviewed else WARN,
            "reviewed by a human"
            if reviewed
            else "labels_reviewed_by_human=false — review before publishing numbers",
        ),
        Check("eval reports", OK, f"{len(reports)} report(s): {', '.join(p.stem for p in reports) or '–'}"),
    ]


def cost_estimate() -> Check:
    # rough per-email token budgets measured from the prompts; refreshed by the first real run
    from app.llm.pricing import cost_usd

    classify_h = cost_usd("claude-haiku-5-5", 3000, 700)
    reply_s = cost_usd("claude-sonnet-5-5", 7000, 900)
    reply_h = cost_usd("claude-haiku-5-5", 7000, 900)
    judge = cost_usd("claude-sonnet-5-5", 2500, 300)
    jev = cost_usd("typesafe:jev-latest", 1500, 0)
    per = {
        "default": classify_h + reply_s + judge,
        "default-jev": jev,  # classify/draft/judge cassettes are shared with default: only Jev is new
        "haiku": classify_h + reply_h + judge,
    }
    total = 60 * sum(per.values()) + 20 * (classify_h + reply_s)
    parts = ", ".join(f"{k} ≈ ${60 * v:.2f}" for k, v in per.items())
    return Check(
        "eval-all cost estimate",
        OK if total < 20 else WARN,
        f"{parts}; demo recording ≈ ${20 * (classify_h + reply_s):.2f}; total ≈ ${total:.2f} (budget $20)",
    )


async def run_doctor() -> int:
    s = get_settings()
    checks: list[Check] = [Check("LLM_MODE", OK, s.llm_mode)]
    from pathlib import Path

    env_file = REPO_ROOT / ".env"
    shared = Path.home() / ".config" / "ai-demos" / ".env"
    checks.append(
        Check(
            "shared keys file",
            OK if shared.exists() else WARN,
            str(shared) if shared.exists() else f"{shared} missing",
        )
    )
    checks.append(
        Check(
            ".env",
            OK if env_file.exists() else WARN,
            str(env_file) if env_file.exists() else "missing — run `just env`",
        )
    )
    checks.append(await check_anthropic(s))
    checks.append(await check_typesafe(s))
    checks += await check_db(s)
    checks.append(await check_redis(s))
    checks.append(await check_http("mailpit", f"{s.mailpit_api_url}/api/v1/info"))
    checks.append(await check_http("api", "http://localhost:8100/health", required=False))
    checks.append(await check_http("web", "http://localhost:3100", required=False))
    checks.append(check_langfuse(s))
    checks += check_cassettes(s)
    checks += check_evals()
    checks.append(cost_estimate())
    width = max(len(c.name) for c in checks)
    for c in checks:
        mark = {"ok": "✓", "warn": "!", "FAIL": "✗"}[c.status]
        print(f" {mark} {c.name.ljust(width)}  {c.detail}")
    needs_key = s.llm_mode in ("live", "record")
    fails = [c for c in checks if c.status == FAIL]
    key_missing = needs_key and any(c.name == "anthropic key" and c.status != OK for c in checks)
    if fails or key_missing:
        print("\ndoctor: problems found" + (" (LLM_MODE needs a valid Anthropic key)" if key_missing else ""))
        return 1
    print("\ndoctor: all good")
    return 0
