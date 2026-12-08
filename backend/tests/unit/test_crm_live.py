"""Live-CRM setup/verify scripts, tested without any org: a fake `sf` runner and a fake Dataverse Web API."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.core.settings import Settings
from app.crm.live import dataverse_live as dv
from app.crm.live import salesforce_live as sf
from app.crm.live.plan import SafetyError
from app.crm.live.schema import DV_PUBLISHER, SF_FIELDS, SF_PERMSET

ORG = "https://calora-test.crm4.dynamics.example"
API = f"{ORG}/api/data/v9.2"
SF_HOST = "https://calora-test.my.salesforce.example"


async def token() -> str:
    return "tok"


# ---- Salesforce ------------------------------------------------------------------------------------------------
class FakeSf:
    """Records every `sf` call; answers describe/query/display from canned data."""

    def __init__(
        self,
        *,
        existing: dict[str, set[str]] | None = None,
        assigned: bool = False,
        users: int = 1,
        instance: str = SF_HOST,
    ) -> None:
        self.calls: list[list[str]] = []
        self.existing = existing or {}
        self.assigned = assigned
        self.users = users
        self.instance = instance
        self.deployed: list[str] = []
        self.types: dict[str, str] = {}

    def __call__(self, args: list[str], cwd: Path | None) -> dict[str, Any]:
        self.calls.append(args)
        if args[:2] == ["org", "display"]:
            return {"result": {"instanceUrl": self.instance, "username": "admin@demo", "accessToken": "x"}}
        if args[:2] == ["sobject", "describe"]:
            obj = args[args.index("--sobject") + 1]
            types = {f"{f.name}__c": sf.DESCRIBE_TYPES[f.type] for f in SF_FIELDS} | {"Email": "email"}
            names = self.existing.get(obj, set())
            return {
                "result": {"fields": [{"name": n, "type": self.types.get(n, types.get(n))} for n in names]}
            }
        if args[:2] == ["data", "query"]:
            q = args[args.index("--query") + 1]
            if "FROM PermissionSetAssignment" in q:
                return {"result": {"records": [{"Id": "0Pa"}] if self.assigned else []}}
            if "FROM User" in q:
                return {"result": {"records": [{"Username": f"int{i}@demo"} for i in range(self.users)]}}
            return {"result": {"records": []}}
        if args[:3] == ["project", "deploy", "start"]:
            assert cwd is not None
            self.deployed = sorted(str(p.relative_to(cwd)) for p in cwd.rglob("*-meta.xml"))
            return {"result": {}}
        if args[:3] == ["org", "assign", "permset"]:
            return {"result": {}}
        raise AssertionError(f"unexpected sf call {args}")

    def writes(self) -> list[list[str]]:
        return [
            c for c in self.calls if c[:3] in (["project", "deploy", "start"], ["org", "assign", "permset"])
        ]


def sf_settings(**kw: Any) -> Settings:
    return Settings(salesforce_instance_url=SF_HOST, _env_file=None, **kw)  # type: ignore[call-arg]


def test_sf_offline_plan_contacts_nothing() -> None:
    def explode(args: list[str], cwd: Path | None) -> dict[str, Any]:
        raise AssertionError("offline must not call sf")

    plan = sf.build_setup_plan(sf_settings(), sf.SfCli(runner=explode), offline=True)
    assert [s.action for s in plan.steps].count("create") == len(SF_FIELDS) + 2
    assert [s.action for s in plan.steps].count("assign") == 2
    vplan = sf.build_verify_plan(sf_settings(), sf.SfCli(runner=explode), offline=True, cleanup=True)
    assert all(s.action == "delete" for s in vplan.steps)
    cases = sf.build_verify_plan(
        sf_settings(), sf.SfCli(runner=explode), offline=True, cleanup=True, cases_only=True
    )
    assert [s.target.split()[0] for s in cases.steps] == ["Case"]


def test_sf_dry_run_only_reads() -> None:
    fake = FakeSf()
    sf.build_setup_plan(sf_settings(), sf.SfCli(runner=fake))
    assert fake.calls and not fake.writes()
    assert all(c[-2:] == ["--target-org", "demo"] for c in fake.calls)


def test_sf_existing_fields_are_reused_not_redeployed_and_assignment_skipped() -> None:
    fake = FakeSf(
        existing={"Contact": {"Vulnerable__c", "Email"}, "Case": {"External_Ref__c"}}, assigned=True
    )
    plan = sf.build_setup_plan(sf_settings(), sf.SfCli(runner=fake))
    reuse = {s.target for s in plan.steps if s.action == "reuse"}
    assert reuse == {"Contact.Vulnerable__c", "Case.External_Ref__c"}
    assert any(s.action == "skip" and SF_PERMSET in s.target for s in plan.steps)
    asyncio.run(plan.execute(echo=lambda _: None))
    assert not any("Vulnerable__c" in p or "External_Ref__c" in p for p in fake.deployed)
    assert (
        "force-app/main/default/permissionsets/Calora_Triage_Integration.permissionset-meta.xml"
        in fake.deployed
    )
    assert "force-app/main/default/permissionsets/Calora_Triage_Admin.permissionset-meta.xml" in fake.deployed
    assert len([p for p in fake.deployed if "/fields/" in p]) == len(SF_FIELDS) - 2
    assert not any(c[:3] == ["org", "assign", "permset"] for c in fake.calls)


def test_sf_shared_field_with_the_wrong_type_stops_setup() -> None:
    fake = FakeSf(existing={"Contact": {"Vulnerable__c"}})
    fake.types = {"Vulnerable__c": "string"}
    with pytest.raises(RuntimeError, match="needs Checkbox"):
        sf.build_setup_plan(sf_settings(), sf.SfCli(runner=fake))
    assert not fake.writes()


def test_sf_assigns_permset_to_the_single_integration_user() -> None:
    fake = FakeSf()
    plan = sf.build_setup_plan(sf_settings(), sf.SfCli(runner=fake))
    asyncio.run(plan.execute(echo=lambda _: None))
    assigned = {
        c[c.index("--name") + 1]: c[c.index("--on-behalf-of") + 1]
        for c in fake.calls
        if c[:3] == ["org", "assign", "permset"]
    }
    assert assigned == {"Calora_Triage_Integration": "int0@demo", "Calora_Triage_Admin": "admin@demo"}


def test_sf_ambiguous_integration_user_needs_a_name() -> None:
    with pytest.raises(RuntimeError, match="SALESFORCE_INTEGRATION_USERNAME"):
        sf.build_setup_plan(sf_settings(), sf.SfCli(runner=FakeSf(users=2)))
    plan = sf.build_setup_plan(
        sf_settings(salesforce_integration_username="int1@demo"), sf.SfCli(runner=FakeSf(users=2))
    )
    assert any("int1@demo" in s.target for s in plan.steps)


def test_sf_refuses_when_credentials_and_alias_are_different_orgs() -> None:
    fake = FakeSf(instance="https://other-org.my.salesforce.example")
    with pytest.raises(SafetyError):
        sf.build_setup_plan(sf_settings(), sf.SfCli(runner=fake))
    with pytest.raises(SafetyError):
        sf.build_verify_plan(sf_settings(), sf.SfCli(runner=fake))
    assert not fake.writes()


def test_sf_metadata_shapes() -> None:
    ext = next(f for f in SF_FIELDS if f.name == "External_Ref")
    xml = sf.field_xml(ext)
    assert "<externalId>true</externalId>" in xml and "<unique>true</unique>" in xml
    ps = sf.permset_xml()
    assert (
        "<allowDelete>true</allowDelete>" not in ps and "<modifyAllRecords>true</modifyAllRecords>" not in ps
    )
    assert re.search(r"<editable>true</editable><field>Case\.AI_Status__c</field>", ps)
    assert re.search(r"<editable>false</editable><field>Contact\.Vulnerable__c</field>", ps)
    admin = sf.admin_permset_xml()
    assert "<objectPermissions>" not in admin
    assert admin.count("<editable>true</editable>") == len(SF_FIELDS)
    case = re.search(r"<objectPermissions>(?:(?!</objectPermissions>).)*<object>Case</object>", ps)
    assert case and "<allowCreate>true</allowCreate>" in case.group(0)


# ---- Dataverse -------------------------------------------------------------------------------------------------
class FakeDv:
    """A tiny Dataverse: metadata that exists answers 200, the rest 404; every POST/DELETE is recorded."""

    def __init__(
        self, *, env: str = "Calora CS Trial", publisher: bool = False, columns: dict[str, str] | None = None
    ) -> None:
        self.env = env
        self.publisher = publisher
        self.columns = columns or {}  # "entity.logical" -> AttributeType
        self.writes: list[tuple[str, str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/data/v9.2/")
        if request.method != "GET":
            body = json.loads(request.content) if request.content else None
            self.writes.append((request.method, path, body))
            guid = "00000000-0000-0000-0000-000000000001"
            return httpx.Response(204, headers={"OData-EntityId": f"{API}/{path}({guid})"})
        if path.startswith("RetrieveCurrentOrganization"):
            return httpx.Response(200, json={"Detail": {"FriendlyName": self.env}})
        if path == "organizations":
            return httpx.Response(200, json={"value": [{"languagecode": 1043}]})
        if path == "businessunits":
            return httpx.Response(200, json={"value": [{"businessunitid": "bu-root"}]})
        if path == "privileges":
            return httpx.Response(200, json={"value": [{"privilegeid": "priv"}]})
        if path == "WhoAmI":
            return httpx.Response(200, json={"UserId": "app-user"})
        if path == "publishers":
            rows = [{"publisherid": "pub-1", "customizationprefix": "cal"}] if self.publisher else []
            return httpx.Response(200, json={"value": rows})
        if m := re.fullmatch(
            r"EntityDefinitions\(LogicalName='(\w+)'\)/Attributes\(LogicalName='(\w+)'\)", path
        ):
            t = self.columns.get(f"{m[1]}.{m[2]}")
            return httpx.Response(200, json={"AttributeType": t}) if t else httpx.Response(404, json={})
        if path.startswith(("EntityDefinitions(", "RelationshipDefinitions(")) and "/" not in path:
            return httpx.Response(404, json={})
        return httpx.Response(200, json={"value": []})


def dv_settings(**kw: Any) -> Settings:
    return Settings(dataverse_url=ORG, dataverse_env_name="calora cs trial", _env_file=None, **kw)  # type: ignore[call-arg]


async def plan_with(fake: FakeDv, settings: Settings, *, execute: bool = False) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.route(host=httpx.URL(ORG).host).mock(side_effect=fake)
        admin = dv.DataverseAdmin(settings, token_provider=token)
        try:
            plan = await dv.build_setup_plan(settings, admin)
            if execute:
                await plan.execute(echo=lambda _: None)
        finally:
            await admin.aclose()


def test_dv_refuses_another_environment_before_anything_else() -> None:
    fake = FakeDv(env="MCRH Production")
    with pytest.raises(SafetyError, match="refusing"):
        asyncio.run(plan_with(fake, dv_settings()))
    assert not fake.writes


def test_dv_refuses_without_an_env_name() -> None:
    fake = FakeDv()
    with pytest.raises(SafetyError, match="DATAVERSE_ENV_NAME"):
        asyncio.run(plan_with(fake, Settings(dataverse_url=ORG, _env_file=None)))  # type: ignore[call-arg]
    assert not fake.writes


def test_dv_dry_run_only_reads() -> None:
    fake = FakeDv()
    asyncio.run(plan_with(fake, dv_settings()))
    assert not fake.writes


def test_dv_reuses_shared_publisher_and_columns() -> None:
    fake = FakeDv(publisher=True, columns={"contact.cal_vulnerable": "Boolean"})
    asyncio.run(plan_with(fake, dv_settings(), execute=True))
    posts = [(p, b) for m, p, b in fake.writes if m == "POST"]
    assert not any(p == "publishers" for p, _ in posts)
    labels = [
        b["DisplayName"]["LocalizedLabels"][0]["LanguageCode"] for p, b in posts if p.endswith("/Attributes")
    ]
    assert set(labels) == {1043}  # the organisation's base language, not a hard-coded 1033
    contact_cols = [
        b["SchemaName"] for p, b in posts if p == "EntityDefinitions(LogicalName='contact')/Attributes"
    ]
    assert "cal_Vulnerable" not in contact_cols and "cal_PreferredLanguage" in contact_cols
    sol = next(b for p, b in posts if p == "solutions")
    assert sol["publisherid@odata.bind"] == "/publishers(pub-1)"


def test_dv_creates_the_publisher_when_missing() -> None:
    fake = FakeDv()
    asyncio.run(plan_with(fake, dv_settings(), execute=True))
    pub = next(b for m, p, b in fake.writes if m == "POST" and p == "publishers")
    assert pub == DV_PUBLISHER
    paths = [p for m, p, _ in fake.writes if m == "POST"]
    # tables before their columns and lookups; publish before the role
    assert paths.index("EntityDefinitions") < paths.index(
        "EntityDefinitions(LogicalName='cal_asset')/Attributes"
    )
    assert paths.index("PublishAllXml") < paths.index("roles")
    privs = next(b for _, p, b in fake.writes if p.endswith("AddPrivilegesRole"))
    assert {x["Depth"] for x in privs["Privileges"]} == {"Global"}
    assert "systemusers(app-user)/systemuserroles_association/$ref" in paths


def test_dv_shared_column_with_the_wrong_type_stops_setup() -> None:
    fake = FakeDv(columns={"contact.cal_vulnerable": "String"})
    with pytest.raises(RuntimeError, match="needs Boolean"):
        asyncio.run(plan_with(fake, dv_settings()))
    assert not fake.writes


def test_dv_column_bodies() -> None:
    from app.crm.live.schema import DV_COLUMNS

    status = next(c for c in DV_COLUMNS if c.schema_name == "cal_AIStatus")
    values = [o["Value"] for o in dv.column_body(status)["OptionSet"]["Options"]]
    assert values == list(range(100000000, 100000005))
    from app.crm.dataverse import DataverseCrm

    assert sorted(DataverseCrm.AI_STATUS_CODES.values()) == values


def test_cli_offline_contacts_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    from app.cli.crm_live import run

    with respx.mock(assert_all_mocked=True):
        assert asyncio.run(run("dataverse", "setup", dry_run=True, offline=True)) == 0
        assert asyncio.run(run("dataverse", "verify", dry_run=False, offline=True, cleanup=True)) == 0
    assert "nothing was contacted" in capsys.readouterr().out


def test_dv_errors_never_print_ids() -> None:
    msg = "Principal user (Id=ea877078-1bf3-f111-84e9-000d3a386d34) is missing prvCreateRole"
    r = httpx.Response(403, json={"error": {"message": msg}})
    with pytest.raises(RuntimeError) as exc:
        dv._raise(r, "GET systemusers(ea877078-1bf3-f111-84e9-000d3a386d34)/x")  # pyright: ignore[reportPrivateUsage]
    assert "ea877078" not in str(exc.value) and "<id>" in str(exc.value)


def test_sf_deploy_errors_name_the_component() -> None:
    out = {
        "status": 1,
        "result": {
            "details": {
                "componentFailures": {
                    "fullName": "Calora_Triage_Integration",
                    "problem": "Invalid field permission",
                }
            }
        },
    }
    assert sf.sf_error(out) == "Calora_Triage_Integration: Invalid field permission"
