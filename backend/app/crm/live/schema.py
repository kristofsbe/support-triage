"""What support-triage needs in each CRM, as data (the adapters' module docstrings describe how it is read)."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.models import Category

TAG = "calora-verify"  # every record the verify run creates carries this marker

# ---- Salesforce --------------------------------------------------------------------------------------------
SF_ALIAS = "demo"  # the admin org alias connected on desk-1 (shared convention)
SF_PERMSET = "Calora_Triage_Integration"
SF_PERMSET_LABEL = "Calora Triage Integration"
# fields deployed via metadata are invisible to every profile, admins included: this one gives the admin alias
# user edit access to the custom fields so verify can seed records (no object rights, no profile changes)
SF_ADMIN_PERMSET = "Calora_Triage_Admin"
SF_ADMIN_PERMSET_LABEL = "Calora Triage Admin"


@dataclass(frozen=True)
class SfField:
    sobject: str
    name: str  # API name without __c
    type: str  # Text | Checkbox | Date | Number | Picklist | LongTextArea
    label: str
    length: int | None = None
    precision: int | None = None
    scale: int | None = None
    values: tuple[str, ...] = ()
    external_id: bool = False
    unique: bool = False
    writable: bool = False  # the integration user writes it (Case fields); otherwise read-only

    @property
    def full_name(self) -> str:
        return f"{self.sobject}.{self.name}__c"


SF_FIELDS: tuple[SfField, ...] = (
    SfField("Contact", "Preferred_Language", "Picklist", "Preferred language", values=("nl", "fr", "en")),
    SfField(
        "Contact", "Vulnerable", "Checkbox", "Vulnerable"
    ),  # shared with crm-mcp-gateway: reused if present
    SfField("Contact", "Vulnerable_Note", "Text", "Vulnerable note", length=255),
    SfField("Account", "Customer_Since", "Date", "Customer since"),
    SfField("Asset", "Brand", "Text", "Brand", length=40),
    SfField("ServiceContract", "Contract_Type", "Picklist", "Contract type", values=("Basic", "Premium")),
    SfField("ServiceContract", "Annual_Service", "Checkbox", "Annual service"),
    SfField(
        "ServiceContract", "Response_Time_Hours", "Number", "Response time (hours)", precision=4, scale=0
    ),
    SfField(
        "Case",
        "External_Ref",
        "Text",
        "External ref",
        length=64,
        external_id=True,
        unique=True,
        writable=True,
    ),
    SfField(
        "Case",
        "AI_Category",
        "Picklist",
        "AI category",
        values=tuple(c.value for c in Category),
        writable=True,
    ),
    SfField("Case", "AI_Summary", "LongTextArea", "AI summary", length=32768, writable=True),
    SfField("Case", "AI_Suggested_Reply", "LongTextArea", "AI suggested reply", length=32768, writable=True),
    SfField("Case", "AI_Confidence", "Number", "AI confidence", precision=5, scale=4, writable=True),
    SfField(
        "Case",
        "AI_Status",
        "Picklist",
        "AI status",
        values=("Suggested", "Sent", "Edited", "Rejected", "Escalated"),
        writable=True,
    ),
)

# object → (read, create, edit) for the integration user's permission set (minimum the adapter needs)
SF_OBJECT_ACCESS: dict[str, tuple[bool, bool, bool]] = {
    "Account": (True, False, False),
    "Contact": (True, False, False),
    "Asset": (True, False, False),
    "Product2": (True, False, False),
    "ServiceContract": (True, False, False),
    "Case": (True, True, True),
}
# standard fields the adapter reads or writes that are not always visible (field-level security)
SF_STANDARD_FIELDS: dict[str, bool] = {  # field → writable
    "Contact.Phone": False,
    "Contact.Email": False,
    "Contact.MailingAddress": False,  # FLS is set on the compound field, which covers street/city/postcode/state
    "Contact.AccountId": False,
    "Account.Type": False,
    "Asset.AccountId": False,
    "Asset.SerialNumber": False,
    "Asset.InstallDate": False,
    "Asset.Status": False,
    "Asset.Product2Id": False,
    "Product2.ProductCode": False,
    "ServiceContract.AccountId": False,
    "ServiceContract.StartDate": False,
    "ServiceContract.EndDate": False,
    "ServiceContract.Status": False,
    "Case.Type": False,
    "Case.Priority": True,
    "Case.Origin": True,
    "Case.Subject": True,
    "Case.ContactId": True,
    "Case.AccountId": True,
}

# ---- Dataverse ---------------------------------------------------------------------------------------------
DV_PUBLISHER = {  # shared with claim-intake and crm-mcp-gateway: created only if missing
    "uniquename": "calora",
    "friendlyname": "Calora (demo)",
    "customizationprefix": "cal",
    "customizationoptionvalueprefix": 10000,
}
DV_SOLUTION = {"uniquename": "CaloraTriage", "friendlyname": "Calora Triage", "version": "1.0.0.0"}
DV_ROLE = "Calora Triage Integration"
AI_STATUS_OPTIONS = {
    "Suggested": 100000000,
    "Sent": 100000001,
    "Edited": 100000002,
    "Rejected": 100000003,
    "Escalated": 100000004,
}


@dataclass(frozen=True)
class DvColumn:
    entity: str
    schema_name: str  # e.g. cal_PreferredLanguage; the logical name is its lower-case form
    kind: str  # string | memo | boolean | date | decimal | integer | choice
    label: str
    max_length: int | None = None
    options: dict[str, int] = field(default_factory=dict)

    @property
    def logical_name(self) -> str:
        return self.schema_name.lower()


@dataclass(frozen=True)
class DvTable:
    schema_name: str  # cal_Asset
    label: str
    plural: str
    columns: tuple[DvColumn, ...]

    @property
    def logical_name(self) -> str:
        return self.schema_name.lower()

    @property
    def entity_set(self) -> str:
        return self.logical_name + "s"


DV_COLUMNS: tuple[DvColumn, ...] = (
    DvColumn("contact", "cal_PreferredLanguage", "string", "Preferred language", max_length=10),
    DvColumn(
        "contact", "cal_Vulnerable", "boolean", "Vulnerable"
    ),  # shared with crm-mcp-gateway: reused if present
    DvColumn("contact", "cal_VulnerableNote", "string", "Vulnerable note", max_length=255),
    DvColumn("account", "cal_AccountType", "string", "Account type", max_length=20),
    DvColumn("account", "cal_CustomerSince", "date", "Customer since"),
    DvColumn("incident", "cal_ExternalRef", "string", "External ref", max_length=64),
    DvColumn("incident", "cal_AICategory", "string", "AI category", max_length=40),
    DvColumn("incident", "cal_AISummary", "memo", "AI summary", max_length=4000),
    DvColumn("incident", "cal_AISuggestedReply", "memo", "AI suggested reply", max_length=10000),
    DvColumn("incident", "cal_AIConfidence", "decimal", "AI confidence"),
    DvColumn("incident", "cal_AIStatus", "choice", "AI status", options=AI_STATUS_OPTIONS),
)

DV_TABLES: tuple[DvTable, ...] = (
    DvTable(
        "cal_Asset",
        "Asset (Calora)",
        "Assets (Calora)",
        (
            DvColumn("cal_asset", "cal_SerialNumber", "string", "Serial number", max_length=40),
            DvColumn("cal_asset", "cal_ModelCode", "string", "Model code", max_length=40),
            DvColumn("cal_asset", "cal_Brand", "string", "Brand", max_length=40),
            DvColumn("cal_asset", "cal_InstallDate", "date", "Install date"),
        ),
    ),
    DvTable(
        "cal_ServiceContract",
        "Service contract (Calora)",
        "Service contracts (Calora)",
        (
            DvColumn("cal_servicecontract", "cal_ContractType", "string", "Contract type", max_length=20),
            DvColumn("cal_servicecontract", "cal_StartDate", "date", "Start date"),
            DvColumn("cal_servicecontract", "cal_EndDate", "date", "End date"),
            DvColumn("cal_servicecontract", "cal_AnnualService", "boolean", "Annual service"),
            DvColumn("cal_servicecontract", "cal_ResponseTimeHours", "integer", "Response time (hours)"),
        ),
    ),
)
# lookups from the custom tables to account (navigation property `cal_account`, column `cal_account`)
DV_LOOKUPS: tuple[tuple[str, str], ...] = (
    ("cal_asset", "cal_account_cal_asset"),
    ("cal_servicecontract", "cal_account_cal_servicecontract"),
)
DV_ALTERNATE_KEY = ("incident", "cal_externalref_key", "cal_externalref")

# privileges for the integration role: (privilege name, depth)
DV_PRIVILEGES: tuple[str, ...] = (
    "prvReadContact",
    "prvAppendToContact",
    "prvReadAccount",
    "prvAppendToAccount",
    "prvReadcal_asset",
    "prvReadcal_servicecontract",
    "prvReadIncident",
    "prvCreateIncident",
    "prvWriteIncident",
    "prvAppendIncident",
)
