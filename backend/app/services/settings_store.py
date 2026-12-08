"""Runtime-editable settings (thresholds, auto-send categories) stored in app_settings."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import get_settings
from app.core.tables import SettingRow
from app.domain.decide import DecisionConfig
from app.domain.models import Category

KEY = "triage"


class TriageSettings(BaseModel):
    auto_send_threshold: float = Field(ge=0, le=1)
    auto_send_categories: list[Category]


def defaults() -> TriageSettings:
    s = get_settings()
    return TriageSettings(
        auto_send_threshold=s.auto_send_threshold,
        auto_send_categories=[Category(c) for c in s.auto_send_categories],
    )


async def load_triage_settings(session: AsyncSession) -> TriageSettings:
    row = (await session.execute(select(SettingRow).where(SettingRow.key == KEY))).scalar_one_or_none()
    if row is None:
        return defaults()
    merged: dict[str, Any] = defaults().model_dump() | row.value
    return TriageSettings.model_validate(merged)


async def save_triage_settings(session: AsyncSession, value: TriageSettings) -> TriageSettings:
    data = value.model_dump(mode="json")
    await session.execute(
        insert(SettingRow)
        .values(key=KEY, value=data)
        .on_conflict_do_update(index_elements=[SettingRow.key], set_={"value": data})
    )
    await session.commit()
    return value


def to_decision_config(t: TriageSettings) -> DecisionConfig:
    return DecisionConfig(
        auto_send_categories=frozenset(c.value for c in t.auto_send_categories),
        threshold=t.auto_send_threshold,
    )
