"""Salesforce live setup and verification.

Admin work (metadata deploy, permission-set assignment, seeding and cleaning up verify records) goes through
the `sf` CLI with the admin org alias `demo`; the adapter itself is exercised as the integration user (client
credentials, External Client App `ai-demos`), exactly as production uses it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from xml.sax.saxutils import escape

from app.core.settings import Settings
from app.crm.base import external_ref_for
from app.crm.live.plan import Plan, SafetyError
from app.crm.live.schema import (
    SF_ADMIN_PERMSET,
    SF_ADMIN_PERMSET_LABEL,
    SF_ALIAS,
    SF_FIELDS,
    SF_OBJECT_ACCESS,
    SF_PERMSET,
    SF_PERMSET_LABEL,
    SF_STANDARD_FIELDS,
    TAG,
    SfField,
)
from app.crm.salesforce import SalesforceCrm, soql_quote
from app.domain.models import CaseFields

Runner = Callable[[list[str], Path | None], dict[str, Any]]
NS = "http://soap.sforce.com/2006/04/metadata"


def _sf_runner(args: list[str], cwd: Path | None) -> dict[str, Any]:
    proc = subprocess.run(["sf", *args, "--json"], capture_output=True, text=True, cwd=cwd, check=False)  # noqa: S603, S607
    try:
        out: dict[str, Any] = json.loads(proc.stdout or "{}")
    except ValueError as exc:
        raise RuntimeError(f"sf {args[0]} {args[1] if len(args) > 1 else ''}: unreadable output") from exc
    if proc.returncode != 0 or out.get("status", 0) != 0:
        raise RuntimeError(f"sf {' '.join(args[:3])} failed: {sf_error(out) or proc.stderr[-300:]}")
    return out


def sf_error(out: dict[str, Any]) -> str:
    """The useful part of a failed `sf --json` result: deploy component failures first, then the message."""
    result = out.get("result") or out.get("data") or {}
    failures = (result.get("details") or {}).get("componentFailures") if isinstance(result, dict) else None
    if isinstance(failures, dict):
        failures = [failures]
    parts = [f"{f.get('fullName')}: {f.get('problem')}" for f in failures or []]
    return "; ".join(parts) or str(out.get("message") or out.get("name") or "")


class SfCli:
    def __init__(self, alias: str = SF_ALIAS, runner: Runner = _sf_runner) -> None:
        self.alias = alias
        self.runner = runner

    def run(self, *args: str, cwd: Path | None = None) -> dict[str, Any]:
        return self.runner([*args, "--target-org", self.alias], cwd)

    def org(self) -> dict[str, Any]:
        return self.run("org", "display")["result"]

    def query(self, soql: str) -> list[dict[str, Any]]:
        return self.run("data", "query", "--query", soql)["result"]["records"]

    def field_types(self, sobject: str) -> dict[str, str]:
        fields = self.run("sobject", "describe", "--sobject", sobject)["result"]["fields"]
        return {f["name"]: str(f.get("type", "")) for f in fields}


# objects without record sharing: the Salesforce Integration license rejects "View All" on them
NO_VIEW_ALL = {"Product2"}

# metadata type → the type `sobject describe` reports, to catch a shared field defined differently
DESCRIBE_TYPES = {
    "Text": "string",
    "Checkbox": "boolean",
    "Date": "date",
    "Number": "double",
    "Picklist": "picklist",
    "LongTextArea": "textarea",
}


# ---- metadata ------------------------------------------------------------------------------------------------
def field_xml(f: SfField) -> str:
    parts = [
        f"<fullName>{f.name}__c</fullName>",
        f"<label>{escape(f.label)}</label>",
        f"<type>{f.type}</type>",
    ]
    if f.type == "Text":
        parts += [f"<length>{f.length or 255}</length>"]
        if f.external_id:
            parts += ["<externalId>true</externalId>"]
        if f.unique:
            parts += ["<unique>true</unique>", "<caseSensitive>false</caseSensitive>"]
    elif f.type == "Checkbox":
        parts += ["<defaultValue>false</defaultValue>"]
    elif f.type == "Number":
        parts += [f"<precision>{f.precision}</precision>", f"<scale>{f.scale}</scale>"]
    elif f.type == "LongTextArea":
        parts += [f"<length>{f.length}</length>", "<visibleLines>5</visibleLines>"]
    elif f.type == "Picklist":
        values = "".join(
            f"<value><fullName>{escape(v)}</fullName><default>false</default><label>{escape(v)}</label></value>"
            for v in f.values
        )
        parts += [
            f"<valueSet><restricted>true</restricted><valueSetDefinition><sorted>false</sorted>{values}</valueSetDefinition></valueSet>"
        ]
    body = "\n    ".join(parts)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<CustomField xmlns="{NS}">\n    {body}\n</CustomField>\n'


def _fls(fields: list[tuple[str, bool]]) -> str:
    return "".join(
        f"<fieldPermissions><editable>{str(w).lower()}</editable><field>{name}</field><readable>true</readable></fieldPermissions>"
        for name, w in sorted(fields)
    )


def _permset(label: str, description: str, body: str) -> str:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<PermissionSet xmlns="{NS}">\n'
        f"    <label>{label}</label>\n    <description>{description}</description>\n"
        f"    <hasActivationRequired>false</hasActivationRequired>\n    {body}\n</PermissionSet>\n"
    )


def permset_xml() -> str:
    """The integration user's rights: read customers/installations/contracts, write the AI fields on Cases."""
    fps = _fls([(f.full_name, f.writable) for f in SF_FIELDS] + list(SF_STANDARD_FIELDS.items()))
    ops = "".join(
        "<objectPermissions>"
        f"<allowCreate>{str(c).lower()}</allowCreate><allowDelete>false</allowDelete><allowEdit>{str(e).lower()}</allowEdit>"
        f"<allowRead>{str(r).lower()}</allowRead><modifyAllRecords>false</modifyAllRecords><object>{obj}</object>"
        f"<viewAllRecords>{str(obj not in NO_VIEW_ALL).lower()}</viewAllRecords></objectPermissions>"
        for obj, (r, c, e) in sorted(SF_OBJECT_ACCESS.items())
    )
    return _permset(
        SF_PERMSET_LABEL,
        "support-triage: read customers/installations/contracts, write AI fields on Cases",
        fps + ops,
    )


def admin_permset_xml() -> str:
    """Edit access to support-triage's custom fields for the admin alias user (seeding verify records)."""
    return _permset(
        SF_ADMIN_PERMSET_LABEL,
        "support-triage: lets the admin user seed and clean up verify records",
        _fls([(f.full_name, True) for f in SF_FIELDS]),
    )


def write_project(root: Path, fields: list[SfField]) -> Path:
    """An SFDX source project with the missing fields and the permission set."""
    (root / "sfdx-project.json").write_text(
        json.dumps(
            {"packageDirectories": [{"path": "force-app", "default": True}], "sourceApiVersion": "64.0"}
        )
    )
    base = root / "force-app" / "main" / "default"
    for f in fields:
        d = base / "objects" / f.sobject / "fields"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{f.name}__c.field-meta.xml").write_text(field_xml(f), encoding="utf-8")
    ps = base / "permissionsets"
    ps.mkdir(parents=True, exist_ok=True)
    (ps / f"{SF_PERMSET}.permissionset-meta.xml").write_text(permset_xml(), encoding="utf-8")
    (ps / f"{SF_ADMIN_PERMSET}.permissionset-meta.xml").write_text(admin_permset_xml(), encoding="utf-8")
    return root


# ---- setup -----------------------------------------------------------------------------------------------------
def build_setup_plan(settings: Settings, cli: SfCli, *, offline: bool = False) -> Plan:
    """Missing fields are created, existing ones (e.g. the shared Vulnerable__c) reused; the permission set is
    deployed (create or update) and assigned to the shared integration user if it isn't already."""
    plan = Plan(f"Salesforce setup (admin alias `{cli.alias}`)")
    existing: dict[str, dict[str, str]] = {}
    admin_user = ""
    if not offline:
        if settings.salesforce_instance_url:
            same_org(settings, cli)
        admin_user = str(cli.org().get("username") or "")
        plan.add("check", f"alias `{cli.alias}` connected as {admin_user}")
        for sobject in sorted({f.sobject for f in SF_FIELDS}):
            existing[sobject] = cli.field_types(sobject)
    missing: list[SfField] = []
    for f in SF_FIELDS:
        found = existing.get(f.sobject, {}).get(f"{f.name}__c")
        if found is not None and found != DESCRIBE_TYPES[f.type]:
            raise RuntimeError(f"{f.full_name} exists as {found}, support-triage needs {f.type}")
        if found is not None:
            plan.add("reuse", f.full_name, "already exists")
        else:
            plan.add("create", f.full_name, f.type)
            missing.append(f)
    plan.add(
        "update"
        if not offline and cli.query(f"SELECT Id FROM PermissionSet WHERE Name = '{SF_PERMSET}'")
        else "create",
        f"permission set {SF_PERMSET}",
        "objects: " + ", ".join(sorted(SF_OBJECT_ACCESS)),
    )

    async def deploy() -> None:
        tmp = Path(tempfile.mkdtemp(prefix="calora-sf-"))
        try:
            write_project(tmp, missing)
            cli.run("project", "deploy", "start", "--source-dir", "force-app", "--wait", "15", cwd=tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    plan.add(
        "create",
        "metadata deploy",
        f"{len(missing)} new field(s) + permission sets {SF_PERMSET}, {SF_ADMIN_PERMSET}",
        run=deploy,
    )

    username = settings.salesforce_integration_username
    if not offline and not username:
        users = cli.query(
            "SELECT Username FROM User WHERE IsActive = true AND Profile.Name = 'Minimum Access - API Only Integrations'"
        )
        if len(users) != 1:
            raise RuntimeError(
                f"found {len(users)} API-only integration users; set SALESFORCE_INTEGRATION_USERNAME to pick one"
            )
        username = users[0]["Username"]
    _assign(plan, cli, SF_PERMSET, username or None, "<the API-only integration user>", check=not offline)
    _assign(
        plan, cli, SF_ADMIN_PERMSET, admin_user or None, f"<the `{cli.alias}` admin user>", check=not offline
    )
    return plan


def _assign(
    plan: Plan, cli: SfCli, permset: str, username: str | None, placeholder: str, *, check: bool
) -> None:
    """Assign unless already assigned (check=False: offline, nothing is queried)."""
    if (
        check
        and username
        and cli.query(
            f"SELECT Id FROM PermissionSetAssignment WHERE PermissionSet.Name = '{permset}' "
            f"AND Assignee.Username = {soql_quote(username)}"
        )
    ):
        plan.add("skip", f"assign {permset} → {username}", "already assigned")
        return

    async def assign() -> None:
        assert username is not None
        cli.run("org", "assign", "permset", "--name", permset, "--on-behalf-of", username)

    plan.add("assign", f"{permset} → {username or placeholder}", run=assign)


# ---- verify ----------------------------------------------------------------------------------------------------
WORKFLOW_MESSAGE_ID = f"<{TAG}-workflow@{TAG}.example>"
CONTACTS = (
    {
        "FirstName": "Jan",
        "LastName": f"Verify ({TAG})",
        "Email": f"jan.verify@{TAG}.example",
        "Preferred_Language__c": "nl",
    },
    {
        "FirstName": "Siobhan",
        "LastName": f"O'Brien ({TAG})",
        "Email": f"o'brien@{TAG}.example",
        "Preferred_Language__c": "en",
    },
)


class AdminRest:
    """Records as the admin user, through the `sf` CLI (it refreshes the alias' session; `sf org display` no
    longer hands out a usable access token). Seeding and cleanup only."""

    def __init__(self, cli: SfCli, api_version: str) -> None:
        self.cli = cli
        self.api_version = api_version

    async def query(self, soql: str) -> list[dict[str, Any]]:
        return self.cli.query(soql)

    async def find_or_create(self, sobject: str, where: str, fields: dict[str, Any]) -> str:
        found = await self.query(f"SELECT Id FROM {sobject} WHERE {where} LIMIT 1")
        if found:
            return str(found[0]["Id"])
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(fields, f)
        try:
            out = self.cli.run(
                "api",
                "request",
                "rest",
                f"/services/data/{self.api_version}/sobjects/{sobject}",
                "--method",
                "POST",
                "--body",
                f"@{f.name}",
            )["result"]
        finally:
            Path(f.name).unlink(missing_ok=True)  # noqa: ASYNC240 - CLI script
        if int(out.get("statusCode", 0)) >= 300:
            raise RuntimeError(
                f"creating {sobject} failed: HTTP {out.get('statusCode')} {str(out.get('body'))[:300]}"
            )
        return str(out["body"]["id"])

    async def delete(self, sobject: str, record_id: str) -> None:
        self.cli.run("data", "delete", "record", "--sobject", sobject, "--record-id", record_id)


def same_org(settings: Settings, cli: SfCli) -> None:
    """The integration credentials must point at the org the admin alias is connected to."""
    admin_host = urlparse(cli.org()["instanceUrl"]).hostname
    api_host = urlparse(settings.salesforce_instance_url).hostname
    if not api_host or admin_host != api_host:
        raise SafetyError(f"SALESFORCE_INSTANCE_URL is not the org of the `{cli.alias}` alias")


def build_verify_plan(
    settings: Settings, cli: SfCli, *, offline: bool = False, cleanup: bool = False, cases_only: bool = False
) -> Plan:
    plan = Plan("Salesforce verify" + (" — cleanup" if cleanup else ""))
    if not offline:
        same_org(settings, cli)
        plan.add("check", f"integration credentials and alias `{cli.alias}` point at the same org")
    admin = None if offline else AdminRest(cli, settings.salesforce_api_version)
    refs = [f"{TAG}-0001", external_ref_for(WORKFLOW_MESSAGE_ID)]
    if cleanup:
        targets = (
            ("Case", "External_Ref__c IN (" + ", ".join(soql_quote(r) for r in refs) + ")"),
            ("ServiceContract", f"Name LIKE '%{TAG}%'"),
            ("Asset", f"Name LIKE '%{TAG}%'"),
            ("Contact", f"Email LIKE '%@{TAG}.example'"),
            ("Account", f"Name LIKE '%{TAG}%'"),
        )
        # --cases-only keeps the seed records: the least-privilege verify finds them but cannot create them
        for sobject, where in targets[:1] if cases_only else targets:

            async def run(sobject: str = sobject, where: str = where) -> None:
                assert admin is not None
                for rec in await admin.query(f"SELECT Id FROM {sobject} WHERE {where}"):
                    await admin.delete(sobject, rec["Id"])

            plan.add("delete", f"{sobject} where {where}", run=run)
        return plan

    ids: dict[str, str] = {}

    async def seed() -> None:
        assert admin is not None
        acc = await admin.find_or_create(
            "Account", f"Name = 'Familie Verify ({TAG})'", {"Name": f"Familie Verify ({TAG})"}
        )
        ids["account"] = acc
        for c in CONTACTS:
            await admin.find_or_create(
                "Contact",
                f"Email = {soql_quote(c['Email'])}",
                {**c, "AccountId": acc, "Vulnerable__c": False},
            )
        await admin.find_or_create(
            "Asset",
            f"Name = 'NW-AQ9 ({TAG})'",
            {
                "Name": f"NW-AQ9 ({TAG})",
                "AccountId": acc,
                "SerialNumber": "NW-2114-00387-6",
                "Brand__c": "noordwind",
                "InstallDate": "2021-05-17",
                "Status": "Installed",
            },
        )
        today = datetime.now(UTC).date()
        await admin.find_or_create(
            "ServiceContract",
            f"Name = 'Premium ({TAG})'",
            {
                "Name": f"Premium ({TAG})",
                "AccountId": acc,
                "StartDate": str(today - timedelta(days=30)),
                "EndDate": str(today + timedelta(days=335)),
                "Contract_Type__c": "Premium",
                "Annual_Service__c": True,
                "Response_Time_Hours__c": 24,
            },
        )

    plan.add(
        "create",
        f"1 account, 2 contacts (one with an apostrophe), 1 asset, 1 service contract tagged {TAG}",
        "skipped where they already exist",
        run=seed,
    )

    async def checks() -> None:
        crm = SalesforceCrm(settings)  # as the integration user, like production
        ctx = await crm.lookup(CONTACTS[0]["Email"])
        assert ctx.matched and ctx.assets and ctx.contract and ctx.contract.type == "premium", (
            "lookup mapping"
        )
        assert not (await crm.lookup(f"nobody@{TAG}.example")).matched, "unknown sender must not match"
        assert (await crm.lookup(CONTACTS[1]["Email"])).matched, "apostrophe in the email (SOQL quoting)"
        fields = CaseFields(
            external_ref=refs[0],
            subject=f"Verify ({TAG})",
            category="invoice_billing",
            priority="normal",
            summary="Verification case.",
            suggested_reply=None,
            confidence=0.9,
            ai_status="Suggested",
            contact_id=ctx.contact.id if ctx.contact else None,
            account_id=ids.get("account"),
        )
        first = await crm.upsert_case(fields)
        second = await crm.upsert_case(fields.model_copy(update={"ai_status": "Sent"}))
        assert first.case_id == second.case_id and not second.created, "idempotent upsert"
        assert admin is not None
        n = await admin.query(f"SELECT Id FROM Case WHERE External_Ref__c = {soql_quote(refs[0])}")
        assert len(n) == 1, f"expected exactly one case for the external ref, found {len(n)}"

    plan.add(
        "check",
        "lookup by email, unknown sender, quote escaping, idempotent case upsert (same id, 1 record)",
        run=checks,
    )

    async def workflow() -> None:
        from app.crm.live.workflow_check import run_safety_email

        out = await run_safety_email(settings, SalesforceCrm(settings), WORKFLOW_MESSAGE_ID)
        assert out.contact_id, "the workflow did not link the case to the seeded contact"
        assert admin is not None
        n = await admin.query(
            f"SELECT Id, AI_Status__c FROM Case WHERE External_Ref__c = {soql_quote(refs[1])}"
        )
        assert len(n) == 1 and n[0]["AI_Status__c"] == "Escalated", "workflow escalation case"

    plan.add(
        "check",
        "one recorded safety email through the real workflow → one escalated case (no model calls)",
        run=workflow,
    )
    return plan
