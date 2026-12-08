"""DataverseCrm: CrmClient over the Dataverse Web API v9.2 (httpx + msal client credentials).

Verified against the live CS trial with `just crm-verify dataverse` (2026-12-08); unit-tested with respx fixtures
(tests/unit/test_crm_dataverse.py, tests/fixtures/dataverse/*.json).

Auth
    An Entra ID app registration with a client secret, added to the environment as an *application
    user* with a security role that can read contacts/accounts/the custom tables and write incidents.
    msal ``ConfidentialClientApplication.acquire_token_for_client`` with scope ``{dataverse_url}/.default``
    (run in a worker thread; msal caches the token in memory until shortly before expiry). On a 401 the
    msal cache is cleared, a new token is fetched and the request is retried once. An injected
    ``token_provider`` is called before every request and must do its own caching.

Org schema this adapter assumes (``cal`` publisher prefix):
    contact   emailaddress1, firstname, lastname, telephone1/mobilephone, address1_*, statecode (0 = active),
              parentcustomerid → account, ``cal_preferredlanguage`` (text: nl/fr/en),
              ``cal_vulnerable`` (yes/no), ``cal_vulnerablenote`` (text).
    account   name, ``cal_accounttype`` (text: residential/business), ``cal_customersince`` (date only).
    ``cal_asset`` (custom table, entity set ``cal_assets``; chosen over Field Service's
              ``msdyn_customerasset`` because that needs the Field Service app and has no serial/brand/install
              date columns): ``cal_account`` (lookup → account), ``cal_serialnumber``, ``cal_modelcode``,
              ``cal_brand`` (brand id, e.g. ``noordwind``), ``cal_installdate`` (date only), statecode.
    ``cal_servicecontract`` (custom table, entity set ``cal_servicecontracts``; entitlements lack the
              tier/response-time/annual-service data): ``cal_account`` (lookup → account),
              ``cal_contracttype`` (text: basic/premium), ``cal_startdate``, ``cal_enddate`` (date only),
              ``cal_annualservice`` (yes/no), ``cal_responsetimehours`` (whole number), statecode
              (0 = active, 1 = inactive/expired; a scheduled flow deactivates expired contracts).
    incident  title, createdon, statecode (0 active, 1 resolved, 2 cancelled), customerid / primarycontactid,
              ``cal_externalref`` (text, **alternate key** ``cal_externalref``), ``cal_aicategory`` (text,
              Category enum value), ``cal_aisummary`` / ``cal_aisuggestedreply`` (multiline text),
              ``cal_aiconfidence`` (decimal 0-1), ``cal_aistatus`` (choice, see ``AI_STATUS_CODES``).

Option-set mappings
    prioritycode (standard incident choice; ``PRIORITY_CODES``): low→3 (Low), normal→2 (Normal),
    high→1 (High), urgent→1 (High — the standard choice has no Urgent; urgency is also visible through
    cal_aistatus = Escalated). caseorigincode = 2 (Email).
    cal_aistatus (local choice, publisher ``calora`` with option value prefix 10000; ``just crm-setup dataverse``
    sets these values explicitly): Suggested=100000000, Sent=100000001, Edited=100000002, Rejected=100000003,
    Escalated=100000004.

upsert_case does ``PATCH /api/data/v9.2/incidents(cal_externalref='{ref}')`` without If-Match /
If-None-Match, which Dataverse treats as an upsert on the alternate key, so a re-run updates the same
incident. ``Prefer: return=representation`` makes it answer 201 (created) or 200 (updated); a bare 204
is treated as updated with the id taken from the OData-EntityId header. None-valued fields are omitted.

Errors: no retries in here (Celery retries the task). 429 (service protection limits), 5xx and transport
errors raise CrmTransientError; other failures raise CrmPermanentError (both from app.crm.salesforce).
Secrets and tokens are never logged or put in exception messages.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any, ClassVar, Literal, cast

import httpx

from app.core.logging import get_logger
from app.core.settings import Settings
from app.crm.salesforce import (
    CrmPermanentError,
    CrmTransientError,
    TokenProvider,
    address_of,
    language_of,
    parse_dt,
    raise_for_crm_status,
)
from app.domain.models import Asset, CaseFields, CaseRef, Contact, Contract, CrmContext, CrmTicket

log = get_logger(__name__)

Record = dict[str, Any]

_GUID_RE = re.compile(r"\(([0-9a-fA-F-]{36})\)\s*$")


def odata_quote(value: str) -> str:
    """An OData string literal: single quotes are doubled."""
    return "'" + value.replace("'", "''") + "'"


class MsalTokenProvider:
    """Client-credentials token via msal, run in a thread (msal is synchronous and caches in memory)."""

    def __init__(self, *, tenant_id: str, client_id: str, client_secret: str, resource: str) -> None:
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._client_secret = client_secret
        self._scopes = [f"{resource.rstrip('/')}/.default"]
        self._app: Any = None
        self._force = False

    def invalidate(self) -> None:
        self._force = True

    def _acquire(self) -> str:
        import msal

        if self._app is None:  # built lazily: construction does authority discovery over the network
            self._app = msal.ConfidentialClientApplication(
                self._client_id,
                authority=f"https://login.microsoftonline.com/{self._tenant_id}",
                client_credential=self._client_secret,
            )
        if self._force:
            self._app.remove_tokens_for_client()
            self._force = False
        result = cast(Record, self._app.acquire_token_for_client(scopes=self._scopes))
        token = result.get("access_token")
        if isinstance(token, str) and token:
            return token
        # error / error_description never contain the secret
        raise CrmPermanentError(
            f"dataverse token request failed: {result.get('error')}: {result.get('error_description')}"
        )

    async def __call__(self) -> str:
        try:
            return await asyncio.to_thread(self._acquire)
        except OSError as e:  # requests.RequestException is an OSError
            raise CrmTransientError(f"dataverse token request failed: {type(e).__name__}") from e


class DataverseCrm:
    name = "dataverse"

    PRIORITY_CODES: ClassVar[dict[str, int]] = {"low": 3, "normal": 2, "high": 1, "urgent": 1}
    AI_STATUS_CODES: ClassVar[dict[str, int]] = {
        "Suggested": 100000000,
        "Sent": 100000001,
        "Edited": 100000002,
        "Rejected": 100000003,
        "Escalated": 100000004,
    }
    CASE_ORIGIN_EMAIL = 2
    RECENT_CASES = 5

    def __init__(
        self,
        settings: Settings,
        *,
        http: httpx.AsyncClient | None = None,
        token_provider: TokenProvider | None = None,
        timeout_s: float = 20.0,
    ) -> None:
        self.base_url = settings.dataverse_url.rstrip("/")
        self._http = http
        self._timeout = timeout_s
        self._msal: MsalTokenProvider | None = None
        if token_provider is None:
            self._msal = MsalTokenProvider(
                tenant_id=settings.dataverse_tenant_id,
                client_id=settings.dataverse_client_id,
                client_secret=settings.dataverse_client_secret.get_secret_value(),
                resource=self.base_url,
            )
            token_provider = self._msal
        self._token_provider: TokenProvider = token_provider

    # ---- plumbing ------------------------------------------------------------------------

    @property
    def api_base(self) -> str:
        return f"{self.base_url}/api/data/v9.2"

    @asynccontextmanager
    async def _client(self) -> AsyncGenerator[httpx.AsyncClient]:
        if self._http is not None:
            yield self._http
            return
        async with httpx.AsyncClient(timeout=self._timeout) as c:
            yield c

    async def _request(
        self,
        http: httpx.AsyncClient,
        method: str,
        path: str,
        *,
        what: str,
        params: dict[str, str] | None = None,
        json: Record | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        url = f"{self.api_base}/{path}"
        for attempt in (1, 2):
            token = await self._token_provider()
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "OData-MaxVersion": "4.0",
                "OData-Version": "4.0",
                **(extra_headers or {}),
            }
            try:
                resp = await http.request(method, url, params=params, json=json, headers=headers)
            except httpx.TransportError as e:
                raise CrmTransientError(f"dataverse {what} failed: {type(e).__name__}") from e
            if resp.status_code == 401 and attempt == 1:
                log.info("crm.dataverse.token_refresh", what=what)
                if self._msal is not None:
                    self._msal.invalidate()
                continue
            raise_for_crm_status(resp, backend="dataverse", what=what)
            return resp
        raise AssertionError("unreachable")  # pragma: no cover

    async def _get(
        self, http: httpx.AsyncClient, path: str, params: dict[str, str], *, what: str
    ) -> list[Record]:
        resp = await self._request(http, "GET", path, params=params, what=what)
        return cast(list[Record], resp.json().get("value", []))

    # ---- CrmClient -----------------------------------------------------------------------

    async def lookup(self, email: str) -> CrmContext:
        addr = email.strip().lower()
        if not addr:
            return CrmContext(matched=False)
        async with self._client() as http:
            contacts = await self._get(
                http,
                "contacts",
                {
                    "$select": "contactid,firstname,lastname,emailaddress1,telephone1,mobilephone,"
                    "cal_preferredlanguage,cal_vulnerable,cal_vulnerablenote,address1_line1,"
                    "address1_postalcode,address1_city,address1_stateorprovince,_parentcustomerid_value",
                    "$filter": f"emailaddress1 eq {odata_quote(addr)} and statecode eq 0",
                    "$expand": "parentcustomerid_account($select=accountid,name,cal_accounttype,cal_customersince)",
                    "$orderby": "modifiedon desc",
                    "$top": "1",
                },
                what="contact query",
            )
            if not contacts:
                return CrmContext(matched=False)
            contact = self._contact(contacts[0])
            acc = contact.account_id
            assets: list[Record] = []
            contracts: list[Record] = []
            if acc:
                assets = await self._get(
                    http,
                    "cal_assets",
                    {
                        "$select": "cal_assetid,cal_serialnumber,cal_modelcode,cal_brand,cal_installdate,"
                        "statecode,_cal_account_value",
                        "$filter": f"_cal_account_value eq {acc}",
                        "$orderby": "cal_installdate desc",
                    },
                    what="asset query",
                )
                contracts = await self._get(
                    http,
                    "cal_servicecontracts",
                    {
                        "$select": "cal_servicecontractid,cal_contracttype,cal_startdate,cal_enddate,"
                        "cal_annualservice,cal_responsetimehours,statecode,_cal_account_value",
                        "$filter": f"_cal_account_value eq {acc}",
                        "$orderby": "cal_enddate desc",
                        "$top": "5",
                    },
                    what="service contract query",
                )
            who = f"_customerid_value eq {contact.id} or _primarycontactid_value eq {contact.id}"
            if acc:
                who += f" or _customerid_value eq {acc}"
            cases = await self._get(
                http,
                "incidents",
                {
                    "$select": "incidentid,title,createdon,statecode,cal_aicategory,cal_aisummary,"
                    "_customerid_value,_primarycontactid_value",
                    "$filter": who,
                    "$orderby": "createdon desc",
                    "$top": str(self.RECENT_CASES),
                },
                what="case query",
            )
        contract_models = [self._contract(r) for r in contracts]
        active = next((c for c in contract_models if c.status == "active"), None)
        return CrmContext(
            matched=True,
            contact=contact,
            assets=[self._asset(r) for r in assets],
            contract=active or (contract_models[0] if contract_models else None),
            recent_tickets=[self._ticket(r, contact) for r in cases],
        )

    async def upsert_case(self, fields: CaseFields) -> CaseRef:
        path = f"incidents(cal_externalref={odata_quote(fields.external_ref)})"
        async with self._client() as http:
            resp = await self._request(
                http,
                "PATCH",
                path,
                params={"$select": "incidentid"},
                json=self.case_body(fields),
                extra_headers={"Prefer": "return=representation"},
                what="case upsert",
            )
        created = resp.status_code == 201
        case_id: Any = cast(Record, resp.json()).get("incidentid") if resp.content else None
        if not case_id:
            m = _GUID_RE.search(resp.headers.get("OData-EntityId", ""))
            case_id = m.group(1) if m else fields.external_ref
        log.info("crm.dataverse.case_upserted", case_id=case_id, created=created)
        return CaseRef(
            backend=self.name, case_id=str(case_id), external_ref=fields.external_ref, created=created
        )

    # ---- mapping -------------------------------------------------------------------------

    @classmethod
    def case_body(cls, f: CaseFields) -> Record:
        body: Record = {
            "title": f.subject,
            "cal_externalref": f.external_ref,
            "caseorigincode": cls.CASE_ORIGIN_EMAIL,
            "cal_aicategory": f.category,
            "prioritycode": cls.PRIORITY_CODES.get(f.priority or ""),
            "cal_aisummary": f.summary,
            "cal_aisuggestedreply": f.suggested_reply,
            "cal_aiconfidence": round(f.confidence, 4) if f.confidence is not None else None,
            "cal_aistatus": cls.AI_STATUS_CODES[f.ai_status],
        }
        if f.contact_id:
            body["customerid_contact@odata.bind"] = f"/contacts({f.contact_id})"
        elif f.account_id:
            body["customerid_account@odata.bind"] = f"/accounts({f.account_id})"
        return {k: v for k, v in body.items() if v is not None}

    @staticmethod
    def _contact(r: Record) -> Contact:
        raw_account = r.get("parentcustomerid_account")
        account = cast(Record, raw_account) if isinstance(raw_account, dict) else {}
        account_type: Literal["residential", "business"] = (
            "business" if "business" in str(account.get("cal_accounttype") or "").lower() else "residential"
        )
        since = account.get("cal_customersince")
        return Contact(
            id=str(r["contactid"]),
            account_id=str(account.get("accountid") or ""),
            account_name=str(account.get("name") or ""),
            account_type=account_type,
            first_name=str(r.get("firstname") or ""),
            last_name=str(r.get("lastname") or ""),
            email=str(r.get("emailaddress1") or ""),
            phone=r.get("telephone1") or r.get("mobilephone"),
            language=language_of(r.get("cal_preferredlanguage")),
            vulnerable=bool(r.get("cal_vulnerable")),
            vulnerable_note=r.get("cal_vulnerablenote"),
            address=address_of(
                r.get("address1_line1"),
                r.get("address1_postalcode"),
                r.get("address1_city"),
                r.get("address1_stateorprovince"),
            ),
            customer_since=str(since)[:10] if since else None,
        )

    @staticmethod
    def _asset(r: Record) -> Asset:
        return Asset(
            id=str(r["cal_assetid"]),
            account_id=str(r.get("_cal_account_value") or ""),
            brand_id=str(r.get("cal_brand") or ""),
            model_code=str(r.get("cal_modelcode") or ""),
            serial=str(r.get("cal_serialnumber") or ""),
            install_date=str(r.get("cal_installdate") or "")[:10],
            status="active" if r.get("statecode", 0) == 0 else "inactive",
        )

    @staticmethod
    def _contract(r: Record) -> Contract:
        hours = r.get("cal_responsetimehours")
        kind: Literal["basic", "premium"] = (
            "premium" if "premium" in str(r.get("cal_contracttype") or "").lower() else "basic"
        )
        return Contract(
            id=str(r["cal_servicecontractid"]),
            account_id=str(r.get("_cal_account_value") or ""),
            type=kind,
            start_date=str(r.get("cal_startdate") or "")[:10],
            end_date=str(r.get("cal_enddate") or "")[:10],
            annual_service=bool(r.get("cal_annualservice", True)),
            response_time_hours=int(hours) if hours is not None else None,
            status="active" if r.get("statecode", 0) == 0 else "expired",
        )

    @staticmethod
    def _ticket(r: Record, contact: Contact) -> CrmTicket:
        customer = r.get("_customerid_value")
        return CrmTicket(
            id=str(r["incidentid"]),
            contact_id=r.get("_primarycontactid_value") or (customer if customer == contact.id else None),
            account_id=contact.account_id if customer == contact.account_id else None,
            created_at=parse_dt(str(r["createdon"])),
            subject=str(r.get("title") or ""),
            category=r.get("cal_aicategory"),
            status="open" if r.get("statecode", 0) == 0 else "closed",
            summary=r.get("cal_aisummary"),
        )
