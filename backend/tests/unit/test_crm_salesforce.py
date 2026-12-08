"""SalesforceCrm against handwritten REST fixtures (respx). No live org involved."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from app.core.settings import Settings
from app.crm.base import external_ref_for
from app.crm.salesforce import CrmPermanentError, CrmTransientError, SalesforceCrm, soql_quote
from app.domain.models import CaseFields

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "salesforce"
INSTANCE = "https://calora.my.salesforce.com"
API = f"{INSTANCE}/services/data/v64.0"
TOKEN_URL = f"{INSTANCE}/services/oauth2/token"
SECRET = "sf-client-secret-do-not-log"


def fx(name: str) -> Any:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def soql(request: httpx.Request) -> str:
    return request.url.params["q"]


def query_router(request: httpx.Request) -> httpx.Response:
    q = soql(request)
    for obj, name in (
        ("FROM Contact", "contact.json"),
        ("FROM Asset", "assets.json"),
        ("FROM ServiceContract", "service_contracts.json"),
        ("FROM Case", "cases.json"),
    ):
        if obj in q:
            return httpx.Response(200, json=fx(name))
    raise AssertionError(f"unexpected query {q}")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        salesforce_instance_url=INSTANCE + "/",
        salesforce_client_id="sf-client-id",
        salesforce_client_secret=SECRET,  # type: ignore[arg-type]
        salesforce_api_version="v64.0",
        _env_file=None,  # type: ignore[call-arg]
    )


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as c:
        yield c


@pytest.fixture
def mock() -> respx.MockRouter:
    with respx.mock(assert_all_called=False) as m:
        yield m


@pytest.fixture
def crm(settings: Settings, http: httpx.AsyncClient) -> SalesforceCrm:
    return SalesforceCrm(settings, http=http)


def case_fields(**over: Any) -> CaseFields:
    base: dict[str, Any] = {
        "external_ref": external_ref_for("<abc-123@inbox.example>"),
        "subject": "Warmtepomp geeft foutcode E07",
        "category": "breakdown",
        "priority": "urgent",
        "summary": "Heat pump shows E07.",
        "suggested_reply": "Beste Jan, ...",
        "confidence": 0.91234,
        "ai_status": "Suggested",
        "contact_id": "0037Q00000JanPeAAA",
        "account_id": "0017Q00000AccPeAAA",
    }
    return CaseFields(**(base | over))


# ---- token flow ---------------------------------------------------------------------------


async def test_client_credentials_token_then_lookup(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    token = mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    query = mock.get(f"{API}/query").mock(side_effect=query_router)

    ctx = await crm.lookup("  Jan.Peeters@Inbox.example ")

    assert token.call_count == 1
    form = parse_qs(token.calls[0].request.content.decode())
    assert form == {
        "grant_type": ["client_credentials"],
        "client_id": ["sf-client-id"],
        "client_secret": [SECRET],
    }
    assert query.call_count == 4
    for call in query.calls:
        assert call.request.headers["Authorization"] == "Bearer 00D7Q000000FAKE!AQ0AQ.fake-access-token-1"

    assert ctx.matched
    c = ctx.contact
    assert c is not None
    assert (c.id, c.account_id, c.account_name, c.account_type) == (
        "0037Q00000JanPeAAA",
        "0017Q00000AccPeAAA",
        "Familie Peeters",
        "residential",
    )
    assert (c.first_name, c.last_name, c.language, c.vulnerable) == ("Jan", "Peeters", "nl", True)
    assert c.vulnerable_note == "Elderly resident, no heating backup"
    assert c.address is not None and c.address.city == "Gent" and c.address.region == "Flanders"
    assert c.customer_since == "2021-04-25"

    assert [(a.brand_id, a.model_code, a.serial, a.status) for a in ctx.assets] == [
        ("noordwind", "NW-AQ9", "NW-2114-00387-6", "active"),
        ("polderlucht", "Polderlucht D300", "PL-2021-002022-6", "obsolete"),
    ]
    assert ctx.contract is not None
    assert (ctx.contract.id, ctx.contract.type, ctx.contract.status) == (
        "8107Q00000CtrNewAAA",
        "premium",
        "active",
    )
    assert ctx.contract.response_time_hours == 24
    assert [(t.id, t.status, t.category) for t in ctx.recent_tickets] == [
        ("5007Q00000CasOpAAA", "open", "breakdown"),
        ("5007Q00000CasClAAA", "closed", "Question"),
    ]
    assert ctx.recent_tickets[0].created_at.utcoffset() is not None

    q_contact = soql(query.calls[0].request)
    assert "WHERE Email = 'jan.peeters@inbox.example'" in q_contact
    q_case = soql(query.calls[3].request)
    assert "ContactId = '0037Q00000JanPeAAA' OR AccountId = '0017Q00000AccPeAAA'" in q_case
    assert "LIMIT 5" in q_case


async def test_token_is_cached_between_calls(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    token = mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    mock.get(f"{API}/query").mock(side_effect=query_router)

    await crm.lookup("jan.peeters@inbox.example")
    await crm.lookup("jan.peeters@inbox.example")

    assert token.call_count == 1


async def test_refreshes_token_once_on_401(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    second = fx("token.json") | {"access_token": "fresh-token-2"}
    token = mock.post(TOKEN_URL).mock(
        side_effect=[httpx.Response(200, json=fx("token.json")), httpx.Response(200, json=second)]
    )
    calls: list[str] = []

    def router(request: httpx.Request) -> httpx.Response:
        calls.append(request.headers["Authorization"])
        if len(calls) == 1:
            return httpx.Response(401, json=fx("session_expired.json"))
        return query_router(request)

    mock.get(f"{API}/query").mock(side_effect=router)

    ctx = await crm.lookup("jan.peeters@inbox.example")

    assert ctx.matched
    assert token.call_count == 2
    assert calls[0].endswith("fake-access-token-1")
    assert all(c == "Bearer fresh-token-2" for c in calls[1:])


async def test_second_401_is_permanent(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    token = mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    mock.get(f"{API}/query").respond(401, json=fx("session_expired.json"))

    with pytest.raises(CrmPermanentError, match="401"):
        await crm.lookup("jan.peeters@inbox.example")
    assert token.call_count == 2


async def test_bad_credentials_never_leak_the_secret(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    mock.post(TOKEN_URL).respond(400, json=fx("token_invalid_client.json"))

    with pytest.raises(CrmPermanentError) as ei:
        await crm.lookup("jan.peeters@inbox.example")
    assert "invalid_client" in str(ei.value)
    assert SECRET not in str(ei.value)


async def test_injected_token_provider_skips_oauth(settings: Settings, http: httpx.AsyncClient) -> None:
    async def provider() -> str:
        return "injected"

    crm = SalesforceCrm(settings, http=http, token_provider=provider)
    with respx.mock(assert_all_called=False) as m:
        token = m.post(TOKEN_URL).respond(200, json=fx("token.json"))
        q = m.get(f"{API}/query").respond(200, json=fx("empty_query.json"))
        await crm.lookup("x@y.example")
    assert token.call_count == 0
    assert q.calls[0].request.headers["Authorization"] == "Bearer injected"


# ---- lookup ---------------------------------------------------------------------------------


async def test_unknown_email_is_unmatched(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    q = mock.get(f"{API}/query").respond(200, json=fx("empty_query.json"))

    ctx = await crm.lookup("nobody@nowhere.example")

    assert ctx.matched is False and ctx.contact is None and ctx.assets == []
    assert q.call_count == 1  # no asset/contract/case queries for an unknown sender


async def test_email_with_apostrophe_is_escaped(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    q = mock.get(f"{API}/query").respond(200, json=fx("empty_query.json"))

    await crm.lookup("O'Brien@x.example")

    assert "WHERE Email = 'o\\'brien@x.example' ORDER BY" in soql(q.calls[0].request)


def test_soql_quote_escapes_backslash_before_quote() -> None:
    assert soql_quote("a'b") == "'a\\'b'"
    assert soql_quote("a\\' OR Name != '") == "'a\\\\\\' OR Name != \\''"
    assert soql_quote('x"y\nz') == "'x\\\"y\\nz'"


# ---- upsert -------------------------------------------------------------------------------


async def test_upsert_created(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    route = mock.patch(f"{API}/sobjects/Case/External_Ref__c/{f.external_ref}").respond(
        201, json=fx("upsert_created.json")
    )

    ref = await crm.upsert_case(f)

    assert ref.model_dump() == {
        "backend": "salesforce",
        "case_id": "5007Q00000CasNwAAA",
        "external_ref": f.external_ref,
        "created": True,
    }
    body = json.loads(route.calls[0].request.content)
    assert body == {
        "Subject": "Warmtepomp geeft foutcode E07",
        "Origin": "Email",
        "AI_Category__c": "breakdown",
        "Priority": "Critical",
        "AI_Summary__c": "Heat pump shows E07.",
        "AI_Suggested_Reply__c": "Beste Jan, ...",
        "AI_Confidence__c": 0.9123,
        "AI_Status__c": "Suggested",
        "ContactId": "0037Q00000JanPeAAA",
        "AccountId": "0017Q00000AccPeAAA",
    }


@pytest.mark.parametrize(
    ("priority", "expected"), [("low", "Low"), ("normal", "Medium"), ("high", "High"), ("urgent", "Critical")]
)
def test_priority_mapping(priority: str, expected: str) -> None:
    assert SalesforceCrm.case_body(case_fields(priority=priority))["Priority"] == expected


def test_none_fields_are_not_sent() -> None:
    body = SalesforceCrm.case_body(
        case_fields(summary=None, suggested_reply=None, confidence=None, contact_id=None, account_id=None)
    )
    assert set(body) == {"Subject", "Origin", "AI_Category__c", "Priority", "AI_Status__c"}


async def test_upsert_updated_200(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    f = case_fields(ai_status="Sent")
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    mock.patch(f"{API}/sobjects/Case/External_Ref__c/{f.external_ref}").respond(
        200, json=fx("upsert_updated.json")
    )

    ref = await crm.upsert_case(f)

    assert ref.created is False and ref.case_id == "5007Q00000CasNwAAA"


async def test_upsert_updated_204_reads_id_back(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    url = f"{API}/sobjects/Case/External_Ref__c/{f.external_ref}"
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    mock.patch(url).respond(204)
    get = mock.get(url).respond(200, json={"attributes": {"type": "Case"}, "Id": "5007Q00000CasNwAAA"})

    ref = await crm.upsert_case(f)

    assert ref.created is False and ref.case_id == "5007Q00000CasNwAAA"
    assert get.calls[0].request.url.params["fields"] == "Id"


async def test_upsert_is_idempotent_on_external_ref(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    route = mock.patch(f"{API}/sobjects/Case/External_Ref__c/{f.external_ref}").mock(
        side_effect=[
            httpx.Response(201, json=fx("upsert_created.json")),
            httpx.Response(200, json=fx("upsert_updated.json")),
        ]
    )
    create = mock.post(url__startswith=f"{API}/sobjects/Case")

    first = await crm.upsert_case(f)
    second = await crm.upsert_case(f.model_copy(update={"ai_status": "Sent"}))

    assert route.call_count == 2
    assert create.call_count == 0
    assert {str(c.request.url) for c in route.calls} == {
        f"{API}/sobjects/Case/External_Ref__c/{f.external_ref}"
    }
    assert (first.created, second.created) == (True, False)
    assert first.case_id == second.case_id


# ---- transient errors ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "body"),
    [(429, []), (503, []), (500, []), (403, "rate_limited.json")],
)
async def test_rate_limits_and_5xx_are_transient(
    crm: SalesforceCrm, mock: respx.MockRouter, status: int, body: Any
) -> None:
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    mock.get(f"{API}/query").respond(status, json=fx(body) if isinstance(body, str) else body)

    with pytest.raises(CrmTransientError):
        await crm.lookup("jan.peeters@inbox.example")


async def test_upsert_429_is_transient(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    f = case_fields()
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    mock.patch(f"{API}/sobjects/Case/External_Ref__c/{f.external_ref}").respond(429)

    with pytest.raises(CrmTransientError):
        await crm.upsert_case(f)


async def test_connection_error_is_transient(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    mock.post(TOKEN_URL).mock(side_effect=httpx.ConnectError("boom"))

    with pytest.raises(CrmTransientError):
        await crm.lookup("jan.peeters@inbox.example")


async def test_400_is_permanent(crm: SalesforceCrm, mock: respx.MockRouter) -> None:
    mock.post(TOKEN_URL).respond(200, json=fx("token.json"))
    mock.get(f"{API}/query").respond(400, json=[{"errorCode": "INVALID_FIELD", "message": "No such column"}])

    with pytest.raises(CrmPermanentError, match="INVALID_FIELD"):
        await crm.lookup("jan.peeters@inbox.example")


def test_transient_error_is_retried_by_the_worker() -> None:
    assert issubclass(CrmTransientError, ConnectionError)
