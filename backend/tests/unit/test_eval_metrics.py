from app.evals.metrics import ItemResult, compute
from app.evals.report import render_markdown


def item(
    i: int, *, route: str, expected_route: str, cat: str, exp_cat: str, conf: float, jev: float | None
) -> ItemResult:
    return ItemResult(
        id=f"e{i}",
        language="nl",
        expected={
            "category": exp_cat,
            "expected_route": expected_route,
            "priority": "normal",
            "language": "nl",
            "safety": False,
            "fields": {},
        },
        got={
            "category": cat,
            "route": route,
            "confidence": conf,
            "jev": jev,
            "priority": "normal",
            "language": "nl",
            "safety": False,
        },
        fields={},
        decision_inputs=None,
        draft=None,
        reasons=[],
        cost_usd=0.001,
        latency_ms=10,
    )


def test_auto_send_precision_and_jev_calibration() -> None:
    results = [
        item(
            1,
            route="auto_send",
            expected_route="auto_send",
            cat="invoice_billing",
            exp_cat="invoice_billing",
            conf=0.95,
            jev=0.93,
        ),
        item(
            2,
            route="auto_send",
            expected_route="review",
            cat="invoice_billing",
            exp_cat="invoice_billing",
            conf=0.95,
            jev=0.91,
        ),
        item(
            3,
            route="auto_send",
            expected_route="auto_send",
            cat="general_question",
            exp_cat="complaint",
            conf=0.92,
            jev=0.22,
        ),
        item(
            4,
            route="review",
            expected_route="review",
            cat="breakdown",
            exp_cat="breakdown",
            conf=0.9,
            jev=None,
        ),
    ]
    out = compute(results, threshold=0.85, known_article_ids=set())
    m = out["metrics"]
    assert m["auto_send_share"] == 0.75 and m["auto_send_precision"] == round(1 / 3, 4)
    jev = {(b["lo"]): b for b in out["calibration_jev"] if b["count"]}
    assert jev[0.9]["count"] == 2 and jev[0.9]["accuracy"] == 1.0
    assert jev[0.2]["count"] == 1 and jev[0.2]["accuracy"] == 0.0
    report = {
        "name": "t",
        "setup": "default-jev",
        "subset": "full",
        "description": "",
        "created": "now",
        "llm_mode": "replay",
        "dataset": "eval",
        "n": 4,
        "threshold": 0.85,
        "models": {"classify": "a", "reply": "b", "judge": None},
        "labels_reviewed_by_human": False,
        "per_item": [],
        **out,
    }
    md = render_markdown(report)
    assert "Auto-send precision" in md and "Calibration: Jev vs self-reported" in md
