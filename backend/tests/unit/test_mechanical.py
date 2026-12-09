"""The automatic part of the label review: extracted fields, contact and language (app/evals/mechanical.py)."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from app.core.settings import REPO_ROOT
from app.crm.jsonfile import JsonCrm
from app.evals.mechanical import check_item, norm

DATASET = REPO_ROOT / "evals" / "dataset" / "emails.jsonl"
RECORDS = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
CONTACTS = {c.email.lower(): c.id for c in JsonCrm().contacts}


def rec(**over: Any) -> dict[str, Any]:
    r = copy.deepcopy(next(x for x in RECORDS if x["id"] == "eval-001"))
    for k, v in over.items():
        section, key = k.split("__", 1) if "__" in k else ("expected", k)
        target = r["expected"]["fields"] if section == "fields" else r[section]
        target[key] = v
    return r


@pytest.mark.parametrize("r", RECORDS, ids=lambda r: r["id"])
def test_dataset_labels_pass_the_mechanical_checks(r: dict[str, Any]) -> None:
    assert check_item(r, contacts_by_email=CONTACTS) == []


def test_norm_ignores_case_accents_spacing_and_punctuation() -> None:
    assert norm("0476 58 20 13") == norm("0476/582013") == "0476582013"
    assert norm("Rue de l'Église 4") in norm("habite rue de l’eglise 4, Namur")


def test_a_field_missing_from_the_email_is_flagged_in_words() -> None:
    issues = check_item(rec(fields__serial="NW-9999-00000-0"), contacts_by_email=CONTACTS)
    assert [(i.field, i.message) for i in issues] == [
        ("fields.serial", "The serial number “NW-9999-00000-0” does not appear in the email.")
    ]


def test_a_model_may_appear_by_its_name() -> None:
    r = rec()
    assert r["expected"]["fields"]["model"] == "NW-AQ9" and "NW-AQ9" not in r["input"]["body"]
    assert check_item(r, contacts_by_email=CONTACTS) == []  # "Noordwind Aqua 9" in the body


def test_contact_must_match_the_crm_by_sender_address() -> None:
    wrong = check_item(rec(contact_id="CUST-0002"), contacts_by_email=CONTACTS)
    assert [i.message for i in wrong] == [
        "The contact is CUST-0002, but the sender address belongs to CUST-0001 in the CRM."
    ]
    empty = check_item(rec(contact_id=None), contacts_by_email=CONTACTS)
    assert empty[0].message.startswith("The contact is empty")
    unknown = check_item(rec(input__from_email="nobody@nowhere.example"), contacts_by_email=CONTACTS)
    assert unknown[0].message == "The contact is set to CUST-0001, but the sender address is not in the CRM."


def test_language_mismatch_unless_the_models_agreed() -> None:
    r = rec(language="fr")  # eval-001 is Dutch
    assert [i.field for i in check_item(r, contacts_by_email=CONTACTS)] == ["language"]
    assert check_item(r, contacts_by_email=CONTACTS, models_agree_on_language=True) == []
