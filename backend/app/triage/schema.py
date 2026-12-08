"""The triage workflow DAG (see README §Architecture)."""

from __future__ import annotations

from app.engine.workflow import WorkflowSchema
from app.triage.nodes.classify import ClassifyNode, TriageRouter
from app.triage.nodes.intake import CrmLookupNode, GuardNode, NormaliseNode, SafetyRuleNode
from app.triage.nodes.outbound import (
    CloseNode,
    CrmWriteNode,
    EscalateNode,
    ReviewNode,
    SafetyTemplateNode,
    SendReplyNode,
)
from app.triage.nodes.reply import DecideNode, DraftReplyNode, RetrieveNode

_NODES = [
    GuardNode(),
    NormaliseNode(),
    SafetyRuleNode(),
    CrmLookupNode(),
    ClassifyNode(),
    TriageRouter(),
    CloseNode(),
    SafetyTemplateNode(),
    EscalateNode(),
    RetrieveNode(),
    DraftReplyNode(),
    DecideNode(),
    ReviewNode(),
    CrmWriteNode(),
    SendReplyNode(),
]

TRIAGE_SCHEMA = WorkflowSchema(
    name="triage",
    start="guard",
    nodes={n.name: n for n in _NODES},
    edges={
        "normalise": "safety_rules",
        "crm_lookup": "classify",
        "classify": "triage_router",
        "safety_template": "escalate",
        "escalate": "review",
        "retrieve": "draft_reply",
        "draft_reply": "decide",
        "send_reply": None,
        "close": None,
    },
)
TRIAGE_SCHEMA.validate()
