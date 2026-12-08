"""DataverseCrm against handwritten Web API fixtures (respx). No live environment, no msal network."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.core.settings import Settings
from app.crm.base import external_ref_for
from app.crm.dataverse import DataverseCrm, MsalTokenProvider, odata_quote
from app.crm.salesforce import CrmPermanentError, CrmTransientError
from app.domain.models import CaseFields

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "dataverse"
ORG = "https://calora.crm4.dynamics.com"
API = f"{ORG}/api/data/v9.2"
CONTACT_ID = "6f1b2c3d-0003-4a5b-8c9d-00000000c003"
ACCOUNT_ID = "9a8b7c6d-0003-4e5f-a1b2-00000000a003"


def fx(name: str) -> Any:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class Tokens:
    """Injected token provider: hands out tok-1, tok-2, ... and counts calls."""

    def __init__(self) -> None:
        self.calls = 0
        self.current = "tok-1"

    def rotate(self) -> None:
        self.current = f"tok-{int(self.current.split('-')[1]) + 1}"

    async def __call__(self) -> str:
        self.calls += 1
        return self.current


@pytest.fixture
def settings() -> Settings:
    return Settings(
        dataverse_url=ORG + "/",
        dataverse_tenant_id="tenant-guid",
        dataverse_client_id="client-guid",
        dataverse_client_secret="dv-secret-do-not-log",  # type: ignore[arg-type]
        _env_file=None,  # type: ignore[call-arg]
    )


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as c:
        yield c


@pytest.fixture
def tokens() -> Tokens:
    return Tokens()


@pytest.fixture
def mock() -> respx.MockRouter:
    with respx.mock(assert_all_called=False) as m:
        yield m


@pytest.fixture
def crm(settings: Settings, http: httpx.AsyncClient, tokens: Tokens) -> DataverseCrm:
    return DataverseCrm(settings, http=http, token_provider=tokens)


def happy_routes(mock: respx.MockRouter) -> dict[str, respx.Route]:
    return {
        "contacts": mock.get(f"{API}/contacts").respond(200, json=fx("contact.json")),
        "assets": mock.get(f"{API}/cal_assets").respond(200, json=fx("assets.json")),
        "contracts": mock.get(f"{API}/cal_servicecontracts").respond(200, json=fx("service_contracts.json")),
        "incidents": mock.get(f"{API}/incidents").respond(200, json=fx("incidents.json")),
    }


def case_fields(**over: Any) -> CaseFields:
    base: dict[str, Any] = {
        "external_ref": external_ref_for("<chaudiere-42@courrier.example>"),
        "subject": "Chaudière en panne",
        "category": "breakdown",
        "priority": "high",
        "summary": "Boiler does not start.",
        "suggested_reply": "Bonjour Monsieur Lambert, ...",
        "confidence": 0.8,
        "ai_status": "Escalated",
        "contact_id": CONTACT_ID,
        "account_id": ACCOUNT_ID,
    }
    return CaseFields(**(base | over))


def upsert_url(ref: str) -> str:
    return f"{API}/incidents(cal_externalref='{ref}')"


# ---- lookup -------------------------------------------------------------------------------


async def test_lookup_happy_path(crm: DataverseCrm, mock: respx.MockRouter, tokens: Tokens) -> None:
    routes = happy_routes(mock)

    ctx = await crm.lookup("JP.Lambert@courrier.example")

    req = routes["contacts"].calls[0].request
    p = req.url.params
    assert p["$filter"] == "emailaddress1 eq 'jp.lambert@courrier.example' and statecode eq 0"
    assert p["$expand"].startswith("parentcustomerid_account($select=")
    assert p["$top"] == "1"
    assert req.headers["Authorization"] == "Bearer tok-1"
    assert req.headers["OData-Version"] == "4.0"
    assert routes["assets"].calls[0].request.url.params["$filter"] == f"_cal_account_value eq {ACCOUNT_ID}"
    inc = routes["incidents"].calls[0].request.url.params
    assert inc["$top"] == "5" and inc["$orderby"] == "createdon desc"
    assert ACCOUNT_ID in inc["$filter"] and CONTACT_ID in inc["$filter"]
    assert tokens.calls == 4

    assert ctx.matched
    c = ctx.contact
    assert c is not None
    assert (c.id, c.account_id, c.account_name, c.account_type, c.language) == (
        CONTACT_ID,
        ACCOUNT_ID,
        "Lambert Consulting SRL",
        "business",
        "fr",
    )
    assert c.phone == "+32 476 58 20 13"
    assert c.address is not None and c.address.city == "Ixelles"
    assert c.customer_since == "2018-09-03"
    assert [(a.brand_id, a.model_code, a.serial, a.install_date) for a in ctx.assets] == [
        ("ardenne_thermique", "AT-COMBI-28", "AT-LG-19005677-B", "2019-03-12")
    ]
    assert ctx.contract is not None
    assert (ctx.contract.type, ctx.contract.status, ctx.contract.response_time_hours) == (
        "basic",
        "active",
        48,
    )
    t_open, t_closed = ctx.recent_tickets
    assert (t_open.status, t_open.category, t_open.contact_id) == ("open", "breakdown", CONTACT_ID)
    assert (t_closed.status, t_closed.account_id, t_closed.contact_id) == ("closed", ACCOUNT_ID, None)
    assert t_open.created_at.utcoffset() is not None


async def test_unknown_email_is_unmatched(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    routes = happy_routes(mock)
    routes["contacts"].respond(200, json=fx("empty.json"))

    ctx = await crm.lookup("nobody@nowhere.example")

    assert ctx.matched is False and ctx.contact is None
    assert routes["incidents"].call_count == 0 and routes["assets"].call_count == 0


async def test_email_with_apostrophe_is_odata_escaped(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    route = mock.get(f"{API}/contacts").respond(200, json=fx("empty.json"))

    await crm.lookup("o'brien@x.example")

    assert (
        route.calls[0].request.url.params["$filter"]
        == "emailaddress1 eq 'o''brien@x.example' and statecode eq 0"
    )


def test_odata_quote() -> None:
    assert odata_quote("a'b''c") == "'a''b''''c'"


# ---- tokens -------------------------------------------------------------------------------


async def test_refreshes_token_once_on_401(crm: DataverseCrm, mock: respx.MockRouter, tokens: Tokens) -> None:
    seen: list[str] = []

    def contacts(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["Authorization"])
        if len(seen) == 1:
            tokens.rotate()  # the provider would hand out a new token after expiry
            return httpx.Response(401, json={"error": {"code": "0x80040220", "message": "expired"}})
        return httpx.Response(200, json=fx("empty.json"))

    mock.get(f"{API}/contacts").mock(side_effect=contacts)

    ctx = await crm.lookup("jp.lambert@courrier.example")

    assert ctx.matched is False
    assert seen == ["Bearer tok-1", "Bearer tok-2"]
    assert tokens.calls == 2


async def test_second_401_is_permanent(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    mock.get(f"{API}/contacts").respond(401, json={"error": {"code": "0x80040220", "message": "nope"}})

    with pytest.raises(CrmPermanentError, match="401"):
        await crm.lookup("jp.lambert@courrier.example")


class FakeMsalApp:
    instances: list[FakeMsalApp] = []  # noqa: RUF012

    def __init__(self, client_id: str, *, authority: str, client_credential: str) -> None:
        self.client_id, self.authority, self.secret = client_id, authority, client_credential
        self.scopes: list[list[str]] = []
        self.removed = 0
        self.result: dict[str, Any] = {"access_token": "msal-token", "expires_in": 3599}
        FakeMsalApp.instances.append(self)

    def acquire_token_for_client(self, scopes: list[str]) -> dict[str, Any]:
        self.scopes.append(scopes)
        return self.result

    def remove_tokens_for_client(self) -> None:
        self.removed += 1


async def test_default_provider_uses_msal_client_credentials(
    settings: Settings, http: httpx.AsyncClient, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    import msal

    FakeMsalApp.instances.clear()
    monkeypatch.setattr(msal, "ConfidentialClientApplication", FakeMsalApp)
    crm = DataverseCrm(settings, http=http)  # no token_provider → MsalTokenProvider
    route = mock.get(f"{API}/contacts").mock(
        side_effect=[httpx.Response(401), httpx.Response(200, json=fx("empty.json"))]
    )

    await crm.lookup("jp.lambert@courrier.example")

    (app,) = FakeMsalApp.instances
    assert app.authority == "https://login.microsoftonline.com/tenant-guid"
    assert app.client_id == "client-guid"
    assert app.scopes == [[f"{ORG}/.default"], [f"{ORG}/.default"]]
    assert app.removed == 1  # the 401 cleared msal's cache before re-acquiring
    assert route.calls[1].request.headers["Authorization"] == "Bearer msal-token"


async def test_msal_error_is_permanent_and_secret_free(monkeypatch: pytest.MonkeyPatch) -> None:
    import msal

    FakeMsalApp.instances.clear()
    monkeypatch.setattr(msal, "ConfidentialClientApplication", FakeMsalApp)
    provider = MsalTokenProvider(
        tenant_id="t", client_id="c", client_secret="dv-secret-do-not-log", resource=ORG
    )
    await provider()
    FakeMsalApp.instances[0].result = {"error": "invalid_client", "error_description": "AADSTS7000215"}

    with pytest.raises(CrmPermanentError) as ei:
        await provider()
    assert "invalid_client" in str(ei.value) and "dv-secret" not in str(ei.value)


# ---- upsert -------------------------------------------------------------------------------


async def test_upsert_created(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    route = mock.patch(url__startswith=upsert_url(f.external_ref)).respond(
        201, json=fx("incident_upserted.json")
    )

    ref = await crm.upsert_case(f)

    assert ref.model_dump() == {
        "backend": "dataverse",
        "case_id": "bbbb0001-0000-4d4d-8e8e-0000000000b1",
        "external_ref": f.external_ref,
        "created": True,
    }
    req = route.calls[0].request
    assert req.url.path == f"/api/data/v9.2/incidents(cal_externalref='{f.external_ref}')"
    assert req.url.params["$select"] == "incidentid"
    assert req.headers["Prefer"] == "return=representation"
    assert "If-Match" not in req.headers and "If-None-Match" not in req.headers
    assert json.loads(req.content) == {
        "title": "Chaudière en panne",
        "cal_externalref": f.external_ref,
        "caseorigincode": 2,
        "cal_aicategory": "breakdown",
        "prioritycode": 1,
        "cal_aisummary": "Boiler does not start.",
        "cal_aisuggestedreply": "Bonjour Monsieur Lambert, ...",
        "cal_aiconfidence": 0.8,
        "cal_aistatus": 100000004,
        "customerid_contact@odata.bind": f"/contacts({CONTACT_ID})",
    }


@pytest.mark.parametrize(("priority", "code"), [("low", 3), ("normal", 2), ("high", 1), ("urgent", 1)])
def test_priority_codes(priority: str, code: int) -> None:
    assert DataverseCrm.case_body(case_fields(priority=priority))["prioritycode"] == code


@pytest.mark.parametrize(
    ("status", "code"),
    [("Suggested", 100000000), ("Sent", 100000001), ("Edited", 100000002), ("Rejected", 100000003)],
)
def test_ai_status_codes(status: str, code: int) -> None:
    assert DataverseCrm.case_body(case_fields(ai_status=status))["cal_aistatus"] == code


def test_account_bind_when_no_contact() -> None:
    body = DataverseCrm.case_body(case_fields(contact_id=None, summary=None))
    assert body["customerid_account@odata.bind"] == f"/accounts({ACCOUNT_ID})"
    assert "customerid_contact@odata.bind" not in body and "cal_aisummary" not in body


async def test_upsert_updated_200(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    mock.patch(url__startswith=upsert_url(f.external_ref)).respond(200, json=fx("incident_upserted.json"))

    ref = await crm.upsert_case(f)

    assert ref.created is False and ref.case_id == "bbbb0001-0000-4d4d-8e8e-0000000000b1"


async def test_upsert_204_takes_id_from_entity_header(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    mock.patch(url__startswith=upsert_url(f.external_ref)).respond(
        204, headers={"OData-EntityId": f"{API}/incidents(bbbb0001-0000-4d4d-8e8e-0000000000b1)"}
    )

    ref = await crm.upsert_case(f)

    assert ref.created is False and ref.case_id == "bbbb0001-0000-4d4d-8e8e-0000000000b1"


async def test_upsert_is_idempotent_on_external_ref(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    route = mock.patch(url__startswith=upsert_url(f.external_ref)).mock(
        side_effect=[
            httpx.Response(201, json=fx("incident_upserted.json")),
            httpx.Response(200, json=fx("incident_upserted.json")),
        ]
    )
    create = mock.post(url__startswith=f"{API}/incidents")

    first = await crm.upsert_case(f)
    second = await crm.upsert_case(f.model_copy(update={"ai_status": "Sent"}))

    assert route.call_count == 2 and create.call_count == 0
    assert route.calls[0].request.url == route.calls[1].request.url
    assert (first.created, second.created) == (True, False)
    assert first.case_id == second.case_id


def test_upsert_key_with_quote_is_escaped() -> None:
    # external_ref_for() only yields hex, but a hand-made ref with a quote must not break the key literal.
    assert odata_quote("cal-o'x") == "'cal-o''x'"


# ---- transient errors ---------------------------------------------------------------------


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_throttling_and_5xx_are_transient(
    crm: DataverseCrm, mock: respx.MockRouter, status: int
) -> None:
    mock.get(f"{API}/contacts").respond(status, json=fx("throttled.json"), headers={"Retry-After": "30"})

    with pytest.raises(CrmTransientError):
        await crm.lookup("jp.lambert@courrier.example")


async def test_upsert_429_is_transient(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    mock.patch(url__startswith=upsert_url(f.external_ref)).respond(429, json=fx("throttled.json"))

    with pytest.raises(CrmTransientError):
        await crm.upsert_case(f)


async def test_timeout_is_transient(crm: DataverseCrm, mock: respx.MockRouter) -> None:
    mock.get(f"{API}/contacts").mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(CrmTransientError):
        await crm.lookup("jp.lambert@courrier.example")
