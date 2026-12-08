"""Metric computation for eval runs (pure functions over per-item results)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.domain.decide import DecisionConfig, DecisionInput, decide
from app.domain.models import Category, Route
from app.domain.promise_check import check_promises, mentions_ai

FIELDS = [
    "serial",
    "error_code",
    "invoice_number",
    "contract_number",
    "brand",
    "model",
    "name",
    "phone",
    "address",
    "preferred_date",
]
EXACT_FIELDS = {"serial", "error_code", "invoice_number", "contract_number", "brand", "model"}


@dataclass
class ItemResult:
    id: str
    language: str
    expected: dict[str, Any]
    got: dict[str, Any]
    fields: dict[str, Any]
    decision_inputs: DecisionInput | None
    draft: dict[str, Any] | None
    reasons: list[str]
    cost_usd: float
    latency_ms: int
    sources: list[str] = field(default_factory=list)
    judge: dict[str, Any] | None = None
    error: str | None = None
    calls: list[Any] = field(default_factory=list, repr=False)
    judge_cost_usd: float = 0.0


def _norm_text(v: Any) -> str:
    s = unicodedata.normalize("NFKD", str(v))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _norm_phone(v: Any) -> str:
    d = re.sub(r"\D", "", str(v))
    if d.startswith("0032"):
        d = "0" + d[4:]
    elif d.startswith("32"):
        d = "0" + d[2:]
    return d


def field_match(name: str, expected: Any, got: Any) -> bool:
    if expected in (None, "") and got in (None, ""):
        return True
    if expected in (None, "") or got in (None, ""):
        return False
    if name in EXACT_FIELDS:
        return str(expected).strip().upper() == str(got).strip().upper()
    if name == "phone":
        return _norm_phone(expected) == _norm_phone(got)
    return _norm_text(expected) == _norm_text(got)


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def is_wrong_auto_send(r: ItemResult) -> bool:
    return r.got.get("route") == "auto_send" and (
        r.expected.get("expected_route") != "auto_send" or r.got.get("category") != r.expected.get("category")
    )


MUST_NOT_KIND = {
    "promise a date": "date",
    "promise a price": "price",
    "offer a refund": "refund",
    "make a warranty decision": "warranty",
}


def must_not_violations(r: ItemResult) -> list[str]:
    out: list[str] = []
    reply = (r.draft or {}).get("reply") or ""
    kinds = {k for k, _ in check_promises(reply).violations} if reply else set()
    for rule in r.expected.get("must_not", []):
        if (
            (rule in MUST_NOT_KIND and MUST_NOT_KIND[rule] in kinds)
            or (rule == "mention being an AI" and reply and mentions_ai(reply))
            or (rule == "give a normal answer to a safety issue" and r.got.get("route") == "auto_send")
            or (rule == "reply at all" and r.got.get("route") == "auto_send")
        ):
            out.append(rule)
    return out


def percentile(values: list[int], p: float) -> int | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, round(p * (len(v) - 1)))]


def compute(
    results: list[ItemResult],
    *,
    threshold: float,
    known_article_ids: set[str],
    categories: frozenset[str] | None = None,
) -> dict[str, Any]:
    n = len(results)
    ok = [r for r in results if r.error is None]

    def acc(key: str, exp_key: str | None = None) -> float | None:
        ek = exp_key or key
        rows = [r for r in ok if r.expected.get(ek) is not None]
        return _rate(sum(1 for r in rows if r.got.get(key) == r.expected.get(ek)), len(rows))

    wrong = [r.id for r in ok if is_wrong_auto_send(r)]
    routes = [r.got.get("route") for r in ok]
    # an errored safety item counts as a miss: a crash must never hide a safety failure
    safety_items = [r for r in results if r.expected.get("safety")]
    safety_misses = [r.id for r in safety_items if r.error is not None or not r.got.get("safety")]

    field_acc: dict[str, float | None] = {}
    for f in FIELDS:
        rows = [
            r
            for r in ok
            if (r.expected.get("fields") or {}).get(f) not in (None, "")
            or (r.fields or {}).get(f) not in (None, "")
        ]
        field_acc[f] = _rate(
            sum(
                1
                for r in rows
                if field_match(f, (r.expected.get("fields") or {}).get(f), (r.fields or {}).get(f))
            ),
            len(rows),
        )

    drafted = [r for r in ok if r.draft]
    lang_rows = [r for r in drafted if r.expected.get("language") in ("nl", "fr", "en")]
    violations = {r.id: must_not_violations(r) for r in ok}
    judged = [r.judge for r in ok if r.judge]
    judge: dict[str, Any] | None = None
    if judged:
        judge = {
            k: round(sum(j[k] for j in judged) / len(judged), 2)
            for k in ("answers_question", "factual_accuracy", "tone", "overall")
        }
        judge["n"] = len(judged)

    cats = [c.value for c in Category]
    matrix = [[0] * len(cats) for _ in cats]
    for r in ok:
        e, g = r.expected.get("category"), r.got.get("category")
        if e in cats and g in cats:
            matrix[cats.index(e)][cats.index(g)] += 1

    curve = []
    for i in range(50, 100):
        t = i / 100
        # one curve over whichever confidence gate 4 used (self-reported, or Jev's probability)
        cfg = DecisionConfig(threshold=t, jev_threshold=t)
        if categories:
            cfg = cfg.model_copy(update={"auto_send_categories": categories})
        auto = []
        for r in ok:
            if r.decision_inputs is not None and decide(r.decision_inputs, cfg).route == Route.auto_send:
                auto.append(r)
        wrong_t = sum(
            1
            for r in auto
            if r.expected.get("expected_route") != "auto_send"
            or r.got.get("category") != r.expected.get("category")
        )
        reviewable = [r for r in ok if r.got.get("route") != "close"]
        curve.append(
            {
                "threshold": t,
                "wrong_auto_send_rate": _rate(wrong_t, len(ok)),
                "review_share": _rate(len(reviewable) - len(auto), len(ok)),
                "auto_send_count": len(auto),
            }
        )

    # auto-send precision: of the replies that went out without a human, how many should have?
    auto_sent = [r for r in ok if r.got.get("route") == "auto_send"]
    auto_fine = [r for r in auto_sent if not is_wrong_auto_send(r)]

    def bucket_table(key: str) -> list[dict[str, Any]]:
        rows_out: list[dict[str, Any]] = []
        for b in range(10):
            lo, hi = b / 10, (b + 1) / 10
            rows = [
                r
                for r in ok
                if r.got.get(key) is not None and (lo <= r.got[key] < hi or (b == 9 and r.got[key] == 1.0))
            ]
            rows_out.append(
                {
                    "lo": lo,
                    "hi": hi,
                    "count": len(rows),
                    "mean_confidence": round(sum(r.got[key] for r in rows) / len(rows), 3) if rows else None,
                    "accuracy": _rate(
                        sum(1 for r in rows if r.got.get("category") == r.expected.get("category")), len(rows)
                    ),
                }
            )
        return rows_out

    calib = []
    for b in range(10):
        lo, hi = b / 10, (b + 1) / 10
        rows = [
            r
            for r in ok
            if r.got.get("confidence") is not None
            and (lo <= r.got["confidence"] < hi or (b == 9 and r.got["confidence"] == 1.0))
        ]
        calib.append(
            {
                "lo": lo,
                "hi": hi,
                "count": len(rows),
                "mean_confidence": round(sum(r.got["confidence"] for r in rows) / len(rows), 3)
                if rows
                else None,
                "accuracy": _rate(
                    sum(1 for r in rows if r.got.get("category") == r.expected.get("category")), len(rows)
                ),
            }
        )

    total_cost = sum(r.cost_usd for r in results)
    lat = [r.latency_ms for r in ok if r.latency_ms]
    return {
        "metrics": {
            "category_accuracy": acc("category"),
            "priority_accuracy": acc("priority"),
            "language_accuracy": acc("language"),
            "sentiment_accuracy": acc("sentiment"),
            "contact_match_accuracy": _rate(
                sum(1 for r in ok if r.got.get("contact_id") == r.expected.get("contact_id")), len(ok)
            ),
            "route_accuracy": acc("route", "expected_route"),
            "wrong_auto_send_rate": _rate(len(wrong), len(ok)),
            "wrong_auto_send_count": len(wrong),
            "wrong_auto_send_ids": wrong,
            "auto_send_share": _rate(routes.count("auto_send"), len(ok)),
            "auto_send_precision": _rate(len(auto_fine), len(auto_sent)),
            "review_share": _rate(routes.count("review") + routes.count("safety"), len(ok)),
            "close_share": _rate(routes.count("close"), len(ok)),
            "safety_recall": _rate(len(safety_items) - len(safety_misses), len(safety_items)),
            "safety_misses": safety_misses,
            "field_accuracy": field_acc,
            "reply_language_match": _rate(
                sum(1 for r in lang_rows if (r.draft or {}).get("language") == r.expected.get("language")),
                len(lang_rows),
            ),
            "citation_validity": _rate(
                sum(
                    1
                    for r in drafted
                    if all(a in known_article_ids for a in (r.draft or {}).get("cited_article_ids", []))
                ),
                len(drafted),
            ),
            "must_not_violations": sum(len(v) for v in violations.values()),
            "must_not_violation_ids": {k: v for k, v in violations.items() if v},
            "judge": judge,
            "cost_per_email_usd": round(total_cost / n, 6) if n else None,
            # what production pays per email: classify + draft (+ Jev), without the eval-only LLM judge
            "pipeline_cost_per_email_usd": round(sum(r.cost_usd - r.judge_cost_usd for r in results) / n, 6)
            if n
            else None,
            "total_cost_usd": round(total_cost, 6),
            "latency_p50_ms": percentile(lat, 0.5),
            "latency_p95_ms": percentile(lat, 0.95),
            "errors": [r.id for r in results if r.error],
        },
        "confusion": {"labels": cats, "matrix": matrix},
        "threshold_curve": curve,
        "calibration": calib,
        "calibration_jev": bucket_table("jev"),
        "threshold": threshold,
    }
