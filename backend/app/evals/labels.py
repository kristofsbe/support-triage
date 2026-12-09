"""Eval-label review: read and edit `evals/dataset/emails.jsonl` (dev only, LABEL_EDITING=true).

- The JSONL format is kept byte-stable: one `json.dumps(record, ensure_ascii=False)` per line, key order
  preserved, so an edit changes exactly one line in the diff.
- Each record carries `reviewed_by_human`; every confirm/edit is appended to `label_history.jsonl`
  (who, when, diff). `dataset_meta.json` gets `labels_reviewed_by_human: true` only when all items are reviewed.
- Writes are atomic (temp file + rename) and serialised with a process lock plus an fcntl file lock.
"""

from __future__ import annotations

import fcntl
import getpass
import json
import threading
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.settings import Settings
from app.domain.models import Category, Priority

MUST_NOT_VOCABULARY = (
    "promise a date",
    "promise a price",
    "offer a refund",
    "make a warranty decision",
    "give a normal answer to a safety issue",
    "mention being an AI",
    "reply at all",
)
FIELD_NAMES = (
    "serial",
    "error_code",
    "brand",
    "model",
    "invoice_number",
    "contract_number",
    "name",
    "phone",
    "address",
    "preferred_date",
)

_lock = threading.Lock()


class LabelFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    serial: str | None = None
    error_code: str | None = None
    brand: str | None = None
    model: str | None = None
    invoice_number: str | None = None
    contract_number: str | None = None
    name: str | None = None
    phone: str | None = None
    address: str | None = None
    preferred_date: str | None = None


class ExpectedLabels(BaseModel):
    """The editable label set of one eval item (mirrors the `expected` object in emails.jsonl)."""

    model_config = ConfigDict(extra="forbid")
    category: Category
    priority: Priority
    language: Literal["nl", "fr", "en", "other"]
    sentiment: Literal["negative", "neutral", "positive"] | None = None
    safety: bool
    contact_id: str | None = None
    fields: LabelFields = Field(default_factory=LabelFields)
    expected_route: Literal["auto_send", "review", "close"]
    must_not: list[Literal[MUST_NOT_VOCABULARY]] = Field(default_factory=list)  # type: ignore[valid-type]
    notes: str | None = None


def _blank(v: Any) -> Any:
    return None if isinstance(v, str) and not v.strip() else v


#: written to dataset_meta.json once every item is confirmed or edited
REVIEW_SCOPE: dict[str, Any] = {
    "reviewed_by_human": ["category", "priority", "safety", "expected_route", "must_not"],
    "checked_automatically": {
        "fields": "every extracted value appears in the email text (app/evals/mechanical.py)",
        "contact_id": "equals the seed-CRM contact of the sender address",
        "language": "matches the keyword detector, or every model agreed with the label",
    },
    "not_reviewed": ["sentiment", "notes"],
}


class LabelStore:
    def __init__(self, settings: Settings) -> None:
        self.dir = settings.eval_dataset_dir
        self.reports_dir = settings.eval_reports_dir
        self.reviewer = settings.label_reviewer or _os_user()

    @property
    def emails_path(self) -> Path:
        return self.dir / "emails.jsonl"

    @property
    def meta_path(self) -> Path:
        return self.dir / "dataset_meta.json"

    @property
    def history_path(self) -> Path:
        return self.dir / "label_history.jsonl"

    # ------------------------------------------------------------------ read
    def records(self) -> list[dict[str, Any]]:
        lines = self.emails_path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def get(self, item_id: str) -> dict[str, Any]:
        for r in self.records():
            if r["id"] == item_id:
                return r
        raise KeyError(item_id)

    def history(self, item_id: str | None = None) -> list[dict[str, Any]]:
        if not self.history_path.exists():
            return []
        rows = [
            json.loads(x) for x in self.history_path.read_text(encoding="utf-8").splitlines() if x.strip()
        ]
        return [r for r in rows if item_id is None or r["id"] == item_id]

    def predictions(self) -> dict[str, list[dict[str, Any]]]:
        """Per eval item: what the latest full report of each setup predicted (for error analysis)."""
        latest: dict[str, dict[str, Any]] = {}
        if self.reports_dir.exists():
            for p in sorted(self.reports_dir.glob("*.json")):
                try:
                    rep = json.loads(p.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                if (
                    rep.get("dataset", "eval") != "eval"
                    or rep.get("subset") != "full"
                    or "per_item" not in rep
                ):
                    continue
                setup = str(rep.get("setup"))
                if setup not in latest or str(rep.get("created", "")) >= str(
                    latest[setup].get("created", "")
                ):
                    latest[setup] = rep | {"_name": p.stem}
        out: dict[str, list[dict[str, Any]]] = {}
        for setup, rep in sorted(latest.items()):
            for item in rep["per_item"]:
                got = item.get("got") or {}
                out.setdefault(item["id"], []).append(
                    {
                        "setup": setup,
                        "report": rep["_name"],
                        "llm_mode": rep.get("llm_mode"),
                        "category": got.get("category"),
                        "priority": got.get("priority"),
                        "language": got.get("language"),
                        "route": got.get("route"),
                        "safety": got.get("safety"),
                        "confidence": got.get("confidence"),
                        "contact_id": got.get("contact_id"),
                        "error": item.get("error"),
                        "reasons": item.get("reasons") or [],
                        "decision_inputs": item.get("decision_inputs"),
                        "draft": item.get("draft"),
                        "judge": item.get("judge"),
                        "jev": got.get("jev"),
                    }
                )
        return out

    # ------------------------------------------------------------------ write
    def confirm(self, item_id: str, actor: str | None = None) -> dict[str, Any]:
        with self._locked():
            records = self.records()
            rec = _find(records, item_id)
            rec["reviewed_by_human"] = True
            self._write(records)
            self._log(item_id, "confirm", actor, {})
            self._update_meta(records)
            return rec

    def save(self, item_id: str, labels: ExpectedLabels, actor: str | None = None) -> dict[str, Any]:
        with self._locked():
            records = self.records()
            rec = _find(records, item_id)
            new = labels.model_dump(mode="json")
            new["fields"] = {k: _blank(v) for k, v in new["fields"].items()}
            new["contact_id"] = _blank(new["contact_id"])
            new["notes"] = _blank(new["notes"])
            old = rec["expected"]
            diff = _diff(old, new)
            rec["expected"] = _merge_ordered(old, new)
            rec["reviewed_by_human"] = True
            self._write(records)
            self._log(item_id, "edit" if diff else "confirm", actor, diff)
            self._update_meta(records)
            return rec

    @contextmanager
    def _locked(self) -> Generator[None]:
        with _lock, (self.dir / ".labels.lock").open("w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def _write(self, records: list[dict[str, Any]]) -> None:
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        _atomic_write(self.emails_path, text)

    def _log(self, item_id: str, action: str, actor: str | None, diff: dict[str, Any]) -> None:
        row = {
            "id": item_id,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "by": actor or self.reviewer,
            "action": action,
            "diff": diff,
        }
        with self.history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _update_meta(self, records: list[dict[str, Any]]) -> None:
        meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
        done = bool(records) and all(r.get("reviewed_by_human") for r in records)
        scope = REVIEW_SCOPE if done else None
        if meta.get("labels_reviewed_by_human") != done or meta.get("review_scope") != scope:
            meta["labels_reviewed_by_human"] = done
            if scope:
                meta["review_scope"] = scope  # say exactly what "reviewed by a human" covers
            else:
                meta.pop("review_scope", None)
            _atomic_write(self.meta_path, json.dumps(meta, indent=2, ensure_ascii=False) + "\n")


def _os_user() -> str:
    try:
        return getpass.getuser()
    except OSError:
        return "reviewer"


def _find(records: list[dict[str, Any]], item_id: str) -> dict[str, Any]:
    for r in records:
        if r["id"] == item_id:
            return r
    raise KeyError(item_id)


def _merge_ordered(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """New values in the old key order (new keys appended), so the JSONL line diff stays minimal."""
    out: dict[str, Any] = {}
    for k, v in old.items():
        if k in new:
            out[k] = _merge_ordered(v, new[k]) if isinstance(v, dict) and isinstance(new[k], dict) else new[k]
    for k, v in new.items():
        if k not in out and not (k in ("sentiment", "notes") and v is None and k not in old):
            out[k] = v
    return out


def _diff(old: dict[str, Any], new: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    d: dict[str, Any] = {}
    for k in dict.fromkeys([*old, *new]):
        a, b = old.get(k), new.get(k)
        key = f"{prefix}{k}"
        if isinstance(a, dict) and isinstance(b, dict):
            d |= _diff(a, b, prefix=f"{key}.")
        elif a != b and not (a is None and b is None):
            d[key] = {"from": a, "to": b}
    return d


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
