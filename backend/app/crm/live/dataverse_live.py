"""Dataverse live setup and verification (Customer Service trial, shared app `ai-demos-crm`).

Everything runs as the application user. Setup needs it to hold System Customizer; once Kristof swaps that
for *Calora Triage Integration*, `crm-verify dataverse` re-runs the checks with exactly the production rights.
Every run first checks that the connected environment's name equals `DATAVERSE_ENV_NAME`.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.core.settings import Settings
from app.crm.base import external_ref_for
from app.crm.dataverse import DataverseCrm, MsalTokenProvider, odata_quote
from app.crm.live.plan import Plan, SafetyError
from app.crm.live.schema import (
    DV_ALTERNATE_KEY,
    DV_COLUMNS,
    DV_LOOKUPS,
    DV_PRIVILEGES,
    DV_PUBLISHER,
    DV_ROLE,
    DV_SOLUTION,
    DV_TABLES,
    TAG,
    DvColumn,
    DvTable,
)
from app.domain.models import CaseFields

Record = dict[str, Any]
GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
LANG = 1033  # fallback; labels use the organisation's base language (DataverseAdmin.lang)
ATTRIBUTE_TYPES = {  # DvColumn.kind → AttributeMetadata type and the AttributeType Dataverse reports back
    "string": ("StringAttributeMetadata", "String"),
    "memo": ("MemoAttributeMetadata", "Memo"),
    "boolean": ("BooleanAttributeMetadata", "Boolean"),
    "date": ("DateTimeAttributeMetadata", "DateTime"),
    "decimal": ("DecimalAttributeMetadata", "Decimal"),
    "integer": ("IntegerAttributeMetadata", "Integer"),
    "choice": ("PicklistAttributeMetadata", "Picklist"),
}


def label(text: str, lang: int = LANG) -> Record:
    return {"LocalizedLabels": [{"Label": text, "LanguageCode": lang}]}


def column_body(c: DvColumn, lang: int = LANG) -> Record:
    odata, _ = ATTRIBUTE_TYPES[c.kind]
    body: Record = {
        "@odata.type": f"Microsoft.Dynamics.CRM.{odata}",
        "SchemaName": c.schema_name,
        "DisplayName": label(c.label, lang),
        "RequiredLevel": {"Value": "None"},
    }
    if c.kind == "string":
        body |= {"MaxLength": c.max_length or 100, "FormatName": {"Value": "Text"}}
    elif c.kind == "memo":
        body |= {"MaxLength": c.max_length or 4000, "Format": "TextArea"}
    elif c.kind == "boolean":
        body |= {
            "DefaultValue": False,
            "OptionSet": {
                "TrueOption": {"Value": 1, "Label": label("Yes", lang)},
                "FalseOption": {"Value": 0, "Label": label("No", lang)},
            },
        }
    elif c.kind == "date":
        body |= {"Format": "DateOnly", "DateTimeBehavior": {"Value": "DateOnly"}}
    elif c.kind == "decimal":
        body |= {"Precision": 4, "MinValue": 0, "MaxValue": 1}
    elif c.kind == "integer":
        body |= {"Format": "None", "MinValue": 0, "MaxValue": 10000}
    elif c.kind == "choice":
        body["OptionSet"] = {
            "@odata.type": "Microsoft.Dynamics.CRM.OptionSetMetadata",
            "IsGlobal": False,
            "OptionSetType": "Picklist",
            "Options": [{"Value": v, "Label": label(k, lang)} for k, v in (c.options or {}).items()],
        }
    return body


def table_body(t: DvTable, lang: int = LANG) -> Record:
    return {
        "@odata.type": "Microsoft.Dynamics.CRM.EntityMetadata",
        "SchemaName": t.schema_name,
        "DisplayName": label(t.label, lang),
        "DisplayCollectionName": label(t.plural, lang),
        "Description": label("support-triage demo data", lang),
        "OwnershipType": "UserOwned",
        "HasActivities": False,
        "HasNotes": False,
        "IsActivity": False,
        "Attributes": [
            {
                "@odata.type": "Microsoft.Dynamics.CRM.StringAttributeMetadata",
                "SchemaName": "cal_Name",
                "IsPrimaryName": True,
                "MaxLength": 100,
                "FormatName": {"Value": "Text"},
                "RequiredLevel": {"Value": "ApplicationRequired"},
                "DisplayName": label("Name", lang),
            }
        ],
    }


def lookup_body(entity: str, schema_name: str, lang: int = LANG) -> Record:
    return {
        "@odata.type": "Microsoft.Dynamics.CRM.OneToManyRelationshipMetadata",
        "SchemaName": schema_name,
        "ReferencedEntity": "account",
        "ReferencedAttribute": "accountid",
        "ReferencingEntity": entity,
        "ReferencingEntityNavigationPropertyName": "cal_account",
        "CascadeConfiguration": {
            "Assign": "NoCascade",
            "Delete": "RemoveLink",
            "Merge": "NoCascade",
            "Reparent": "NoCascade",
            "Share": "NoCascade",
            "Unshare": "NoCascade",
        },
        "Lookup": {
            "@odata.type": "Microsoft.Dynamics.CRM.LookupAttributeMetadata",
            "AttributeType": "Lookup",
            "SchemaName": "cal_Account",
            "DisplayName": label("Account", lang),
            "RequiredLevel": {"Value": "None"},
        },
    }


class DataverseAdmin:
    """Thin Web API client for metadata and seed records; same app identity as the adapter."""

    def __init__(
        self,
        settings: Settings,
        *,
        http: httpx.AsyncClient | None = None,
        token_provider: Callable[[], Awaitable[str]] | None = None,
    ) -> None:
        self.base = settings.dataverse_url.rstrip("/")
        self.lang = LANG  # replaced by the organisation's base language in check_environment
        self.api = f"{self.base}/api/data/v9.2"
        self.http = http or httpx.AsyncClient(timeout=300)  # creating a table takes over a minute
        self.token = token_provider or MsalTokenProvider(
            tenant_id=settings.dataverse_tenant_id,
            client_id=settings.dataverse_client_id,
            client_secret=settings.dataverse_client_secret.get_secret_value(),
            resource=self.base,
        )

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Record | None = None,
        params: dict[str, str] | None = None,
        solution: bool = False,
    ) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {await self.token()}",
            "Accept": "application/json",
            "OData-MaxVersion": "4.0",
            "OData-Version": "4.0",
        }
        if solution:
            headers["MSCRM.SolutionUniqueName"] = DV_SOLUTION["uniquename"]
        return await self.http.request(
            method, f"{self.api}/{path}", json=json, params=params, headers=headers
        )

    async def get(self, path: str, params: dict[str, str] | None = None) -> Record | None:
        """The JSON body, or None on 404 (metadata lookups use 404 for 'does not exist')."""
        r = await self.request("GET", path, params=params)
        if r.status_code == 404:
            return None
        _raise(r, f"GET {path.split('?')[0]}")
        return r.json()

    async def rows(self, path: str, params: dict[str, str]) -> list[Record]:
        body = await self.get(path, params)
        return list((body or {}).get("value", []))

    async def post(self, path: str, body: Record, *, solution: bool = False) -> httpx.Response:
        r = await self.request("POST", path, json=body, solution=solution)
        _raise(r, f"POST {path}")
        return r

    async def delete(self, path: str) -> None:
        r = await self.request("DELETE", path)
        if r.status_code != 404:
            _raise(r, f"DELETE {path}")

    async def aclose(self) -> None:
        await self.http.aclose()


def _raise(r: httpx.Response, what: str) -> None:
    if r.status_code < 400:
        return
    try:
        msg = r.json().get("error", {}).get("message", "")
    except ValueError:
        msg = r.text[:200]
    msg = GUID.sub("<id>", msg)  # Dataverse errors echo user/tenant/business-unit ids: never print them
    hint = " (the application user lacks this right)" if r.status_code == 403 else ""
    raise RuntimeError(f"dataverse {GUID.sub('<id>', what)}: HTTP {r.status_code} {msg[:300]}{hint}")


async def check_environment(settings: Settings, dv: DataverseAdmin) -> str:
    """Refuse to touch anything unless the connected environment is the one DATAVERSE_ENV_NAME names."""
    expected = settings.dataverse_env_name.strip()
    if not expected:
        raise SafetyError("DATAVERSE_ENV_NAME is not set: refusing to run against an unnamed environment")
    body = await dv.get(
        "RetrieveCurrentOrganization(AccessType=Microsoft.Dynamics.CRM.EndpointAccessType'Default')"
    )
    actual = str(((body or {}).get("Detail") or {}).get("FriendlyName") or "").strip()
    if actual.casefold() != expected.casefold():
        raise SafetyError(
            f"connected environment is {actual!r}, DATAVERSE_ENV_NAME is {expected!r}: refusing to run"
        )
    try:  # only setup needs the language (labels); the least-privilege role cannot read organizations
        org = await dv.rows("organizations", {"$select": "languagecode"})
    except RuntimeError:
        org = []
    if org and org[0].get("languagecode"):
        dv.lang = int(org[0]["languagecode"])
    return actual


# ---- setup -----------------------------------------------------------------------------------------------------
async def build_setup_plan(settings: Settings, dv: DataverseAdmin | None) -> Plan:
    """dv=None plans offline (nothing checked). With dv, existing components are reused and only missing ones
    created, so re-running is safe and the shared publisher/columns of the other demos are left alone."""
    plan = Plan("Dataverse setup (application user of `ai-demos-crm`; needs System Customizer)")
    offline = dv is None
    if dv is not None:
        name = await check_environment(settings, dv)
        plan.add("check", f"environment {name!r} equals DATAVERSE_ENV_NAME")
    else:
        plan.add(
            "check",
            "environment name equals DATAVERSE_ENV_NAME",
            "offline: not checked; a real run stops on mismatch",
        )
    note = "offline: created if missing, reused if present" if offline else ""
    state: dict[str, str] = {}

    # publisher (shared) and solution
    pub = (
        None
        if dv is None
        else (
            await dv.rows(
                "publishers",
                {
                    "$filter": f"uniquename eq '{DV_PUBLISHER['uniquename']}'",
                    "$select": "publisherid,customizationprefix",
                },
            )
            or [None]
        )[0]
    )
    if pub:
        if pub.get("customizationprefix") != DV_PUBLISHER["customizationprefix"]:
            raise RuntimeError(
                f"publisher calora exists with prefix {pub.get('customizationprefix')!r}, expected 'cal'"
            )
        state["publisher"] = pub["publisherid"]
        plan.add(
            "reuse",
            f"publisher {DV_PUBLISHER['friendlyname']} ({DV_PUBLISHER['uniquename']}, prefix cal)",
            "shared",
        )
    else:

        async def create_publisher() -> None:
            assert dv is not None
            r = await dv.post("publishers", DV_PUBLISHER)
            state["publisher"] = _id_from(r)

        plan.add(
            "create",
            f"publisher {DV_PUBLISHER['friendlyname']} ({DV_PUBLISHER['uniquename']}, prefix cal, option prefix 10000)",
            note,
            run=create_publisher,
        )

    sol = (
        None
        if dv is None
        else await dv.rows(
            "solutions", {"$filter": f"uniquename eq '{DV_SOLUTION['uniquename']}'", "$select": "solutionid"}
        )
    )
    if sol:
        plan.add("reuse", f"solution {DV_SOLUTION['uniquename']}")
    else:

        async def create_solution() -> None:
            assert dv is not None
            await dv.post(
                "solutions", {**DV_SOLUTION, "publisherid@odata.bind": f"/publishers({state['publisher']})"}
            )

        plan.add("create", f"solution {DV_SOLUTION['uniquename']}", note, run=create_solution)

    # tables first (their columns and lookups depend on them)
    for t in DV_TABLES:
        exists = dv is not None and await dv.get(
            f"EntityDefinitions(LogicalName='{t.logical_name}')", {"$select": "LogicalName"}
        )
        if exists:
            plan.add("reuse", f"table {t.logical_name}")
        else:

            async def create_table(t: DvTable = t) -> None:
                assert dv is not None
                await dv.post("EntityDefinitions", table_body(t, dv.lang), solution=True)

            plan.add("create", f"table {t.logical_name} ({t.label})", note, run=create_table)

    for c in (*DV_COLUMNS, *(c for t in DV_TABLES for c in t.columns)):
        await _plan_column(plan, dv, c, note)

    for entity, rel in DV_LOOKUPS:
        exists = dv is not None and await dv.get(
            f"RelationshipDefinitions(SchemaName='{rel}')", {"$select": "SchemaName"}
        )
        if exists:
            plan.add("reuse", f"lookup {entity}.cal_account → account")
        else:

            async def create_lookup(entity: str = entity, rel: str = rel) -> None:
                assert dv is not None
                await dv.post("RelationshipDefinitions", lookup_body(entity, rel, dv.lang), solution=True)

            plan.add("create", f"lookup {entity}.cal_account → account ({rel})", note, run=create_lookup)

    entity, key, attr = DV_ALTERNATE_KEY
    keys = (
        []
        if dv is None
        else await dv.rows(f"EntityDefinitions(LogicalName='{entity}')/Keys", {"$select": "LogicalName"})
    )
    if any(k.get("LogicalName") == key for k in keys):
        plan.add("reuse", f"alternate key {entity}.{key} ({attr})")
    else:

        async def create_key() -> None:
            assert dv is not None
            await dv.post(
                f"EntityDefinitions(LogicalName='{entity}')/Keys",
                {"SchemaName": key, "DisplayName": label("External ref", dv.lang), "KeyAttributes": [attr]},
                solution=True,
            )

        plan.add(
            "create",
            f"alternate key {entity}.{key} ({attr})",
            "the index builds asynchronously; verify waits for it",
            run=create_key,
        )

    plan.add("update", "publish customizations", run=(None if dv is None else _publish(dv)))

    # role: created if missing, privileges (re)applied every run — AddPrivilegesRole is additive and idempotent
    role = (
        None
        if dv is None
        else (
            await dv.rows(
                "roles",
                {"$filter": f"name eq '{DV_ROLE}' and _parentroleid_value eq null", "$select": "roleid"},
            )
            or [None]
        )[0]
    )
    if role:
        state["role"] = role["roleid"]
        plan.add("reuse", f"security role {DV_ROLE}")
    else:

        async def create_role() -> None:
            assert dv is not None
            r = await dv.post(
                "roles",
                {"name": DV_ROLE, "businessunitid@odata.bind": f"/businessunits({await _root_bu(dv)})"},
                solution=True,
            )
            state["role"] = _id_from(r)

        plan.add("create", f"security role {DV_ROLE} (root business unit)", note, run=create_role)

    async def add_privileges() -> None:
        assert dv is not None
        bu = await _root_bu(dv)
        privs = []
        for p in DV_PRIVILEGES:
            found = await dv.rows("privileges", {"$filter": f"name eq '{p}'", "$select": "privilegeid"})
            if not found:
                raise RuntimeError(f"privilege {p} not found (did the tables get created?)")
            privs.append({"Depth": "Global", "PrivilegeId": found[0]["privilegeid"], "BusinessUnitId": bu})
        await dv.post(
            f"roles({state['role']})/Microsoft.Dynamics.CRM.AddPrivilegesRole", {"Privileges": privs}
        )

    plan.add(
        "update",
        f"privileges of {DV_ROLE}",
        "organisation-wide: " + ", ".join(DV_PRIVILEGES),
        run=add_privileges,
    )

    async def assign_role() -> None:
        assert dv is not None
        me = await dv.get("WhoAmI")
        uid = (me or {})["UserId"]
        has = await dv.rows(
            f"systemusers({uid})/systemuserroles_association",
            {"$select": "roleid", "$filter": f"roleid eq {state['role']}"},
        )
        if has:
            print("          already assigned")
            return
        try:
            await dv.post(
                f"systemusers({uid})/systemuserroles_association/$ref",
                {"@odata.id": f"{dv.api}/roles({state['role']})"},
            )
        except RuntimeError as exc:
            if "HTTP 403" not in str(exc):
                raise
            print(
                f"          not allowed for System Customizer: add the role {DV_ROLE!r} to the application user by hand when you remove System Customizer"
            )

    plan.add(
        "assign",
        f"{DV_ROLE} → the application user",
        "so it keeps access once System Customizer is removed",
        run=assign_role,
    )
    return plan


async def _plan_column(plan: Plan, dv: DataverseAdmin | None, c: DvColumn, note: str) -> None:
    target = f"column {c.entity}.{c.logical_name} ({c.kind})"
    existing = (
        None
        if dv is None
        else await dv.get(
            f"EntityDefinitions(LogicalName='{c.entity}')/Attributes(LogicalName='{c.logical_name}')",
            {"$select": "LogicalName,AttributeType"},
        )
    )
    if existing:
        want = ATTRIBUTE_TYPES[c.kind][1]
        if existing.get("AttributeType") != want:
            raise RuntimeError(
                f"{c.entity}.{c.logical_name} exists as {existing.get('AttributeType')}, support-triage needs {want}"
            )
        plan.add("reuse", target, "already exists (shared or earlier run)")
        return

    async def create() -> None:
        assert dv is not None
        await dv.post(
            f"EntityDefinitions(LogicalName='{c.entity}')/Attributes", column_body(c, dv.lang), solution=True
        )

    plan.add("create", target, note, run=create)


async def _root_bu(dv: DataverseAdmin) -> str:
    rows = await dv.rows(
        "businessunits", {"$filter": "_parentbusinessunitid_value eq null", "$select": "businessunitid"}
    )
    if not rows:
        raise RuntimeError("root business unit not found")
    return str(rows[0]["businessunitid"])


def _publish(dv: DataverseAdmin) -> Callable[[], Awaitable[object]]:
    async def run() -> None:
        await dv.post("PublishAllXml", {})

    return run


def _id_from(r: httpx.Response) -> str:
    """Dataverse returns the new record's URL in OData-EntityId: .../publishers(<guid>)."""
    loc = r.headers.get("OData-EntityId", "")
    return loc.rsplit("(", 1)[-1].rstrip(")")


# ---- verify ----------------------------------------------------------------------------------------------------
WORKFLOW_MESSAGE_ID = f"<{TAG}-workflow@{TAG}.example>"
ACCOUNT = f"Familie Verify ({TAG})"
CONTACTS = (
    {
        "firstname": "Jan",
        "lastname": f"Verify ({TAG})",
        "emailaddress1": f"jan.verify@{TAG}.example",
        "cal_preferredlanguage": "nl",
    },
    {
        "firstname": "Siobhan",
        "lastname": f"O'Brien ({TAG})",
        "emailaddress1": f"o'brien@{TAG}.example",
        "cal_preferredlanguage": "en",
    },
)


async def _find_or_create(dv: DataverseAdmin, entity_set: str, key: str, where: str, body: Record) -> str:
    found = await dv.rows(entity_set, {"$filter": where, "$select": key})
    if found:
        return str(found[0][key])
    try:
        return _id_from(await dv.post(entity_set, body))
    except RuntimeError as exc:
        if "HTTP 403" in str(exc):
            raise RuntimeError(
                f"cannot seed {entity_set} with the integration role: run the first verify before removing System Customizer"
            ) from exc
        raise


async def build_verify_plan(
    settings: Settings, dv: DataverseAdmin | None, *, cleanup: bool = False, cases_only: bool = False
) -> Plan:
    plan = Plan("Dataverse verify" + (" — cleanup" if cleanup else ""))
    if dv is not None:
        name = await check_environment(settings, dv)
        plan.add("check", f"environment {name!r} equals DATAVERSE_ENV_NAME")
    else:
        plan.add(
            "check",
            "environment name equals DATAVERSE_ENV_NAME",
            "offline: not checked; a real run stops on mismatch",
        )
    refs = [f"{TAG}-0001", external_ref_for(WORKFLOW_MESSAGE_ID)]
    if cleanup:
        targets = (
            ("incidents", "incidentid", " or ".join(f"cal_externalref eq {odata_quote(r)}" for r in refs)),
            ("cal_servicecontracts", "cal_servicecontractid", f"contains(cal_name, '{TAG}')"),
            ("cal_assets", "cal_assetid", f"contains(cal_name, '{TAG}')"),
            ("contacts", "contactid", f"endswith(emailaddress1, '@{TAG}.example')"),
            ("accounts", "accountid", f"contains(name, '{TAG}')"),
        )
        # --cases-only keeps the seed records: the least-privilege verify finds them but cannot create them
        for entity_set, key, where in targets[:1] if cases_only else targets:

            async def run(entity_set: str = entity_set, key: str = key, where: str = where) -> None:
                assert dv is not None
                for row in await dv.rows(entity_set, {"$filter": where, "$select": key}):
                    await dv.delete(f"{entity_set}({row[key]})")

            plan.add(
                "delete",
                f"{entity_set} where {where}",
                "needs System Customizer (records owned by the app user)",
                run=run,
            )
        return plan

    async def key_active() -> None:
        assert dv is not None
        entity, key, _ = DV_ALTERNATE_KEY
        try:
            body = await dv.get(
                f"EntityDefinitions(LogicalName='{entity}')/Keys(LogicalName='{key}')",
                {"$select": "EntityKeyIndexStatus"},
            )
        except RuntimeError as exc:
            if "HTTP 403" not in str(exc):
                raise
            # the production role has no metadata read (prvReadEntity) and doesn't need it; the idempotent-upsert
            # check below proves the key works
            print(
                "          skipped: no metadata read under the production role (the upsert check covers it)"
            )
            return
        status = (body or {}).get("EntityKeyIndexStatus")
        if status != "Active":
            raise RuntimeError(
                f"alternate key {key} index is {status!r}; wait a few minutes after setup and retry"
            )

    plan.add("check", f"alternate key {DV_ALTERNATE_KEY[1]} index is active", run=key_active)
    ids: dict[str, str] = {}

    async def seed() -> None:
        assert dv is not None
        acc = await _find_or_create(
            dv,
            "accounts",
            "accountid",
            f"name eq {odata_quote(ACCOUNT)}",
            {"name": ACCOUNT, "cal_accounttype": "residential"},
        )
        ids["account"] = acc
        for c in CONTACTS:
            await _find_or_create(
                dv,
                "contacts",
                "contactid",
                f"emailaddress1 eq {odata_quote(c['emailaddress1'])}",
                {**c, "cal_vulnerable": False, "parentcustomerid_account@odata.bind": f"/accounts({acc})"},
            )
        await _find_or_create(
            dv,
            "cal_assets",
            "cal_assetid",
            f"cal_name eq 'NW-AQ9 ({TAG})'",
            {
                "cal_name": f"NW-AQ9 ({TAG})",
                "cal_serialnumber": "NW-2114-00387-6",
                "cal_modelcode": "NW-AQ9",
                "cal_brand": "noordwind",
                "cal_installdate": "2021-05-17",
                "cal_account@odata.bind": f"/accounts({acc})",
            },
        )
        today = datetime.now(UTC).date()
        await _find_or_create(
            dv,
            "cal_servicecontracts",
            "cal_servicecontractid",
            f"cal_name eq 'Premium ({TAG})'",
            {
                "cal_name": f"Premium ({TAG})",
                "cal_contracttype": "premium",
                "cal_startdate": str(today - timedelta(days=30)),
                "cal_enddate": str(today + timedelta(days=335)),
                "cal_annualservice": True,
                "cal_responsetimehours": 24,
                "cal_account@odata.bind": f"/accounts({acc})",
            },
        )

    plan.add(
        "create",
        f"1 account, 2 contacts (one with an apostrophe), 1 asset, 1 service contract tagged {TAG}",
        "skipped where they already exist; creating needs System Customizer",
        run=seed,
    )

    async def checks() -> None:
        crm = DataverseCrm(settings)  # the adapter, as production uses it
        ctx = await crm.lookup(CONTACTS[0]["emailaddress1"])
        assert ctx.matched and ctx.assets and ctx.contract and ctx.contract.type == "premium", (
            "lookup mapping"
        )
        assert not (await crm.lookup(f"nobody@{TAG}.example")).matched, "unknown sender must not match"
        assert (await crm.lookup(CONTACTS[1]["emailaddress1"])).matched, (
            "apostrophe in the email (OData quoting)"
        )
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
            account_id=None,
        )
        first = await crm.upsert_case(fields)
        second = await crm.upsert_case(fields.model_copy(update={"ai_status": "Sent"}))
        assert first.case_id == second.case_id and not second.created, "idempotent upsert"
        assert dv is not None
        n = await dv.rows(
            "incidents", {"$filter": f"cal_externalref eq {odata_quote(refs[0])}", "$select": "incidentid"}
        )
        assert len(n) == 1, f"expected exactly one case for the external ref, found {len(n)}"

    plan.add(
        "check",
        "lookup by email, unknown sender, quote escaping, idempotent case upsert (same id, 1 record)",
        run=checks,
    )

    async def workflow() -> None:
        from app.crm.live.workflow_check import run_safety_email

        out = await run_safety_email(settings, DataverseCrm(settings), WORKFLOW_MESSAGE_ID)
        assert out.contact_id, "the workflow did not link the case to the seeded contact"
        assert dv is not None
        n = await dv.rows(
            "incidents", {"$filter": f"cal_externalref eq {odata_quote(refs[1])}", "$select": "cal_aistatus"}
        )
        assert len(n) == 1 and n[0]["cal_aistatus"] == DataverseCrm.AI_STATUS_CODES["Escalated"], (
            "workflow escalation case"
        )

    plan.add(
        "check",
        "one safety email through the real workflow → one escalated case (no model calls)",
        run=workflow,
    )
    return plan
