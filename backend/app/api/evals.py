"""Eval reports (written by `python -m app.evals.run`) for the Evals page."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.auth import require_auth
from app.api.schemas import EvalReportSummary
from app.core.settings import get_settings

router = APIRouter(prefix="/v1/evals", tags=["evals"], dependencies=[Depends(require_auth)])


def _report_summary(path_name: str, data: dict[str, Any]) -> EvalReportSummary:
    m = data.get("metrics", {})
    return EvalReportSummary(
        name=path_name,
        setup=str(data.get("setup", "?")),
        created=data.get("created"),
        mode=data.get("llm_mode"),
        n=data.get("n"),
        category_accuracy=m.get("category_accuracy"),
        wrong_auto_send_rate=m.get("wrong_auto_send_rate"),
        cost_per_email_usd=m.get("cost_per_email_usd"),
        synthetic=bool(data.get("synthetic", False)),
    )


@router.get("/reports", response_model=list[EvalReportSummary])
async def eval_reports() -> list[EvalReportSummary]:
    out: list[EvalReportSummary] = []
    if get_settings().eval_reports_dir.exists():
        for p in sorted(get_settings().eval_reports_dir.glob("*.json"), reverse=True):
            try:
                out.append(_report_summary(p.stem, json.loads(p.read_text(encoding="utf-8"))))
            except (ValueError, OSError):
                continue
    return out


@router.get("/reports/{name}")
async def eval_report(name: str) -> dict[str, Any]:
    p = (get_settings().eval_reports_dir / f"{name}.json").resolve()
    if p.parent != get_settings().eval_reports_dir.resolve() or not p.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "report not found")
    return json.loads(p.read_text(encoding="utf-8"))
