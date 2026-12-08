"""Live-CRM setup and verification (Salesforce Developer org, Dynamics 365 Customer Service trial).

`python -m app.cli crm-setup salesforce|dataverse [--dry-run | --offline]` creates this demo's schema and
permissions; `python -m app.cli crm-verify salesforce|dataverse [--dry-run | --offline] [--cleanup]` exercises the
adapters against it. Both are idempotent (every step checks first). The orgs are shared with the other Calora
demos, so the conventions are shared too: Salesforce admin alias `demo` and External Client App `ai-demos`,
Dataverse app `ai-demos-crm` and publisher `calora` (created only if missing), shared columns reused, and the
DATAVERSE_ENV_NAME safety check before any Dataverse call that writes.
"""
