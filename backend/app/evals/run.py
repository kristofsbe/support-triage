"""Eval runner.

    uv run --project backend python -m evals.run --setup default [--subset smoke] [--mode replay]

Runs every labelled email through the real triage workflow (same nodes, same Postgres retrieval) with an
in-memory step store and mailer, so no queue or worker is needed. Needs Postgres with the KB seeded. Writes evals/reports/<date>-<setup>[-smoke].md/.json.
Cost is logged per call and summed per run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("LOG_LEVEL", "WARNING")

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.db import make_engine
from app.core.logging import configure_logging, get_logger
from app.core.settings import REPO_ROOT, LlmMode, Settings, get_settings
from app.crm.jsonfile import JsonCrm
from app.domain.guard import check_guard
from app.domain.models import Category
from app.domain.policy import AUTO_SEND_CATEGORIES, AUTO_SEND_THRESHOLD
from app.domain.priority_rules import apply_priority_rules
from app.domain.rules_classifier import classify_by_rules
from app.domain.safety_rules import check_safety
from app.engine import MemoryStepStore, TaskContext, Workflow
from app.evals.judge import judge_reply
from app.evals.metrics import ItemResult, compute
from app.evals.report import write_report
from app.evals.setups import SETUPS, Setup
from app.kb.search import KbSearcher, PgKbSearch
from app.llm.gateway import LlmGateway
from app.mail.parse import language_hint, normalise
from app.mail.smtp import MemoryMailer
from app.triage.deps import MemorySink, TriageDeps
from app.triage.outputs import ClassifyOut, CrmLookupOut, DecideOut, DraftOut, EscalateOut, GuardOut
from app.triage.schema import TRIAGE_SCHEMA

log = get_logger("evals")

DATASET = REPO_ROOT / "evals" / "dataset" / "emails.jsonl"
META = REPO_ROOT / "evals" / "dataset" / "dataset_meta.json"
DEMO = REPO_ROOT / "data" / "demo_emails.jsonl"
DEMO_EXPECTED = REPO_ROOT / "data" / "demo_expected.json"
REPORTS = REPO_ROOT / "evals" / "reports"


def load_dataset(name: str, subset: str) -> list[dict[str, Any]]:
    if name == "demo":
        expected = json.loads(DEMO_EXPECTED.read_text(encoding="utf-8"))
        recs = []
        for line in DEMO.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                e = dict(expected.get(r["id"], {}))
                e.setdefault("fields", {})
                recs.append({"id": r["id"], "input": r["input"], "expected": e})
        return recs
    recs = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
    if subset == "smoke":
        ids = set(json.loads(META.read_text(encoding="utf-8"))["smoke_subset"])
        recs = [r for r in recs if r["id"] in ids]
    return recs


def payload_from(rec: dict[str, Any]) -> dict[str, Any]:
    i = rec["input"]
    return {
        "ticket_id": str(uuid4()),
        "message_id": i["message_id"],
        "from_email": i["from_email"],
        "from_name": i.get("from_name"),
        "subject": i.get("subject", ""),
        "body": i.get("body", ""),
        "html": i.get("html"),
        "attachments": i.get("attachments", []),
        "headers": i.get("headers", {}),
        "received_at": i["received_at"],
    }


async def run_item(
    rec: dict[str, Any],
    setup: Setup,
    shared: LlmGateway,
    kb: KbSearcher,
    crm: JsonCrm,
    settings: Settings,
    judge: bool,
    judge_model: str,
) -> ItemResult:
    if setup.rules_only:
        return await rules_item(rec, crm)
    # one gateway per item (sharing the cassettes) so concurrent items don't mix up their calls
    gateway = LlmGateway(settings, mode=shared.mode, store=shared.store, model_factory=shared.model_factory)
    payload = payload_from(rec)
    deps = TriageDeps(
        settings=settings,
        crm=crm,
        kb=kb,
        llm=gateway,
        mailer=MemoryMailer(),
        sink=MemorySink(),
        classify_model=setup.classify,
        reply_model=setup.reply,
        use_jev=setup.use_jev,
    )
    store = MemoryStepStore()
    ctx = TaskContext(run_id=payload["ticket_id"], payload=payload)
    t0 = time.perf_counter()
    exp = rec["expected"]
    try:
        await Workflow(TRIAGE_SCHEMA, store).run(ctx, deps)
    except Exception as exc:  # recorded per item; the run continues
        log.warning("eval.item_failed", id=rec["id"], error=repr(exc)[:300])
        cost = sum(x.cost_usd for x in gateway.calls)
        return ItemResult(
            rec["id"], exp.get("language", "?"), exp, {}, {}, None, None, [], cost, 0, error=repr(exc)[:500]
        )
    wall_ms = int((time.perf_counter() - t0) * 1000)
    calls = gateway.calls
    guard = ctx.get("guard", GuardOut)
    c = ctx.get("classify", ClassifyOut)
    crm_out = ctx.get("crm_lookup", CrmLookupOut)
    d = ctx.get("draft_reply", DraftOut)
    dec = ctx.get("decide", DecideOut)
    if guard and guard.route == "close":
        from app.mail.parse import language_hint, normalise

        lang = language_hint(f"{payload['subject']}\n{normalise(payload['body'])}")
        got: dict[str, Any] = {
            "category": "not_support",
            "priority": "low",
            "route": "close",
            "safety": False,
            "language": lang,
        }
    elif c is None:
        # safety fast path: the rules fired, the template went out and the ticket escalated without a model call
        esc = ctx.get("escalate", EscalateOut)
        assert esc is not None, "workflow ended without classify or escalate"
        got = {
            "category": "safety",
            "priority": "urgent",
            "language": esc.language,
            "sentiment": None,
            "safety": True,
            "route": "review",
            "confidence": None,
        }
    else:
        route = "review" if c.safety else (dec.route if dec else "review")
        got = {
            "category": c.category.value,
            "priority": c.priority.value,
            "language": c.raw.language,
            "sentiment": c.raw.sentiment,
            "safety": c.safety,
            "route": route,
            "confidence": c.raw.confidence,
        }
    got["contact_id"] = crm_out.context.contact.id if crm_out and crm_out.context.contact else None
    verify = ctx.outputs.get("verify_classification") or {}
    got["jev"] = verify.get("probability")
    if crm_out is None:
        # the guard runs before CRM lookup; resolve the contact for the contact-match metric
        lookup = await crm.lookup(payload["from_email"])
        got["contact_id"] = lookup.contact.id if lookup.contact else None
    draft: dict[str, Any] | None = (
        d.draft.model_dump() | {"validation_errors": d.validation_errors} if d and d.draft else None
    )
    cost = sum(x.cost_usd for x in calls)
    model_ms = sum(x.latency_ms for x in calls)
    judge_out = None
    judge_cost = 0.0
    if judge and draft:
        try:
            email_txt = f"Subject: {payload['subject']}\n\n{payload['body']}"
            ctx_crm = crm_out.context if crm_out else None
            if ctx_crm and ctx_crm.contact:
                contract = ctx_crm.contract
                assets = (
                    "; ".join(f"{a.brand_id} {a.model_code} ({a.serial})" for a in ctx_crm.assets) or "none"
                )
                crm_text = (
                    f"Customer: {ctx_crm.contact.full_name}; contract: "
                    f"{f'{contract.type} ({contract.status})' if contract else 'none'}; installations: {assets}"
                )
            else:
                crm_text = "Unknown sender (no CRM match)."
            score, jcost = await judge_reply(
                gateway,
                kb,
                model=judge_model,
                email=email_txt,
                reply=draft["reply"],
                cited=draft["cited_article_ids"],
                crm_context=crm_text,
            )
            judge_out = score.model_dump()
            cost += jcost
            judge_cost = jcost
        except Exception as exc:
            log.warning("eval.judge_failed", id=rec["id"], error=repr(exc)[:200])
    return ItemResult(
        id=rec["id"],
        language=exp.get("language", "?"),
        expected=exp,
        got=got,
        fields=c.raw.extracted.model_dump() if c else {},
        decision_inputs=dec.inputs if dec else None,
        draft=draft,
        reasons=[r.value for r in dec.decision.reasons] if dec else (["safety"] if c and c.safety else []),
        cost_usd=cost,
        latency_ms=model_ms or wall_ms,
        sources=[x.source for x in calls],
        judge=judge_out,
        calls=list(calls),
        judge_cost_usd=judge_cost,
    )


async def rules_item(rec: dict[str, Any], crm: JsonCrm) -> ItemResult:
    """The `rules` baseline: the deterministic guard, safety rules and keyword classifier, no LLM and no draft
    (so it can never auto-send). It is the bar the model setups have to clear."""
    i, exp = rec["input"], rec["expected"]
    lookup = await crm.lookup(i["from_email"])
    contact_id = lookup.contact.id if lookup.contact else None
    text = f"{i.get('subject', '')}\n{normalise(i.get('body', ''))}"
    guard = check_guard(
        from_email=i["from_email"],
        subject=i.get("subject", ""),
        headers=i.get("headers", {}),
        own_addresses={get_settings().support_address},
    )
    if guard.stop:
        got: dict[str, Any] = {
            "category": "not_support",
            "priority": "low",
            "route": "close",
            "safety": False,
            "language": language_hint(text),
            "contact_id": contact_id,
        }
        return ItemResult(
            rec["id"], exp.get("language", "?"), exp, got, {}, None, None, [], 0.0, 0, sources=["rules"]
        )
    c = classify_by_rules(
        subject=i.get("subject", ""),
        body=normalise(i.get("body", "")),
        from_name=i.get("from_name"),
        received_at=datetime.fromisoformat(i["received_at"]),
        has_attachments=bool(i.get("attachments")),
    )
    safety = check_safety(f"{i.get('subject', '')}\n{i.get('body', '')}").triggered or c.safety_concern
    category = Category.safety if safety else c.category
    pr = apply_priority_rules(
        model_priority=c.priority,
        category=category,
        safety=safety,
        text=text,
        received_at=datetime.fromisoformat(i["received_at"]),
        vulnerable=bool(lookup.contact and lookup.contact.vulnerable),
    )
    got = {
        "category": category.value,
        "priority": pr.priority.value,
        "language": c.language,
        "sentiment": c.sentiment,
        "safety": safety,
        "route": "review",
        "confidence": c.confidence,
        "contact_id": contact_id,
    }
    return ItemResult(
        rec["id"],
        exp.get("language", "?"),
        exp,
        got,
        c.extracted.model_dump(),
        None,
        None,
        [],
        0.0,
        0,
        sources=["rules"],
    )


async def run(
    setup: Setup,
    *,
    subset: str,
    dataset: str,
    mode: LlmMode,
    judge: bool,
    concurrency: int,
    out_dir: Path,
    tag: str | None,
) -> dict[str, Any]:
    settings = get_settings()
    gateway = LlmGateway(settings, mode=mode)
    # Same retrieval code as production (pgvector + full text in Postgres; needs `just up-infra && just seed`).
    # The CRM side reads the seed files (JsonCrm, same data as the crm_* tables) so live demo tickets in
    # the database can't leak into the repeat-contact gate and make results non-deterministic.
    engine = make_engine(pooled=False)
    kb = PgKbSearch(async_sessionmaker(engine, expire_on_commit=False))
    crm = JsonCrm()
    recs = load_dataset(dataset, subset)
    sem = asyncio.Semaphore(concurrency)

    async def one(rec: dict[str, Any]) -> ItemResult:
        async with sem:
            return await run_item(rec, setup, gateway, kb, crm, settings, judge, settings.judge_model)

    started = time.perf_counter()
    try:
        results = await asyncio.gather(*(one(r) for r in recs))
        known = await kb.article_ids()
    finally:
        await engine.dispose()
    elapsed = time.perf_counter() - started
    computed = compute(
        list(results),
        threshold=AUTO_SEND_THRESHOLD,
        known_article_ids=known,
        categories=AUTO_SEND_CATEGORIES,
    )
    sources = Counter(("rules" if setup.rules_only else s) for r in results for s in r.sources)
    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    date = datetime.now(UTC).strftime("%Y-%m-%d")
    name = (
        f"{date}-{setup.name}"
        + ("" if dataset == "eval" else f"-{dataset}")
        + ("-smoke" if subset == "smoke" else "")
        + (f"-{tag}" if tag else "")
    )
    report: dict[str, Any] = {
        "name": name,
        "setup": setup.name,
        "description": setup.description,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "llm_mode": "none (rules)" if setup.rules_only else mode,
        "dataset": dataset,
        "subset": subset,
        "n": len(results),
        "labels_reviewed_by_human": bool(meta.get("labels_reviewed_by_human", False)),
        "models": {
            "classify": setup.classify,
            "reply": setup.reply,
            "judge": settings.judge_model if judge and not setup.rules_only else None,
        },
        "sources": dict(sources),
        "elapsed_s": round(elapsed, 1),
        **computed,
        "per_item": [
            {
                "id": r.id,
                "language": r.language,
                "expected": {
                    "category": r.expected.get("category"),
                    "priority": r.expected.get("priority"),
                    "route": r.expected.get("expected_route"),
                    "safety": r.expected.get("safety"),
                },
                "got": r.got,
                "correct": {
                    "category": r.got.get("category") == r.expected.get("category"),
                    "priority": r.got.get("priority") == r.expected.get("priority"),
                    "route": r.got.get("route") == r.expected.get("expected_route"),
                },
                "wrong_auto_send": r.got.get("route") == "auto_send"
                and (
                    r.expected.get("expected_route") != "auto_send"
                    or r.got.get("category") != r.expected.get("category")
                ),
                "reasons": r.reasons,
                # what the drafter wrote and what decide() saw, for the label-review screen
                "draft": r.draft,
                "decision_inputs": r.decision_inputs.model_dump(mode="json") if r.decision_inputs else None,
                "cost_usd": round(r.cost_usd, 6),
                "latency_ms": r.latency_ms,
                "judge": r.judge,
                "error": r.error,
            }
            for r in results
        ],
    }
    _, mpath = write_report(report, out_dir)
    m = report["metrics"]
    print(
        f"[{setup.name}] n={report['n']} mode={report['llm_mode']} "
        f"cat={m['category_accuracy']} wrong_auto={m['wrong_auto_send_rate']} safety_recall={m['safety_recall']} "
        f"auto={m['auto_send_share']} run cost=${m['total_cost_usd']:.4f} (production {m['cost_per_email_usd']}/email) -> {mpath}"
    )
    return report


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    p = argparse.ArgumentParser(prog="app.evals.run")
    p.add_argument("--setup", default="default", choices=[*sorted(SETUPS), "all"])
    p.add_argument("--subset", default="full", choices=["full", "smoke"])
    p.add_argument("--dataset", default="eval", choices=["eval", "demo"])
    p.add_argument("--mode", default=None, choices=["live", "record", "replay"], help="defaults to LLM_MODE")
    p.add_argument("--no-judge", action="store_true")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--out-dir", type=Path, default=REPORTS)
    p.add_argument("--tag", default=None)
    p.add_argument(
        "--fail-on-safety-miss",
        action="store_true",
        help="exit 1 if safety recall < 100%% or any item errored (CI)",
    )
    args = p.parse_args(argv)
    mode: LlmMode = args.mode or get_settings().llm_mode
    names = [s for s in SETUPS if s != "rules"] + ["rules"] if args.setup == "all" else [args.setup]
    exit_code = 0
    total = 0.0
    for n in names:
        setup = SETUPS[n]
        report = asyncio.run(
            run(
                setup,
                subset=args.subset,
                dataset=args.dataset,
                mode=mode,
                judge=not args.no_judge,
                concurrency=args.concurrency,
                out_dir=args.out_dir,
                tag=args.tag,
            )
        )
        total += report["metrics"]["total_cost_usd"] or 0.0
        if args.fail_on_safety_miss and (report["metrics"]["safety_recall"] or 0) < 1.0:
            print(f"[{n}] SAFETY MISS: {report['metrics']['safety_misses']}")
            exit_code = 1
        if args.fail_on_safety_miss and report["metrics"]["errors"]:
            print(f"[{n}] ERRORED ITEMS: {report['metrics']['errors']}")
            exit_code = 1
    print(f"total cost: ${total:.4f}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
