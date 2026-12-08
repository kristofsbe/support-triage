"""Business policy: every knob that decides what the system may do on its own lives here.

Change policy by changing this file (reviewed in a pull request, measured by the evals). It is deliberately
not runtime-editable: a threshold that drives automatic replies to customers should have an audit trail.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.domain.models import Category, Priority

# --- auto-send gates (see decide.py) -------------------------------------------------------------------
#: Only these categories may ever be answered without a human.
AUTO_SEND_CATEGORIES: frozenset[str] = frozenset(
    {Category.general_question, Category.maintenance_booking, Category.invoice_billing}
)
#: Minimum self-reported model confidence for auto-send (used when no Jev probability is available).
AUTO_SEND_THRESHOLD = 0.85
#: Minimum Jev probability that the proposed category is correct (gate 4 when the Jev check ran).
#: Jev answers a yes/no question with a probability instead of a self-report. Starting value; tune it on the
#: eval calibration table against a pinned Jev version.
JEV_CATEGORY_THRESHOLD = 0.85
#: Another open ticket from the same contact within this window sends the email to a human.
REPEAT_CONTACT_DAYS = 7

# --- trust in model output ------------------------------------------------------------------------------
#: Heuristic stand-ins (e.g. a replay cache miss): never sent without a human.
UNTRUSTED_SOURCES = frozenset({"fake", "fake_fallback"})
#: Hand-written synthetic outputs: allowed to auto-send only in demo mode.
SYNTHETIC_SOURCES = frozenset({"fixture", "replay_synthetic"})


def output_trusted(sources: Iterable[str | None], *, demo_mode: bool) -> bool:
    """Real model output (live, or a replayed recording) is trusted; the heuristic fake never is;
    hand-written synthetic fixtures only in demo mode."""
    present = {s for s in sources if s}
    if present & UNTRUSTED_SOURCES:
        return False
    return demo_mode or not (present & SYNTHETIC_SOURCES)


# --- SLA (BR8) ------------------------------------------------------------------------------------------
SLA_REVIEW_SECONDS = 4 * 3600
SLA_URGENT_SECONDS = 15 * 60
SLA_REVIEW_SECONDS_DEMO = 2 * 60
SLA_URGENT_SECONDS_DEMO = 30


def sla_seconds(priority: Priority | str, *, demo_mode: bool) -> int:
    """How long a review item may stay untouched before it is escalated (priority +1, flagged)."""
    urgent = Priority(priority) == Priority.urgent
    if demo_mode:
        return SLA_URGENT_SECONDS_DEMO if urgent else SLA_REVIEW_SECONDS_DEMO
    return SLA_URGENT_SECONDS if urgent else SLA_REVIEW_SECONDS


def sla_sweep_interval_seconds(*, demo_mode: bool) -> int:
    return 30 if demo_mode else 300
