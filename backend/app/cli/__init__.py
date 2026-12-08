"""The one command-line entry point: `python -m app.cli <command>` (the justfile wraps these)."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import delete, text
from sqlalchemy.dialects.postgresql import insert

from app.core.db import get_sessionmaker
from app.core.logging import configure_logging
from app.core.settings import REPO_ROOT
from app.core.tables import CrmAssetRow, CrmContactRow, CrmContractRow, CrmTicketRow

CRM_DIR = REPO_ROOT / "data" / "crm"


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((CRM_DIR / name).read_text(encoding="utf-8"))


async def seed_crm() -> dict[str, int]:
    sm = get_sessionmaker()
    async with sm() as s:
        for table in (CrmTicketRow, CrmContractRow, CrmAssetRow, CrmContactRow):
            await s.execute(delete(table))
        contacts = _load("customers.json")
        for c in contacts:
            await s.execute(
                insert(CrmContactRow).values(
                    id=c["id"], account_id=c["account_id"], email=c["email"].lower(), data=c
                )
            )
        assets = _load("assets.json")
        for a in assets:
            await s.execute(
                insert(CrmAssetRow).values(id=a["id"], account_id=a["account_id"], serial=a["serial"], data=a)
            )
        contracts = _load("contracts.json")
        for c in contracts:
            await s.execute(insert(CrmContractRow).values(id=c["id"], account_id=c["account_id"], data=c))
        tickets = _load("tickets.json")
        from datetime import datetime

        for t in tickets:
            await s.execute(
                insert(CrmTicketRow).values(
                    id=t["id"],
                    contact_id=t.get("contact_id"),
                    account_id=t.get("account_id"),
                    created_at=datetime.fromisoformat(t["created_at"]),
                    status=t["status"],
                    data=t,
                )
            )
        await s.commit()
    return {
        "contacts": len(contacts),
        "assets": len(assets),
        "contracts": len(contracts),
        "tickets": len(tickets),
    }


async def seed_kb() -> dict[str, int]:
    from app.kb.ingest import ingest_kb

    async with get_sessionmaker()() as s:
        return await ingest_kb(s)


async def reset_tickets() -> None:
    async with get_sessionmaker()() as s:
        await s.execute(
            text(
                "TRUNCATE ticket_steps, ai_calls, human_actions, outbound_emails, tickets, inbound_events, crm_cases "
                "RESTART IDENTITY CASCADE"
            )
        )
        await s.execute(text("ALTER SEQUENCE ticket_number_seq RESTART WITH 1001"))
        await s.commit()


async def ingest_file(path: Path) -> list[str]:
    from app.domain.models import InboundEmail
    from app.services.ingest import ingest_email
    from app.worker.tasks import triage_ticket

    ids: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():  # noqa: ASYNC240 - CLI, tiny file
        if not line.strip():
            continue
        rec = json.loads(line)
        raw = rec.get("input", rec)
        async with get_sessionmaker()() as s:
            res = await ingest_email(s, InboundEmail.model_validate(raw), source="cli")
        if res.created:
            triage_ticket.delay(str(res.ticket_id))  # pyright: ignore[reportFunctionMemberAccess]
        ids.append(str(res.ticket_id))
    return ids


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed", help="load CRM seed and embed the knowledge base (idempotent)")
    sub.add_parser("reset", help="delete all tickets, events, cases and outbound mail")
    f = sub.add_parser("ingest-file", help="ingest a JSONL file of emails (eval/demo format)")
    f.add_argument("path", type=Path)
    d = sub.add_parser("play-demo", help="play the 20-email demo script through the queue")
    d.add_argument("--interval", type=float, default=2.0)
    sub.add_parser("doctor", help="check keys, services, seed, cassettes and the eval setup")
    e = sub.add_parser("env", help="merge API keys from a shared env file into .env (never printed)")
    e.add_argument("src")
    e.add_argument("dst")
    for name, help_ in (
        ("crm-setup", "create the live CRM fields/permissions (idempotent; reuses shared components)"),
        ("crm-verify", "seed tagged records and check the adapter + one workflow run against the live CRM"),
    ):
        c = sub.add_parser(name, help=help_)
        c.add_argument("crm", choices=["salesforce", "dataverse"])
        c.add_argument(
            "--dry-run", action="store_true", help="print the plan; read the org but write nothing"
        )
        c.add_argument("--offline", action="store_true", help="print the plan without contacting anything")
        if name == "crm-verify":
            c.add_argument("--cleanup", action="store_true", help="delete the tagged verify records instead")
            c.add_argument(
                "--cases-only",
                action="store_true",
                help="cleanup that keeps the seed records (deletes cases only)",
            )
    args = p.parse_args(argv)
    if args.cmd == "seed":

        async def seed_all() -> None:
            print("crm:", await seed_crm())
            print("kb:", await seed_kb())

        asyncio.run(seed_all())
    elif args.cmd == "reset":
        asyncio.run(reset_tickets())
        print("reset done")
    elif args.cmd == "ingest-file":
        print(json.dumps(asyncio.run(ingest_file(args.path)), indent=1))
    elif args.cmd == "play-demo":
        from app.worker.tasks import schedule_demo

        print("scheduled", schedule_demo(args.interval))
    elif args.cmd == "doctor":
        from app.cli.doctor import run_doctor

        return asyncio.run(run_doctor())
    elif args.cmd == "env":
        from app.cli.env import merge_env

        return merge_env(args.src, args.dst)
    elif args.cmd in ("crm-setup", "crm-verify"):
        from app.cli.crm_live import run

        command = "setup" if args.cmd == "crm-setup" else "verify"
        return asyncio.run(
            run(
                args.crm,
                command,
                dry_run=args.dry_run,
                offline=args.offline,
                cleanup=getattr(args, "cleanup", False),
                cases_only=getattr(args, "cases_only", False),
            )
        )
    return 0
