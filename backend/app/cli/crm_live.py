"""`crm-setup` and `crm-verify` for the live Salesforce / Dataverse orgs (see docs/architecture.md §CRM).

--dry-run prints the plan (reading the org to see what exists; nothing is written); --offline prints it without
contacting anything. Every real run is idempotent: existing components are reused, seed records found again.
"""

from __future__ import annotations

from typing import Literal

import httpx

from app.core.settings import get_settings
from app.crm.live.plan import Plan, SafetyError
from app.crm.salesforce import CrmPermanentError, CrmTransientError

CrmError = (CrmPermanentError, CrmTransientError)

Crm = Literal["salesforce", "dataverse"]


async def _plan(
    crm: Crm, command: str, *, offline: bool, cleanup: bool, cases_only: bool = False
) -> tuple[Plan, object | None]:
    settings = get_settings()
    if crm == "salesforce":
        from app.crm.live import salesforce_live as sf

        cli = sf.SfCli()
        if command == "setup":
            return sf.build_setup_plan(settings, cli, offline=offline), None
        return sf.build_verify_plan(
            settings, cli, offline=offline, cleanup=cleanup, cases_only=cases_only
        ), None
    from app.crm.live import dataverse_live as dv

    admin = None if offline else dv.DataverseAdmin(settings)
    if command == "setup":
        return await dv.build_setup_plan(settings, admin), admin
    return await dv.build_verify_plan(settings, admin, cleanup=cleanup, cases_only=cases_only), admin


async def run(
    crm: Crm, command: str, *, dry_run: bool, offline: bool, cleanup: bool = False, cases_only: bool = False
) -> int:
    admin = None
    try:
        plan, admin = await _plan(
            crm, command, offline=offline, cleanup=cleanup or cases_only, cases_only=cases_only
        )
        print(plan.render())
        if dry_run or offline:
            print("\ndry run: nothing was written" + (" (offline: nothing was contacted)" if offline else ""))
            return 0
        print("\nrunning:")
        await plan.execute()
        print("done")
        return 0
    except SafetyError as exc:
        print(f"REFUSED: {exc}")
        return 2
    except (AssertionError, RuntimeError) as exc:
        print(f"FAILED: {exc}")
        return 1
    except CrmError as exc:  # the adapter itself failed: that is what verify is for
        print(f"FAILED: {type(exc).__name__}: {exc}")
        return 1
    except httpx.HTTPError as exc:  # e.g. a timeout; metadata calls may still complete server-side, so re-run
        # never str(exc): it carries the org URL
        status = f" HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else ""
        print(f"FAILED: {type(exc).__name__}{status}; re-running is safe (every step checks first)")
        return 1
    finally:
        aclose = getattr(admin, "aclose", None)
        if aclose is not None:
            await aclose()
