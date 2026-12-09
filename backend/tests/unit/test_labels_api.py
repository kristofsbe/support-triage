"""Label review API against a temporary copy of the eval dataset."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import httpx
import pytest

from app.core.settings import REPO_ROOT, get_settings

DATASET = REPO_ROOT / "evals" / "dataset"
REPORTS = REPO_ROOT / "evals" / "reports"


@pytest.fixture
def dataset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "dataset"
    d.mkdir()
    # start from an unreviewed copy, whatever the committed review state is
    emails = (DATASET / "emails.jsonl").read_text()
    (d / "emails.jsonl").write_text(emails.replace('"reviewed_by_human": true', '"reviewed_by_human": false'))
    meta = json.loads((DATASET / "dataset_meta.json").read_text())
    meta["labels_reviewed_by_human"] = False
    meta.pop("review_scope", None)
    (d / "dataset_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
    reports = tmp_path / "reports"
    reports.mkdir()
    shutil.copy(
        REPORTS / "2026-12-08-rules.json", reports
    )  # tests stay independent of other committed reports
    s = get_settings()
    monkeypatch.setattr(s, "eval_dataset_dir", d)
    monkeypatch.setattr(s, "eval_reports_dir", reports)
    monkeypatch.setattr(s, "label_editing", True)
    monkeypatch.setattr(s, "label_reviewer", "tester")
    monkeypatch.setattr(s, "admin_password", None)
    return d


@pytest.fixture
async def client(dataset: Path):  # type: ignore[no-untyped-def]
    from app.api.main import create_app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://t") as c:
        yield c


async def test_list_and_progress(client: httpx.AsyncClient) -> None:
    r = (await client.get("/v1/evals/labels")).json()
    assert r["total"] == 60 and r["reviewed"] == 0 and r["editing_enabled"]
    first = r["items"][0]
    assert first["id"] == "eval-001" and first["category"] == "breakdown" and not first["reviewed"]
    assert "rules" in r["setups"]  # the committed rules-only baseline report feeds the error analysis
    assert any(i["disagreements"] == ["rules"] for i in r["items"])


async def test_detail_has_predictions_and_sender(client: httpx.AsyncClient) -> None:
    d = (await client.get("/v1/evals/labels/eval-001")).json()
    assert d["input"]["subject"] and d["expected"]["fields"]["serial"] == "NW-2114-00387-6"
    assert d["sender_contact"]["id"] == "CUST-0001"
    assert [p["setup"] for p in d["predictions"]] == ["rules"]
    assert (await client.get("/v1/evals/labels/nope")).status_code == 404


async def test_confirm_marks_reviewed_and_logs(client: httpx.AsyncClient, dataset: Path) -> None:
    before = (dataset / "emails.jsonl").read_text(encoding="utf-8").splitlines()
    r = await client.post("/v1/evals/labels/eval-002/confirm")
    assert r.status_code == 200 and r.json()["reviewed"]
    after = (dataset / "emails.jsonl").read_text(encoding="utf-8").splitlines()
    changed = [i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    assert changed == [1]  # exactly one line changes: stable formatting
    assert before[1].replace('"reviewed_by_human": false', '"reviewed_by_human": true') == after[1]
    hist = [json.loads(x) for x in (dataset / "label_history.jsonl").read_text().splitlines()]
    assert hist[-1]["id"] == "eval-002" and hist[-1]["action"] == "confirm" and hist[-1]["by"] == "tester"


async def test_save_edits_with_diff_and_key_order(client: httpx.AsyncClient, dataset: Path) -> None:
    d = (await client.get("/v1/evals/labels/eval-001")).json()
    expected = d["expected"] | {"priority": "urgent", "must_not": ["promise a date"]}
    expected["fields"] = d["expected"]["fields"] | {"phone": "  "}  # blank → null
    r = await client.put("/v1/evals/labels/eval-001", json={"expected": expected})
    assert r.status_code == 200, r.text
    line = (dataset / "emails.jsonl").read_text(encoding="utf-8").splitlines()[0]
    rec = json.loads(line)
    assert rec["expected"]["priority"] == "urgent" and rec["reviewed_by_human"] is True
    assert list(rec["expected"]) == [
        "category",
        "priority",
        "language",
        "sentiment",
        "safety",
        "contact_id",
        "fields",
        "expected_route",
        "must_not",
        "notes",
    ]
    assert rec["expected"]["fields"]["phone"] is None
    hist = json.loads((dataset / "label_history.jsonl").read_text().splitlines()[-1])
    assert hist["action"] == "edit"
    assert hist["diff"] == {
        "priority": {"from": "high", "to": "urgent"},
        "must_not": {"from": ["promise a date", "promise a price"], "to": ["promise a date"]},
    }


async def test_invalid_labels_rejected(client: httpx.AsyncClient) -> None:
    d = (await client.get("/v1/evals/labels/eval-001")).json()
    bad = d["expected"] | {"category": "nonsense"}
    assert (await client.put("/v1/evals/labels/eval-001", json={"expected": bad})).status_code == 422
    bad = d["expected"] | {"must_not": ["say hello"]}
    assert (await client.put("/v1/evals/labels/eval-001", json={"expected": bad})).status_code == 422


async def test_meta_flag_flips_only_when_all_reviewed(client: httpx.AsyncClient, dataset: Path) -> None:
    ids = [i["id"] for i in (await client.get("/v1/evals/labels")).json()["items"]]
    for i in ids[:-1]:
        await client.post(f"/v1/evals/labels/{i}/confirm")
    meta = json.loads((dataset / "dataset_meta.json").read_text())
    assert meta["labels_reviewed_by_human"] is False
    assert "review_scope" not in meta
    await client.post(f"/v1/evals/labels/{ids[-1]}/confirm")
    meta = json.loads((dataset / "dataset_meta.json").read_text())
    assert meta["labels_reviewed_by_human"] is True
    # honest about what "reviewed" means
    scope = meta["review_scope"]
    assert scope["reviewed_by_human"] == ["category", "priority", "safety", "expected_route", "must_not"]
    assert set(scope["checked_automatically"]) == {"fields", "contact_id", "language"}
    assert (await client.get("/v1/evals/labels")).json()["reviewed"] == 60


async def test_editing_off_is_read_only(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "label_editing", False)
    assert (await client.get("/v1/evals/labels")).status_code == 200
    assert (await client.post("/v1/evals/labels/eval-001/confirm")).status_code == 403
    d = (await client.get("/v1/evals/labels/eval-001")).json()
    assert (
        await client.put("/v1/evals/labels/eval-001", json={"expected": d["expected"]})
    ).status_code == 403


@pytest.fixture
def with_default_report(dataset: Path) -> None:
    shutil.copy(REPORTS / "2026-12-08-default.json", get_settings().eval_reports_dir)


@pytest.mark.usefixtures("with_default_report")
async def test_detail_shows_what_the_ai_wrote_and_why(client: httpx.AsyncClient) -> None:
    d = (await client.get("/v1/evals/labels/eval-005")).json()
    p = next(x for x in d["predictions"] if x["setup"] == "default")
    draft = p["draft"]
    assert draft["reply"] and draft["reasoning"] and draft["enough_information"] is False
    assert draft["promises_action"] is False and draft["validation_errors"] == []
    assert [c["id"] for c in draft["cited"]] == ["KB-EN-007", "KB-EN-005", "KB-EN-004"]
    assert all(c["title"] for c in draft["cited"])  # titles resolved from data/kb
    assert p["gates"] == [
        {
            "code": "not_enough_information",
            "explanation": "the drafter said the email lacks the information to answer fully",
            "detail": None,
        }
    ]
    judge = p["judge"]
    assert 1 <= judge["overall"] <= 5 and judge["rationale"] and isinstance(judge["violations"], list)
    rules = next(x for x in d["predictions"] if x["setup"] == "rules")
    assert rules["draft"] is None and rules["judge"] is None  # the rules baseline writes no reply


@pytest.mark.usefixtures("with_default_report")
async def test_repeat_contact_is_checkable_from_the_crm_card(client: httpx.AsyncClient) -> None:
    d = (await client.get("/v1/evals/labels/eval-031")).json()
    p = next(x for x in d["predictions"] if x["setup"] == "default")
    gate = next(g for g in p["gates"] if g["code"] == "repeat_contact")
    assert gate["detail"] == "1 open ticket(s) created within 7 days before the email"
    crm = d["crm"]
    assert crm["repeat_contact_days"] == 7 and crm["tickets"]
    repeat = [t for t in crm["tickets"] if t["repeat_contact"]]
    assert len(repeat) == 1 and repeat[0]["status"] == "open" and 0 <= repeat[0]["days_before_email"] <= 7
    assert all(t["created_at"] for t in crm["tickets"])


async def test_gate_details_use_the_policy_thresholds() -> None:
    from app.api.labels import _gate  # pyright: ignore[reportPrivateUsage]

    low = _gate("low_confidence", {"confidence": 0.72, "confidence_source": "jev"}, None)
    assert low.detail == "0.72 (Jev) < 0.85"
    cat = _gate("category_not_auto_sendable", {"category": "breakdown"}, None)
    assert cat.detail and cat.detail.startswith("breakdown is not one of general_question")
    bad = _gate("validation_failed", {}, {"validation_errors": ["language mismatch"]})
    assert bad.detail == "language mismatch"
    assert _gate("future_gate", None, None).explanation == "future gate"


async def test_unknown_sender_has_no_crm_card(client: httpx.AsyncClient) -> None:
    items = (await client.get("/v1/evals/labels")).json()["items"]
    from app.crm.jsonfile import JsonCrm

    known = {c.email.lower() for c in JsonCrm().contacts}
    unknown = next(i for i in items if i["from_email"].lower() not in known)
    assert (await client.get(f"/v1/evals/labels/{unknown['id']}")).json()["crm"] is None


@pytest.fixture
def with_model_reports(dataset: Path) -> None:
    for s in ("default", "default-jev", "haiku"):
        shutil.copy(REPORTS / f"2026-12-08-{s}.json", get_settings().eval_reports_dir)


@pytest.mark.usefixtures("with_model_reports")
async def test_quick_check_queue_puts_disputed_items_first(client: httpx.AsyncClient) -> None:
    q = (await client.get("/v1/evals/labels/check")).json()
    assert q["total"] == 60 and q["model_setups"] == ["default", "default-jev", "haiku"]
    n = q["disputed"]
    assert n == sum(1 for i in q["items"] if i["disputes"]) and n > 0
    assert all(i["disputes"] for i in q["items"][:n]) and not any(i["disputes"] for i in q["items"][n:])
    assert [i["id"] for i in q["items"][:n]] == sorted(i["id"] for i in q["items"][:n])
    assert q["start"] == 0 and all(
        not i["issues"] for i in q["items"]
    )  # the committed dataset passes the checks
    e005 = next(i for i in q["items"] if i["id"] == "eval-005")
    assert e005["disputes"] == [{"field": "route", "models": "review", "key": "auto_send"}]


@pytest.mark.usefixtures("with_model_reports")
async def test_quick_check_resumes_at_first_unreviewed_and_follows_the_label(
    client: httpx.AsyncClient,
) -> None:
    q = (await client.get("/v1/evals/labels/check")).json()
    first = q["items"][0]["id"]
    await client.post(f"/v1/evals/labels/{first}/confirm")
    q2 = (await client.get("/v1/evals/labels/check")).json()
    assert q2["start"] == 1 and q2["reviewed"] == 1
    # accepting the models' answer removes the dispute
    d = (await client.get("/v1/evals/labels/eval-005")).json()
    await client.put(
        "/v1/evals/labels/eval-005", json={"expected": d["expected"] | {"expected_route": "review"}}
    )
    q3 = (await client.get("/v1/evals/labels/check")).json()
    assert next(i for i in q3["items"] if i["id"] == "eval-005")["disputes"] == []


async def test_quick_check_without_model_reports_has_no_disputes(client: httpx.AsyncClient) -> None:
    q = (await client.get("/v1/evals/labels/check")).json()
    assert q["disputed"] == 0 and q["model_setups"] == []  # only the rules baseline report is present
