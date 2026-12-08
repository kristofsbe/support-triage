"""SalesforceCrm: CrmClient over the Salesforce REST API (httpx, OAuth 2.0 client-credentials).

Not verified against a live Salesforce org; tested with respx fixtures
(tests/unit/test_crm_salesforce.py, tests/fixtures/salesforce/*.json).

Auth
    An External Client App with the client-credentials flow enabled and a "Run As" integration user.
    ``POST {instance_url}/services/oauth2/token`` with ``grant_type=client_credentials``, ``client_id``
    and ``client_secret`` (form-encoded). ``instance_url`` must be the org's My Domain URL. The token is
    cached until ``expires_in`` (if the response has one; Salesforce usually omits it) or until the API
    answers 401, after which it is fetched again once and the request is retried once.

API version
    ``settings.salesforce_api_version`` (default ``v68.0``, Winter '27).

Org schema this adapter assumes (custom fields must exist; API names as listed):
    Contact   Email, FirstName, LastName, Phone, Mailing* address, AccountId,
              ``Preferred_Language__c`` (picklist or text: nl/fr/en, labels such as "Dutch" also accepted),
              ``Vulnerable__c`` (checkbox), ``Vulnerable_Note__c`` (text).
    Account   Name, ``Type`` (picklist; any value containing "business" → business, else residential),
              ``Customer_Since__c`` (date).
    Asset     SerialNumber, InstallDate, Status, Product2.ProductCode (falls back to Product2.Name, then
              Asset.Name) and ``Brand__c`` (text/picklist holding the brand id, e.g. ``noordwind``).
    ServiceContract (not Contract)  StartDate, EndDate, Status (computed: Active/Expired/Inactive),
              ``Contract_Type__c`` (Basic/Premium), ``Annual_Service__c`` (checkbox),
              ``Response_Time_Hours__c`` (number).
    Case      ``External_Ref__c`` (text, External ID + Unique) — the upsert key —, ``AI_Category__c``
              (picklist with the Category enum values as API names), ``AI_Summary__c`` (long text),
              ``AI_Suggested_Reply__c`` (long text), ``AI_Confidence__c`` (Number(1,4), 0-1 — *not* a
              Percent field), ``AI_Status__c`` (picklist: Suggested/Sent/Edited/Rejected/Escalated).

Case priority mapping (``PRIORITY_MAP``): low→Low, normal→Medium, high→High, urgent→High. The standard
Case.Priority picklist has no "Critical", and adding one means redeploying the whole standard value set in an
org shared with other demos, so urgent maps to High (as on Dataverse); ``AI_Status__c = Escalated`` and the
SLA timer still mark urgency.
accepts it either way, but reports would show an inactive value).

upsert_case does ``PATCH /sobjects/Case/External_Ref__c/{external_ref}`` (upsert by external ID), so a
re-run updates the same Case instead of creating a second one. 201 → created; 200 (body with
``created: false``) or 204 → updated. None-valued fields are omitted so an update never blanks data.

Errors: no retries in here (Celery retries the task). 429, 5xx, ``REQUEST_LIMIT_EXCEEDED`` and transport
errors raise :class:`CrmTransientError`; other failures raise :class:`CrmPermanentError`. Secrets and
tokens are never logged or put in exception messages.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, ClassVar, Literal, cast
from urllib.parse import quote

import httpx

from app.core.logging import get_logger
from app.core.settings import Settings
from app.domain.models import (
    Address,
    Asset,
    CaseFields,
    CaseRef,
    Contact,
    Contract,
    CrmContext,
    CrmTicket,
    ReplyLanguage,
)

log = get_logger(__name__)

TokenProvider = Callable[[], Awaitable[str]]
Record = dict[str, Any]


class CrmTransientError(ConnectionError):
    """Rate limit, 5xx, timeout or connection failure: safe to retry the task later.

    Subclasses ConnectionError so the worker's existing TRANSIENT tuple retries it without changes.
    """


class CrmPermanentError(Exception):
    """Auth failure, bad request, missing field/object: retrying will not help."""


def raise_for_crm_status(resp: httpx.Response, *, backend: str, what: str) -> None:
    """Map a non-2xx response to CrmTransientError / CrmPermanentError (body excerpt only, no headers)."""
    if resp.is_success:
        return
    code = resp.status_code
    excerpt = resp.text[:300]
    msg = f"{backend} {what} failed: HTTP {code}: {excerpt}"
    if code == 429 or code >= 500 or (code == 403 and "REQUEST_LIMIT_EXCEEDED" in excerpt):
        raise CrmTransientError(msg)
    raise CrmPermanentError(msg)


def soql_quote(value: str) -> str:
    """A SOQL string literal: backslash-escape \\ ' " and control characters, then wrap in quotes."""
    out = value.replace("\\", "\\\\")
    for ch, esc in (("'", "\\'"), ('"', '\\"'), ("\n", "\\n"), ("\r", "\\r"), ("\t", "\\t")):
        out = out.replace(ch, esc)
    return f"'{out}'"


def language_of(value: object) -> ReplyLanguage:
    v = str(value or "").strip().lower()
    if v.startswith(("fr", "fra")):
        return "fr"
    if v.startswith(("en", "eng")):
        return "en"
    return "nl"


def address_of(street: Any, postal_code: Any, city: Any, region: Any) -> Address | None:
    if not (street and postal_code and city):
        return None
    return Address(street=str(street), postal_code=str(postal_code), city=str(city), region=region or None)


def parse_dt(value: str) -> datetime:
    """Salesforce '2026-12-04T08:00:00.000+0000' and Dataverse '2026-12-04T08:00:00Z' both parse."""
    return datetime.fromisoformat(value)


def _account_type(value: Any) -> Literal["residential", "business"]:
    return "business" if "business" in str(value or "").lower() else "residential"


def _contract_type(value: Any) -> Literal["basic", "premium"]:
    return "premium" if "premium" in str(value or "").lower() else "basic"


def _rel(rec: Record, name: str) -> Record:
    v = rec.get(name)
    return cast(Record, v) if isinstance(v, dict) else {}


class SalesforceCrm:
    name = "salesforce"

    PRIORITY_MAP: ClassVar[dict[str, str]] = {
        "low": "Low",
        "normal": "Medium",
        "high": "High",
        "urgent": "High",  # the standard picklist has no Critical; AI_Status__c=Escalated marks urgency
    }
    RECENT_CASES = 5

    def __init__(
        self,
        settings: Settings,
        *,
        http: httpx.AsyncClient | None = None,
        token_provider: TokenProvider | None = None,
        timeout_s: float = 20.0,
    ) -> None:
        self.instance_url = settings.salesforce_instance_url.rstrip("/")
        self.api_version = settings.salesforce_api_version
        self._client_id = settings.salesforce_client_id
        self._client_secret = settings.salesforce_client_secret
        self._http = http
        self._token_provider = token_provider
        self._timeout = timeout_s
        self._token: str | None = None
        self._token_expires_at: float | None = None
        self._token_lock = asyncio.Lock()

    # ---- plumbing ------------------------------------------------------------------------

    @property
    def api_base(self) -> str:
        return f"{self.instance_url}/services/data/{self.api_version}"

    @asynccontextmanager
    async def _client(self) -> AsyncGenerator[httpx.AsyncClient]:
        # A fresh client per public call unless one is injected: workers run each task in its own loop.
        if self._http is not None:
            yield self._http
            return
        async with httpx.AsyncClient(timeout=self._timeout) as c:
            yield c

    async def _fetch_token(self, http: httpx.AsyncClient) -> tuple[str, float | None]:
        if self._token_provider is not None:
            return await self._token_provider(), None
        try:
            resp = await http.post(
                f"{self.instance_url}/services/oauth2/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret.get_secret_value(),
                },
                headers={"Accept": "application/json"},
            )
        except httpx.TransportError as e:
            raise CrmTransientError(f"salesforce token request failed: {type(e).__name__}") from e
        raise_for_crm_status(resp, backend="salesforce", what="token request")
        body = cast(Record, resp.json())
        token = body.get("access_token")
        if not isinstance(token, str) or not token:
            raise CrmPermanentError("salesforce token response has no access_token")
        expires_in = body.get("expires_in")
        expires_at = time.monotonic() + float(expires_in) - 60 if expires_in else None
        log.info("crm.salesforce.token_acquired", expires_in=expires_in)
        return token, expires_at

    async def _get_token(self, http: httpx.AsyncClient, *, stale: str | None = None) -> str:
        async with self._token_lock:
            fresh = self._token is not None and (
                self._token_expires_at is None or time.monotonic() < self._token_expires_at
            )
            # `stale` is the token that just got a 401; another coroutine may already have replaced it.
            if fresh and self._token != stale and self._token is not None:
                return self._token
            self._token, self._token_expires_at = await self._fetch_token(http)
            return self._token

    async def _request(
        self,
        http: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        what: str,
        params: dict[str, str] | None = None,
        json: Record | None = None,
    ) -> httpx.Response:
        token = await self._get_token(http)
        for attempt in (1, 2):
            headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
            try:
                resp = await http.request(method, url, params=params, json=json, headers=headers)
            except httpx.TransportError as e:
                raise CrmTransientError(f"salesforce {what} failed: {type(e).__name__}") from e
            if resp.status_code == 401 and attempt == 1:
                log.info("crm.salesforce.token_refresh", what=what)
                token = await self._get_token(http, stale=token)
                continue
            raise_for_crm_status(resp, backend="salesforce", what=what)
            return resp
        raise AssertionError("unreachable")  # pragma: no cover

    async def _query(self, http: httpx.AsyncClient, soql: str, *, what: str) -> list[Record]:
        resp = await self._request(http, "GET", f"{self.api_base}/query", params={"q": soql}, what=what)
        return cast(list[Record], resp.json().get("records", []))

    # ---- CrmClient -----------------------------------------------------------------------

    async def lookup(self, email: str) -> CrmContext:
        addr = email.strip().lower()
        if not addr:
            return CrmContext(matched=False)
        async with self._client() as http:
            contacts = await self._query(
                http,
                "SELECT Id, FirstName, LastName, Email, Phone, Preferred_Language__c, Vulnerable__c, "
                "Vulnerable_Note__c, MailingStreet, MailingPostalCode, MailingCity, MailingState, "
                "AccountId, Account.Name, Account.Type, Account.Customer_Since__c "
                f"FROM Contact WHERE Email = {soql_quote(addr)} ORDER BY LastModifiedDate DESC LIMIT 1",
                what="contact query",
            )
            if not contacts:
                return CrmContext(matched=False)
            contact = self._contact(contacts[0])
            acc = contact.account_id
            assets: list[Record] = []
            contracts: list[Record] = []
            if acc:
                assets = await self._query(
                    http,
                    "SELECT Id, AccountId, Name, SerialNumber, InstallDate, Status, Brand__c, "
                    "Product2.ProductCode, Product2.Name "
                    f"FROM Asset WHERE AccountId = {soql_quote(acc)} ORDER BY InstallDate DESC NULLS LAST",
                    what="asset query",
                )
                contracts = await self._query(
                    http,
                    "SELECT Id, AccountId, StartDate, EndDate, Status, Contract_Type__c, Annual_Service__c, "
                    "Response_Time_Hours__c "
                    f"FROM ServiceContract WHERE AccountId = {soql_quote(acc)} ORDER BY EndDate DESC LIMIT 5",
                    what="service contract query",
                )
            who = f"ContactId = {soql_quote(contact.id)}"
            if acc:
                who += f" OR AccountId = {soql_quote(acc)}"
            cases = await self._query(
                http,
                "SELECT Id, ContactId, AccountId, CreatedDate, Subject, Type, AI_Category__c, AI_Summary__c, "
                f"IsClosed FROM Case WHERE {who} ORDER BY CreatedDate DESC LIMIT {self.RECENT_CASES}",
                what="case query",
            )
        contract_models = [self._contract(r) for r in contracts]
        active = next((c for c in contract_models if c.status == "active"), None)
        return CrmContext(
            matched=True,
            contact=contact,
            assets=[self._asset(r) for r in assets],
            contract=active or (contract_models[0] if contract_models else None),
            recent_tickets=[self._ticket(r) for r in cases],
        )

    async def upsert_case(self, fields: CaseFields) -> CaseRef:
        ref_path = quote(fields.external_ref, safe="")
        url = f"{self.api_base}/sobjects/Case/External_Ref__c/{ref_path}"
        body = self.case_body(fields)
        async with self._client() as http:
            resp = await self._request(http, "PATCH", url, json=body, what="case upsert")
            created = resp.status_code == 201
            data = cast(Record, resp.json()) if resp.content else {}
            case_id = data.get("id")
            if isinstance(data.get("created"), bool):
                created = bool(data["created"])
            if not case_id:  # 204 (older API versions): no body, read the Id back by external ID
                got = await self._request(http, "GET", url, params={"fields": "Id"}, what="case read")
                case_id = got.json().get("Id")
        log.info("crm.salesforce.case_upserted", case_id=case_id, created=created)
        return CaseRef(
            backend=self.name, case_id=str(case_id), external_ref=fields.external_ref, created=created
        )

    # ---- mapping -------------------------------------------------------------------------

    @classmethod
    def case_body(cls, f: CaseFields) -> Record:
        """Case fields for the upsert; External_Ref__c travels in the URL, None values are left out."""
        body: Record = {
            "Subject": f.subject,
            "Origin": "Email",
            "AI_Category__c": f.category,
            "Priority": cls.PRIORITY_MAP.get(f.priority or "", None),
            "AI_Summary__c": f.summary,
            "AI_Suggested_Reply__c": f.suggested_reply,
            "AI_Confidence__c": round(f.confidence, 4) if f.confidence is not None else None,
            "AI_Status__c": f.ai_status,
            "ContactId": f.contact_id,
            "AccountId": f.account_id,
        }
        return {k: v for k, v in body.items() if v is not None}

    @staticmethod
    def _contact(r: Record) -> Contact:
        account = _rel(r, "Account")
        since = account.get("Customer_Since__c")
        return Contact(
            id=str(r["Id"]),
            account_id=str(r.get("AccountId") or ""),
            account_name=str(account.get("Name") or ""),
            account_type=_account_type(account.get("Type")),
            first_name=str(r.get("FirstName") or ""),
            last_name=str(r.get("LastName") or ""),
            email=str(r.get("Email") or ""),
            phone=r.get("Phone"),
            language=language_of(r.get("Preferred_Language__c")),
            vulnerable=bool(r.get("Vulnerable__c")),
            vulnerable_note=r.get("Vulnerable_Note__c"),
            address=address_of(
                r.get("MailingStreet"),
                r.get("MailingPostalCode"),
                r.get("MailingCity"),
                r.get("MailingState"),
            ),
            customer_since=str(since)[:10] if since else None,
        )

    @staticmethod
    def _asset(r: Record) -> Asset:
        product = _rel(r, "Product2")
        status = str(r.get("Status") or "Installed")
        return Asset(
            id=str(r["Id"]),
            account_id=str(r.get("AccountId") or ""),
            brand_id=str(r.get("Brand__c") or ""),
            model_code=str(product.get("ProductCode") or product.get("Name") or r.get("Name") or ""),
            serial=str(r.get("SerialNumber") or ""),
            install_date=str(r.get("InstallDate") or "")[:10],
            status="active"
            if status in {"Installed", "Registered", "Purchased", "Shipped"}
            else status.lower(),
        )

    @staticmethod
    def _contract(r: Record) -> Contract:
        hours = r.get("Response_Time_Hours__c")
        return Contract(
            id=str(r["Id"]),
            account_id=str(r.get("AccountId") or ""),
            type=_contract_type(r.get("Contract_Type__c")),
            start_date=str(r.get("StartDate") or ""),
            end_date=str(r.get("EndDate") or ""),
            annual_service=bool(r.get("Annual_Service__c", True)),
            response_time_hours=int(hours) if hours is not None else None,
            status="active" if r.get("Status") == "Active" else "expired",
        )

    @staticmethod
    def _ticket(r: Record) -> CrmTicket:
        return CrmTicket(
            id=str(r["Id"]),
            contact_id=r.get("ContactId"),
            account_id=r.get("AccountId"),
            created_at=parse_dt(str(r["CreatedDate"])),
            subject=str(r.get("Subject") or ""),
            category=r.get("AI_Category__c") or r.get("Type"),
            status="closed" if r.get("IsClosed") else "open",
            summary=r.get("AI_Summary__c"),
        )
