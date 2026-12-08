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
    for name in ("emails.jsonl", "dataset_meta.json"):
        shutil.copy(DATASET / name, d / name)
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
    await client.post(f"/v1/evals/labels/{ids[-1]}/confirm")
    meta = json.loads((dataset / "dataset_meta.json").read_text())
    assert meta["labels_reviewed_by_human"] is True
    assert (await client.get("/v1/evals/labels")).json()["reviewed"] == 60


async def test_editing_off_is_read_only(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "label_editing", False)
    assert (await client.get("/v1/evals/labels")).status_code == 200
    assert (await client.post("/v1/evals/labels/eval-001/confirm")).status_code == 403
    d = (await client.get("/v1/evals/labels/eval-001")).json()
    assert (
        await client.put("/v1/evals/labels/eval-001", json={"expected": d["expected"]})
    ).status_code == 403
